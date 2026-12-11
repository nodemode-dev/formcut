//! VST3: a module's factory and classes, and one effect with its component, processor and controller, the host
//! objects it calls back into (application, component handler, plug frame and on Linux the run loop), parameters,
//! state, processing and editor view. Everything here runs on the host's main thread.

use std::cell::{Cell, RefCell};
use std::collections::HashMap;
use std::ffi::{c_char, c_void};
use std::path::{Path, PathBuf};
use std::ptr;
use std::rc::Rc;
#[cfg(target_os = "linux")]
use std::time::Duration;

use libloading::Library;
use serde_json::{json, Value};
use vst3::Steinberg::Vst::*;
use vst3::Steinberg::*;
use vst3::{Class, ComPtr, ComRef, ComWrapper, Interface};

use crate::plugin::{Param, Parent, Plugin};
use crate::runloop::RunLoop;
#[cfg(target_os = "linux")]
use crate::runloop::READ;

struct Module {
    factory: ComPtr<IPluginFactory>,
    _library: Library,
}

thread_local! {
    static MODULES: RefCell<HashMap<PathBuf, Rc<Module>>> = RefCell::new(HashMap::new());
}

/// The binary inside a .vst3 bundle for this platform, or the file itself for a single-file plugin.
fn binary(path: &Path) -> PathBuf {
    if !path.is_dir() {
        return path.to_path_buf();
    }
    let stem = path.file_stem().map(|s| s.to_string_lossy().into_owned()).unwrap_or_default();
    let arch = if cfg!(target_arch = "aarch64") { "aarch64" } else { "x86_64" };
    let (folder, named, extension) = if cfg!(target_os = "macos") {
        (path.join("Contents").join("MacOS"), stem.clone(), "")
    } else if cfg!(windows) {
        let win = if cfg!(target_arch = "aarch64") { "arm64-win" } else { "x86_64-win" };
        (path.join("Contents").join(win), format!("{stem}.vst3"), "vst3")
    } else {
        (path.join("Contents").join(format!("{arch}-linux")), format!("{stem}.so"), "so")
    };
    let expected = folder.join(&named);
    if expected.is_file() {
        return expected;
    }
    // a bundle renamed after it was built keeps its binary's first name: the one binary in the folder is the module
    std::fs::read_dir(&folder)
        .ok()
        .and_then(|entries| {
            entries
                .filter_map(|e| e.ok().map(|e| e.path()))
                .find(|p| p.is_file() && (extension.is_empty() || p.extension().is_some_and(|x| x.eq_ignore_ascii_case(extension))))
        })
        .unwrap_or(expected)
}

#[cfg(target_os = "linux")]
unsafe fn enter(library: &Library, file: &Path) -> Result<(), String> {
    if let Ok(entry) = library.get::<unsafe extern "C" fn(*mut c_void) -> bool>(b"ModuleEntry\0") {
        let name = std::ffi::CString::new(file.to_string_lossy().as_bytes()).map_err(|e| e.to_string())?;
        let handle = libc::dlopen(name.as_ptr(), libc::RTLD_LAZY | libc::RTLD_NOLOAD);
        if !entry(handle) {
            return Err("the module refused to start".into());
        }
    }
    Ok(())
}

#[cfg(target_os = "macos")]
unsafe fn enter(library: &Library, file: &Path) -> Result<(), String> {
    use core_foundation::base::TCFType;
    use core_foundation::bundle::CFBundle;
    use core_foundation::url::CFURL;
    // the SDK names it bundleEntry; newer modules export BundleEntry as well, some only that
    let entry = library
        .get::<unsafe extern "C" fn(*mut c_void) -> bool>(b"bundleEntry\0")
        .or_else(|_| library.get::<unsafe extern "C" fn(*mut c_void) -> bool>(b"BundleEntry\0"));
    if let Ok(entry) = entry {
        let bundle_path = file.ancestors().nth(3).unwrap_or(file);
        let url = CFURL::from_path(bundle_path, true).ok_or("no bundle url")?;
        let bundle = CFBundle::new(url).ok_or("not a bundle")?;
        let reference = bundle.as_concrete_TypeRef() as *mut c_void;
        std::mem::forget(bundle);
        if !entry(reference) {
            return Err("the bundle refused to start".into());
        }
    }
    Ok(())
}

#[cfg(windows)]
unsafe fn enter(library: &Library, _file: &Path) -> Result<(), String> {
    if let Ok(entry) = library.get::<unsafe extern "system" fn() -> bool>(b"InitDll\0") {
        if !entry() {
            return Err("the module refused to start".into());
        }
    }
    Ok(())
}

fn module(path: &Path) -> Result<Rc<Module>, String> {
    if let Some(found) = MODULES.with(|m| m.borrow().get(path).cloned()) {
        return Ok(found);
    }
    let file = binary(path);
    // SAFETY: loading a plugin runs its code; that is the point of this process, and why it is a process of its own.
    let library = unsafe { Library::new(&file) }.map_err(|e| crate::plugin::load_error(&file, &e))?;
    unsafe { enter(&library, &file)? };
    let get = unsafe { library.get::<unsafe extern "system" fn() -> *mut IPluginFactory>(b"GetPluginFactory\0") }
        .map_err(|_| "no GetPluginFactory".to_string())?;
    let factory = unsafe { ComPtr::from_raw(get()) }.ok_or("no plugin factory")?;
    let module = Rc::new(Module { factory, _library: library });
    MODULES.with(|m| m.borrow_mut().insert(path.to_path_buf(), module.clone()));
    Ok(module)
}

