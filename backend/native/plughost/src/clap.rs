//! CLAP: a plugin library's entry, its factory and descriptors, and one plugin instance with its parameters, state,
//! processing and editor. Everything here runs on the host's main thread.

use std::cell::{Cell, RefCell};
use std::collections::HashMap;
use std::ffi::{c_char, c_void, CStr, CString};
use std::path::{Path, PathBuf};
use std::ptr;
use std::rc::Rc;
use std::time::Duration;

use clap_sys::audio_buffer::clap_audio_buffer;
use clap_sys::entry::clap_plugin_entry;
use clap_sys::events::*;
use clap_sys::ext::audio_ports::*;
use clap_sys::ext::gui::*;
use clap_sys::ext::latency::*;
use clap_sys::ext::log::*;
use clap_sys::ext::params::*;
use clap_sys::ext::posix_fd_support::*;
use clap_sys::ext::state::*;
use clap_sys::ext::timer_support::*;
use clap_sys::factory::plugin_factory::*;
use clap_sys::host::clap_host;
use clap_sys::id::clap_id;
use clap_sys::plugin::clap_plugin;
use clap_sys::process::clap_process;
use clap_sys::stream::{clap_istream, clap_ostream};
use clap_sys::version::{clap_version_is_compatible, CLAP_VERSION};
use libloading::Library;
use serde_json::{json, Value};

use crate::plugin::{Param, Parent, Plugin};
use crate::runloop::RunLoop;

struct Module {
    _library: Library,
    entry: *const clap_plugin_entry,
}

thread_local! {
    static MODULES: RefCell<HashMap<PathBuf, Rc<Module>>> = RefCell::new(HashMap::new());
}

/// The shared library inside a .clap: the file itself, or the executable in a macOS bundle.
fn binary(path: &Path) -> PathBuf {
    if path.is_dir() {
        let macos = path.join("Contents").join("MacOS");
        if let Some(entry) = std::fs::read_dir(&macos).ok().and_then(|mut dir| dir.find_map(|e| e.ok())) {
            return entry.path();
        }
        // 2.36.0: elsewhere a folder named like a plugin holds the plugin's file (DPF installs ProM.clap/ProM.clap)
        if let Some(name) = path.file_name() {
            if path.join(name).is_file() {
                return path.join(name);
            }
        }
        let inner = std::fs::read_dir(path).ok().and_then(|dir| {
            dir.filter_map(|e| e.ok().map(|e| e.path())).find(|p| {
                p.is_file() && p.extension().and_then(|e| e.to_str()).is_some_and(|e| e.eq_ignore_ascii_case("clap") || e == "so")
            })
        });
        if let Some(found) = inner {
            return found;
        }
    }
    path.to_path_buf()
}

fn module(path: &Path) -> Result<Rc<Module>, String> {
    if let Some(found) = MODULES.with(|m| m.borrow().get(path).cloned()) {
        return Ok(found);
    }
    // SAFETY: loading a plugin runs its code; that is the point of this process, and why it is a process of its own.
    let library = unsafe { Library::new(binary(path)) }.map_err(|e| crate::plugin::load_error(path, &e))?;
    let entry = unsafe { library.get::<*const clap_plugin_entry>(b"clap_entry\0") }.map_err(|_| "no clap_entry".to_string())?;
    let entry = *entry;
    if entry.is_null() || !clap_version_is_compatible(unsafe { (*entry).clap_version }) {
        return Err("an incompatible CLAP version".into());
    }
    let location = CString::new(path.to_string_lossy().as_bytes()).map_err(|e| e.to_string())?;
    let init = unsafe { (*entry).init }.ok_or("the entry has no init")?;
    if !unsafe { init(location.as_ptr()) } {
        return Err("the plugin library refused to start".into());
    }
    let module = Rc::new(Module { _library: library, entry });
    MODULES.with(|m| m.borrow_mut().insert(path.to_path_buf(), module.clone()));
    Ok(module)
}

