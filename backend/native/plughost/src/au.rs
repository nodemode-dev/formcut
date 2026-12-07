//! AudioUnit effects on macOS (2.33.0): version 2 units in this process, version 3 units through the system, which runs
//! them out of process behind the same AudioComponent interface. A unit is found by its component description, not
//! a file; it processes through AudioUnitRender with a render callback that gives it its input; its parameters,
//! latency and saved state (ClassInfo, kept as a binary property list) come from its properties. Its window is its
//! Cocoa view (version 2), the view controller it hands back (version 3), or Apple's generic view.

use std::cell::RefCell;
use std::ffi::{c_char, c_void, CString};
use std::ptr;
use std::sync::atomic::{AtomicPtr, Ordering};
use std::sync::OnceLock;

use core_foundation::base::{CFRelease, CFTypeRef, TCFType};
use core_foundation::data::CFData;
use core_foundation::propertylist::{create_data, create_with_data, kCFPropertyListBinaryFormat_v1_0};
use core_foundation::string::CFString;
use serde_json::{json, Value};

use crate::plugin::{Param, Parent, Plugin};
use crate::runloop::RunLoop;

type OSStatus = i32;
type AudioUnit = *mut c_void;
type AudioComponent = *mut c_void;

#[repr(C)]
#[derive(Clone, Copy, Default)]
struct Description {
    kind: u32,
    sub_type: u32,
    manufacturer: u32,
    flags: u32,
    flags_mask: u32,
}

#[repr(C)]
#[derive(Default)]
struct StreamFormat {
    sample_rate: f64,
    format: u32,
    format_flags: u32,
    bytes_per_packet: u32,
    frames_per_packet: u32,
    bytes_per_frame: u32,
    channels: u32,
    bits: u32,
    reserved: u32,
}

#[repr(C)]
#[derive(Clone, Copy)]
struct Buffer {
    channels: u32,
    size: u32,
    data: *mut c_void,
}

#[repr(C)]
struct BufferList {
    count: u32,
    buffers: [Buffer; 2],
}

#[repr(C)]
#[derive(Default)]
struct Smpte {
    subframes: i16,
    subframe_divisor: i16,
    counter: u32,
    kind: u32,
    flags: u32,
    hours: i16,
    minutes: i16,
    seconds: i16,
    frames: i16,
}

#[repr(C)]
#[derive(Default)]
struct TimeStamp {
    sample_time: f64,
    host_time: u64,
    rate_scalar: f64,
    word_clock_time: u64,
    smpte: Smpte,
    flags: u32,
    reserved: u32,
}

type RenderProc = unsafe extern "C" fn(*mut c_void, *mut u32, *const TimeStamp, u32, u32, *mut BufferList) -> OSStatus;

#[repr(C)]
struct RenderCallback {
    callback: RenderProc,
    refcon: *mut c_void,
}

#[repr(C)]
struct ParameterInfo {
    name: [c_char; 52],
    unit_name: CFTypeRef,
    clump: u32,
    cf_name: CFTypeRef,
    unit: u32,
    min: f32,
    max: f32,
    default: f32,
    flags: u32,
}

#[repr(C)]
struct CocoaViewInfo {
    bundle: CFTypeRef,
    class: [CFTypeRef; 1],
}

// CoreAudioKit holds AUGenericView, which is looked up by name
#[link(name = "CoreAudioKit", kind = "framework")]
extern "C" {}