fn chars(value: &[c_char]) -> String {
    let bytes: Vec<u8> = value.iter().take_while(|&&c| c != 0).map(|&c| c as u8).collect();
    String::from_utf8_lossy(&bytes).into_owned()
}

// TChar is u16 on some platforms and i16 on others
#[allow(clippy::unnecessary_cast)]
fn wide(value: &[TChar]) -> String {
    let units: Vec<u16> = value.iter().take_while(|&&c| c != 0).map(|&c| c as u16).collect();
    String::from_utf16_lossy(&units)
}

fn hex(cid: &TUID) -> String {
    cid.iter().map(|b| format!("{:02X}", *b as u8)).collect()
}

fn parse_hex(text: &str) -> Option<TUID> {
    if text.len() != 32 {
        return None;
    }
    let mut out: TUID = [0; 16];
    for (index, slot) in out.iter_mut().enumerate() {
        *slot = u8::from_str_radix(&text[index * 2..index * 2 + 2], 16).ok()? as c_char;
    }
    Some(out)
}

const AUDIO_MODULE: &str = "Audio Module Class";

/// Every audio class a .vst3 offers, as the scan reports them.
pub fn describe(path: &Path) -> Result<Vec<Value>, String> {
    let module = module(path)?;
    let factory = &module.factory;
    let second = factory.cast::<IPluginFactory2>();
    let mut vendor = String::new();
    unsafe {
        let mut info: PFactoryInfo = std::mem::zeroed();
        if factory.getFactoryInfo(&mut info) == kResultOk {
            vendor = chars(&info.vendor);
        }
    }
    let mut out = Vec::new();
    for index in 0..unsafe { factory.countClasses() } {
        let mut info: PClassInfo = unsafe { std::mem::zeroed() };
        if unsafe { factory.getClassInfo(index, &mut info) } != kResultOk || chars(&info.category) != AUDIO_MODULE {
            continue;
        }
        let (mut categories, mut version, mut class_vendor) = (String::new(), String::new(), String::new());
        if let Some(second) = &second {
            let mut info2: PClassInfo2 = unsafe { std::mem::zeroed() };
            if unsafe { second.getClassInfo2(index, &mut info2) } == kResultOk {
                categories = chars(&info2.subCategories);
                version = chars(&info2.version);
                class_vendor = chars(&info2.vendor);
            }
        }
        let features: Vec<&str> = categories.split('|').filter(|s| !s.is_empty()).collect();
        let effect = features.is_empty() || features.contains(&"Fx");
        out.push(json!({"format": "vst3", "path": path.to_string_lossy(), "uid": hex(&info.cid), "name": chars(&info.name),
                        "vendor": if class_vendor.is_empty() { vendor.clone() } else { class_vendor }, "version": version,
                        "features": features, "effect": effect}));
    }
    Ok(out)
}

// The host's own objects, which the plugin calls into.

struct HostApp;

impl Class for HostApp {
    type Interfaces = (IHostApplication,);
}

impl IHostApplicationTrait for HostApp {
    unsafe fn getName(&self, name: *mut String128) -> tresult {
        for (slot, unit) in (*name).iter_mut().zip("formcut".encode_utf16().chain(std::iter::once(0))) {
            *slot = unit as TChar;
        }
        kResultOk
    }

    /// 2.36.0: a plugin whose editor and processor talk through messages (DPF's, and others with a separate
    /// controller) asks the host for each message; without one its editor could not tell the processor anything.
    unsafe fn createInstance(&self, cid: *mut TUID, iid: *mut TUID, obj: *mut *mut c_void) -> tresult {
        if obj.is_null() {
            return kInvalidArgument;
        }
        *obj = ptr::null_mut();
        let is = |id: *mut TUID, wanted: &[u8; 16]| !id.is_null() && std::slice::from_raw_parts(id as *const u8, 16) == wanted;
        if is(cid, &IMessage::IID) && (iid.is_null() || is(iid, &IMessage::IID)) {
            if let Some(message) = ComWrapper::new(Message::default()).to_com_ptr::<IMessage>() {
                *obj = message.into_raw() as *mut c_void;
                return kResultOk;
            }
        } else if is(cid, &IAttributeList::IID) && (iid.is_null() || is(iid, &IAttributeList::IID)) {
            if let Some(list) = ComWrapper::new(Attributes::default()).to_com_ptr::<IAttributeList>() {
                *obj = list.into_raw() as *mut c_void;
                return kResultOk;
            }
        }
        kNoInterface
    }
}

use vst3::Steinberg::Vst::IAttributeList_::AttrID;

/// A value in a message's attribute list.
#[derive(Clone)]
enum Attribute {
    Int(i64),
    Float(f64),
    Text(Vec<TChar>),
    Bytes(Vec<u8>),
}