fn factory(module: &Module) -> Result<*const clap_plugin_factory, String> {
    let get = unsafe { (*module.entry).get_factory }.ok_or("the entry has no factory")?;
    let found = unsafe { get(CLAP_PLUGIN_FACTORY_ID.as_ptr()) } as *const clap_plugin_factory;
    if found.is_null() {
        return Err("no plugin factory".into());
    }
    Ok(found)
}

fn text(value: *const c_char) -> String {
    if value.is_null() {
        return String::new();
    }
    unsafe { CStr::from_ptr(value) }.to_string_lossy().into_owned()
}

fn array_text(value: &[c_char]) -> String {
    let bytes: Vec<u8> = value.iter().take_while(|&&c| c != 0).map(|&c| c as u8).collect();
    String::from_utf8_lossy(&bytes).into_owned()
}

/// Every plugin a .clap offers, as the scan reports them.
pub fn describe(path: &Path) -> Result<Vec<Value>, String> {
    let module = module(path)?;
    let factory = factory(&module)?;
    let count = unsafe { (*factory).get_plugin_count.map(|f| f(factory)).unwrap_or(0) };
    let mut out = Vec::new();
    for index in 0..count {
        let Some(get) = (unsafe { (*factory).get_plugin_descriptor }) else { continue };
        let descriptor = unsafe { get(factory, index) };
        if descriptor.is_null() {
            continue;
        }
        let d = unsafe { &*descriptor };
        let mut features = Vec::new();
        if !d.features.is_null() {
            let mut at = d.features;
            while !unsafe { *at }.is_null() {
                features.push(text(unsafe { *at }));
                at = unsafe { at.add(1) };
            }
        }
        let effect = features.iter().any(|f| f == "audio-effect");
        out.push(json!({"format": "clap", "path": path.to_string_lossy(), "uid": text(d.id), "name": text(d.name),
                        "vendor": text(d.vendor), "version": text(d.version), "features": features, "effect": effect}));
    }
    Ok(out)
}

/// What the plugin can reach of the host through its clap_host: the run loop for its editor, and what it asked for.
struct HostData {
    host: clap_host,
    runloop: RunLoop,
    plugin: Cell<*const clap_plugin>,
    callback: Cell<bool>,
    resize: Cell<Option<(u32, u32)>>,
    closed: Cell<bool>,
    timers: RefCell<HashMap<clap_id, u64>>,
}

unsafe fn data(host: *const clap_host) -> &'static HostData {
    &*((*host).host_data as *const HostData)
}

unsafe extern "C" fn host_extension(_host: *const clap_host, id: *const c_char) -> *const c_void {
    let id = CStr::from_ptr(id);
    if id == CLAP_EXT_LOG {
        &HOST_LOG as *const _ as *const c_void
    } else if id == CLAP_EXT_PARAMS {
        &HOST_PARAMS as *const _ as *const c_void
    } else if id == CLAP_EXT_STATE {
        &HOST_STATE as *const _ as *const c_void
    } else if id == CLAP_EXT_LATENCY {
        &HOST_LATENCY as *const _ as *const c_void
    } else if id == CLAP_EXT_GUI {
        &HOST_GUI as *const _ as *const c_void
    } else if id == CLAP_EXT_TIMER_SUPPORT {
        &HOST_TIMERS as *const _ as *const c_void
    } else if id == CLAP_EXT_POSIX_FD_SUPPORT && cfg!(unix) {
        &HOST_FDS as *const _ as *const c_void
    } else {
        ptr::null()
    }
}

unsafe extern "C" fn request_nothing(_host: *const clap_host) {}

unsafe extern "C" fn request_callback(host: *const clap_host) {
    data(host).callback.set(true);
}

unsafe extern "C" fn log(_host: *const clap_host, _severity: clap_log_severity, message: *const c_char) {
    eprintln!("plugin: {}", text(message));
}

static HOST_LOG: clap_host_log = clap_host_log { log: Some(log) };

