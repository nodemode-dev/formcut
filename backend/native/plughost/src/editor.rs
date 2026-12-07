//! Editor mode: the requests of serve mode plus `editor` (open a plugin's own editor in a window of this process),
//! `editor_state` (whether it is still open) and `editor_close`. The window's event loop owns the main thread, as
//! plugin editors require; requests arrive from a reader thread as user events, and the loop also serves the
//! timers and descriptors the editors registered (runloop.rs).

use std::collections::HashMap;
use std::io::{self, BufReader, BufWriter, Stdout};
use std::time::{Duration, Instant};

use serde_json::{json, Value};
use winit::application::ApplicationHandler;
use winit::dpi::PhysicalSize;
use winit::event::WindowEvent;
use winit::event_loop::{ActiveEventLoop, ControlFlow, EventLoop};
use winit::raw_window_handle::{HasWindowHandle, RawWindowHandle};
use winit::window::{Window, WindowId};

use crate::plugin::Parent;
use crate::proto::{self, Message};
use crate::{handle, Slots};

enum Event {
    Request(Message),
    Closed,
}

struct App {
    slots: Slots,
    windows: HashMap<WindowId, (String, Window)>,
    output: BufWriter<Stdout>,
}

// an X11 window id is a c_ulong, 64 bits here and 32 on Windows, where the variant exists but is never used
#[allow(clippy::useless_conversion)]
fn parent(window: &Window) -> Option<Parent> {
    match window.window_handle().ok()?.as_raw() {
        RawWindowHandle::Xlib(handle) => Some(Parent::X11(u64::from(handle.window))),
        RawWindowHandle::Xcb(handle) => Some(Parent::X11(handle.window.get() as u64)),
        RawWindowHandle::AppKit(handle) => Some(Parent::Cocoa(handle.ns_view.as_ptr())),
        RawWindowHandle::Win32(handle) => Some(Parent::Win32(handle.hwnd.get() as *mut std::ffi::c_void)),
        _ => None,
    }
}

impl App {
    fn open(&mut self, event_loop: &ActiveEventLoop, name: &str) -> Value {
        if self.windows.values().any(|(slot, _)| slot == name) {
            return json!({"ok": true, "open": true});
        }
        let Some(slot) = self.slots.slots.get_mut(name) else { return json!({"ok": false, "error": "no plugin in that slot"}) };
        let Some((width, height)) = slot.plugin.editor_size() else {
            return json!({"ok": false, "error": "this plugin has no editor this host can show"});
        };
        let attributes = Window::default_attributes()
            .with_title(slot.plugin.name())
            .with_inner_size(PhysicalSize::new(width, height))
            .with_resizable(false);
        let window = match event_loop.create_window(attributes) {
            Ok(window) => window,
            Err(error) => return json!({"ok": false, "error": format!("no window: {error}")}),
        };
        let Some(handle) = parent(&window) else { return json!({"ok": false, "error": "no window handle this host can use"}) };
        if !slot.plugin.open_editor(handle, &self.slots.runloop) {
            slot.plugin.close_editor();
            return json!({"ok": false, "error": "the plugin did not open its editor"});
        }
        self.windows.insert(window.id(), (name.to_string(), window));
        json!({"ok": true, "open": true, "width": width, "height": height})
    }

    fn close(&mut self, name: &str) {
        let ids: Vec<WindowId> = self.windows.iter().filter(|(_, (slot, _))| slot == name).map(|(id, _)| *id).collect();
        for id in ids {
            if let Some(slot) = self.slots.slots.get_mut(name) {
                slot.plugin.close_editor();
            }
            self.windows.remove(&id);
        }
    }

    fn reply(&mut self, header: &Value, payload: &[u8]) {
        let _ = proto::write(&mut self.output, header, payload);
    }
}

impl ApplicationHandler<Event> for App {
    fn resumed(&mut self, _event_loop: &ActiveEventLoop) {}