#[derive(Default)]
struct Attributes {
    values: RefCell<HashMap<Vec<u8>, Attribute>>,
}

impl Class for Attributes {
    type Interfaces = (IAttributeList,);
}

unsafe fn attribute_key(id: AttrID) -> Option<Vec<u8>> {
    (!id.is_null()).then(|| std::ffi::CStr::from_ptr(id).to_bytes().to_vec())
}

impl IAttributeListTrait for Attributes {
    unsafe fn setInt(&self, id: AttrID, value: int64) -> tresult {
        let Some(key) = attribute_key(id) else { return kInvalidArgument };
        self.values.borrow_mut().insert(key, Attribute::Int(value));
        kResultOk
    }

    unsafe fn getInt(&self, id: AttrID, value: *mut int64) -> tresult {
        match (attribute_key(id).and_then(|k| self.values.borrow().get(&k).cloned()), value.is_null()) {
            (Some(Attribute::Int(found)), false) => {
                *value = found;
                kResultOk
            }
            _ => kResultFalse,
        }
    }

    unsafe fn setFloat(&self, id: AttrID, value: f64) -> tresult {
        let Some(key) = attribute_key(id) else { return kInvalidArgument };
        self.values.borrow_mut().insert(key, Attribute::Float(value));
        kResultOk
    }

    unsafe fn getFloat(&self, id: AttrID, value: *mut f64) -> tresult {
        match (attribute_key(id).and_then(|k| self.values.borrow().get(&k).cloned()), value.is_null()) {
            (Some(Attribute::Float(found)), false) => {
                *value = found;
                kResultOk
            }
            _ => kResultFalse,
        }
    }

    unsafe fn setString(&self, id: AttrID, string: *const TChar) -> tresult {
        let Some(key) = attribute_key(id) else { return kInvalidArgument };
        let mut text = Vec::new();
        if !string.is_null() {
            let mut at = 0;
            while *string.add(at) != 0 {
                text.push(*string.add(at));
                at += 1;
            }
        }
        self.values.borrow_mut().insert(key, Attribute::Text(text));
        kResultOk
    }

    unsafe fn getString(&self, id: AttrID, string: *mut TChar, size: uint32) -> tresult {
        let found = attribute_key(id).and_then(|k| self.values.borrow().get(&k).cloned());
        let (Some(Attribute::Text(text)), false) = (found, string.is_null()) else { return kResultFalse };
        // the size is in bytes; the text is cut to fit and always ends with a zero
        let room = (size as usize / std::mem::size_of::<TChar>()).saturating_sub(1);
        let count = text.len().min(room);
        ptr::copy_nonoverlapping(text.as_ptr(), string, count);
        if size as usize >= std::mem::size_of::<TChar>() {
            *string.add(count) = 0;
        }
        kResultOk
    }

    unsafe fn setBinary(&self, id: AttrID, data: *const c_void, size: uint32) -> tresult {
        let Some(key) = attribute_key(id) else { return kInvalidArgument };
        let bytes = if data.is_null() { Vec::new() } else { std::slice::from_raw_parts(data as *const u8, size as usize).to_vec() };
        self.values.borrow_mut().insert(key, Attribute::Bytes(bytes));
        kResultOk
    }

    unsafe fn getBinary(&self, id: AttrID, data: *mut *const c_void, size: *mut uint32) -> tresult {
        if data.is_null() || size.is_null() {
            return kInvalidArgument;
        }
        let Some(key) = attribute_key(id) else { return kInvalidArgument };
        // the bytes stay where they are while the list lives, as the interface promises the caller
        match self.values.borrow().get(&key) {
            Some(Attribute::Bytes(bytes)) => {
                *data = bytes.as_ptr() as *const c_void;
                *size = bytes.len() as uint32;
                kResultOk
            }
            _ => kResultFalse,
        }
    }
}

struct Message {
    id: RefCell<std::ffi::CString>,
    attributes: ComWrapper<Attributes>,
}

impl Default for Message {
    fn default() -> Self {
        Message { id: RefCell::new(std::ffi::CString::default()), attributes: ComWrapper::new(Attributes::default()) }
    }
}

impl Class for Message {
    type Interfaces = (IMessage,);
}

impl IMessageTrait for Message {
    unsafe fn getMessageID(&self) -> FIDString {
        self.id.borrow().as_ptr()
    }

    unsafe fn setMessageID(&self, id: FIDString) {
        let text = if id.is_null() { std::ffi::CString::default() } else { std::ffi::CStr::from_ptr(id).to_owned() };
        *self.id.borrow_mut() = text;
    }

    unsafe fn getAttributes(&self) -> *mut IAttributeList {
        self.attributes.as_com_ref::<IAttributeList>().map(|list| list.as_ptr()).unwrap_or(ptr::null_mut())
    }
}

/// Edits the plugin's own editor makes, queued for the processor's next block.
struct Handler {
    edits: Rc<RefCell<Vec<(u32, f64)>>>,
}

impl Class for Handler {
    type Interfaces = (IComponentHandler,);
}

impl IComponentHandlerTrait for Handler {
    unsafe fn beginEdit(&self, _id: ParamID) -> tresult {
        kResultOk
    }