unsafe extern "C" fn params_rescan(_host: *const clap_host, _flags: clap_param_rescan_flags) {}
unsafe extern "C" fn params_clear(_host: *const clap_host, _id: clap_id, _flags: clap_param_clear_flags) {}

static HOST_PARAMS: clap_host_params =
    clap_host_params { rescan: Some(params_rescan), clear: Some(params_clear), request_flush: Some(request_nothing) };

static HOST_STATE: clap_host_state = clap_host_state { mark_dirty: Some(request_nothing) };

static HOST_LATENCY: clap_host_latency = clap_host_latency { changed: Some(request_nothing) };

unsafe extern "C" fn gui_resize(host: *const clap_host, width: u32, height: u32) -> bool {
    data(host).resize.set(Some((width, height)));
    true
}

unsafe extern "C" fn gui_show(_host: *const clap_host) -> bool {
    true
}

unsafe extern "C" fn gui_closed(host: *const clap_host, _was_destroyed: bool) {
    data(host).closed.set(true);
}

static HOST_GUI: clap_host_gui = clap_host_gui {
    resize_hints_changed: Some(request_nothing),
    request_resize: Some(gui_resize),
    request_show: Some(gui_show),
    request_hide: Some(gui_show),
    closed: Some(gui_closed),
};

unsafe extern "C" fn register_timer(host: *const clap_host, period_ms: u32, timer_id: *mut clap_id) -> bool {
    let host_data = data(host);
    let plugin = host_data.plugin.get();
    let ext = plugin_ext::<clap_plugin_timer_support>(plugin, CLAP_EXT_TIMER_SUPPORT);
    let Some(ext) = ext else { return false };
    let next = host_data.timers.borrow().keys().max().map(|id| id + 1).unwrap_or(1);
    let id = host_data.runloop.add_timer(
        Duration::from_millis(period_ms as u64),
        Box::new(move |_| {
            if let Some(on_timer) = (*ext).on_timer {
                on_timer(plugin, next);
            }
        }),
    );
    host_data.timers.borrow_mut().insert(next, id);
    *timer_id = next;
    true
}

unsafe extern "C" fn unregister_timer(host: *const clap_host, timer_id: clap_id) -> bool {
    let host_data = data(host);
    match host_data.timers.borrow_mut().remove(&timer_id) {
        Some(id) => host_data.runloop.remove_timer(id),
        None => false,
    }
}

static HOST_TIMERS: clap_host_timer_support =
    clap_host_timer_support { register_timer: Some(register_timer), unregister_timer: Some(unregister_timer) };

unsafe extern "C" fn register_fd(host: *const clap_host, fd: i32, flags: clap_posix_fd_flags) -> bool {
    let host_data = data(host);
    let plugin = host_data.plugin.get();
    let Some(ext) = plugin_ext::<clap_plugin_posix_fd_support>(plugin, CLAP_EXT_POSIX_FD_SUPPORT) else { return false };
    host_data.runloop.add_fd(
        fd,
        flags,
        Box::new(move |fd, ready| {
            if let Some(on_fd) = (*ext).on_fd {
                on_fd(plugin, fd, ready);
            }
        }),
    );
    true
}

unsafe extern "C" fn modify_fd(host: *const clap_host, fd: i32, flags: clap_posix_fd_flags) -> bool {
    data(host).runloop.modify_fd(fd, flags)
}

unsafe extern "C" fn unregister_fd(host: *const clap_host, fd: i32) -> bool {
    data(host).runloop.remove_fd(fd)
}

static HOST_FDS: clap_host_posix_fd_support =
    clap_host_posix_fd_support { register_fd: Some(register_fd), modify_fd: Some(modify_fd), unregister_fd: Some(unregister_fd) };

unsafe fn plugin_ext<T>(plugin: *const clap_plugin, id: &CStr) -> Option<*const T> {
    if plugin.is_null() {
        return None;
    }
    let found = (*plugin).get_extension?(plugin, id.as_ptr()) as *const T;
    (!found.is_null()).then_some(found)
}