    fn user_event(&mut self, event_loop: &ActiveEventLoop, event: Event) {
        let message = match event {
            Event::Request(message) => message,
            Event::Closed => {
                event_loop.exit();
                return;
            }
        };
        let op = message.header["op"].as_str().unwrap_or("").to_string();
        let name = message.header["slot"].as_str().unwrap_or("").to_string();
        match op.as_str() {
            "quit" => event_loop.exit(),
            "editor" => {
                let reply = self.open(event_loop, &name);
                self.reply(&reply, &[]);
            }
            "editor_state" => {
                let open = self.windows.values().any(|(slot, _)| *slot == name);
                self.reply(&json!({"ok": true, "open": open}), &[]);
            }
            "editor_close" => {
                self.close(&name);
                self.reply(&json!({"ok": true}), &[]);
            }
            _ => {
                if op == "unload" {
                    self.close(&name);
                }
                let (header, payload) = handle(&mut self.slots, &message);
                self.reply(&header, &payload);
            }
        }
    }

    fn window_event(&mut self, _event_loop: &ActiveEventLoop, id: WindowId, event: WindowEvent) {
        match event {
            WindowEvent::CloseRequested => {
                if let Some((name, _)) = self.windows.get(&id).map(|(n, w)| (n.clone(), w.id())) {
                    self.close(&name);
                }
            }
            WindowEvent::Resized(size) => {
                if let Some((name, _)) = self.windows.get(&id) {
                    if let Some(slot) = self.slots.slots.get_mut(name) {
                        slot.plugin.editor_resized(size.width, size.height);
                    }
                }
            }
            _ => {}
        }
    }

    fn about_to_wait(&mut self, event_loop: &ActiveEventLoop) {
        self.slots.runloop.dispatch();
        for (name, window) in self.windows.values() {
            if let Some(slot) = self.slots.slots.get_mut(name) {
                slot.plugin.idle();
                if let Some((width, height)) = slot.plugin.take_resize() {
                    let _ = window.request_inner_size(PhysicalSize::new(width, height));
                }
            }
        }
        // Editors draw from their timers and descriptors, so the loop wakes for the next timer, and at least every
        // 16 ms while anything is registered or a window is open.
        let soon = Instant::now() + Duration::from_millis(16);
        let wake = self.slots.runloop.next_deadline().map(|t| t.min(soon)).unwrap_or(soon);
        if self.windows.is_empty() && !self.slots.runloop.has_fds() && self.slots.runloop.next_deadline().is_none() {
            event_loop.set_control_flow(ControlFlow::Wait);
        } else {
            event_loop.set_control_flow(ControlFlow::WaitUntil(wake));
        }
    }
}

pub fn run() -> i32 {
    let mut builder = EventLoop::<Event>::with_user_event();
    #[cfg(target_os = "linux")]
    {
        // plugin editors on Linux embed in X11 windows; under Wayland they run through XWayland
        use winit::platform::x11::EventLoopBuilderExtX11;
        builder.with_x11();
    }
    let event_loop = match builder.build() {
        Ok(event_loop) => event_loop,
        Err(error) => {
            eprintln!("formcut-plughost: no window system: {error}");
            return 3;
        }
    };
    let proxy = event_loop.create_proxy();
    std::thread::spawn(move || {
        let mut input = BufReader::new(io::stdin());
        while let Ok(message) = proto::read(&mut input) {
            if proxy.send_event(Event::Request(message)).is_err() {
                return;
            }
        }
        let _ = proxy.send_event(Event::Closed);
    });
    let mut app = App { slots: Slots::default(), windows: HashMap::new(), output: BufWriter::new(io::stdout()) };
    if event_loop.run_app(&mut app).is_err() {
        return 4;
    }
    // editors close and plugins unload before the libraries they came from
    let names: Vec<String> = app.slots.slots.keys().cloned().collect();
    for name in names {
        app.close(&name);
    }
    app.slots.slots.clear();
    0
}
