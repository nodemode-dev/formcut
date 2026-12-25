#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod browser_menu;
mod close_guard;
#[cfg(target_os = "linux")]
mod desktop_entry;
mod engine_lifecycle;
mod engine_start;
mod reveal;
#[cfg(target_os = "linux")]
mod system_wayland;
mod titlebar;
mod ui_scale;
#[cfg(windows)]
mod win_job;
mod window_store;
use std::sync::Mutex;

use tauri::menu::{
    AboutMetadata, MenuBuilder, MenuItemBuilder, PredefinedMenuItem, SubmenuBuilder,
};
use tauri::{Manager, RunEvent};
use tauri_plugin_shell::process::{CommandChild, CommandEvent};
use tauri_plugin_shell::ShellExt;

struct Backend(Mutex<Option<CommandChild>>);

const FALLBACK_LOGICAL: (f64, f64) = (1323.0, 860.0);
const MIN_LOGICAL: (f64, f64) = (980.0, 640.0);
const SCREEN_FRACTION: f64 = 0.9;

#[cfg(target_os = "linux")]
const DESKTOP: desktop_entry::Spec = desktop_entry::Spec {
    id: "app.formcut.desktop",
    name: "FormCut",
    comment: "A local-first multi-track video editor with no account and no upload: timeline, colour grading, captions, effects and export.",
    categories: "AudioVideo;Video;AudioVideoEditing;",
};

#[cfg(target_os = "linux")]
#[tauri::command]
fn desktop_entry_status(
    app: tauri::AppHandle,
    state: tauri::State<'_, desktop_entry::DesktopEntry>,
) -> desktop_entry::Status {
    desktop_entry::status(&app, &state, &DESKTOP)
}

#[cfg(target_os = "linux")]
#[tauri::command]
fn desktop_entry_set(
    app: tauri::AppHandle,
    state: tauri::State<'_, desktop_entry::DesktopEntry>,
    on: bool,
) -> Result<desktop_entry::Status, String> {
    desktop_entry::set_enabled(&app, &DESKTOP, on)?;
    Ok(desktop_entry::status(&app, &state, &DESKTOP))
}

#[cfg(not(target_os = "linux"))]
#[tauri::command]
fn desktop_entry_status() -> serde_json::Value {
    serde_json::json!({ "outcome": "none", "appimage": false, "enabled": false, "path": "" })
}

#[cfg(not(target_os = "linux"))]
#[tauri::command]
fn desktop_entry_set(on: bool) -> serde_json::Value {
    let _ = on;
    desktop_entry_status()
}

fn kill_backend(handle: &tauri::AppHandle) {
    if let Some(child) = handle.state::<Backend>().0.lock().unwrap().take() {
        #[cfg(windows)]
        win_job::end();
        #[cfg(unix)]
        let media = media_processes(child.pid());
        #[cfg(unix)]
        if stop_gently(child.pid()) {
            return;
        }
        let _ = child.kill();
        #[cfg(unix)]
        if !media.is_empty() {
            let _ = std::process::Command::new("kill")
                .arg("-9")
                .args(&media)
                .status();
        }
    }
}

#[cfg(unix)]
fn stop_gently(engine: u32) -> bool {
    let signal = |name: &str| {
        std::process::Command::new("kill")
            .args([name, &engine.to_string()])
            .stderr(std::process::Stdio::null())
            .status()
            .is_ok_and(|status| status.success())
    };
    if !signal("-TERM") {
        return false;
    }
    for _ in 0..60 {
        std::thread::sleep(std::time::Duration::from_millis(50));
        if !signal("-0") {
            return true;
        }
    }
    false
}

#[cfg(unix)]
fn media_processes(engine: u32) -> Vec<String> {
    let Ok(listed) = std::process::Command::new("ps")
        .args(["-A", "-o", "pid=,ppid=,comm="])
        .output()
    else {
        return Vec::new();
    };
    let listed = String::from_utf8_lossy(&listed.stdout);
    let rows: Vec<(u32, u32, &str)> = listed
        .lines()
        .filter_map(|line| {
            let (pid, rest) = line.trim_start().split_once(' ')?;
            let (parent, command) = rest.trim_start().split_once(' ')?;
            Some((pid.parse().ok()?, parent.parse().ok()?, command.trim()))
        })
        .collect();
    let mut tree = vec![engine];
    let mut found = Vec::new();
    let mut next = 0;
    while next < tree.len() {
        for &(pid, parent, command) in &rows {
            if parent == tree[next] && !tree.contains(&pid) {
                tree.push(pid);
                let name = command.rsplit('/').next().unwrap_or(command);
                if name.starts_with("ffmpeg") || name.starts_with("ffprobe") {
                    found.push(pid.to_string());
                }
            }
        }
        next += 1;
    }
    found
}