unsafe extern "C" fn events_size(list: *const clap_input_events) -> u32 {
    (*((*list).ctx as *const Vec<clap_event_param_value>)).len() as u32
}

unsafe extern "C" fn events_get(list: *const clap_input_events, index: u32) -> *const clap_event_header {
    let events = &*((*list).ctx as *const Vec<clap_event_param_value>);
    events.get(index as usize).map(|event| &event.header as *const _).unwrap_or(ptr::null())
}

unsafe extern "C" fn events_push(_list: *const clap_output_events, _event: *const clap_event_header) -> bool {
    true
}

unsafe extern "C" fn stream_write(stream: *const clap_ostream, buffer: *const c_void, size: u64) -> i64 {
    let target = &mut *((*stream).ctx as *mut Vec<u8>);
    target.extend_from_slice(std::slice::from_raw_parts(buffer as *const u8, size as usize));
    size as i64
}

struct Reader {
    data: Vec<u8>,
    at: usize,
}

unsafe extern "C" fn stream_read(stream: *const clap_istream, buffer: *mut c_void, size: u64) -> i64 {
    let reader = &mut *((*stream).ctx as *mut Reader);
    let count = (size as usize).min(reader.data.len() - reader.at);
    ptr::copy_nonoverlapping(reader.data.as_ptr().add(reader.at), buffer as *mut u8, count);
    reader.at += count;
    count as i64
}

pub struct ClapPlugin {
    plugin: *const clap_plugin,
    host: Box<HostData>,
    _name: CString,
    channels: (u32, u32),
    /// The channel counts of every port after the main one (a sidechain input, extra outputs): each is handed a buffer
    /// of its own, silent, since a plugin may read every port it declared whatever count the host gives.
    extra: (Vec<u32>, Vec<u32>),
    pending: Vec<clap_event_param_value>,
    processing: bool,
    gui_api: Option<&'static CStr>,
    gui_open: bool,
    steady: i64,
}

fn audio_buffer(ptrs: &mut [*mut f32]) -> clap_audio_buffer {
    clap_audio_buffer { data32: ptrs.as_mut_ptr(), data64: ptr::null_mut(), channel_count: ptrs.len() as u32, latency: 0, constant_mask: 0 }
}

impl ClapPlugin {
    pub fn load(path: &Path, uid: &str, rate: f64, block: u32, runloop: RunLoop) -> Result<ClapPlugin, String> {
        let module = module(path)?;
        let factory = factory(&module)?;
        let name = CString::new("formcut").unwrap();
        let mut host = Box::new(HostData {
            host: clap_host {
                clap_version: CLAP_VERSION,
                host_data: ptr::null_mut(),
                name: name.as_ptr(),
                vendor: name.as_ptr(),
                url: c"https://nodemode.ai".as_ptr(),
                version: c"2.31.0".as_ptr(),
                get_extension: Some(host_extension),
                request_restart: Some(request_nothing),
                request_process: Some(request_nothing),
                request_callback: Some(request_callback),
            },
            runloop,
            plugin: Cell::new(ptr::null()),
            callback: Cell::new(false),
            resize: Cell::new(None),
            closed: Cell::new(false),
            timers: RefCell::new(HashMap::new()),
        });
        host.host.host_data = &*host as *const HostData as *mut c_void;
        let id = CString::new(uid).map_err(|e| e.to_string())?;
        let create = unsafe { (*factory).create_plugin }.ok_or("the factory cannot create plugins")?;
        let plugin = unsafe { create(factory, &host.host, id.as_ptr()) };
        if plugin.is_null() {
            return Err(format!("the library has no plugin {uid}"));
        }
        host.plugin.set(plugin);
        if !unsafe { (*plugin).init.map(|init| init(plugin)).unwrap_or(false) } {
            return Err("the plugin did not start".into());
        }
        let mut loaded = ClapPlugin {
            plugin,
            host,
            _name: name,
            channels: (2, 2),
            extra: (Vec::new(), Vec::new()),
            pending: Vec::new(),
            processing: false,
            gui_api: None,
            gui_open: false,
            steady: 0,
        };
        loaded.channels = (loaded.port_channels(true), loaded.port_channels(false));
        loaded.extra = (loaded.extra_ports(true), loaded.extra_ports(false));
        if !unsafe { (*plugin).activate.map(|a| a(plugin, rate, 1, block)).unwrap_or(false) } {
            return Err("the plugin would not activate".into());
        }
        Ok(loaded)
    }

