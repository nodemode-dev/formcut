//! What the host asks of a loaded plugin, whichever format it is.

use serde_json::{json, Value};

use crate::runloop::RunLoop;

#[derive(Clone, Debug)]
pub struct Param {
    pub id: u32,
    pub name: String,
    pub min: f64,
    pub max: f64,
    pub default: f64,
    pub value: f64,
    pub stepped: bool,
}

impl Param {
    pub fn json(&self) -> Value {
        json!({"id": self.id, "name": self.name, "min": self.min, "max": self.max, "default": self.default,
               "value": self.value, "stepped": self.stepped})
    }
}

/// 2.36.0: why a plugin's library did not load, with the system's own reason (a missing library, a libstdc++ too old
/// for it), which libloading keeps as the error's source rather than in its message.
pub fn load_error(path: &std::path::Path, error: &libloading::Error) -> String {
    match std::error::Error::source(error) {
        Some(reason) => format!("cannot load {}: {reason}", path.display()),
        None => format!("cannot load {}: {error}", path.display()),
    }
}

/// A platform window the plugin's editor is placed in.
#[derive(Clone, Copy, Debug)]
pub enum Parent {
    X11(u64),
    Cocoa(*mut std::ffi::c_void),
    Win32(*mut std::ffi::c_void),
}

pub trait Plugin {
    fn name(&self) -> String;
    fn params(&mut self) -> Vec<Param>;
    /// Values in the plugin's own units for CLAP, normalised 0 to 1 for VST3, as `params` reports them.
    fn set_params(&mut self, values: &[(u32, f64)]);
    fn latency(&mut self) -> u32;
    /// One block, planar: `input[channel][frame]` in, `output[channel][frame]` out, two channels each.
    fn process(&mut self, input: &[Vec<f32>; 2], output: &mut [Vec<f32>; 2], frames: usize);
    fn save_state(&mut self) -> Option<Vec<u8>>;
    fn load_state(&mut self, state: &[u8]) -> bool;
    /// The editor's size in pixels, or None when the plugin has no editor this host can show.
    fn editor_size(&mut self) -> Option<(u32, u32)>;
    fn open_editor(&mut self, parent: Parent, runloop: &RunLoop) -> bool;
    fn editor_resized(&mut self, width: u32, height: u32);
    /// A size the plugin asked its window to take since the last call.
    fn take_resize(&mut self) -> Option<(u32, u32)>;
    fn close_editor(&mut self);
    /// Work the plugin asked to have done on the main thread.
    fn idle(&mut self);
}