    unsafe fn performEdit(&self, id: ParamID, value: ParamValue) -> tresult {
        self.edits.borrow_mut().push((id, value));
        kResultOk
    }

    unsafe fn endEdit(&self, _id: ParamID) -> tresult {
        kResultOk
    }

    unsafe fn restartComponent(&self, _flags: int32) -> tresult {
        kResultOk
    }
}

/// The window the editor sits in: it hears the editor ask to be resized, and on Linux it is the run loop too.
struct Frame {
    resize: Rc<Cell<Option<(u32, u32)>>>,
    #[cfg(target_os = "linux")]
    runloop: RunLoop,
    #[cfg(target_os = "linux")]
    handlers: RefCell<HashMap<usize, Vec<i32>>>,
    #[cfg(target_os = "linux")]
    timers: RefCell<HashMap<usize, Vec<u64>>>,
}

impl Class for Frame {
    #[cfg(target_os = "linux")]
    type Interfaces = (IPlugFrame, Linux::IRunLoop);
    #[cfg(not(target_os = "linux"))]
    type Interfaces = (IPlugFrame,);
}

impl IPlugFrameTrait for Frame {
    unsafe fn resizeView(&self, view: *mut IPlugView, size: *mut ViewRect) -> tresult {
        if size.is_null() {
            return kInvalidArgument;
        }
        let rect = *size;
        self.resize.set(Some(((rect.right - rect.left).max(1) as u32, (rect.bottom - rect.top).max(1) as u32)));
        if let Some(view) = ComRef::from_raw(view) {
            view.onSize(size);
        }
        kResultOk
    }
}

#[cfg(target_os = "linux")]
use vst3::Steinberg::Linux::{IEventHandlerTrait, ITimerHandlerTrait};

#[cfg(target_os = "linux")]
impl Linux::IRunLoopTrait for Frame {
    unsafe fn registerEventHandler(&self, handler: *mut Linux::IEventHandler, fd: Linux::FileDescriptor) -> tresult {
        let Some(handler) = ComRef::from_raw(handler).map(|h| h.to_com_ptr()) else { return kInvalidArgument };
        let key = handler.as_ptr() as usize;
        self.runloop.add_fd(
            fd,
            READ,
            Box::new(move |fd, _| {
                handler.onFDIsSet(fd);
            }),
        );
        self.handlers.borrow_mut().entry(key).or_default().push(fd);
        kResultOk
    }

    unsafe fn unregisterEventHandler(&self, handler: *mut Linux::IEventHandler) -> tresult {
        for fd in self.handlers.borrow_mut().remove(&(handler as usize)).unwrap_or_default() {
            self.runloop.remove_fd(fd);
        }
        kResultOk
    }

    unsafe fn registerTimer(&self, handler: *mut Linux::ITimerHandler, milliseconds: Linux::TimerInterval) -> tresult {
        let Some(handler) = ComRef::from_raw(handler).map(|h| h.to_com_ptr()) else { return kInvalidArgument };
        let key = handler.as_ptr() as usize;
        let id = self.runloop.add_timer(
            Duration::from_millis(milliseconds),
            Box::new(move |_| {
                handler.onTimer();
            }),
        );
        self.timers.borrow_mut().entry(key).or_default().push(id);
        kResultOk
    }

    unsafe fn unregisterTimer(&self, handler: *mut Linux::ITimerHandler) -> tresult {
        for id in self.timers.borrow_mut().remove(&(handler as usize)).unwrap_or_default() {
            self.runloop.remove_timer(id);
        }
        kResultOk
    }
}

/// A plugin's state, or the bytes it reads its state back from.
struct Stream {
    data: RefCell<Vec<u8>>,
    at: Cell<usize>,
}

impl Class for Stream {
    type Interfaces = (IBStream,);
}

impl Stream {
    fn new(data: Vec<u8>) -> ComWrapper<Stream> {
        ComWrapper::new(Stream { data: RefCell::new(data), at: Cell::new(0) })
    }
}

impl IBStreamTrait for Stream {
    unsafe fn read(&self, buffer: *mut c_void, count: int32, read: *mut int32) -> tresult {
        let data = self.data.borrow();
        let at = self.at.get();
        let n = (count.max(0) as usize).min(data.len().saturating_sub(at));
        ptr::copy_nonoverlapping(data.as_ptr().add(at), buffer as *mut u8, n);
        self.at.set(at + n);
        if !read.is_null() {
            *read = n as int32;
        }
        kResultOk
    }

    unsafe fn write(&self, buffer: *mut c_void, count: int32, written: *mut int32) -> tresult {
        let mut data = self.data.borrow_mut();
        let at = self.at.get();
        let n = count.max(0) as usize;
        if data.len() < at + n {
            data.resize(at + n, 0);
        }
        ptr::copy_nonoverlapping(buffer as *const u8, data.as_mut_ptr().add(at), n);
        self.at.set(at + n);
        if !written.is_null() {
            *written = n as int32;
        }
        kResultOk
    }

    unsafe fn seek(&self, pos: int64, mode: int32, result: *mut int64) -> tresult {
        let len = self.data.borrow().len() as i64;
        let base = match mode {
            1 => self.at.get() as i64,
            2 => len,
            _ => 0,
        };
        let next = (base + pos).clamp(0, len);
        self.at.set(next as usize);
        if !result.is_null() {
            *result = next;
        }
        kResultOk
    }