    fn ext<T>(&self, id: &CStr) -> Option<*const T> {
        unsafe { plugin_ext(self.plugin, id) }
    }

    fn port_channels(&self, input: bool) -> u32 {
        let Some(ports) = self.ext::<clap_plugin_audio_ports>(CLAP_EXT_AUDIO_PORTS) else { return 2 };
        unsafe {
            let count = (*ports).count.map(|c| c(self.plugin, input)).unwrap_or(0);
            if count == 0 {
                return 0;
            }
            let mut info: clap_audio_port_info = std::mem::zeroed();
            if (*ports).get.map(|g| g(self.plugin, 0, input, &mut info)).unwrap_or(false) {
                info.channel_count.min(2)
            } else {
                2
            }
        }
    }

    fn extra_ports(&self, input: bool) -> Vec<u32> {
        let Some(ports) = self.ext::<clap_plugin_audio_ports>(CLAP_EXT_AUDIO_PORTS) else { return Vec::new() };
        unsafe {
            let count = (*ports).count.map(|c| c(self.plugin, input)).unwrap_or(0);
            (1..count)
                .map(|index| {
                    let mut info: clap_audio_port_info = std::mem::zeroed();
                    if (*ports).get.map(|g| g(self.plugin, index, input, &mut info)).unwrap_or(false) {
                        info.channel_count.min(64)
                    } else {
                        2
                    }
                })
                .collect()
        }
    }

    fn events(&mut self) -> clap_input_events {
        clap_input_events { ctx: &mut self.pending as *mut _ as *mut c_void, size: Some(events_size), get: Some(events_get) }
    }
}

impl Plugin for ClapPlugin {
    fn name(&self) -> String {
        unsafe { text((*(*self.plugin).desc).name) }
    }

    fn params(&mut self) -> Vec<Param> {
        let Some(params) = self.ext::<clap_plugin_params>(CLAP_EXT_PARAMS) else { return Vec::new() };
        let mut out = Vec::new();
        unsafe {
            let count = (*params).count.map(|c| c(self.plugin)).unwrap_or(0);
            for index in 0..count {
                let mut info: clap_param_info = std::mem::zeroed();
                if !(*params).get_info.map(|g| g(self.plugin, index, &mut info)).unwrap_or(false) {
                    continue;
                }
                if info.flags & CLAP_PARAM_IS_HIDDEN != 0 {
                    continue;
                }
                let mut value = info.default_value;
                if let Some(get) = (*params).get_value {
                    get(self.plugin, info.id, &mut value);
                }
                out.push(Param {
                    id: info.id,
                    name: array_text(&info.name),
                    min: info.min_value,
                    max: info.max_value,
                    default: info.default_value,
                    value,
                    stepped: info.flags & CLAP_PARAM_IS_STEPPED != 0,
                });
            }
        }
        out
    }

    fn set_params(&mut self, values: &[(u32, f64)]) {
        for &(id, value) in values {
            self.pending.push(clap_event_param_value {
                header: clap_event_header {
                    size: std::mem::size_of::<clap_event_param_value>() as u32,
                    time: 0,
                    space_id: CLAP_CORE_EVENT_SPACE_ID,
                    type_: CLAP_EVENT_PARAM_VALUE,
                    flags: 0,
                },
                param_id: id,
                cookie: ptr::null_mut(),
                note_id: -1,
                port_index: -1,
                channel: -1,
                key: -1,
                value,
            });
        }
        // Outside processing the values reach the plugin by a flush, so params and state read them back at once.
        if !self.processing {
            if let Some(params) = self.ext::<clap_plugin_params>(CLAP_EXT_PARAMS) {
                let events = self.events();
                let out = clap_output_events { ctx: ptr::null_mut(), try_push: Some(events_push) };
                if let Some(flush) = unsafe { (*params).flush } {
                    unsafe { flush(self.plugin, &events, &out) };
                }
                self.pending.clear();
            }
        }
    }

