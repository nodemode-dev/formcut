//! The main window's titlebar and the macOS menu bar (CONTRACTS.md C4).
//!
//! Linux and Windows: the window draws its own titlebar (decorations off), with the menus inside it. Linux keeps a
//! setting, "Use the desktop's titlebar", read here when the window is built and applied at once when it changes.
//! macOS: the native titlebar with its traffic lights, and every menu in the global menu bar, built from the
//! window's one command list (`menu_set`); no menu is drawn inside the window.

use std::path::PathBuf;

use serde::Deserialize;
use tauri::{AppHandle, Manager, Runtime};

const FILE: &str = "titlebar.json";

fn setting_file<R: Runtime>(app: &AppHandle<R>) -> Option<PathBuf> {
    app.path().app_config_dir().ok().map(|dir| dir.join(FILE))
}

fn desktop_setting<R: Runtime>(app: &AppHandle<R>) -> bool {
    setting_file(app)
        .and_then(|path| std::fs::read_to_string(path).ok())
        .and_then(|text| serde_json::from_str::<serde_json::Value>(&text).ok())
        .and_then(|value| value.get("desktop").and_then(|on| on.as_bool()))
        .unwrap_or(false)
}

/// "own" (the window draws it), "desktop" (Linux, by the setting) or "mac" (the native one).
pub fn kind<R: Runtime>(app: &AppHandle<R>) -> &'static str {
    if cfg!(target_os = "macos") {
        "mac"
    } else if cfg!(target_os = "linux") && desktop_setting(app) {
        "desktop"
    } else {
        "own"
    }
}

#[tauri::command]
pub fn titlebar_get(app: AppHandle) -> serde_json::Value {
    serde_json::json!({ "kind": kind(&app), "setting": cfg!(target_os = "linux") })
}

#[tauri::command]
pub fn titlebar_set(app: AppHandle, desktop: bool) -> Result<serde_json::Value, String> {
    if !cfg!(target_os = "linux") {
        return Err("only Linux offers the desktop's titlebar".into());
    }
    let path = setting_file(&app).ok_or("formcut has no settings folder")?;
    if let Some(dir) = path.parent() {
        std::fs::create_dir_all(dir).map_err(|error| error.to_string())?;
    }
    std::fs::write(&path, serde_json::json!({ "desktop": desktop }).to_string())
        .map_err(|error| error.to_string())?;
    if let Some(window) = app.get_webview_window("main") {
        window
            .set_decorations(desktop)
            .map_err(|error| error.to_string())?;
    }
    Ok(titlebar_get(app))
}

#[derive(Deserialize)]
#[cfg_attr(not(target_os = "macos"), allow(dead_code))]
pub struct MenuItemSpec {
    id: String,
    label: String,
    #[serde(default)]
    accelerator: Option<String>,
    #[serde(default = "enabled")]
    enabled: bool,
    #[serde(default)]
    separator: bool,
}

fn enabled() -> bool {
    true
}

#[derive(Deserialize)]
#[cfg_attr(not(target_os = "macos"), allow(dead_code))]
pub struct MenuSpec {
    id: String,
    label: String,
    items: Vec<MenuItemSpec>,
}

/// The macOS menu bar from the window's command list. The app menu, but for Quit, and Edit's text commands stay the
/// system's own.
#[cfg(target_os = "macos")]
#[tauri::command]
pub fn menu_set(app: AppHandle, menus: Vec<MenuSpec>) -> Result<(), String> {
    use tauri::menu::{
        AboutMetadata, MenuBuilder, MenuItemBuilder, PredefinedMenuItem, SubmenuBuilder,
    };
    let fail = |error: tauri::Error| error.to_string();
    let app_menu = SubmenuBuilder::new(&app, "FormCut")
        .about(Some(AboutMetadata::default()))
        .separator()
        .services()
        .separator()
        .hide()
        .hide_others()
        .show_all()
        .separator()
        .item(&crate::close_guard::quit_item(&app).map_err(fail)?)
        .build()
        .map_err(fail)?;
    let mut bar = MenuBuilder::new(&app).item(&app_menu);
    for spec in menus.iter().take(12) {
        let mut sub = SubmenuBuilder::new(&app, &spec.label);
        for item in spec.items.iter().take(80) {
            if item.separator {
                sub = sub.separator();
                continue;
            }
            let mut built = MenuItemBuilder::new(&item.label)
                .id(format!("cmd:{}", item.id))
                .enabled(item.enabled);
            if let Some(keys) = item.accelerator.as_deref().filter(|keys| !keys.is_empty()) {
                built = built.accelerator(keys);
            }
            sub = sub.item(&built.build(&app).map_err(fail)?);
        }
        if spec.id == "edit" {
            sub = sub
                .separator()
                .item(&PredefinedMenuItem::cut(&app, None).map_err(fail)?)
                .item(&PredefinedMenuItem::copy(&app, None).map_err(fail)?)
                .item(&PredefinedMenuItem::paste(&app, None).map_err(fail)?);
        }
        let built = sub.build().map_err(fail)?;
        if spec.id == "window" {
            built.set_as_windows_menu_for_nsapp().map_err(fail)?;
        }
        if spec.id == "help" {
            built.set_as_help_menu_for_nsapp().map_err(fail)?;
        }
        bar = bar.item(&built);
    }
    app.set_menu(bar.build().map_err(fail)?).map_err(fail)?;
    Ok(())
}

#[cfg(not(target_os = "macos"))]
#[tauri::command]
pub fn menu_set(menus: Vec<MenuSpec>) -> Result<(), String> {
    drop(menus);
    Ok(())
}

/// A native menu item from `menu_set` runs the same command as the window's menu would.
pub fn run_command(id: &str) -> Option<String> {
    let command = id.strip_prefix("cmd:")?;
    serde_json::to_string(command).ok().map(|quoted| {
        format!(
            "window.formcut && window.formcut.commands && window.formcut.commands.run({quoted})"
        )
    })
}