    unsafe fn tell(&self, pos: *mut int64) -> tresult {
        if !pos.is_null() {
            *pos = self.at.get() as int64;
        }
        kResultOk
    }
}

struct Queue {
    id: ParamID,
    value: f64,
}

impl Class for Queue {
    type Interfaces = (IParamValueQueue,);
}

impl IParamValueQueueTrait for Queue {
    unsafe fn getParameterId(&self) -> ParamID {
        self.id
    }

    unsafe fn getPointCount(&self) -> int32 {
        1
    }

    unsafe fn getPoint(&self, index: int32, offset: *mut int32, value: *mut ParamValue) -> tresult {
        if index != 0 {
            return kInvalidArgument;
        }
        *offset = 0;
        *value = self.value;
        kResultOk
    }

    unsafe fn addPoint(&self, _offset: int32, _value: ParamValue, _index: *mut int32) -> tresult {
        kResultFalse
    }
}

/// The parameter changes handed to one block: one point each, at its start.
struct Changes {
    queues: Vec<ComWrapper<Queue>>,
}

impl Class for Changes {
    type Interfaces = (IParameterChanges,);
}

impl IParameterChangesTrait for Changes {
    unsafe fn getParameterCount(&self) -> int32 {
        self.queues.len() as int32
    }

    unsafe fn getParameterData(&self, index: int32) -> *mut IParamValueQueue {
        self.queues
            .get(index as usize)
            .and_then(|queue| queue.as_com_ref::<IParamValueQueue>())
            .map(|queue| queue.as_ptr())
            .unwrap_or(ptr::null_mut())
    }

    unsafe fn addParameterData(&self, _id: *const ParamID, _index: *mut int32) -> *mut IParamValueQueue {
        ptr::null_mut()
    }
}

fn channels(arrangement: SpeakerArrangement) -> u32 {
    arrangement.count_ones()
}

pub struct Vst3Plugin {
    name: String,
    component: ComPtr<IComponent>,
    processor: ComPtr<IAudioProcessor>,
    controller: Option<ComPtr<IEditController>>,
    separate: bool,
    points: Option<(ComPtr<IConnectionPoint>, ComPtr<IConnectionPoint>)>,
    host: ComWrapper<HostApp>,
    _handler: ComWrapper<Handler>,
    frame: ComWrapper<Frame>,
    view: Option<ComPtr<IPlugView>>,
    edits: Rc<RefCell<Vec<(u32, f64)>>>,
    resize: Rc<Cell<Option<(u32, u32)>>>,
    channels: (u32, u32),
    /// The channel counts of every bus after the main one (a sidechain input, extra outputs), each given a silent buffer
    /// in every block: a plugin is owed a buffer for each bus it declares.
    aux: (Vec<u32>, Vec<u32>),
    processing: bool,
}

fn bus_buffers(ptrs: &mut [*mut f32]) -> AudioBusBuffers {
    AudioBusBuffers {
        numChannels: ptrs.len() as int32,
        silenceFlags: 0,
        __field0: AudioBusBuffers__type0 { channelBuffers32: ptrs.as_mut_ptr() },
    }
}

impl Vst3Plugin {
    pub fn load(path: &Path, uid: &str, rate: f64, block: u32, runloop: RunLoop) -> Result<Vst3Plugin, String> {
        #[cfg(not(target_os = "linux"))]
        drop(runloop);
        let module = module(path)?;
        let cid = parse_hex(uid).ok_or("not a VST3 class id")?;
        let mut name = String::new();
        for index in 0..unsafe { module.factory.countClasses() } {
            let mut info: PClassInfo = unsafe { std::mem::zeroed() };
            if unsafe { module.factory.getClassInfo(index, &mut info) } == kResultOk && info.cid == cid {
                name = chars(&info.name);
            }
        }
        let host = ComWrapper::new(HostApp);
        let context = host.as_com_ref::<FUnknown>().map(|c| c.as_ptr()).unwrap_or(ptr::null_mut());
        let mut object: *mut c_void = ptr::null_mut();
        let created = unsafe { module.factory.createInstance(cid.as_ptr(), IComponent::IID.as_ptr() as *const c_char, &mut object) };
        if created != kResultOk || object.is_null() {
            return Err(format!("the module has no class {uid}"));
        }
        let component = unsafe { ComPtr::from_raw(object as *mut IComponent) }.ok_or("no component")?;
        if unsafe { component.initialize(context) } != kResultOk {
            return Err("the component did not start".into());
        }
        let processor = component.cast::<IAudioProcessor>().ok_or("the component processes no audio")?;
        let mut controller = component.cast::<IEditController>();
        let mut separate = false;
        if controller.is_none() {
            let mut controller_cid: TUID = [0; 16];
            if unsafe { component.getControllerClassId(&mut controller_cid) } == kResultOk {
                let mut object: *mut c_void = ptr::null_mut();
                let made = unsafe {
                    module.factory.createInstance(controller_cid.as_ptr(), IEditController::IID.as_ptr() as *const c_char, &mut object)
                };
                if made == kResultOk && !object.is_null() {
                    let made = unsafe { ComPtr::from_raw(object as *mut IEditController) };
                    if let Some(made) = made {
                        if unsafe { made.initialize(context) } == kResultOk {
                            controller = Some(made);
                            separate = true;
                        }
                    }
                }
            }
        }
        let edits = Rc::new(RefCell::new(Vec::new()));
        let handler = ComWrapper::new(Handler { edits: edits.clone() });
        let resize = Rc::new(Cell::new(None));
        let frame = ComWrapper::new(Frame {
            resize: resize.clone(),
            #[cfg(target_os = "linux")]
            runloop,
            #[cfg(target_os = "linux")]
            handlers: RefCell::new(HashMap::new()),
            #[cfg(target_os = "linux")]
            timers: RefCell::new(HashMap::new()),
        });
        let mut points = None;
        if let Some(controller) = &controller {
            if let Some(h) = handler.as_com_ref::<IComponentHandler>() {
                unsafe { controller.setComponentHandler(h.as_ptr()) };
            }
            if separate {
                if let (Some(a), Some(b)) = (component.cast::<IConnectionPoint>(), controller.cast::<IConnectionPoint>()) {
                    unsafe {
                        a.connect(b.as_ptr());
                        b.connect(a.as_ptr());
                    }
                    points = Some((a, b));
                }
            }
        }
        let mut plugin = Vst3Plugin {
            name,
            component,
            processor,
            controller,
            separate,
            points,
            host,
            _handler: handler,
            frame,
            view: None,
            edits,
            resize,
            channels: (2, 2),
            aux: (Vec::new(), Vec::new()),
            processing: false,
        };
        plugin.sync_controller();
        plugin.setup(rate, block)?;
        Ok(plugin)
    }