    fn latency(&mut self) -> u32 {
        self.ext::<clap_plugin_latency>(CLAP_EXT_LATENCY).and_then(|l| unsafe { (*l).get.map(|g| g(self.plugin)) }).unwrap_or(0)
    }

    fn process(&mut self, input: &[Vec<f32>; 2], output: &mut [Vec<f32>; 2], frames: usize) {
        if !self.processing {
            self.processing = unsafe { (*self.plugin).start_processing.map(|s| s(self.plugin)).unwrap_or(false) };
            if !self.processing {
                for (out, inp) in output.iter_mut().zip(input.iter()) {
                    out[..frames].copy_from_slice(&inp[..frames]);
                }
                return;
            }
        }
        let mut inputs: Vec<Vec<f32>> =
            (0..self.channels.0 as usize)
                .map(|c| {
                    if self.channels.0 == 1 {
                        input[0].iter().zip(&input[1]).map(|(l, r)| (l + r) * 0.5).collect()
                    } else {
                        input[c].clone()
                    }
                })
                .collect();
        let mut outputs: Vec<Vec<f32>> = (0..self.channels.1.max(1) as usize).map(|_| vec![0.0; frames]).collect();
        let mut in_ptrs: Vec<*mut f32> = inputs.iter_mut().map(|c| c.as_mut_ptr()).collect();
        let mut out_ptrs: Vec<*mut f32> = outputs.iter_mut().map(|c| c.as_mut_ptr()).collect();
        let ins = self.extra.0.len();
        let mut spare: Vec<Vec<Vec<f32>>> =
            self.extra.0.iter().chain(&self.extra.1).map(|&n| (0..n).map(|_| vec![0.0; frames]).collect()).collect();
        let mut spare_ptrs: Vec<Vec<*mut f32>> = spare.iter_mut().map(|port| port.iter_mut().map(|c| c.as_mut_ptr()).collect()).collect();
        let mut in_buffers: Vec<clap_audio_buffer> = Vec::new();
        if self.channels.0 > 0 {
            in_buffers.push(audio_buffer(&mut in_ptrs));
        }
        let mut out_buffers = vec![audio_buffer(&mut out_ptrs)];
        for (index, ptrs) in spare_ptrs.iter_mut().enumerate() {
            if index < ins {
                in_buffers.push(audio_buffer(ptrs));
            } else {
                out_buffers.push(audio_buffer(ptrs));
            }
        }
        let events = self.events();
        let out_events = clap_output_events { ctx: ptr::null_mut(), try_push: Some(events_push) };
        let process = clap_process {
            steady_time: self.steady,
            frames_count: frames as u32,
            transport: ptr::null(),
            audio_inputs: if in_buffers.is_empty() { ptr::null() } else { in_buffers.as_ptr() },
            audio_outputs: out_buffers.as_mut_ptr(),
            audio_inputs_count: in_buffers.len() as u32,
            audio_outputs_count: out_buffers.len() as u32,
            in_events: &events,
            out_events: &out_events,
        };
        if let Some(run) = unsafe { (*self.plugin).process } {
            unsafe { run(self.plugin, &process) };
        }
        self.pending.clear();
        self.steady += frames as i64;
        for (channel, out) in output.iter_mut().enumerate() {
            let source = &outputs[channel.min(outputs.len() - 1)];
            out[..frames].copy_from_slice(&source[..frames]);
        }
    }

    fn save_state(&mut self) -> Option<Vec<u8>> {
        let state = self.ext::<clap_plugin_state>(CLAP_EXT_STATE)?;
        let mut target: Vec<u8> = Vec::new();
        let stream = clap_ostream { ctx: &mut target as *mut _ as *mut c_void, write: Some(stream_write) };
        unsafe { (*state).save?(self.plugin, &stream) }.then_some(target)
    }