fn start_engine(
    handle: &tauri::AppHandle,
) -> Result<tauri::async_runtime::Receiver<CommandEvent>, engine_start::Failure> {
    let (rx, child) = handle
        .shell()
        .sidecar("formcut-engine")
        .map_err(|_| engine_start::Failure::Missing)
        .and_then(|engine| {
            engine
                .env("FORMCUT_PORT", "0")
                .env("FORMCUT_WINDOW_KEY_STDOUT", "1")
                .env(engine_start::SHELL_ENV, std::process::id().to_string())
                .spawn()
                .map_err(|error| engine_start::Failure::NotStarted(error.to_string()))
        })?;
    #[cfg(windows)]
    win_job::hold_pid(child.pid());
    handle.state::<Backend>().0.lock().unwrap().replace(child);
    Ok(rx)
}

fn main() {
    #[cfg(target_os = "linux")]
    system_wayland::use_system_wayland();
    reveal::mark_launch();
    let builder = tauri::Builder::default();
    #[cfg(target_os = "linux")]
    let builder = builder.manage(desktop_entry::DesktopEntry::default());
    let app = builder
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            reveal::bring_forward(app)
        }))
        .invoke_handler(tauri::generate_handler![
            reveal::app_ready,
            desktop_entry_status,
            desktop_entry_set,
            ui_scale::ui_scale_get,
            ui_scale::ui_scale_set,
            titlebar::titlebar_get,
            titlebar::titlebar_set,
            titlebar::menu_set,
            window_store::window_store_set,
            close_guard::close_guard
        ])
        .on_window_event(close_guard::on_event)
        .on_page_load(|webview, payload| {
            if payload.event() == tauri::webview::PageLoadEvent::Started {
                ui_scale::apply(webview);
                close_guard::reset(webview);
            }
        })
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_dialog::init())
        .manage(Backend(Mutex::new(None)))
        .manage(close_guard::CloseGuard::default())
        .setup(|app| {
            #[cfg(target_os = "linux")]
            desktop_entry::sync(app.handle(), &DESKTOP);
            reveal::round_splash(app.handle());
            let file_new = MenuItemBuilder::new("New Project")
                .id("file-new")
                .accelerator("CmdOrCtrl+N")
                .build(app)?;
            let file_save = MenuItemBuilder::new("Save Project")
                .id("file-save")
                .accelerator("CmdOrCtrl+S")
                .build(app)?;
            let app_menu = SubmenuBuilder::new(app, "FormCut")
                .about(Some(AboutMetadata::default()))
                .separator()
                .services()
                .separator()
                .hide()
                .hide_others()
                .show_all()
                .separator()
                .item(&close_guard::quit_item(app.handle())?)
                .build()?;
            let file = SubmenuBuilder::new(app, "File")
                .item(&file_new)
                .item(&file_save)
                .build()?;
            let history_undo = MenuItemBuilder::new("Undo").id("edit-undo").accelerator("CmdOrCtrl+Z").build(app)?;
            let history_redo = MenuItemBuilder::new("Redo").id("edit-redo").accelerator("CmdOrCtrl+Shift+Z").build(app)?;
            let edit = SubmenuBuilder::new(app, "Edit")
                .item(&history_undo)
                .item(&history_redo)
                .separator()
                .cut()
                .copy()
                .paste()
                .select_all()
                .build()?;
            let zoom_in = MenuItemBuilder::new("Zoom In").id("view-zoom-in").accelerator("CmdOrCtrl+=").build(app)?;
            let zoom_out = MenuItemBuilder::new("Zoom Out").id("view-zoom-out").accelerator("CmdOrCtrl+-").build(app)?;
            let zoom_reset = MenuItemBuilder::new("Actual Size").id("view-zoom-reset").accelerator("CmdOrCtrl+0").build(app)?;
            let view = SubmenuBuilder::new(app, "View")
                .item(&zoom_in)
                .item(&zoom_out)
                .item(&zoom_reset)
                .separator()
                .item(&PredefinedMenuItem::fullscreen(app, None)?)
                .build()?;
            let window = SubmenuBuilder::new(app, "Window")
                .minimize()
                .separator()
                .close_window()
                .build()?;
            #[cfg(target_os = "macos")]
            window.set_as_windows_menu_for_nsapp()?;
            let help_version = MenuItemBuilder::new(format!("formcut v{}", env!("CARGO_PKG_VERSION")))
                .id("help-version")
                .enabled(false)
                .build(app)?;
            let demo_edit = MenuItemBuilder::new("Demo: High Country").id("help-demo-edit").build(app)?;
            let demo_grade = MenuItemBuilder::new("Demo: Last Light").id("help-demo-grade").build(app)?;
            let demo_deliver = MenuItemBuilder::new("Demo: Why I went to the woods").id("help-demo-deliver").build(app)?;
            let help = SubmenuBuilder::new(app, "Help")
                .item(&demo_edit)
                .item(&demo_grade)
                .item(&demo_deliver)
                .separator()
                .item(&help_version)
                .build()?;
            #[cfg(target_os = "macos")]
            help.set_as_help_menu_for_nsapp()?;
            let menu = MenuBuilder::new(app)
                .items(&[&app_menu, &file, &edit, &view, &window, &help])
                .build()?;
            // only the Mac's menu bar sits outside the window; on Linux and Windows a native bar would sit above the
            // window's own menus and show them twice
            #[cfg(target_os = "macos")]
            app.set_menu(menu)?;
            #[cfg(not(target_os = "macos"))]
            drop(menu);
            app.on_menu_event(|handle, event| {
                if event.id().as_ref() == close_guard::QUIT {
                    close_guard::quit(handle);
                    return;
                }
                if let Some(script) = titlebar::run_command(event.id().as_ref()) {
                    if let Some(webview) = handle.get_webview_window("main") {
                        let _ = webview.eval(&script);
                    }
                    return;
                }
                let script = match event.id().as_ref() {
                    "file-new" => "window.formcut && window.formcut.actions.newProject()",
                    "file-save" => "window.formcut && window.formcut.actions.save()",
                    "view-zoom-in" => "window.formcut && window.formcut.actions.zoomIn()",
                    "view-zoom-out" => "window.formcut && window.formcut.actions.zoomOut()",
                    "view-zoom-reset" => "window.formcut && window.formcut.actions.zoomReset()",
                    "help-demo-edit" => "window.formcut && window.formcut.actions.openDemo(\"edit\")",
                    "help-demo-grade" => "window.formcut && window.formcut.actions.openDemo(\"grade\")",
                    "help-demo-deliver" => "window.formcut && window.formcut.actions.openDemo(\"deliver\")",
                    "edit-undo" => "document.activeElement?.matches(\"input,textarea,[contenteditable=true]\") ? document.execCommand(\"undo\") : window.formcut?.engine.dispatch(\"history.undo\")",
                    "edit-redo" => "document.activeElement?.matches(\"input,textarea,[contenteditable=true]\") ? document.execCommand(\"redo\") : window.formcut?.engine.dispatch(\"history.redo\")",
                    _ => return,
                };
                if let Some(webview) = handle.get_webview_window("main") {
                    let _ = webview.eval(script);
                }
            });

            let handle = app.handle().clone();
            let rx = match start_engine(&handle) {
                Ok(rx) => rx,
                Err(failure) => {
                    std::thread::spawn(move || {
                        engine_lifecycle::failed(
                            &handle,
                            failure,
                            &engine_start::Tail::default(),
                        )
                    });
                    return Ok(());
                }
            };

            tauri::async_runtime::spawn(engine_lifecycle::supervise(handle, rx));
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("tauri app should build");

    app.run(|handle, event| match event {
        RunEvent::ExitRequested {
            api, code: None, ..
        } if engine_lifecycle::restarting() => {
            api.prevent_exit();
        }
        RunEvent::Exit => {
            engine_lifecycle::quitting();
            kill_backend(handle);
        }
        _ => {}
    });
}