    /// The component's state handed to a separate controller, so both agree on every value.
    fn sync_controller(&mut self) {
        if !self.separate {
            return;
        }
        let Some(controller) = &self.controller else { return };
        let stream = Stream::new(Vec::new());
        let Some(s) = stream.as_com_ref::<IBStream>() else { return };
        unsafe {
            if self.component.getState(s.as_ptr()) == kResultOk {
                s.seek(0, 0, ptr::null_mut());
                controller.setComponentState(s.as_ptr());
            }
        }
    }

    fn setup(&mut self, rate: f64, block: u32) -> Result<(), String> {
        unsafe {
            let audio = MediaTypes_::kAudio as MediaType;
            let inputs = self.component.getBusCount(audio, BusDirections_::kInput as BusDirection);
            let outputs = self.component.getBusCount(audio, BusDirections_::kOutput as BusDirection);
            if outputs < 1 {
                return Err("the plugin has no audio output".into());
            }
            // every bus is arranged, the main ones stereo and the rest (a sidechain, extra outputs) as the plugin has them
            let arranged = |direction: BusDirection, count: int32| -> Vec<SpeakerArrangement> {
                (0..count)
                    .map(|index| {
                        let mut arrangement = SpeakerArr::kStereo;
                        if index > 0 {
                            self.processor.getBusArrangement(direction, index, &mut arrangement);
                        }
                        arrangement
                    })
                    .collect()
            };
            let mut ins = arranged(BusDirections_::kInput as BusDirection, inputs);
            let mut outs = arranged(BusDirections_::kOutput as BusDirection, outputs);
            let accepted = self.processor.setBusArrangements(
                if inputs > 0 { ins.as_mut_ptr() } else { ptr::null_mut() },
                inputs,
                outs.as_mut_ptr(),
                outputs,
            );
            if accepted != kResultOk {
                // a bus that is not stereo: keep what the plugin has and fold or spread around it
                if inputs > 0 {
                    self.processor.getBusArrangement(BusDirections_::kInput as BusDirection, 0, &mut ins[0]);
                }
                self.processor.getBusArrangement(BusDirections_::kOutput as BusDirection, 0, &mut outs[0]);
            }
            let input = ins.first().copied().unwrap_or(SpeakerArr::kStereo);
            let output = outs[0];
            self.channels = (if inputs > 0 { channels(input).clamp(1, 2) } else { 0 }, channels(output).clamp(1, 2));
            self.aux = (ins.iter().skip(1).map(|&a| channels(a)).collect(), outs.iter().skip(1).map(|&a| channels(a)).collect());
            if inputs > 0 {
                self.component.activateBus(audio, BusDirections_::kInput as BusDirection, 0, 1);
            }
            self.component.activateBus(audio, BusDirections_::kOutput as BusDirection, 0, 1);
            let mut setup = ProcessSetup {
                processMode: ProcessModes_::kOffline as int32,
                symbolicSampleSize: SymbolicSampleSizes_::kSample32 as int32,
                maxSamplesPerBlock: block as int32,
                sampleRate: rate,
            };
            if self.processor.setupProcessing(&mut setup) != kResultOk {
                return Err("the plugin refused the sample rate or block size".into());
            }
            if self.component.setActive(1) != kResultOk {
                return Err("the plugin would not activate".into());
            }
        }
        Ok(())
    }