    fn load_state(&mut self, data: &[u8]) -> bool {
        let Some(state) = self.ext::<clap_plugin_state>(CLAP_EXT_STATE) else { return false };
        let mut reader = Reader { data: data.to_vec(), at: 0 };
        let stream = clap_istream { ctx: &mut reader as *mut _ as *mut c_void, read: Some(stream_read) };
        unsafe { (*state).load.map(|l| l(self.plugin, &stream)).unwrap_or(false) }
    }

    fn editor_size(&mut self) -> Option<(u32, u32)> {
        let gui = self.ext::<clap_plugin_gui>(CLAP_EXT_GUI)?;
        let api = if cfg!(target_os = "macos") {
            CLAP_WINDOW_API_COCOA
        } else if cfg!(windows) {
            CLAP_WINDOW_API_WIN32
        } else {
            CLAP_WINDOW_API_X11
        };
        unsafe {
            if !(*gui).is_api_supported?(self.plugin, api.as_ptr(), false) {
                return None;
            }
            if !self.gui_open && !(*gui).create?(self.plugin, api.as_ptr(), false) {
                return None;
            }
            self.gui_api = Some(api);
            self.gui_open = true;
            let (mut width, mut height) = (0u32, 0u32);
            if !(*gui).get_size?(self.plugin, &mut width, &mut height) {
                return Some((640, 400));
            }
            Some((width.max(64), height.max(48)))
        }
    }

    fn open_editor(&mut self, parent: Parent, _runloop: &RunLoop) -> bool {
        let (Some(gui), Some(api)) = (self.ext::<clap_plugin_gui>(CLAP_EXT_GUI), self.gui_api) else { return false };
        let specific = match parent {
            Parent::X11(window) => clap_window_handle { x11: window as _ },
            Parent::Cocoa(view) => clap_window_handle { cocoa: view },
            Parent::Win32(hwnd) => clap_window_handle { win32: hwnd },
        };
        let window = clap_window { api: api.as_ptr(), specific };
        unsafe {
            (*gui).set_parent.map(|s| s(self.plugin, &window)).unwrap_or(false) && (*gui).show.map(|s| s(self.plugin)).unwrap_or(false)
        }
    }

    fn editor_resized(&mut self, width: u32, height: u32) {
        if let Some(gui) = self.ext::<clap_plugin_gui>(CLAP_EXT_GUI) {
            unsafe {
                if let (Some(can), Some(set)) = ((*gui).can_resize, (*gui).set_size) {
                    if can(self.plugin) {
                        set(self.plugin, width, height);
                    }
                }
            }
        }
    }

    fn take_resize(&mut self) -> Option<(u32, u32)> {
        self.host.resize.take()
    }

    fn close_editor(&mut self) {
        if self.gui_open {
            if let Some(gui) = self.ext::<clap_plugin_gui>(CLAP_EXT_GUI) {
                if let Some(destroy) = unsafe { (*gui).destroy } {
                    unsafe { destroy(self.plugin) };
                }
            }
            self.gui_open = false;
        }
    }

    fn idle(&mut self) {
        if self.host.callback.replace(false) {
            if let Some(callback) = unsafe { (*self.plugin).on_main_thread } {
                unsafe { callback(self.plugin) };
            }
        }
    }
}

impl Drop for ClapPlugin {
    fn drop(&mut self) {
        self.close_editor();
        unsafe {
            if let (true, Some(stop)) = (self.processing, (*self.plugin).stop_processing) {
                stop(self.plugin);
            }
            if let Some(deactivate) = (*self.plugin).deactivate {
                deactivate(self.plugin);
            }
            if let Some(destroy) = (*self.plugin).destroy {
                destroy(self.plugin);
            }
        }
        for (_, id) in self.host.timers.borrow_mut().drain() {
            self.host.runloop.remove_timer(id);
        }
    }
}
