use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::sync::atomic::{AtomicBool, AtomicU32, Ordering};
use std::time::{Duration, Instant};

use tauri::{Manager, WebviewUrl, WebviewWindowBuilder};
use tauri_plugin_dialog::{DialogExt, MessageDialogKind};
use tauri_plugin_shell::process::CommandEvent;

use crate::engine_start::{self, Failure, Tail, Wait};

const MOST_RESTARTS: u32 = 2;
static RESTARTS: AtomicU32 = AtomicU32::new(0);
static RESTARTING: AtomicBool = AtomicBool::new(false);
static QUITTING: AtomicBool = AtomicBool::new(false);

pub fn restarting() -> bool {
    RESTARTING.load(Ordering::SeqCst)
}

pub fn quitting() {
    QUITTING.store(true, Ordering::SeqCst);
}

fn restart(handle: tauri::AppHandle, failure: &Failure, tail: &Tail) -> bool {
    if RESTARTS.fetch_add(1, Ordering::SeqCst) >= MOST_RESTARTS {
        return false;
    }
    eprintln!("formcut: {failure:?}; starting the engine again");
    for line in tail.lines() {
        eprintln!("formcut:   {line}");
    }
    RESTARTING.store(true, Ordering::SeqCst);
    if let Some(window) = handle.get_webview_window("main") {
        let _ = window.destroy();
    }
    crate::kill_backend(&handle);
    match crate::start_engine(&handle) {
        Ok(rx) => {
            tauri::async_runtime::spawn(Box::pin(supervise(handle, rx)));
            true
        }
        Err(again) => {
            RESTARTING.store(false, Ordering::SeqCst);
            std::thread::spawn(move || failed(&handle, again, &Tail::default()));
            true
        }
    }
}

pub fn failed(handle: &tauri::AppHandle, failure: Failure, tail: &Tail) {
    let log = if failure.ran() {
        engine_start::engine_log()
    } else {
        None
    };
    let text = engine_start::message(&failure, &tail.lines(), log.as_deref());
    eprintln!("formcut: {text}");
    let _ = handle
        .dialog()
        .message(text)
        .title(engine_start::APP)
        .kind(MessageDialogKind::Error)
        .blocking_show();
    crate::reveal::close_splash(handle);
    crate::kill_backend(handle);
    handle.exit(1);
}

fn healthy(port: u16) -> bool {
    let address = SocketAddr::from(([127, 0, 0, 1], port));
    let Ok(mut stream) = TcpStream::connect_timeout(&address, Duration::from_secs(1)) else {
        return false;
    };
    let _ = stream.set_read_timeout(Some(Duration::from_secs(1)));
    let _ = stream.set_write_timeout(Some(Duration::from_secs(1)));
    let request =
        format!("GET /api/health HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n");
    if stream.write_all(request.as_bytes()).is_err() {
        return false;
    }
    let mut response = String::new();
    stream.read_to_string(&mut response).is_ok()
        && response.starts_with("HTTP/1.1 200")
        && response.contains("\"status\":\"ok\"")
}