    fn changes(&self) -> ComWrapper<Changes> {
        let edits: Vec<(u32, f64)> = self.edits.borrow_mut().drain(..).collect();
        ComWrapper::new(Changes { queues: edits.into_iter().map(|(id, value)| ComWrapper::new(Queue { id, value })).collect() })
    }

    fn run(&mut self, inputs: &mut [Vec<f32>], outputs: &mut [Vec<f32>], frames: usize) {
        if !self.processing {
            unsafe { self.processor.setProcessing(1) };
            self.processing = true;
        }
        let mut in_ptrs: Vec<*mut f32> = inputs.iter_mut().map(|c| c.as_mut_ptr()).collect();
        let mut out_ptrs: Vec<*mut f32> = outputs.iter_mut().map(|c| c.as_mut_ptr()).collect();
        let ins = self.aux.0.len();
        let mut spare: Vec<Vec<Vec<f32>>> =
            self.aux.0.iter().chain(&self.aux.1).map(|&n| (0..n).map(|_| vec![0.0; frames.max(1)]).collect()).collect();
        let mut spare_ptrs: Vec<Vec<*mut f32>> = spare.iter_mut().map(|bus| bus.iter_mut().map(|c| c.as_mut_ptr()).collect()).collect();
        let mut in_buses: Vec<AudioBusBuffers> = Vec::new();
        if self.channels.0 > 0 {
            in_buses.push(bus_buffers(&mut in_ptrs));
        }
        let mut out_buses = vec![bus_buffers(&mut out_ptrs)];
        for (index, ptrs) in spare_ptrs.iter_mut().enumerate() {
            if index < ins {
                in_buses.push(bus_buffers(ptrs));
            } else {
                out_buses.push(bus_buffers(ptrs));
            }
        }
        let changes = self.changes();
        let changes_ptr = changes.as_com_ref::<IParameterChanges>().map(|c| c.as_ptr()).unwrap_or(ptr::null_mut());
        let mut data = ProcessData {
            processMode: ProcessModes_::kOffline as int32,
            symbolicSampleSize: SymbolicSampleSizes_::kSample32 as int32,
            numSamples: frames as int32,
            numInputs: in_buses.len() as int32,
            numOutputs: out_buses.len() as int32,
            inputs: if in_buses.is_empty() { ptr::null_mut() } else { in_buses.as_mut_ptr() },
            outputs: out_buses.as_mut_ptr(),
            inputParameterChanges: changes_ptr,
            outputParameterChanges: ptr::null_mut(),
            inputEvents: ptr::null_mut(),
            outputEvents: ptr::null_mut(),
            processContext: ptr::null_mut(),
        };
        unsafe { self.processor.process(&mut data) };
    }

    /// Edits the editor made reach the processor with a block of no samples, so its state holds them.
    fn flush(&mut self) {
        if self.edits.borrow().is_empty() {
            return;
        }
        let mut inputs: Vec<Vec<f32>> = (0..self.channels.0).map(|_| vec![0.0; 1]).collect();
        let mut outputs: Vec<Vec<f32>> = (0..self.channels.1).map(|_| vec![0.0; 1]).collect();
        self.run(&mut inputs, &mut outputs, 0);
    }
}

impl Plugin for Vst3Plugin {
    fn name(&self) -> String {
        self.name.clone()
    }

    fn params(&mut self) -> Vec<Param> {
        let Some(controller) = &self.controller else { return Vec::new() };
        let mut out = Vec::new();
        unsafe {
            for index in 0..controller.getParameterCount() {
                let mut info: ParameterInfo = std::mem::zeroed();
                if controller.getParameterInfo(index, &mut info) != kResultOk {
                    continue;
                }
                let hidden = info.flags & (ParameterInfo_::ParameterFlags_::kIsHidden as int32) != 0;
                if hidden {
                    continue;
                }
                out.push(Param {
                    id: info.id,
                    name: wide(&info.title),
                    min: 0.0,
                    max: 1.0,
                    default: info.defaultNormalizedValue,
                    value: controller.getParamNormalized(info.id),
                    stepped: info.stepCount > 0,
                });
            }
        }
        out
    }

    fn set_params(&mut self, values: &[(u32, f64)]) {
        for &(id, value) in values {
            let value = value.clamp(0.0, 1.0);
            if let Some(controller) = &self.controller {
                unsafe { controller.setParamNormalized(id, value) };
            }
            self.edits.borrow_mut().push((id, value));
        }
    }

    fn latency(&mut self) -> u32 {
        unsafe { self.processor.getLatencySamples() }
    }

    fn process(&mut self, input: &[Vec<f32>; 2], output: &mut [Vec<f32>; 2], frames: usize) {
        let mut inputs: Vec<Vec<f32>> = match self.channels.0 {
            0 => Vec::new(),
            1 => vec![input[0][..frames].iter().zip(&input[1][..frames]).map(|(l, r)| (l + r) * 0.5).collect()],
            _ => vec![input[0][..frames].to_vec(), input[1][..frames].to_vec()],
        };
        let mut outputs: Vec<Vec<f32>> = (0..self.channels.1).map(|_| vec![0.0; frames]).collect();
        self.run(&mut inputs, &mut outputs, frames);
        for (channel, out) in output.iter_mut().enumerate() {
            out[..frames].copy_from_slice(&outputs[channel.min(outputs.len() - 1)][..frames]);
        }
    }

