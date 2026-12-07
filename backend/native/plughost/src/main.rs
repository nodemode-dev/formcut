//! formcut-plughost: CLAP, VST3, LV2 and (on macOS) AudioUnit audio effects and OFX image effects, run in a process of
//! their own beside the engine, so a plugin that crashes or hangs takes down this process and nothing else.
//!
//!   formcut-plughost --scan PATH   describe the plugins in one .clap, .vst3, .lv2 or .ofx.bundle as JSON and exit
//!   formcut-plughost --scan-au     describe the AudioUnit effects the system has registered, on macOS
//!   formcut-plughost               serve the engine's requests on standard input and output (proto.rs)
//!   formcut-plughost --editor      the same, with plugin editors opened in windows of their own (editor.rs)

#[cfg(target_os = "macos")]
mod au;
mod clap;
mod editor;
mod lv2;
mod ofx;
mod plugin;
mod proto;
mod runloop;
mod vst3;

use std::collections::HashMap;
use std::io::{self, BufReader, BufWriter};
use std::path::Path;

use base64::engine::general_purpose::STANDARD;
use base64::Engine;
use serde_json::{json, Value};

use crate::plugin::Plugin;
use crate::proto::Message;
use crate::runloop::RunLoop;

pub const VERSION: &str = env!("CARGO_PKG_VERSION");

pub struct Slot {
    pub plugin: Box<dyn Plugin>,
    pub block: usize,
}

#[derive(Default)]
pub struct Slots {
    pub slots: HashMap<String, Slot>,
    /// 2.32.0: OFX image effects, which render frames rather than process sound
    pub effects: HashMap<String, ofx::OfxInstance>,
    pub runloop: RunLoop,
}

fn load_effect(slots: &mut Slots, slot: String, path: &Path, uid: &str, header: &Value) -> Result<Value, String> {
    let width = header["width"].as_f64().unwrap_or(1920.0).clamp(1.0, 32768.0);
    let height = header["height"].as_f64().unwrap_or(1080.0).clamp(1.0, 32768.0);
    let mut effect = ofx::OfxInstance::load(path, uid, width, height)?;
    let mut restored = true;
    if let Some(state) = header["state"].as_str().filter(|s| !s.is_empty()) {
        restored = effect.load_state(&STANDARD.decode(state).map_err(|e| e.to_string())?);
    }
    let given = values(&header["params"]);
    if !given.is_empty() {
        effect.set_params(&given);
    }
    let params: Vec<Value> = effect.params().iter().map(|p| p.json()).collect();
    let reply = json!({"ok": true, "name": effect.name(), "params": params, "latency": 0, "restored": restored});
    slots.effects.insert(slot, effect);
    Ok(reply)
}

fn handle_effect(effect: &mut ofx::OfxInstance, op: &str, header: &Value) -> (Value, Vec<u8>) {
    match op {
        "render" => {
            let (Some(path), Some(width), Some(height)) = (header["path"].as_str(), header["width"].as_u64(), header["height"].as_u64())
            else {
                return fail("render needs the frame file and its size");
            };
            let time = header["time"].as_f64().unwrap_or(0.0);
            let scale = header["scale"].as_f64().unwrap_or(1.0);
            match effect.render(Path::new(path), width as usize, height as usize, time, scale) {
                Ok(()) => (json!({"ok": true}), Vec::new()),
                Err(error) => fail(error),
            }
        }
        "set" => {
            effect.set_params(&values(&header["params"]));
            (json!({"ok": true}), Vec::new())
        }
        "params" => {
            let params: Vec<Value> = effect.params().iter().map(|p| p.json()).collect();
            (json!({"ok": true, "params": params}), Vec::new())
        }
        "state" => (json!({"ok": true, "state": STANDARD.encode(effect.save_state())}), Vec::new()),
        _ => fail(format!("unknown request {op} for an image effect")),
    }
}

fn fail(message: impl Into<String>) -> (Value, Vec<u8>) {
    (json!({"ok": false, "error": message.into()}), Vec::new())
}

fn values(given: &Value) -> Vec<(u32, f64)> {
    given
        .as_object()
        .map(|map| map.iter().filter_map(|(id, value)| Some((id.parse::<u32>().ok()?, value.as_f64()?))).collect())
        .unwrap_or_default()
}

fn load(slots: &mut Slots, header: &Value) -> Result<Value, String> {
    let slot = header["slot"].as_str().ok_or("load needs a slot")?.to_string();
    let path = Path::new(header["path"].as_str().ok_or("load needs a path")?);
    let uid = header["uid"].as_str().ok_or("load needs the plugin's uid")?;
    let rate = header["rate"].as_f64().unwrap_or(48000.0);
    let block = header["block"].as_u64().unwrap_or(4096).clamp(32, 65536) as u32;
    if header["format"] == "ofx" {
        return load_effect(slots, slot, path, uid, header);
    }
    let mut plugin: Box<dyn Plugin> = match header["format"].as_str() {
        Some("clap") => Box::new(clap::ClapPlugin::load(path, uid, rate, block, slots.runloop.clone())?),
        Some("vst3") => Box::new(vst3::Vst3Plugin::load(path, uid, rate, block, slots.runloop.clone())?),
        Some("lv2") => Box::new(lv2::Lv2Plugin::load(path, uid, rate, block)?),
        #[cfg(target_os = "macos")]
        Some("au") => Box::new(au::AuPlugin::load(uid, rate, block)?),
        #[cfg(not(target_os = "macos"))]
        Some("au") => return Err("AudioUnits run on macOS only".into()),
        other => return Err(format!("no host for the format {other:?}")),
    };
    let mut restored = true;
    if let Some(state) = header["state"].as_str().filter(|s| !s.is_empty()) {
        let bytes = STANDARD.decode(state).map_err(|e| e.to_string())?;
        restored = plugin.load_state(&bytes);
    }
    let given = values(&header["params"]);
    if !given.is_empty() {
        plugin.set_params(&given);
    }
    let params: Vec<Value> = plugin.params().iter().map(|p| p.json()).collect();
    let reply = json!({"ok": true, "name": plugin.name(), "params": params, "latency": plugin.latency(), "restored": restored});
    slots.slots.insert(slot, Slot { plugin, block: block as usize });
    Ok(reply)
}