pub async fn supervise(
    handle: tauri::AppHandle,
    mut rx: tauri::async_runtime::Receiver<CommandEvent>,
) {
    let deadline = Instant::now() + Wait::Address.limit();
    let pattern = regex::Regex::new(r"http://127\.0\.0\.1:(\d+)").expect("static port pattern");
    let mut ready = false;
    let key_pattern = regex::Regex::new(r"formcut-window-key: ([A-Za-z0-9_-]{32,})\r?\n")
        .expect("static key pattern");
    let mut key: Option<String> = None;
    let mut address: Option<(u16, Instant)> = None;
    let mut pending = String::new();
    let mut stdout_pending = String::new();
    let mut failure = Failure::Stopped(None);
    let mut tail = Tail::default();
    let mut stopped: Option<Instant> = None;
    loop {
        let limit = match (stopped, address) {
            (Some(at), _) => Some((at + engine_start::EXIT_WAIT, None)),
            (None, _) if ready => None,
            (None, Some((_, at))) => Some((at + Wait::Key.limit(), Some(Wait::Key))),
            (None, None) => Some((deadline, Some(Wait::Address))),
        };
        let event = match limit {
            None => rx.recv().await,
            Some((until, wait)) => {
                let remaining = until.saturating_duration_since(Instant::now());
                match tokio::time::timeout(remaining, rx.recv()).await {
                    Ok(event) => event,
                    Err(_) => {
                        if let Some(wait) = wait {
                            failure = Failure::TimedOut(wait);
                        }
                        break;
                    }
                }
            }
        };
        let Some(event) = event else {
            break;
        };
        let from_stdout = matches!(&event, CommandEvent::Stdout(_));
        match event {
            CommandEvent::Stdout(bytes) | CommandEvent::Stderr(bytes) => {
                for line in String::from_utf8_lossy(&bytes).lines() {
                    tail.push(line);
                }
                if ready || stopped.is_some() {
                    continue;
                }
                if from_stdout && key.is_none() {
                    stdout_pending.push_str(&String::from_utf8_lossy(&bytes));
                    key = key_pattern
                        .captures(&stdout_pending)
                        .map(|found| found[1].to_string());
                    if stdout_pending.len() > 8192 {
                        stdout_pending.clear();
                    }
                }
                pending.push_str(&String::from_utf8_lossy(&bytes));
                if address.is_none() {
                    if let Some(captures) = pattern.captures(&pending) {
                        if let Ok(port) = captures[1].parse::<u16>() {
                            let ok = tauri::async_runtime::spawn_blocking(move || healthy(port))
                                .await
                                .unwrap_or(false);
                            if ok {
                                address = Some((port, Instant::now()));
                            }
                        }
                    }
                }
                if let (Some((port, _)), Some(value)) = (address, key.as_ref()) {
                    let origin = format!("http://127.0.0.1:{port}");
                    let url = origin.parse().expect("loopback URL");
                    let (width, height) = handle
                        .primary_monitor()
                        .ok()
                        .flatten()
                        .map(|monitor| {
                            let size = monitor.size();
                            let scale = monitor.scale_factor();
                            (
                                f64::min(
                                    1600.0,
                                    size.width as f64 / scale * crate::SCREEN_FRACTION,
                                ),
                                f64::min(
                                    1100.0,
                                    size.height as f64 / scale * crate::SCREEN_FRACTION,
                                ),
                            )
                        })
                        .unwrap_or(crate::FALLBACK_LOGICAL);
                    let titlebar = crate::titlebar::kind(&handle);
                    match WebviewWindowBuilder::new(&handle, "main", WebviewUrl::External(url))
                        .title("FormCut")
                        .decorations(titlebar != "own")
                        .visible(crate::reveal::BUILD_VISIBLE)
                        .background_color(crate::reveal::BACKGROUND)
                        .inner_size(width, height)
                        .min_inner_size(
                            crate::MIN_LOGICAL.0.min(width),
                            crate::MIN_LOGICAL.1.min(height),
                        )
                        .center()
                        // files dropped from the system's file manager reach the page's own drop zones
                        .disable_drag_drop_handler()
                        .initialization_script(crate::window_store::script(&handle, &origin))
                        .initialization_script_for_all_frames(crate::browser_menu::FRAMES)
                        .initialization_script(format!(
                            "if (window.location.origin === {origin:?}) {{ window.__FORMCUT_WINDOW_KEY = {value:?}; }} window.__FORMCUT_TITLEBAR__ = {titlebar:?};"
                        ))
                        .build()
                    {
                        Ok(window) => {
                            crate::reveal::conceal(&window);
                            RESTARTING.store(false, Ordering::SeqCst);
                            ready = true;
                            pending.clear();
                            stdout_pending.clear();
                        }
                        Err(error) => {
                            failure = Failure::Window(error.to_string());
                            break;
                        }
                    }
                }
                if pending.len() > 8192 {
                    pending.clear();
                }
            }
            CommandEvent::Terminated(payload) => {
                failure = Failure::Stopped(payload.code);
                stopped = Some(Instant::now());
            }
            CommandEvent::Error(error) if stopped.is_none() => {
                failure = Failure::Output(error);
                break;
            }
            _ => {}
        }
    }
    if QUITTING.load(Ordering::SeqCst) {
        return;
    }
    if ready {
        failure = failure.after_the_window();
    }
    let open = handle.get_webview_window("main").is_some();
    if ready
        && open
        && matches!(failure, Failure::Later(_))
        && restart(handle.clone(), &failure, &tail)
    {
        return;
    }
    if !ready || open {
        failed(&handle, failure, &tail);
        return;
    }
    crate::kill_backend(&handle);
    handle.exit(1);
}