    fn save_state(&mut self) -> Option<Vec<u8>> {
        self.flush();
        let component = Stream::new(Vec::new());
        let controller = Stream::new(Vec::new());
        unsafe {
            let c = component.as_com_ref::<IBStream>()?;
            if self.component.getState(c.as_ptr()) != kResultOk {
                return None;
            }
            if self.separate {
                if let (Some(edit), Some(s)) = (&self.controller, controller.as_com_ref::<IBStream>()) {
                    edit.getState(s.as_ptr());
                }
            }
        }
        // "FCV3", then the component's bytes and the controller's, each after its length
        let first = component.data.borrow();
        let second = controller.data.borrow();
        let mut out = b"FCV3".to_vec();
        out.extend_from_slice(&(first.len() as u32).to_le_bytes());
        out.extend_from_slice(&first);
        out.extend_from_slice(&(second.len() as u32).to_le_bytes());
        out.extend_from_slice(&second);
        Some(out)
    }

    fn load_state(&mut self, state: &[u8]) -> bool {
        if state.len() < 12 || &state[..4] != b"FCV3" {
            return false;
        }
        let first_len = u32::from_le_bytes([state[4], state[5], state[6], state[7]]) as usize;
        let Some(first) = state.get(8..8 + first_len) else { return false };
        let rest = &state[8 + first_len..];
        let second = if rest.len() >= 4 {
            let len = u32::from_le_bytes([rest[0], rest[1], rest[2], rest[3]]) as usize;
            rest.get(4..4 + len).unwrap_or(&[])
        } else {
            &[]
        };
        unsafe {
            let stream = Stream::new(first.to_vec());
            let Some(s) = stream.as_com_ref::<IBStream>() else { return false };
            if self.component.setState(s.as_ptr()) != kResultOk {
                return false;
            }
            if let Some(controller) = &self.controller {
                if self.separate {
                    s.seek(0, 0, ptr::null_mut());
                    controller.setComponentState(s.as_ptr());
                    if !second.is_empty() {
                        let extra = Stream::new(second.to_vec());
                        if let Some(e) = extra.as_com_ref::<IBStream>() {
                            controller.setState(e.as_ptr());
                        }
                    }
                }
            }
        }
        true
    }

    fn editor_size(&mut self) -> Option<(u32, u32)> {
        let controller = self.controller.as_ref()?;
        if self.view.is_none() {
            let view = unsafe { controller.createView(c"editor".as_ptr()) };
            self.view = unsafe { ComPtr::from_raw(view) };
        }
        let view = self.view.as_ref()?;
        let platform = platform_type();
        if unsafe { view.isPlatformTypeSupported(platform) } != kResultOk {
            return None;
        }
        let mut rect = ViewRect { left: 0, top: 0, right: 0, bottom: 0 };
        if unsafe { view.getSize(&mut rect) } != kResultOk {
            return Some((640, 400));
        }
        Some(((rect.right - rect.left).max(64) as u32, (rect.bottom - rect.top).max(48) as u32))
    }

    fn open_editor(&mut self, parent: Parent, _runloop: &RunLoop) -> bool {
        let Some(view) = &self.view else { return false };
        let handle: *mut c_void = match parent {
            Parent::X11(window) => window as usize as *mut c_void,
            Parent::Cocoa(view) => view,
            Parent::Win32(hwnd) => hwnd,
        };
        unsafe {
            if let Some(frame) = self.frame.as_com_ref::<IPlugFrame>() {
                view.setFrame(frame.as_ptr());
            }
            view.attached(handle, platform_type()) == kResultOk
        }
    }

    fn editor_resized(&mut self, width: u32, height: u32) {
        if let Some(view) = &self.view {
            let mut rect = ViewRect { left: 0, top: 0, right: width as int32, bottom: height as int32 };
            unsafe {
                if view.canResize() == kResultTrue {
                    view.onSize(&mut rect);
                }
            }
        }
    }

    fn take_resize(&mut self) -> Option<(u32, u32)> {
        self.resize.take()
    }

    fn close_editor(&mut self) {
        if let Some(view) = self.view.take() {
            unsafe {
                view.removed();
                view.setFrame(ptr::null_mut());
            }
        }
    }

    fn idle(&mut self) {}
}

fn platform_type() -> FIDString {
    if cfg!(target_os = "macos") {
        kPlatformTypeNSView
    } else if cfg!(windows) {
        kPlatformTypeHWND
    } else {
        kPlatformTypeX11EmbedWindowID
    }
}

impl Drop for Vst3Plugin {
    fn drop(&mut self) {
        self.close_editor();
        unsafe {
            if self.processing {
                self.processor.setProcessing(0);
            }
            self.component.setActive(0);
            if let Some((a, b)) = self.points.take() {
                a.disconnect(b.as_ptr());
                b.disconnect(a.as_ptr());
            }
            if let Some(controller) = self.controller.take() {
                controller.setComponentHandler(ptr::null_mut());
                if self.separate {
                    controller.terminate();
                }
            }
            self.component.terminate();
        }
        let _ = &self.host;
    }
}