/// One request that does not need a window, from either mode.
pub fn handle(slots: &mut Slots, message: &Message) -> (Value, Vec<u8>) {
    let header = &message.header;
    let op = header["op"].as_str().unwrap_or("");
    if op == "hello" {
        return (json!({"ok": true, "version": VERSION, "formats": ["clap", "vst3", "lv2", "ofx", "au"]}), Vec::new());
    }
    if op == "load" {
        return match load(slots, header) {
            Ok(reply) => (reply, Vec::new()),
            Err(error) => fail(error),
        };
    }
    let name = header["slot"].as_str().unwrap_or("");
    if op == "unload" {
        slots.slots.remove(name);
        slots.effects.remove(name);
        return (json!({"ok": true}), Vec::new());
    }
    if let Some(effect) = slots.effects.get_mut(name) {
        return handle_effect(effect, op, header);
    }
    let Some(slot) = slots.slots.get_mut(name) else { return fail(format!("no plugin in slot {name}")) };
    match op {
        "process" => {
            let samples = proto::floats(&message.payload);
            let frames = samples.len() / 2;
            let mut out = vec![0f32; frames * 2];
            let mut at = 0;
            while at < frames {
                let count = (frames - at).min(slot.block);
                let input = [
                    (0..count).map(|i| samples[(at + i) * 2]).collect::<Vec<f32>>(),
                    (0..count).map(|i| samples[(at + i) * 2 + 1]).collect::<Vec<f32>>(),
                ];
                let mut output = [vec![0f32; count], vec![0f32; count]];
                slot.plugin.process(&input, &mut output, count);
                for i in 0..count {
                    out[(at + i) * 2] = output[0][i];
                    out[(at + i) * 2 + 1] = output[1][i];
                }
                at += count;
            }
            (json!({"ok": true, "frames": frames}), proto::bytes(&out))
        }
        "set" => {
            slot.plugin.set_params(&values(&header["params"]));
            (json!({"ok": true}), Vec::new())
        }
        "params" => {
            let params: Vec<Value> = slot.plugin.params().iter().map(|p| p.json()).collect();
            (json!({"ok": true, "params": params}), Vec::new())
        }
        "state" => match slot.plugin.save_state() {
            Some(state) => (json!({"ok": true, "state": STANDARD.encode(state)}), Vec::new()),
            None => (json!({"ok": true, "state": ""}), Vec::new()),
        },
        _ => fail(format!("unknown request {op}")),
    }
}

fn scan(path: &str) -> i32 {
    let path = Path::new(path);
    let found = match path.extension().and_then(|e| e.to_str()).map(|e| e.to_ascii_lowercase()).as_deref() {
        Some("clap") => clap::describe(path),
        Some("vst3") => vst3::describe(path),
        Some("lv2") => lv2::describe(path),
        Some("bundle") if path.to_string_lossy().to_ascii_lowercase().ends_with(".ofx.bundle") => ofx::describe(path),
        _ => Err("not a .clap, .vst3, .lv2 or .ofx.bundle".to_string()),
    };
    match found {
        Ok(plugins) => {
            println!("{}", json!({"plugins": plugins}));
            0
        }
        Err(error) => {
            println!("{}", json!({"plugins": [], "error": error}));
            1
        }
    }
}

fn serve() {
    let mut input = BufReader::new(io::stdin().lock());
    let mut output = BufWriter::new(io::stdout().lock());
    let mut slots = Slots::default();
    while let Ok(message) = proto::read(&mut input) {
        if message.header["op"] == "quit" {
            break;
        }
        let (header, payload) = handle(&mut slots, &message);
        if proto::write(&mut output, &header, &payload).is_err() {
            break;
        }
    }
}

/// 2.33.0: the AudioUnit effects the system has registered; AudioUnits are components, not files to scan one by one.
fn scan_au() -> i32 {
    #[cfg(target_os = "macos")]
    let plugins = au::describe();
    #[cfg(not(target_os = "macos"))]
    let plugins: Vec<Value> = Vec::new();
    println!("{}", json!({"plugins": plugins}));
    0
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let code = match args.get(1).map(String::as_str) {
        Some("--version") => {
            println!("formcut-plughost {VERSION}");
            0
        }
        Some("--scan") => match args.get(2) {
            Some(path) => scan(path),
            None => 2,
        },
        Some("--scan-au") => scan_au(),
        Some("--editor") => editor::run(),
        _ => {
            serve();
            0
        }
    };
    std::process::exit(code);
}
