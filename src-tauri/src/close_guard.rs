use std::sync::Mutex;
use std::time::{Duration, Instant};

use tauri::menu::{MenuItem, MenuItemBuilder};
use tauri::{AppHandle, Emitter, Manager, Runtime, Webview, Window, WindowEvent};

pub const QUIT: &str = "app-quit";
const ASK_LIMIT: Duration = Duration::from_secs(8);

#[derive(Default)]
pub struct CloseGuard {
    armed: Mutex<bool>,
    allowed: Mutex<bool>,
    asked: Mutex<Option<Instant>>,
}

/// The page's side: "ready" arms the guard, "ask" brings the window forward for the question, "close" closes it now,
/// "stay" keeps it, "off" disarms the guard.
#[tauri::command]
pub fn close_guard(window: tauri::WebviewWindow, action: String) -> Result<(), String> {
    let guard = window.state::<CloseGuard>();
    match action.as_str() {
        "ready" => *guard.armed.lock().unwrap() = true,
        "off" => *guard.armed.lock().unwrap() = false,
        "ask" => {
            let _ = window.unminimize();
            let _ = window.set_focus();
        }
        "close" => {
            *guard.allowed.lock().unwrap() = true;
            *guard.asked.lock().unwrap() = None;
            window.close().map_err(|error| error.to_string())?;
        }
        "stay" => *guard.asked.lock().unwrap() = None,
        _ => return Err(format!("close_guard: no action {action}")),
    }
    Ok(())
}

/// A page that starts loading has not armed the guard yet: a reload, or the window a restarted engine opens.
pub fn reset(webview: &Webview) {
    if webview.label() != "main" {
        return;
    }
    let guard = webview.state::<CloseGuard>();
    *guard.armed.lock().unwrap() = false;
    *guard.allowed.lock().unwrap() = false;
    *guard.asked.lock().unwrap() = None;
}

/// Called for every window event: holds the main window's close while the page decides.
pub fn on_event(window: &Window, event: &WindowEvent) {
    let WindowEvent::CloseRequested { api, .. } = event else {
        return;
    };
    if window.label() != "main" {
        return;
    }
    let guard = window.state::<CloseGuard>();
    if *guard.allowed.lock().unwrap() || !*guard.armed.lock().unwrap() {
        return;
    }
    let mut asked = guard.asked.lock().unwrap();
    if asked.is_some_and(|at| at.elapsed() > ASK_LIMIT) {
        return;
    }
    api.prevent_close();
    if asked.is_none() {
        *asked = Some(Instant::now());
        let _ = window.emit_to("main", "formcut-close-requested", ());
    }
}

/// The system's own Quit item ends the app without a close request, so the macOS app menu has this one in its place.
pub fn quit_item<R: Runtime>(app: &AppHandle<R>) -> tauri::Result<MenuItem<R>> {
    MenuItemBuilder::with_id(QUIT, "Quit FormCut")
        .accelerator("CmdOrCtrl+Q")
        .build(app)
}

/// Quits by closing the main window, the app's last one, once its page can be asked; before that at once.
pub fn quit<R: Runtime>(app: &AppHandle<R>) {
    let armed = *app.state::<CloseGuard>().armed.lock().unwrap();
    match app.get_webview_window("main").filter(|_| armed) {
        Some(window) => {
            let _ = window.close();
        }
        None => app.exit(0),
    }
}