#[link(name = "AudioToolbox", kind = "framework")]
extern "C" {
    fn AudioComponentFindNext(after: AudioComponent, description: *const Description) -> AudioComponent;
    fn AudioComponentGetDescription(component: AudioComponent, out: *mut Description) -> OSStatus;
    fn AudioComponentCopyName(component: AudioComponent, out: *mut CFTypeRef) -> OSStatus;
    fn AudioComponentGetVersion(component: AudioComponent, out: *mut u32) -> OSStatus;
    fn AudioComponentInstanceNew(component: AudioComponent, out: *mut AudioUnit) -> OSStatus;
    fn AudioComponentInstanceDispose(unit: AudioUnit) -> OSStatus;
    fn AudioUnitInitialize(unit: AudioUnit) -> OSStatus;
    fn AudioUnitUninitialize(unit: AudioUnit) -> OSStatus;
    fn AudioUnitSetProperty(unit: AudioUnit, id: u32, scope: u32, element: u32, data: *const c_void, size: u32) -> OSStatus;
    fn AudioUnitGetProperty(unit: AudioUnit, id: u32, scope: u32, element: u32, data: *mut c_void, size: *mut u32) -> OSStatus;
    fn AudioUnitGetPropertyInfo(unit: AudioUnit, id: u32, scope: u32, element: u32, size: *mut u32, writable: *mut u8) -> OSStatus;
    fn AudioUnitRender(unit: AudioUnit, flags: *mut u32, stamp: *const TimeStamp, bus: u32, frames: u32, data: *mut BufferList)
        -> OSStatus;
    fn AudioUnitGetParameter(unit: AudioUnit, id: u32, scope: u32, element: u32, value: *mut f32) -> OSStatus;
    fn AudioUnitSetParameter(unit: AudioUnit, id: u32, scope: u32, element: u32, value: f32, offset: u32) -> OSStatus;
}

#[link(name = "objc")]
extern "C" {
    fn objc_getClass(name: *const c_char) -> *mut c_void;
    fn sel_registerName(name: *const c_char) -> *mut c_void;
    fn objc_msgSend();
    fn objc_retain(object: *mut c_void) -> *mut c_void;
    fn objc_release(object: *mut c_void);
    static _NSConcreteGlobalBlock: c_void;
}

#[cfg(target_arch = "x86_64")]
#[link(name = "objc")]
extern "C" {
    fn objc_msgSend_stret();
}

const GLOBAL: u32 = 0;
const INPUT: u32 = 1;
const OUTPUT: u32 = 2;
const CLASS_INFO: u32 = 0;
const PARAMETER_LIST: u32 = 3;
const PARAMETER_INFO: u32 = 4;
const STREAM_FORMAT: u32 = 8;
const LATENCY: u32 = 12;
const MAXIMUM_FRAMES: u32 = 14;
const SET_RENDER_CALLBACK: u32 = 23;
const COCOA_UI: u32 = 31;
const REQUEST_VIEW_CONTROLLER: u32 = 56;
const EFFECT: u32 = u32::from_be_bytes(*b"aufx");
const MUSIC_EFFECT: u32 = u32::from_be_bytes(*b"aumf");
const LINEAR_PCM: u32 = u32::from_be_bytes(*b"lpcm");
// float, packed, one buffer per channel
const FLOAT_PLANAR: u32 = 1 | 8 | 32;
const HAS_CF_NAME: u32 = 1 << 27;
const CF_NAME_RELEASE: u32 = 1 << 4;
const UNIT_INDEXED: u32 = 1;
const UNIT_BOOLEAN: u32 = 2;

fn sel(name: &str) -> *mut c_void {
    let name = CString::new(name).unwrap();
    unsafe { sel_registerName(name.as_ptr()) }
}

fn class(name: &str) -> *mut c_void {
    let name = CString::new(name).unwrap();
    unsafe { objc_getClass(name.as_ptr()) }
}

/// One Objective-C message with a typed prototype: objc_msgSend must be called as the method's own signature.
macro_rules! send {
    ($object:expr, $selector:expr) => {{
        let call: unsafe extern "C" fn(*mut c_void, *mut c_void) -> *mut c_void =
            std::mem::transmute(objc_msgSend as unsafe extern "C" fn());
        call($object, sel($selector))
    }};
    ($object:expr, $selector:expr, $a:expr) => {{
        let call: unsafe extern "C" fn(*mut c_void, *mut c_void, *mut c_void) -> *mut c_void =
            std::mem::transmute(objc_msgSend as unsafe extern "C" fn());
        call($object, sel($selector), $a)
    }};
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
struct Rect {
    x: f64,
    y: f64,
    width: f64,
    height: f64,
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
struct Size {
    width: f64,
    height: f64,
}

/// A view's frame; NSRect comes back in memory on x86_64, in registers on arm64.
unsafe fn frame(view: *mut c_void) -> Rect {
    #[cfg(target_arch = "x86_64")]
    {
        let call: unsafe extern "C" fn(*mut Rect, *mut c_void, *mut c_void) =
            std::mem::transmute(objc_msgSend_stret as unsafe extern "C" fn());
        let mut out = Rect::default();
        call(&mut out, view, sel("frame"));
        out
    }
    #[cfg(not(target_arch = "x86_64"))]
    {
        let call: unsafe extern "C" fn(*mut c_void, *mut c_void) -> Rect = std::mem::transmute(objc_msgSend as unsafe extern "C" fn());
        call(view, sel("frame"))
    }
}

/// The four-character codes of a component, as 24 hex digits: type, subtype, manufacturer.
fn uid_of(description: &Description) -> String {
    format!("{:08x}{:08x}{:08x}", description.kind, description.sub_type, description.manufacturer)
}

fn description_of(uid: &str) -> Option<Description> {
    if uid.len() != 24 || !uid.is_ascii() {
        return None;
    }
    let part = |at: usize| u32::from_str_radix(&uid[at..at + 8], 16).ok();
    Some(Description { kind: part(0)?, sub_type: part(8)?, manufacturer: part(16)?, flags: 0, flags_mask: 0 })
}

fn cf_text(value: CFTypeRef) -> String {
    if value.is_null() {
        return String::new();
    }
    unsafe { CFString::wrap_under_create_rule(value as _) }.to_string()
}

fn component(uid: &str) -> Result<AudioComponent, String> {
    let wanted = description_of(uid).ok_or("not an AudioUnit id")?;
    let found = unsafe { AudioComponentFindNext(ptr::null_mut(), &wanted) };
    if found.is_null() {
        return Err("this AudioUnit is not installed".into());
    }
    Ok(found)
}

/// Every AudioUnit effect the system knows, as the scan reports them; no unit's code is loaded to list them.
pub fn describe() -> Vec<Value> {
    let mut out = Vec::new();
    let any = Description::default();
    let mut at: AudioComponent = ptr::null_mut();
    loop {
        at = unsafe { AudioComponentFindNext(at, &any) };
        if at.is_null() {
            break;
        }
        let mut found = Description::default();
        if unsafe { AudioComponentGetDescription(at, &mut found) } != 0 || (found.kind != EFFECT && found.kind != MUSIC_EFFECT) {
            continue;
        }
        let mut name: CFTypeRef = ptr::null();
        unsafe { AudioComponentCopyName(at, &mut name) };
        let full = cf_text(name);
        let (vendor, label) = full.split_once(": ").map(|(v, n)| (v.to_string(), n.to_string())).unwrap_or((String::new(), full.clone()));
        let mut version = 0u32;
        unsafe { AudioComponentGetVersion(at, &mut version) };
        out.push(json!({"format": "au", "path": "audiounit", "uid": uid_of(&found), "name": label, "vendor": vendor,
                        "version": format!("{}.{}.{}", version >> 16, (version >> 8) & 0xff, version & 0xff), "effect": true}));
    }
    out
}

struct Input {
    channels: usize,
    buffers: [Vec<f32>; 2],
}

unsafe extern "C" fn give_input(
    refcon: *mut c_void,
    _flags: *mut u32,
    _stamp: *const TimeStamp,
    _bus: u32,
    frames: u32,
    data: *mut BufferList,
) -> OSStatus {
    let input = &mut *(refcon as *mut Input);
    let list = &mut *data;
    for index in 0..(list.count as usize).min(2) {
        let source = &mut input.buffers[index.min(input.channels - 1)];
        let buffer = &mut list.buffers[index];
        let count = (frames as usize).min(source.len());
        if buffer.data.is_null() {
            buffer.data = source.as_mut_ptr() as *mut c_void;
        } else {
            ptr::copy_nonoverlapping(source.as_ptr(), buffer.data as *mut f32, count);
        }
        buffer.size = (count * 4) as u32;
    }
    0
}

#[repr(C)]
struct BlockDescriptor {
    reserved: usize,
    size: usize,
}

#[repr(C)]
struct BlockLiteral {
    isa: *const c_void,
    flags: i32,
    reserved: i32,
    invoke: unsafe extern "C" fn(*mut BlockLiteral, *mut c_void),
    descriptor: *const BlockDescriptor,
}

/// A version 3 unit hands its view controller to a block, later, on the main thread; it waits here for `idle`.
static VIEW_CONTROLLER: AtomicPtr<c_void> = AtomicPtr::new(ptr::null_mut());

unsafe extern "C" fn take_view_controller(_block: *mut BlockLiteral, controller: *mut c_void) {
    if !controller.is_null() {
        VIEW_CONTROLLER.store(objc_retain(controller), Ordering::SeqCst);
    }
}

static DESCRIPTOR: BlockDescriptor = BlockDescriptor { reserved: 0, size: std::mem::size_of::<BlockLiteral>() };

enum ViewSource {
    Cocoa,
    Controller,
    Generic,
}

pub struct AuPlugin {
    unit: AudioUnit,
    name: String,
    channels: usize,
    input: Box<Input>,
    output: [Vec<f32>; 2],
    sample_time: f64,
    rate: f64,
    view_source: Option<ViewSource>,
    view: *mut c_void,
    parent: *mut c_void,
    resize: RefCell<Option<(u32, u32)>>,
    waiting: bool,
}

impl AuPlugin {
    pub fn load(uid: &str, rate: f64, block: u32) -> Result<AuPlugin, String> {
        let found = component(uid)?;
        let mut name: CFTypeRef = ptr::null();
        unsafe { AudioComponentCopyName(found, &mut name) };
        let full = cf_text(name);
        let name = full.split_once(": ").map(|(_, n)| n.to_string()).unwrap_or(full);
        let mut unit: AudioUnit = ptr::null_mut();
        let status = unsafe { AudioComponentInstanceNew(found, &mut unit) };
        if status != 0 || unit.is_null() {
            return Err(format!("the AudioUnit would not start ({status})"));
        }
        let mut plugin = AuPlugin {
            unit,
            name,
            channels: 2,
            input: Box::new(Input { channels: 2, buffers: [vec![0.0; block as usize], vec![0.0; block as usize]] }),
            output: [vec![0.0; block as usize], vec![0.0; block as usize]],
            sample_time: 0.0,
            rate,
            view_source: None,
            view: ptr::null_mut(),
            parent: ptr::null_mut(),
            resize: RefCell::new(None),
            waiting: false,
        };
        plugin.prepare(block)?;
        Ok(plugin)
    }

    fn set<T>(&self, id: u32, scope: u32, element: u32, value: &T) -> OSStatus {
        unsafe { AudioUnitSetProperty(self.unit, id, scope, element, value as *const T as *const c_void, std::mem::size_of::<T>() as u32) }
    }

    fn format(&self, channels: u32) -> StreamFormat {
        StreamFormat {
            sample_rate: self.rate,
            format: LINEAR_PCM,
            format_flags: FLOAT_PLANAR,
            bytes_per_packet: 4,
            frames_per_packet: 1,
            bytes_per_frame: 4,
            channels,
            bits: 32,
            reserved: 0,
        }
    }

    fn prepare(&mut self, block: u32) -> Result<(), String> {
        self.set(MAXIMUM_FRAMES, GLOBAL, 0, &block);
        // stereo where the unit takes it, mono where it does not
        let stereo = self.format(2);
        if self.set(STREAM_FORMAT, INPUT, 0, &stereo) != 0 || self.set(STREAM_FORMAT, OUTPUT, 0, &stereo) != 0 {
            let mono = self.format(1);
            if self.set(STREAM_FORMAT, INPUT, 0, &mono) != 0 || self.set(STREAM_FORMAT, OUTPUT, 0, &mono) != 0 {
                return Err("the AudioUnit takes neither stereo nor mono floats".into());
            }
            self.channels = 1;
            self.input.channels = 1;
        }
        let callback = RenderCallback { callback: give_input, refcon: &mut *self.input as *mut Input as *mut c_void };
        if self.set(SET_RENDER_CALLBACK, INPUT, 0, &callback) != 0 {
            return Err("the AudioUnit takes no input".into());
        }
        let status = unsafe { AudioUnitInitialize(self.unit) };
        if status != 0 {
            return Err(format!("the AudioUnit would not initialise ({status})"));
        }
        Ok(())
    }

    fn parameter_ids(&self) -> Vec<u32> {
        let mut size = 0u32;
        let mut writable = 0u8;
        if unsafe { AudioUnitGetPropertyInfo(self.unit, PARAMETER_LIST, GLOBAL, 0, &mut size, &mut writable) } != 0 || size == 0 {
            return Vec::new();
        }
        let mut ids = vec![0u32; size as usize / 4];
        if unsafe { AudioUnitGetProperty(self.unit, PARAMETER_LIST, GLOBAL, 0, ids.as_mut_ptr() as *mut c_void, &mut size) } != 0 {
            return Vec::new();
        }
        ids.truncate(size as usize / 4);
        ids
    }

    fn has_property(&self, id: u32) -> bool {
        let (mut size, mut writable) = (0u32, 0u8);
        unsafe { AudioUnitGetPropertyInfo(self.unit, id, GLOBAL, 0, &mut size, &mut writable) == 0 }
    }

    fn attach(&mut self, view: *mut c_void) {
        if view.is_null() || self.parent.is_null() {
            return;
        }
        self.view = unsafe { objc_retain(view) };
        unsafe { send!(self.parent, "addSubview:", view) };
        let rect = unsafe { frame(view) };
        if rect.width > 1.0 && rect.height > 1.0 {
            *self.resize.borrow_mut() = Some((rect.width as u32, rect.height as u32));
        }
    }
}

impl Plugin for AuPlugin {
    fn name(&self) -> String {
        self.name.clone()
    }

    fn params(&mut self) -> Vec<Param> {
        let mut out = Vec::new();
        for id in self.parameter_ids() {
            // SAFETY: the info is plain data the unit fills
            let mut info: ParameterInfo = unsafe { std::mem::zeroed() };
            let mut size = std::mem::size_of::<ParameterInfo>() as u32;
            if unsafe {
                AudioUnitGetProperty(self.unit, PARAMETER_INFO, GLOBAL, id, &mut info as *mut ParameterInfo as *mut c_void, &mut size)
            } != 0
            {
                continue;
            }
            let name = if info.flags & HAS_CF_NAME != 0 && !info.cf_name.is_null() {
                let text = unsafe { CFString::wrap_under_get_rule(info.cf_name as _) }.to_string();
                if info.flags & CF_NAME_RELEASE != 0 {
                    unsafe { CFRelease(info.cf_name) };
                }
                text
            } else {
                let bytes: Vec<u8> = info.name.iter().take_while(|&&c| c != 0).map(|&c| c as u8).collect();
                String::from_utf8_lossy(&bytes).into_owned()
            };
            let mut value = info.default;
            unsafe { AudioUnitGetParameter(self.unit, id, GLOBAL, 0, &mut value) };
            out.push(Param {
                id,
                name,
                min: info.min as f64,
                max: info.max as f64,
                default: info.default as f64,
                value: value as f64,
                stepped: info.unit == UNIT_INDEXED || info.unit == UNIT_BOOLEAN,
            });
        }
        out
    }

    fn set_params(&mut self, values: &[(u32, f64)]) {
        for (id, value) in values {
            unsafe { AudioUnitSetParameter(self.unit, *id, GLOBAL, 0, *value as f32, 0) };
        }
    }

    fn latency(&mut self) -> u32 {
        let mut seconds = 0f64;
        let mut size = 8u32;
        if unsafe { AudioUnitGetProperty(self.unit, LATENCY, GLOBAL, 0, &mut seconds as *mut f64 as *mut c_void, &mut size) } != 0 {
            return 0;
        }
        (seconds * self.rate).round().max(0.0) as u32
    }

    fn process(&mut self, input: &[Vec<f32>; 2], output: &mut [Vec<f32>; 2], frames: usize) {
        if self.channels == 1 {
            for i in 0..frames {
                self.input.buffers[0][i] = (input[0][i] + input[1][i]) * 0.5;
            }
        } else {
            self.input.buffers[0][..frames].copy_from_slice(&input[0][..frames]);
            self.input.buffers[1][..frames].copy_from_slice(&input[1][..frames]);
        }
        let mut list = BufferList {
            count: self.channels as u32,
            buffers: [
                Buffer { channels: 1, size: (frames * 4) as u32, data: self.output[0].as_mut_ptr() as *mut c_void },
                Buffer { channels: 1, size: (frames * 4) as u32, data: self.output[1].as_mut_ptr() as *mut c_void },
            ],
        };
        let stamp = TimeStamp { sample_time: self.sample_time, flags: 1, ..Default::default() };
        let mut flags = 0u32;
        let status = unsafe { AudioUnitRender(self.unit, &mut flags, &stamp, 0, frames as u32, &mut list) };
        self.sample_time += frames as f64;
        for (channel, out) in output.iter_mut().enumerate() {
            let buffer = list.buffers[channel.min(self.channels - 1)];
            if status != 0 || buffer.data.is_null() {
                out[..frames].copy_from_slice(&input[channel][..frames]);
            } else {
                // the unit may answer with buffers of its own
                let source = unsafe { std::slice::from_raw_parts(buffer.data as *const f32, frames) };
                out[..frames].copy_from_slice(source);
            }
        }
    }

    fn save_state(&mut self) -> Option<Vec<u8>> {
        let mut list: CFTypeRef = ptr::null();
        let mut size = std::mem::size_of::<CFTypeRef>() as u32;
        if unsafe { AudioUnitGetProperty(self.unit, CLASS_INFO, GLOBAL, 0, &mut list as *mut CFTypeRef as *mut c_void, &mut size) } != 0
            || list.is_null()
        {
            return None;
        }
        let data = create_data(list, kCFPropertyListBinaryFormat_v1_0).ok();
        unsafe { CFRelease(list) };
        data.map(|d| d.bytes().to_vec())
    }

    fn load_state(&mut self, state: &[u8]) -> bool {
        let Ok((list, _)) = create_with_data(CFData::from_buffer(state), 0) else { return false };
        let status = self.set(CLASS_INFO, GLOBAL, 0, &list);
        unsafe { CFRelease(list) };
        status == 0
    }

    fn editor_size(&mut self) -> Option<(u32, u32)> {
        self.view_source = if self.has_property(COCOA_UI) {
            Some(ViewSource::Cocoa)
        } else if self.has_property(REQUEST_VIEW_CONTROLLER) {
            Some(ViewSource::Controller)
        } else if !class("AUGenericView").is_null() {
            Some(ViewSource::Generic)
        } else {
            None
        };
        self.view_source.as_ref().map(|_| (640, 400))
    }

    fn open_editor(&mut self, parent: Parent, _runloop: &RunLoop) -> bool {
        let Parent::Cocoa(parent) = parent else { return false };
        self.parent = parent;
        match self.view_source {
            Some(ViewSource::Cocoa) => unsafe {
                let mut info: CocoaViewInfo = std::mem::zeroed();
                let mut size = std::mem::size_of::<CocoaViewInfo>() as u32;
                if AudioUnitGetProperty(self.unit, COCOA_UI, GLOBAL, 0, &mut info as *mut CocoaViewInfo as *mut c_void, &mut size) != 0 {
                    return false;
                }
                let bundle = send!(class("NSBundle"), "bundleWithURL:", info.bundle as *mut c_void);
                let factory_class =
                    if bundle.is_null() { ptr::null_mut() } else { send!(bundle, "classNamed:", info.class[0] as *mut c_void) };
                CFRelease(info.bundle);
                CFRelease(info.class[0]);
                if factory_class.is_null() {
                    return false;
                }
                let factory = send!(send!(factory_class, "alloc"), "init");
                let make: unsafe extern "C" fn(*mut c_void, *mut c_void, AudioUnit, Size) -> *mut c_void =
                    std::mem::transmute(objc_msgSend as unsafe extern "C" fn());
                let view = make(factory, sel("uiViewForAudioUnit:withSize:"), self.unit, Size { width: 640.0, height: 400.0 });
                objc_release(factory);
                self.attach(view);
                !self.view.is_null()
            },
            Some(ViewSource::Controller) => {
                VIEW_CONTROLLER.store(ptr::null_mut(), Ordering::SeqCst);
                let status = self.set(REQUEST_VIEW_CONTROLLER, GLOBAL, 0, &view_block());
                self.waiting = status == 0;
                self.waiting
            }
            Some(ViewSource::Generic) => unsafe {
                let view = send!(send!(class("AUGenericView"), "alloc"), "initWithAudioUnit:", self.unit);
                self.attach(view);
                if !view.is_null() {
                    objc_release(view);
                }
                !self.view.is_null()
            },
            None => false,
        }
    }

    fn editor_resized(&mut self, _width: u32, _height: u32) {}

    fn take_resize(&mut self) -> Option<(u32, u32)> {
        self.resize.borrow_mut().take()
    }

    fn close_editor(&mut self) {
        if !self.view.is_null() {
            unsafe {
                send!(self.view, "removeFromSuperview");
                objc_release(self.view);
            }
            self.view = ptr::null_mut();
        }
        self.waiting = false;
    }

    fn idle(&mut self) {
        if self.waiting {
            let controller = VIEW_CONTROLLER.swap(ptr::null_mut(), Ordering::SeqCst);
            if !controller.is_null() {
                self.waiting = false;
                let view = unsafe { send!(controller, "view") };
                self.attach(view);
                unsafe { objc_release(controller) };
            }
        }
    }
}

/// The block a version 3 unit hands its view controller to: global (no captures), made once and kept for the
/// life of the process, so the unit may copy and keep it.
fn view_block() -> *mut BlockLiteral {
    static BLOCK: OnceLock<usize> = OnceLock::new();
    *BLOCK.get_or_init(|| {
        let block = BlockLiteral {
            // only the address of the runtime's global block class is taken
            isa: ptr::addr_of!(_NSConcreteGlobalBlock),
            flags: 1 << 28,
            reserved: 0,
            invoke: take_view_controller,
            descriptor: &DESCRIPTOR,
        };
        Box::into_raw(Box::new(block)) as usize
    }) as *mut BlockLiteral
}

impl Drop for AuPlugin {
    fn drop(&mut self) {
        self.close_editor();
        unsafe {
            AudioUnitUninitialize(self.unit);
            AudioComponentInstanceDispose(self.unit);
        }
    }
}
