//! OFX: an image effect host for the Filter context (and General, used as a filter). The plugin binary in a
//! .ofx.bundle is loaded, each effect it holds is described, and an instance renders one frame at a time from a
//! picture the engine leaves in a mapped file. The host offers the property, image effect, parameter, memory,
//! multi-thread and message suites; the calls of the parameter and message suites that take C varargs are in
//! ofx_varargs.c.

use std::cell::{Cell, RefCell};
use std::collections::HashMap;
use std::ffi::{c_char, c_int, c_uint, c_void, CStr, CString};
use std::fs::OpenOptions;
use std::path::{Path, PathBuf};
use std::ptr;
use std::rc::Rc;
use std::sync::{Condvar, Mutex, OnceLock};
use std::thread::ThreadId;

use libloading::Library;
use serde_json::{json, Map, Value};

use crate::plugin::Param;

const OK: c_int = 0;
const FAILED: c_int = 1;
const UNKNOWN: c_int = 3;
const UNSUPPORTED: c_int = 5;
const EXISTS: c_int = 6;
const MEMORY: c_int = 8;
const BAD_HANDLE: c_int = 9;
const BAD_INDEX: c_int = 10;
const REPLY_DEFAULT: c_int = 14;

const FILTER: &str = "OfxImageEffectContextFilter";
const GENERAL: &str = "OfxImageEffectContextGeneral";
const RGBA: &str = "OfxImageComponentRGBA";
const FLOAT: &str = "OfxBitDepthFloat";
const SHORT: &str = "OfxBitDepthShort";
const BYTE: &str = "OfxBitDepthByte";
const STRAIGHT: &str = "OfxImageAlphaUnPremultiplied";

#[derive(Clone, Debug)]
enum V {
    P(*mut c_void),
    S(CString),
    D(f64),
    I(c_int),
}

/// A property set: named values, each a list of one type, as plugins and the host set them.
#[derive(Default)]
pub struct Props {
    map: Mutex<HashMap<String, Vec<V>>>,
}

impl Props {
    fn copy(&self) -> Props {
        Props { map: Mutex::new(self.map.lock().unwrap().clone()) }
    }
    fn put(&self, name: &str, values: Vec<V>) {
        self.map.lock().unwrap().insert(name.to_string(), values);
    }
    fn s(&self, name: &str, value: &str) {
        self.put(name, vec![V::S(CString::new(value).unwrap_or_default())]);
    }
    fn ss(&self, name: &str, values: &[&str]) {
        self.put(name, values.iter().map(|v| V::S(CString::new(*v).unwrap_or_default())).collect());
    }
    fn i(&self, name: &str, values: &[c_int]) {
        self.put(name, values.iter().map(|v| V::I(*v)).collect());
    }
    fn d(&self, name: &str, values: &[f64]) {
        self.put(name, values.iter().map(|v| V::D(*v)).collect());
    }
    fn p(&self, name: &str, value: *mut c_void) {
        self.put(name, vec![V::P(value)]);
    }
    fn text(&self, name: &str) -> Option<String> {
        self.texts(name).into_iter().next()
    }
    fn texts(&self, name: &str) -> Vec<String> {
        let map = self.map.lock().unwrap();
        map.get(name)
            .map(|values| {
                values.iter().filter_map(|v| if let V::S(s) = v { Some(s.to_string_lossy().into_owned()) } else { None }).collect()
            })
            .unwrap_or_default()
    }
    fn numbers(&self, name: &str) -> Vec<f64> {
        let map = self.map.lock().unwrap();
        map.get(name)
            .map(|values| {
                values
                    .iter()
                    .filter_map(|v| match v {
                        V::D(d) => Some(*d),
                        V::I(i) => Some(*i as f64),
                        _ => None,
                    })
                    .collect()
            })
            .unwrap_or_default()
    }
    fn number(&self, name: &str) -> Option<f64> {
        self.numbers(name).first().copied()
    }
}

fn host_props() -> &'static Props {
    static HOST: OnceLock<usize> = OnceLock::new();
    let at = *HOST.get_or_init(|| {
        let props = Box::new(Props::default());
        props.s("OfxPropType", "OfxTypeImageEffectHost");
        props.s("OfxPropName", "ai.nodemode.formcut");
        props.s("OfxPropLabel", "formcut");
        props.i("OfxPropAPIVersion", &[1, 4]);
        props.i("OfxPropVersion", &[2, 32, 0]);
        props.s("OfxPropVersionLabel", "2.32.0");
        props.i("OfxImageEffectHostPropIsBackground", &[1]);
        props.i("OfxImageEffectPropSupportsOverlays", &[0]);
        props.i("OfxImageEffectPropSupportsMultiResolution", &[1]);
        props.i("OfxImageEffectPropSupportsTiles", &[0]);
        props.i("OfxImageEffectPropTemporalClipAccess", &[0]);
        props.i("OfxImageEffectPropMultipleClipDepths", &[0]);
        props.i("OfxImageEffectPropSupportsMultipleClipPARs", &[0]);
        props.i("OfxImageEffectPropSetableFrameRate", &[0]);
        props.i("OfxImageEffectPropSetableFielding", &[0]);
        props.i("OfxImageEffectInstancePropSequentialRender", &[0]);
        props.s("OfxImageEffectPropOpenGLRenderSupported", "false");
        props.i("OfxImageEffectPropRenderQualityDraft", &[0]);
        props.s("OfxImageEffectHostPropNativeOrigin", "kOfxImageEffectHostPropNativeOriginBottomLeft");
        props.i("OfxParamHostPropSupportsCustomInteract", &[0]);
        props.i("OfxParamHostPropSupportsStringAnimation", &[0]);
        props.i("OfxParamHostPropSupportsChoiceAnimation", &[0]);
        props.i("OfxParamHostPropSupportsStrChoiceAnimation", &[0]);
        props.i("OfxParamHostPropSupportsBooleanAnimation", &[0]);
        props.i("OfxParamHostPropSupportsCustomAnimation", &[0]);
        props.i("OfxParamHostPropSupportsStrChoice", &[1]);
        props.i("OfxParamHostPropSupportsParametricAnimation", &[0]);
        props.i("OfxParamHostPropMaxParameters", &[-1]);
        props.i("OfxParamHostPropMaxPages", &[0]);
        props.i("OfxParamHostPropPageRowColumnCount", &[0, 0]);
        props.p("OfxPropHostOSHandle", ptr::null_mut());
        props.ss("OfxImageEffectPropSupportedComponents", &[RGBA]);
        props.ss("OfxImageEffectPropSupportedContexts", &[FILTER, GENERAL]);
        props.ss("OfxImageEffectPropSupportedPixelDepths", &[FLOAT, SHORT, BYTE]);
        Box::into_raw(props) as usize
    });
    unsafe { &*(at as *const Props) }
}

unsafe fn props<'a>(handle: *mut c_void) -> Option<&'a Props> {
    (handle as *const Props).as_ref()
}

unsafe fn name<'a>(value: *const c_char) -> Option<&'a str> {
    if value.is_null() {
        return None;
    }
    CStr::from_ptr(value).to_str().ok()
}

unsafe extern "C" fn set_pointer(h: *mut c_void, n: *const c_char, index: c_int, value: *mut c_void) -> c_int {
    set_one(h, n, index, V::P(value))
}
unsafe extern "C" fn set_string(h: *mut c_void, n: *const c_char, index: c_int, value: *const c_char) -> c_int {
    let value = if value.is_null() { CString::default() } else { CStr::from_ptr(value).to_owned() };
    set_one(h, n, index, V::S(value))
}
unsafe extern "C" fn set_double(h: *mut c_void, n: *const c_char, index: c_int, value: f64) -> c_int {
    set_one(h, n, index, V::D(value))
}
unsafe extern "C" fn set_int(h: *mut c_void, n: *const c_char, index: c_int, value: c_int) -> c_int {
    set_one(h, n, index, V::I(value))
}

unsafe fn set_one(h: *mut c_void, n: *const c_char, index: c_int, value: V) -> c_int {
    let (Some(props), Some(n)) = (props(h), name(n)) else { return BAD_HANDLE };
    if index < 0 {
        return BAD_INDEX;
    }
    let mut map = props.map.lock().unwrap();
    let values = map.entry(n.to_string()).or_default();
    let index = index as usize;
    if values.len() <= index {
        values.resize(index + 1, value.clone());
    }
    values[index] = value;
    OK
}

unsafe extern "C" fn set_pointer_n(h: *mut c_void, n: *const c_char, count: c_int, values: *const *mut c_void) -> c_int {
    set_many(h, n, (0..count.max(0) as usize).map(|i| V::P(*values.add(i))).collect())
}
unsafe extern "C" fn set_string_n(h: *mut c_void, n: *const c_char, count: c_int, values: *const *const c_char) -> c_int {
    set_many(h, n, (0..count.max(0) as usize).map(|i| V::S(CStr::from_ptr(*values.add(i)).to_owned())).collect())
}
unsafe extern "C" fn set_double_n(h: *mut c_void, n: *const c_char, count: c_int, values: *const f64) -> c_int {
    set_many(h, n, (0..count.max(0) as usize).map(|i| V::D(*values.add(i))).collect())
}
unsafe extern "C" fn set_int_n(h: *mut c_void, n: *const c_char, count: c_int, values: *const c_int) -> c_int {
    set_many(h, n, (0..count.max(0) as usize).map(|i| V::I(*values.add(i))).collect())
}

unsafe fn set_many(h: *mut c_void, n: *const c_char, values: Vec<V>) -> c_int {
    let (Some(props), Some(n)) = (props(h), name(n)) else { return BAD_HANDLE };
    props.put(n, values);
    OK
}

unsafe fn get_one(h: *mut c_void, n: *const c_char, index: c_int) -> Result<V, c_int> {
    let (Some(props), Some(n)) = (props(h), name(n)) else { return Err(BAD_HANDLE) };
    let map = props.map.lock().unwrap();
    let values = map.get(n).ok_or(UNKNOWN)?;
    values.get(index.max(0) as usize).cloned().ok_or(BAD_INDEX)
}

unsafe extern "C" fn get_pointer(h: *mut c_void, n: *const c_char, index: c_int, out: *mut *mut c_void) -> c_int {
    match get_one(h, n, index) {
        Ok(V::P(p)) => {
            *out = p;
            OK
        }
        Ok(_) => UNKNOWN,
        Err(status) => status,
    }
}
unsafe extern "C" fn get_string(h: *mut c_void, n: *const c_char, index: c_int, out: *mut *mut c_char) -> c_int {
    let (Some(props), Some(key)) = (props(h), name(n)) else { return BAD_HANDLE };
    let map = props.map.lock().unwrap();
    match map.get(key).and_then(|values| values.get(index.max(0) as usize)) {
        // the pointer is to the string kept in the set, valid until the property is set again
        Some(V::S(s)) => {
            *out = s.as_ptr() as *mut c_char;
            OK
        }
        Some(_) => UNKNOWN,
        None if map.contains_key(key) => BAD_INDEX,
        None => UNKNOWN,
    }
}
unsafe extern "C" fn get_double(h: *mut c_void, n: *const c_char, index: c_int, out: *mut f64) -> c_int {
    match get_one(h, n, index) {
        Ok(V::D(d)) => {
            *out = d;
            OK
        }
        Ok(V::I(i)) => {
            *out = i as f64;
            OK
        }
        Ok(_) => UNKNOWN,
        Err(status) => status,
    }
}
unsafe extern "C" fn get_int(h: *mut c_void, n: *const c_char, index: c_int, out: *mut c_int) -> c_int {
    match get_one(h, n, index) {
        Ok(V::I(i)) => {
            *out = i;
            OK
        }
        Ok(V::D(d)) => {
            *out = d as c_int;
            OK
        }
        Ok(_) => UNKNOWN,
        Err(status) => status,
    }
}
unsafe extern "C" fn get_pointer_n(h: *mut c_void, n: *const c_char, count: c_int, out: *mut *mut c_void) -> c_int {
    for i in 0..count.max(0) {
        let status = get_pointer(h, n, i, out.add(i as usize));
        if status != OK {
            return status;
        }
    }
    OK
}
unsafe extern "C" fn get_string_n(h: *mut c_void, n: *const c_char, count: c_int, out: *mut *mut c_char) -> c_int {
    for i in 0..count.max(0) {
        let status = get_string(h, n, i, out.add(i as usize));
        if status != OK {
            return status;
        }
    }
    OK
}
unsafe extern "C" fn get_double_n(h: *mut c_void, n: *const c_char, count: c_int, out: *mut f64) -> c_int {
    for i in 0..count.max(0) {
        let status = get_double(h, n, i, out.add(i as usize));
        if status != OK {
            return status;
        }
    }
    OK
}
unsafe extern "C" fn get_int_n(h: *mut c_void, n: *const c_char, count: c_int, out: *mut c_int) -> c_int {
    for i in 0..count.max(0) {
        let status = get_int(h, n, i, out.add(i as usize));
        if status != OK {
            return status;
        }
    }
    OK
}
unsafe extern "C" fn prop_reset(h: *mut c_void, n: *const c_char) -> c_int {
    let (Some(props), Some(n)) = (props(h), name(n)) else { return BAD_HANDLE };
    match props.map.lock().unwrap().get_mut(n) {
        Some(values) => {
            for value in values.iter_mut() {
                *value = match value {
                    V::P(_) => V::P(ptr::null_mut()),
                    V::S(_) => V::S(CString::default()),
                    V::D(_) => V::D(0.0),
                    V::I(_) => V::I(0),
                };
            }
            OK
        }
        None => UNKNOWN,
    }
}
unsafe extern "C" fn get_dimension(h: *mut c_void, n: *const c_char, count: *mut c_int) -> c_int {
    let (Some(props), Some(n)) = (props(h), name(n)) else { return BAD_HANDLE };
    match props.map.lock().unwrap().get(n) {
        Some(values) => {
            *count = values.len() as c_int;
            OK
        }
        None => UNKNOWN,
    }
}

#[repr(C)]
struct PropertySuite {
    set_pointer: unsafe extern "C" fn(*mut c_void, *const c_char, c_int, *mut c_void) -> c_int,
    set_string: unsafe extern "C" fn(*mut c_void, *const c_char, c_int, *const c_char) -> c_int,
    set_double: unsafe extern "C" fn(*mut c_void, *const c_char, c_int, f64) -> c_int,
    set_int: unsafe extern "C" fn(*mut c_void, *const c_char, c_int, c_int) -> c_int,
    set_pointer_n: unsafe extern "C" fn(*mut c_void, *const c_char, c_int, *const *mut c_void) -> c_int,
    set_string_n: unsafe extern "C" fn(*mut c_void, *const c_char, c_int, *const *const c_char) -> c_int,
    set_double_n: unsafe extern "C" fn(*mut c_void, *const c_char, c_int, *const f64) -> c_int,
    set_int_n: unsafe extern "C" fn(*mut c_void, *const c_char, c_int, *const c_int) -> c_int,
    get_pointer: unsafe extern "C" fn(*mut c_void, *const c_char, c_int, *mut *mut c_void) -> c_int,
    get_string: unsafe extern "C" fn(*mut c_void, *const c_char, c_int, *mut *mut c_char) -> c_int,
    get_double: unsafe extern "C" fn(*mut c_void, *const c_char, c_int, *mut f64) -> c_int,
    get_int: unsafe extern "C" fn(*mut c_void, *const c_char, c_int, *mut c_int) -> c_int,
    get_pointer_n: unsafe extern "C" fn(*mut c_void, *const c_char, c_int, *mut *mut c_void) -> c_int,
    get_string_n: unsafe extern "C" fn(*mut c_void, *const c_char, c_int, *mut *mut c_char) -> c_int,
    get_double_n: unsafe extern "C" fn(*mut c_void, *const c_char, c_int, *mut f64) -> c_int,
    get_int_n: unsafe extern "C" fn(*mut c_void, *const c_char, c_int, *mut c_int) -> c_int,
    reset: unsafe extern "C" fn(*mut c_void, *const c_char) -> c_int,
    get_dimension: unsafe extern "C" fn(*mut c_void, *const c_char, *mut c_int) -> c_int,
}

static PROPERTY_SUITE: PropertySuite = PropertySuite {
    set_pointer,
    set_string,
    set_double,
    set_int,
    set_pointer_n,
    set_string_n,
    set_double_n,
    set_int_n,
    get_pointer,
    get_string,
    get_double,
    get_int,
    get_pointer_n,
    get_string_n,
    get_double_n,
    get_int_n,
    reset: prop_reset,
    get_dimension,
};

/// One parameter: its descriptor properties, and as an instance its values.
pub struct OfxParam {
    name: String,
    kind: String,
    props: Props,
    numbers: Mutex<Vec<f64>>,
    texts: Mutex<Vec<CString>>,
}

impl OfxParam {
    /// 1 double, 2 int, 3 string, 0 no value; and how many values
    fn shape(&self) -> (c_int, usize) {
        match self.kind.as_str() {
            "OfxParamTypeDouble" => (1, 1),
            "OfxParamTypeDouble2D" => (1, 2),
            "OfxParamTypeDouble3D" | "OfxParamTypeRGB" => (1, 3),
            "OfxParamTypeRGBA" => (1, 4),
            "OfxParamTypeInteger" | "OfxParamTypeBoolean" | "OfxParamTypeChoice" => (2, 1),
            "OfxParamTypeInteger2D" => (2, 2),
            "OfxParamTypeInteger3D" => (2, 3),
            "OfxParamTypeString" | "OfxParamTypeCustom" | "OfxParamTypeStrChoice" => (3, 1),
            _ => (0, 0),
        }
    }
}

#[derive(Default)]
pub struct ParamSet {
    props: Props,
    // boxed: the plugin holds handles to each parameter, which must not move when the list grows
    #[allow(clippy::vec_box)]
    list: Mutex<Vec<Box<OfxParam>>>,
}

pub struct Clip {
    name: String,
    props: Props,
    image: Mutex<Option<(usize, i32, i32, i32)>>,
}

/// An image effect: a descriptor while the plugin describes itself, an instance while it renders.
#[derive(Default)]
pub struct Effect {
    props: Props,
    params: ParamSet,
    // boxed: the plugin holds handles to each clip, which must not move when the list grows
    #[allow(clippy::vec_box)]
    clips: Mutex<Vec<Box<Clip>>>,
}

unsafe extern "C" fn get_property_set(effect: *mut c_void, out: *mut *mut c_void) -> c_int {
    let Some(effect) = (effect as *const Effect).as_ref() else { return BAD_HANDLE };
    *out = &effect.props as *const Props as *mut c_void;
    OK
}

unsafe extern "C" fn get_param_set(effect: *mut c_void, out: *mut *mut c_void) -> c_int {
    let Some(effect) = (effect as *const Effect).as_ref() else { return BAD_HANDLE };
    *out = &effect.params as *const ParamSet as *mut c_void;
    OK
}

unsafe extern "C" fn clip_define(effect: *mut c_void, n: *const c_char, out: *mut *mut c_void) -> c_int {
    let (Some(effect), Some(n)) = ((effect as *const Effect).as_ref(), name(n)) else { return BAD_HANDLE };
    let mut clips = effect.clips.lock().unwrap();
    if !clips.iter().any(|c| c.name == n) {
        let props = Props::default();
        props.s("OfxPropType", "OfxTypeClip");
        props.s("OfxPropName", n);
        props.i("OfxImageClipPropOptional", &[0]);
        clips.push(Box::new(Clip { name: n.to_string(), props, image: Mutex::new(None) }));
    }
    let clip = clips.iter().find(|c| c.name == n).unwrap();
    *out = &clip.props as *const Props as *mut c_void;
    OK
}

unsafe extern "C" fn clip_get_handle(effect: *mut c_void, n: *const c_char, clip: *mut *mut c_void, out: *mut *mut c_void) -> c_int {
    let (Some(effect), Some(n)) = ((effect as *const Effect).as_ref(), name(n)) else { return BAD_HANDLE };
    let clips = effect.clips.lock().unwrap();
    let Some(found) = clips.iter().find(|c| c.name == n) else { return UNKNOWN };
    *clip = &**found as *const Clip as *mut c_void;
    if !out.is_null() {
        *out = &found.props as *const Props as *mut c_void;
    }
    OK
}

unsafe extern "C" fn clip_get_property_set(clip: *mut c_void, out: *mut *mut c_void) -> c_int {
    let Some(clip) = (clip as *const Clip).as_ref() else { return BAD_HANDLE };
    *out = &clip.props as *const Props as *mut c_void;
    OK
}

unsafe extern "C" fn clip_get_image(clip: *mut c_void, _time: f64, _region: *const c_void, out: *mut *mut c_void) -> c_int {
    let Some(clip) = (clip as *const Clip).as_ref() else { return BAD_HANDLE };
    let Some((data, width, height, row)) = *clip.image.lock().unwrap() else { return FAILED };
    let image = Props::default();
    image.s("OfxPropType", "OfxTypeImage");
    for key in ["OfxImageEffectPropPixelDepth", "OfxImageEffectPropComponents", "OfxImageEffectPropPreMultiplication"] {
        if let Some(value) = clip.props.text(key) {
            image.s(key, &value);
        }
    }
    image.d("OfxImageEffectPropRenderScale", &clip.props.numbers("FormcutRenderScale"));
    image.d("OfxImagePropPixelAspectRatio", &[1.0]);
    image.p("OfxImagePropData", data as *mut c_void);
    image.i("OfxImagePropBounds", &[0, 0, width, height]);
    image.i("OfxImagePropRegionOfDefinition", &[0, 0, width, height]);
    image.i("OfxImagePropRowBytes", &[row]);
    image.s("OfxImagePropField", "OfxFieldNone");
    image.s("OfxImagePropUniqueIdentifier", &format!("{}-{data:x}", clip.name));
    *out = Box::into_raw(Box::new(image)) as *mut c_void;
    OK
}

unsafe extern "C" fn clip_release_image(image: *mut c_void) -> c_int {
    if image.is_null() {
        return BAD_HANDLE;
    }
    drop(Box::from_raw(image as *mut Props));
    OK
}

unsafe extern "C" fn clip_get_rod(clip: *mut c_void, _time: f64, bounds: *mut f64) -> c_int {
    let Some(clip) = (clip as *const Clip).as_ref() else { return BAD_HANDLE };
    let (width, height) = clip.image.lock().unwrap().map(|(_, w, h, _)| (w, h)).unwrap_or((0, 0));
    let size = clip.props.numbers("FormcutProjectSize");
    let (width, height) =
        if width > 0 { (width as f64, height as f64) } else { (size.first().copied().unwrap_or(0.0), size.get(1).copied().unwrap_or(0.0)) };
    for (i, value) in [0.0, 0.0, width, height].into_iter().enumerate() {
        *bounds.add(i) = value;
    }
    OK
}

unsafe extern "C" fn abort_render(_effect: *mut c_void) -> c_int {
    0
}

/// Memory handed out through the suites: the size is kept in front of the block, which is 16-byte aligned.
unsafe fn alloc(bytes: usize) -> *mut c_void {
    let Ok(layout) = std::alloc::Layout::from_size_align(bytes + 16, 16) else { return ptr::null_mut() };
    let base = std::alloc::alloc(layout);
    if base.is_null() {
        return ptr::null_mut();
    }
    *(base as *mut usize) = bytes;
    base.add(16) as *mut c_void
}

unsafe fn free(data: *mut c_void) {
    if data.is_null() {
        return;
    }
    let base = (data as *mut u8).sub(16);
    let bytes = *(base as *const usize);
    std::alloc::dealloc(base, std::alloc::Layout::from_size_align_unchecked(bytes + 16, 16));
}

unsafe extern "C" fn image_memory_alloc(_effect: *mut c_void, bytes: usize, out: *mut *mut c_void) -> c_int {
    *out = alloc(bytes);
    if (*out).is_null() {
        MEMORY
    } else {
        OK
    }
}
unsafe extern "C" fn image_memory_free(memory: *mut c_void) -> c_int {
    free(memory);
    OK
}
unsafe extern "C" fn image_memory_lock(memory: *mut c_void, out: *mut *mut c_void) -> c_int {
    *out = memory;
    OK
}
unsafe extern "C" fn image_memory_unlock(_memory: *mut c_void) -> c_int {
    OK
}

#[repr(C)]
struct ImageEffectSuite {
    get_property_set: unsafe extern "C" fn(*mut c_void, *mut *mut c_void) -> c_int,
    get_param_set: unsafe extern "C" fn(*mut c_void, *mut *mut c_void) -> c_int,
    clip_define: unsafe extern "C" fn(*mut c_void, *const c_char, *mut *mut c_void) -> c_int,
    clip_get_handle: unsafe extern "C" fn(*mut c_void, *const c_char, *mut *mut c_void, *mut *mut c_void) -> c_int,
    clip_get_property_set: unsafe extern "C" fn(*mut c_void, *mut *mut c_void) -> c_int,
    clip_get_image: unsafe extern "C" fn(*mut c_void, f64, *const c_void, *mut *mut c_void) -> c_int,
    clip_release_image: unsafe extern "C" fn(*mut c_void) -> c_int,
    clip_get_rod: unsafe extern "C" fn(*mut c_void, f64, *mut f64) -> c_int,
    abort: unsafe extern "C" fn(*mut c_void) -> c_int,
    image_memory_alloc: unsafe extern "C" fn(*mut c_void, usize, *mut *mut c_void) -> c_int,
    image_memory_free: unsafe extern "C" fn(*mut c_void) -> c_int,
    image_memory_lock: unsafe extern "C" fn(*mut c_void, *mut *mut c_void) -> c_int,
    image_memory_unlock: unsafe extern "C" fn(*mut c_void) -> c_int,
}

static IMAGE_EFFECT_SUITE: ImageEffectSuite = ImageEffectSuite {
    get_property_set,
    get_param_set,
    clip_define,
    clip_get_handle,
    clip_get_property_set,
    clip_get_image,
    clip_release_image,
    clip_get_rod,
    abort: abort_render,
    image_memory_alloc,
    image_memory_free,
    image_memory_lock,
    image_memory_unlock,
};

unsafe extern "C" fn param_define(set: *mut c_void, kind: *const c_char, n: *const c_char, out: *mut *mut c_void) -> c_int {
    let (Some(set), Some(kind), Some(n)) = ((set as *const ParamSet).as_ref(), name(kind), name(n)) else { return BAD_HANDLE };
    let mut list = set.list.lock().unwrap();
    if list.iter().any(|p| p.name == n) {
        return EXISTS;
    }
    let props = Props::default();
    props.s("OfxPropType", "OfxTypeParameter");
    props.s("OfxPropName", n);
    props.s("OfxPropLabel", n);
    props.s("OfxParamPropType", kind);
    props.s("OfxParamPropScriptName", n);
    let param =
        Box::new(OfxParam { name: n.to_string(), kind: kind.to_string(), props, numbers: Mutex::default(), texts: Mutex::default() });
    if !out.is_null() {
        *out = &param.props as *const Props as *mut c_void;
    }
    list.push(param);
    OK
}

unsafe extern "C" fn param_get_handle(set: *mut c_void, n: *const c_char, param: *mut *mut c_void, out: *mut *mut c_void) -> c_int {
    let (Some(set), Some(n)) = ((set as *const ParamSet).as_ref(), name(n)) else { return BAD_HANDLE };
    let list = set.list.lock().unwrap();
    let Some(found) = list.iter().find(|p| p.name == n) else { return UNKNOWN };
    *param = &**found as *const OfxParam as *mut c_void;
    if !out.is_null() {
        *out = &found.props as *const Props as *mut c_void;
    }
    OK
}

unsafe extern "C" fn param_set_get_property_set(set: *mut c_void, out: *mut *mut c_void) -> c_int {
    let Some(set) = (set as *const ParamSet).as_ref() else { return BAD_HANDLE };
    *out = &set.props as *const Props as *mut c_void;
    OK
}

unsafe extern "C" fn param_get_property_set(param: *mut c_void, out: *mut *mut c_void) -> c_int {
    let Some(param) = (param as *const OfxParam).as_ref() else { return BAD_HANDLE };
    *out = &param.props as *const Props as *mut c_void;
    OK
}

unsafe extern "C" fn param_get_num_keys(_param: *mut c_void, count: *mut c_uint) -> c_int {
    *count = 0;
    OK
}
unsafe extern "C" fn param_get_key_time(_param: *mut c_void, _nth: c_uint, _time: *mut f64) -> c_int {
    BAD_INDEX
}
unsafe extern "C" fn param_get_key_index(_param: *mut c_void, _time: f64, _direction: c_int, _index: *mut c_int) -> c_int {
    FAILED
}
unsafe extern "C" fn param_delete_key(_param: *mut c_void, _time: f64) -> c_int {
    BAD_INDEX
}
unsafe extern "C" fn param_delete_all_keys(_param: *mut c_void) -> c_int {
    OK
}
unsafe extern "C" fn param_copy(to: *mut c_void, from: *mut c_void, _offset: f64, _range: *const c_void) -> c_int {
    let (Some(to), Some(from)) = ((to as *const OfxParam).as_ref(), (from as *const OfxParam).as_ref()) else { return BAD_HANDLE };
    if to.kind != from.kind {
        return UNSUPPORTED;
    }
    let numbers = from.numbers.lock().unwrap().clone();
    let texts = from.texts.lock().unwrap().clone();
    *to.numbers.lock().unwrap() = numbers;
    *to.texts.lock().unwrap() = texts;
    OK
}
unsafe extern "C" fn param_edit_begin(_set: *mut c_void, _name: *const c_char) -> c_int {
    OK
}
unsafe extern "C" fn param_edit_end(_set: *mut c_void) -> c_int {
    OK
}

extern "C" {
    fn fcofx_param_get_value();
    fn fcofx_param_get_value_at_time();
    fn fcofx_param_get_derivative();
    fn fcofx_param_get_integral();
    fn fcofx_param_set_value();
    fn fcofx_param_set_value_at_time();
    fn fcofx_message();
    fn fcofx_persistent_message();
}

#[repr(C)]
struct ParameterSuite {
    define: unsafe extern "C" fn(*mut c_void, *const c_char, *const c_char, *mut *mut c_void) -> c_int,
    get_handle: unsafe extern "C" fn(*mut c_void, *const c_char, *mut *mut c_void, *mut *mut c_void) -> c_int,
    set_get_property_set: unsafe extern "C" fn(*mut c_void, *mut *mut c_void) -> c_int,
    get_property_set: unsafe extern "C" fn(*mut c_void, *mut *mut c_void) -> c_int,
    // these six take C varargs: their real signatures are in ofx_varargs.c
    get_value: unsafe extern "C" fn(),
    get_value_at_time: unsafe extern "C" fn(),
    get_derivative: unsafe extern "C" fn(),
    get_integral: unsafe extern "C" fn(),
    set_value: unsafe extern "C" fn(),
    set_value_at_time: unsafe extern "C" fn(),
    get_num_keys: unsafe extern "C" fn(*mut c_void, *mut c_uint) -> c_int,
    get_key_time: unsafe extern "C" fn(*mut c_void, c_uint, *mut f64) -> c_int,
    get_key_index: unsafe extern "C" fn(*mut c_void, f64, c_int, *mut c_int) -> c_int,
    delete_key: unsafe extern "C" fn(*mut c_void, f64) -> c_int,
    delete_all_keys: unsafe extern "C" fn(*mut c_void) -> c_int,
    copy: unsafe extern "C" fn(*mut c_void, *mut c_void, f64, *const c_void) -> c_int,
    edit_begin: unsafe extern "C" fn(*mut c_void, *const c_char) -> c_int,
    edit_end: unsafe extern "C" fn(*mut c_void) -> c_int,
}

static PARAMETER_SUITE: ParameterSuite = ParameterSuite {
    define: param_define,
    get_handle: param_get_handle,
    set_get_property_set: param_set_get_property_set,
    get_property_set: param_get_property_set,
    get_value: fcofx_param_get_value,
    get_value_at_time: fcofx_param_get_value_at_time,
    get_derivative: fcofx_param_get_derivative,
    get_integral: fcofx_param_get_integral,
    set_value: fcofx_param_set_value,
    set_value_at_time: fcofx_param_set_value_at_time,
    get_num_keys: param_get_num_keys,
    get_key_time: param_get_key_time,
    get_key_index: param_get_key_index,
    delete_key: param_delete_key,
    delete_all_keys: param_delete_all_keys,
    copy: param_copy,
    edit_begin: param_edit_begin,
    edit_end: param_edit_end,
};

/// Called from ofx_varargs.c: the kind of a parameter's values (1 double, 2 int, 3 string) and how many.
#[no_mangle]
pub unsafe extern "C" fn fcofx_kind(param: *mut c_void, count: *mut c_int) -> c_int {
    let Some(param) = (param as *const OfxParam).as_ref() else { return -1 };
    let (kind, n) = param.shape();
    *count = n as c_int;
    kind
}

#[no_mangle]
pub unsafe extern "C" fn fcofx_get(
    param: *mut c_void,
    index: c_int,
    number: *mut f64,
    whole: *mut c_int,
    text: *mut *const c_char,
) -> c_int {
    let Some(param) = (param as *const OfxParam).as_ref() else { return BAD_HANDLE };
    let index = index.max(0) as usize;
    let value = param.numbers.lock().unwrap().get(index).copied().unwrap_or(0.0);
    if !number.is_null() {
        *number = value;
    }
    if !whole.is_null() {
        *whole = value.round() as c_int;
    }
    if !text.is_null() {
        let texts = param.texts.lock().unwrap();
        // the pointer is to the string kept with the parameter, valid until it is set again
        *text = texts.get(index).map(|t| t.as_ptr()).unwrap_or(c"".as_ptr());
    }
    OK
}

#[no_mangle]
pub unsafe extern "C" fn fcofx_set(param: *mut c_void, index: c_int, number: f64, whole: c_int, text: *const c_char) -> c_int {
    let Some(param) = (param as *const OfxParam).as_ref() else { return BAD_HANDLE };
    let index = index.max(0) as usize;
    match param.shape().0 {
        1 | 2 => {
            let value = if param.shape().0 == 1 { number } else { whole as f64 };
            let mut numbers = param.numbers.lock().unwrap();
            if numbers.len() <= index {
                numbers.resize(index + 1, 0.0);
            }
            numbers[index] = value;
        }
        3 => {
            let value = if text.is_null() { CString::default() } else { CStr::from_ptr(text).to_owned() };
            let mut texts = param.texts.lock().unwrap();
            if texts.len() <= index {
                texts.resize(index + 1, CString::default());
            }
            texts[index] = value;
        }
        _ => {}
    }
    OK
}

#[no_mangle]
pub unsafe extern "C" fn fcofx_note(kind: *const c_char, text: *const c_char) {
    eprintln!("plugin {}: {}", name(kind).unwrap_or(""), name(text).unwrap_or(""));
}

unsafe extern "C" fn clear_message(_handle: *mut c_void) -> c_int {
    OK
}

#[repr(C)]
struct MessageSuite {
    message: unsafe extern "C" fn(),
    set_persistent: unsafe extern "C" fn(),
    clear_persistent: unsafe extern "C" fn(*mut c_void) -> c_int,
}

static MESSAGE_SUITE: MessageSuite =
    MessageSuite { message: fcofx_message, set_persistent: fcofx_persistent_message, clear_persistent: clear_message };

unsafe extern "C" fn memory_alloc(_handle: *mut c_void, bytes: usize, out: *mut *mut c_void) -> c_int {
    *out = alloc(bytes);
    if (*out).is_null() {
        MEMORY
    } else {
        OK
    }
}
unsafe extern "C" fn memory_free(data: *mut c_void) -> c_int {
    free(data);
    OK
}

#[repr(C)]
struct MemorySuite {
    alloc: unsafe extern "C" fn(*mut c_void, usize, *mut *mut c_void) -> c_int,
    free: unsafe extern "C" fn(*mut c_void) -> c_int,
}

static MEMORY_SUITE: MemorySuite = MemorySuite { alloc: memory_alloc, free: memory_free };

type ThreadFn = unsafe extern "C" fn(c_uint, c_uint, *mut c_void);

thread_local! {
    static THREAD: Cell<Option<c_uint>> = const { Cell::new(None) };
}

struct Shared(*mut c_void);
unsafe impl Send for Shared {}
unsafe impl Sync for Shared {}

unsafe extern "C" fn multi_thread(function: Option<ThreadFn>, count: c_uint, arg: *mut c_void) -> c_int {
    let Some(function) = function else { return BAD_HANDLE };
    let count = count.max(1);
    if count == 1 {
        function(0, 1, arg);
        return OK;
    }
    let shared = Shared(arg);
    std::thread::scope(|scope| {
        for index in 0..count {
            let shared = &shared;
            scope.spawn(move || {
                THREAD.with(|t| t.set(Some(index)));
                // SAFETY: the plugin asked for its function to run on this many threads at once
                unsafe { function(index, count, shared.0) };
            });
        }
    });
    OK
}
unsafe extern "C" fn thread_count(out: *mut c_uint) -> c_int {
    *out = std::thread::available_parallelism().map(|n| n.get() as c_uint).unwrap_or(1);
    OK
}
unsafe extern "C" fn thread_index(out: *mut c_uint) -> c_int {
    *out = THREAD.with(|t| t.get()).unwrap_or(0);
    OK
}
unsafe extern "C" fn is_spawned() -> c_int {
    THREAD.with(|t| t.get()).is_some() as c_int
}

/// A recursive mutex, as the multi-thread suite's are.
struct Lock {
    state: Mutex<(Option<ThreadId>, u32)>,
    free: Condvar,
}

unsafe extern "C" fn mutex_create(out: *mut *mut c_void, count: c_int) -> c_int {
    let owner = (count > 0).then(|| std::thread::current().id());
    *out = Box::into_raw(Box::new(Lock { state: Mutex::new((owner, count.max(0) as u32)), free: Condvar::new() })) as *mut c_void;
    OK
}
unsafe extern "C" fn mutex_destroy(lock: *mut c_void) -> c_int {
    if lock.is_null() {
        return BAD_HANDLE;
    }
    drop(Box::from_raw(lock as *mut Lock));
    OK
}
unsafe extern "C" fn mutex_lock(lock: *mut c_void) -> c_int {
    let Some(lock) = (lock as *const Lock).as_ref() else { return BAD_HANDLE };
    let me = std::thread::current().id();
    let mut state = lock.state.lock().unwrap();
    while state.0.is_some() && state.0 != Some(me) {
        state = lock.free.wait(state).unwrap();
    }
    state.0 = Some(me);
    state.1 += 1;
    OK
}
unsafe extern "C" fn mutex_unlock(lock: *mut c_void) -> c_int {
    let Some(lock) = (lock as *const Lock).as_ref() else { return BAD_HANDLE };
    let mut state = lock.state.lock().unwrap();
    if state.0 == Some(std::thread::current().id()) && state.1 > 0 {
        state.1 -= 1;
        if state.1 == 0 {
            state.0 = None;
            lock.free.notify_one();
        }
    }
    OK
}
unsafe extern "C" fn mutex_try_lock(lock: *mut c_void) -> c_int {
    let Some(lock) = (lock as *const Lock).as_ref() else { return BAD_HANDLE };
    let me = std::thread::current().id();
    let mut state = lock.state.lock().unwrap();
    if state.0.is_some() && state.0 != Some(me) {
        return FAILED;
    }
    state.0 = Some(me);
    state.1 += 1;
    OK
}

#[repr(C)]
struct MultiThreadSuite {
    multi_thread: unsafe extern "C" fn(Option<ThreadFn>, c_uint, *mut c_void) -> c_int,
    count: unsafe extern "C" fn(*mut c_uint) -> c_int,
    index: unsafe extern "C" fn(*mut c_uint) -> c_int,
    is_spawned: unsafe extern "C" fn() -> c_int,
    mutex_create: unsafe extern "C" fn(*mut *mut c_void, c_int) -> c_int,
    mutex_destroy: unsafe extern "C" fn(*mut c_void) -> c_int,
    mutex_lock: unsafe extern "C" fn(*mut c_void) -> c_int,
    mutex_unlock: unsafe extern "C" fn(*mut c_void) -> c_int,
    mutex_try_lock: unsafe extern "C" fn(*mut c_void) -> c_int,
}

static MULTI_THREAD_SUITE: MultiThreadSuite = MultiThreadSuite {
    multi_thread,
    count: thread_count,
    index: thread_index,
    is_spawned,
    mutex_create,
    mutex_destroy,
    mutex_lock,
    mutex_unlock,
    mutex_try_lock,
};

unsafe extern "C" fn fetch_suite(_host: *mut c_void, suite: *const c_char, version: c_int) -> *const c_void {
    match (name(suite).unwrap_or(""), version) {
        ("OfxPropertySuite", 1) => &PROPERTY_SUITE as *const _ as *const c_void,
        ("OfxImageEffectSuite", 1) => &IMAGE_EFFECT_SUITE as *const _ as *const c_void,
        ("OfxParameterSuite", 1) => &PARAMETER_SUITE as *const _ as *const c_void,
        ("OfxMemorySuite", 1) => &MEMORY_SUITE as *const _ as *const c_void,
        ("OfxMultiThreadSuite", 1) => &MULTI_THREAD_SUITE as *const _ as *const c_void,
        // the first version is the second without its persistent messages, so one table serves both
        ("OfxMessageSuite", 1) | ("OfxMessageSuite", 2) => &MESSAGE_SUITE as *const _ as *const c_void,
        _ => ptr::null(),
    }
}

#[repr(C)]
struct OfxHost {
    host: *mut c_void,
    fetch_suite: unsafe extern "C" fn(*mut c_void, *const c_char, c_int) -> *const c_void,
}

fn ofx_host() -> *mut OfxHost {
    static HOST: OnceLock<usize> = OnceLock::new();
    *HOST.get_or_init(|| {
        let host = Box::new(OfxHost { host: host_props() as *const Props as *mut c_void, fetch_suite });
        Box::into_raw(host) as usize
    }) as *mut OfxHost
}

type MainEntry = unsafe extern "C" fn(*const c_char, *const c_void, *mut c_void, *mut c_void) -> c_int;

#[repr(C)]
struct OfxPlugin {
    api: *const c_char,
    api_version: c_int,
    identifier: *const c_char,
    major: c_uint,
    minor: c_uint,
    set_host: Option<unsafe extern "C" fn(*mut OfxHost)>,
    main_entry: Option<MainEntry>,
}

struct Module {
    _library: Library,
    plugins: Vec<*const OfxPlugin>,
    loaded: RefCell<Vec<usize>>,
    described: RefCell<HashMap<usize, Rc<Effect>>>,
}

thread_local! {
    static MODULES: RefCell<HashMap<PathBuf, Rc<Module>>> = RefCell::new(HashMap::new());
}

/// The binary inside a .ofx.bundle for this platform.
fn binary(bundle: &Path) -> Result<PathBuf, String> {
    let arch = if cfg!(target_os = "macos") {
        vec!["MacOS"]
    } else if cfg!(windows) {
        vec!["Win64"]
    } else if cfg!(target_arch = "aarch64") {
        vec!["Linux-arm64", "Linux-aarch64"]
    } else {
        vec!["Linux-x86-64"]
    };
    for folder in arch {
        let dir = bundle.join("Contents").join(folder);
        if let Ok(entries) = std::fs::read_dir(&dir) {
            for entry in entries.flatten() {
                let path = entry.path();
                if path.extension().and_then(|e| e.to_str()).map(|e| e.eq_ignore_ascii_case("ofx")).unwrap_or(false) {
                    return Ok(path);
                }
            }
        }
    }
    Err("the bundle holds no binary for this system".into())
}

fn module(bundle: &Path) -> Result<Rc<Module>, String> {
    if let Some(found) = MODULES.with(|m| m.borrow().get(bundle).cloned()) {
        return Ok(found);
    }
    let path = binary(bundle)?;
    // SAFETY: loading a plugin runs its code; that is the point of this process, and why it is a process of its own.
    let library = unsafe { Library::new(&path) }.map_err(|e| format!("cannot load {}: {e}", path.display()))?;
    let count =
        unsafe { library.get::<unsafe extern "C" fn() -> c_int>(b"OfxGetNumberOfPlugins\0") }.map_err(|_| "no OfxGetNumberOfPlugins")?;
    let get =
        unsafe { library.get::<unsafe extern "C" fn(c_int) -> *const OfxPlugin>(b"OfxGetPlugin\0") }.map_err(|_| "no OfxGetPlugin")?;
    if let Ok(set_host) = unsafe { library.get::<unsafe extern "C" fn(*const OfxHost) -> c_int>(b"OfxSetHost\0") } {
        unsafe { set_host(ofx_host()) };
    }
    let plugins = (0..unsafe { count() }).map(|i| unsafe { get(i) }).filter(|p| !p.is_null()).collect();
    let module = Rc::new(Module { _library: library, plugins, loaded: RefCell::new(Vec::new()), described: RefCell::new(HashMap::new()) });
    MODULES.with(|m| m.borrow_mut().insert(bundle.to_path_buf(), module.clone()));
    Ok(module)
}

fn text(value: *const c_char) -> String {
    unsafe { name(value) }.unwrap_or("").to_string()
}

fn call(plugin: *const OfxPlugin, action: &str, handle: *const c_void, inputs: Option<&Props>, outputs: Option<&Props>) -> c_int {
    let Some(entry) = (unsafe { (*plugin).main_entry }) else { return UNSUPPORTED };
    let action = CString::new(action).unwrap();
    let inputs = inputs.map(|p| p as *const Props as *mut c_void).unwrap_or(ptr::null_mut());
    let outputs = outputs.map(|p| p as *const Props as *mut c_void).unwrap_or(ptr::null_mut());
    unsafe { entry(action.as_ptr(), handle, inputs, outputs) }
}

fn succeeded(status: c_int) -> bool {
    status == OK || status == REPLY_DEFAULT
}

/// The plugin, loaded and described once per process: its descriptor effect.
fn describe_plugin(module: &Module, index: usize) -> Result<Rc<Effect>, String> {
    if let Some(found) = module.described.borrow().get(&index) {
        return Ok(found.clone());
    }
    let plugin = module.plugins[index];
    if text(unsafe { (*plugin).api }) != "OfxImageEffectPluginAPI" {
        return Err("not an image effect".into());
    }
    if !module.loaded.borrow().contains(&index) {
        if let Some(set_host) = unsafe { (*plugin).set_host } {
            unsafe { set_host(ofx_host()) };
        }
        if !succeeded(call(plugin, "OfxActionLoad", ptr::null(), None, None)) {
            return Err("the plugin refused to load".into());
        }
        module.loaded.borrow_mut().push(index);
    }
    let effect = Rc::new(Effect::default());
    effect.props.s("OfxPropType", "OfxTypeImageEffect");
    effect.props.s("OfxPropLabel", &text(unsafe { (*plugin).identifier }));
    effect.props.ss("OfxImageEffectPropSupportedPixelDepths", &[BYTE]);
    effect.props.i("OfxImageEffectPropSupportsMultiResolution", &[1]);
    let status = call(plugin, "OfxActionDescribe", &*effect as *const Effect as *const c_void, None, None);
    if !succeeded(status) {
        return Err(format!("the plugin failed to describe itself ({status})"));
    }
    module.described.borrow_mut().insert(index, effect.clone());
    Ok(effect)
}

fn context_of(effect: &Effect) -> Option<&'static str> {
    let contexts = effect.props.texts("OfxImageEffectPropSupportedContexts");
    if contexts.iter().any(|c| c == FILTER) {
        Some(FILTER)
    } else if contexts.iter().any(|c| c == GENERAL) {
        Some(GENERAL)
    } else {
        None
    }
}

fn describe_in_context(plugin: *const OfxPlugin, descriptor: &Effect, context: &str) -> Result<Box<Effect>, String> {
    let effect = Box::new(Effect { props: descriptor.props.copy(), ..Default::default() });
    effect.props.s("OfxImageEffectPropContext", context);
    let inputs = Props::default();
    inputs.s("OfxImageEffectPropContext", context);
    let status = call(plugin, "OfxImageEffectActionDescribeInContext", &*effect as *const Effect as *const c_void, Some(&inputs), None);
    if !succeeded(status) {
        return Err(format!("the plugin failed to describe itself as a filter ({status})"));
    }
    let clips = effect.clips.lock().unwrap();
    for wanted in ["Source", "Output"] {
        let clip = clips.iter().find(|c| c.name == wanted).ok_or(format!("the effect has no {wanted} clip"))?;
        let components = clip.props.texts("OfxImageEffectPropSupportedComponents");
        if !components.is_empty() && !components.iter().any(|c| c == RGBA) {
            return Err(format!("the {wanted} clip takes no RGBA pictures"));
        }
    }
    drop(clips);
    Ok(effect)
}

/// Every image effect a .ofx.bundle holds, as the scan reports them.
pub fn describe(bundle: &Path) -> Result<Vec<Value>, String> {
    let module = module(bundle)?;
    let mut out = Vec::new();
    for index in 0..module.plugins.len() {
        let plugin = module.plugins[index];
        let identifier = text(unsafe { (*plugin).identifier });
        let version = format!("{}.{}", unsafe { (*plugin).major }, unsafe { (*plugin).minor });
        let (label, group, usable) = match describe_plugin(&module, index) {
            Ok(effect) => {
                let usable = match context_of(&effect) {
                    Some(context) => describe_in_context(plugin, &effect, context).map(|_| String::new()).unwrap_or_else(|e| e),
                    None => "no filter context".into(),
                };
                let label = effect.props.text("OfxPropLabel").unwrap_or_else(|| identifier.clone());
                (label, effect.props.text("OfxImageEffectPluginPropGrouping").unwrap_or_default(), usable)
            }
            Err(error) => (identifier.clone(), String::new(), error),
        };
        out.push(json!({"format": "ofx", "path": bundle.to_string_lossy(), "uid": identifier, "name": label, "vendor": group,
                        "version": version, "effect": usable.is_empty(), "problem": usable}));
    }
    if out.is_empty() {
        return Err("the bundle holds no plugin".into());
    }
    Ok(out)
}

fn depth_bytes(depth: &str) -> usize {
    match depth {
        FLOAT => 4,
        SHORT => 2,
        _ => 1,
    }
}

/// One exposed value: a numeric parameter, or one component of a colour or a point.
struct Exposed {
    param: usize,
    component: usize,
    name: String,
    min: f64,
    max: f64,
    default: f64,
    stepped: bool,
}

pub struct OfxInstance {
    plugin: *const OfxPlugin,
    effect: Box<Effect>,
    label: String,
    depth: &'static str,
    multires: bool,
    exposed: Vec<Exposed>,
    _module: Rc<Module>,
}

fn range(props: &Props, low: &str, high: &str) -> Option<(f64, f64)> {
    let (low, high) = (props.number(low)?, props.number(high)?);
    (low.is_finite() && high.is_finite() && low < high && low > -1e7 && high < 1e7).then_some((low, high))
}

impl OfxInstance {
    pub fn load(bundle: &Path, uid: &str, width: f64, height: f64) -> Result<OfxInstance, String> {
        let module = module(bundle)?;
        let index =
            module.plugins.iter().position(|p| text(unsafe { (**p).identifier }) == uid).ok_or("the bundle does not hold this effect")?;
        let plugin = module.plugins[index];
        let descriptor = describe_plugin(&module, index)?;
        let context = context_of(&descriptor).ok_or("the effect is not a filter")?;
        let described = describe_in_context(plugin, &descriptor, context)?;
        let depths = descriptor.props.texts("OfxImageEffectPropSupportedPixelDepths");
        let depth = [FLOAT, SHORT, BYTE]
            .into_iter()
            .find(|d| depths.iter().any(|x| x == d))
            .ok_or("the effect takes no picture depth this host gives")?;
        let multires = descriptor.props.number("OfxImageEffectPropSupportsMultiResolution").unwrap_or(1.0) != 0.0;
        let effect = Box::new(Effect { props: described.props.copy(), ..Default::default() });
        let props = &effect.props;
        props.s("OfxPropType", "OfxTypeImageEffectInstance");
        props.s("OfxImageEffectPropContext", context);
        props.i("OfxPropIsInteractive", &[0]);
        props.d("OfxImageEffectPropProjectSize", &[width, height]);
        props.d("OfxImageEffectPropProjectExtent", &[width, height]);
        props.d("OfxImageEffectPropProjectOffset", &[0.0, 0.0]);
        props.d("OfxImageEffectPropPixelAspectRatio", &[1.0]);
        props.d("OfxImageEffectInstancePropEffectDuration", &[100000.0]);
        props.i("OfxImageEffectInstancePropSequentialRender", &[0]);
        props.d("OfxImageEffectPropFrameRate", &[25.0]);
        props.p("OfxPropInstanceData", ptr::null_mut());
        for clip in described.clips.lock().unwrap().iter() {
            let copy = clip.props.copy();
            copy.s("OfxImageEffectPropPixelDepth", depth);
            copy.s("OfxImageEffectPropComponents", RGBA);
            copy.s("OfxImageClipPropUnmappedPixelDepth", depth);
            copy.s("OfxImageClipPropUnmappedComponents", RGBA);
            copy.s("OfxImageEffectPropPreMultiplication", STRAIGHT);
            copy.d("OfxImagePropPixelAspectRatio", &[1.0]);
            copy.d("OfxImageEffectPropFrameRate", &[25.0]);
            copy.d("OfxImageEffectPropUnmappedFrameRate", &[25.0]);
            copy.d("OfxImageEffectPropFrameRange", &[0.0, 100000.0]);
            copy.d("OfxImageEffectPropUnmappedFrameRange", &[0.0, 100000.0]);
            copy.s("OfxImageClipPropFieldOrder", "OfxFieldNone");
            copy.i("OfxImageClipPropConnected", &[(clip.name == "Source" || clip.name == "Output") as c_int]);
            copy.i("OfxImageClipPropContinuousSamples", &[0]);
            copy.d("FormcutProjectSize", &[width, height]);
            copy.d("FormcutRenderScale", &[1.0, 1.0]);
            effect.clips.lock().unwrap().push(Box::new(Clip { name: clip.name.clone(), props: copy, image: Mutex::new(None) }));
        }
        for param in described.params.list.lock().unwrap().iter() {
            let copy = param.props.copy();
            let mut values = copy.numbers("OfxParamPropDefault");
            let (kind, count) = param.shape();
            values.resize(count.max(values.len()), 0.0);
            values.truncate(count);
            let spatial = copy.text("OfxParamPropDoubleType").unwrap_or_default();
            if kind == 1 && copy.text("OfxParamPropDefaultCoordinateSystem").as_deref() == Some("OfxParamCoordinatesNormalised") {
                // a normalised default is a share of the project: the value the plugin reads is in pixels
                for (i, value) in values.iter_mut().enumerate() {
                    let across = spatial.contains("XY") && i == 0 || spatial.ends_with("TypeX") || spatial.ends_with("XAbsolute");
                    let down = spatial.contains("XY") && i == 1 || spatial.ends_with("TypeY") || spatial.ends_with("YAbsolute");
                    *value *= if across {
                        width
                    } else if down {
                        height
                    } else {
                        1.0
                    };
                }
            }
            let texts = if kind == 3 {
                copy.texts("OfxParamPropDefault").into_iter().map(|t| CString::new(t).unwrap_or_default()).collect()
            } else {
                Vec::new()
            };
            effect.params.list.lock().unwrap().push(Box::new(OfxParam {
                name: param.name.clone(),
                kind: param.kind.clone(),
                props: copy,
                numbers: Mutex::new(values),
                texts: Mutex::new(texts),
            }));
        }
        let status = call(plugin, "OfxActionCreateInstance", &*effect as *const Effect as *const c_void, None, None);
        if !succeeded(status) {
            return Err(format!("the effect would not start ({status})"));
        }
        let preferences = Props::default();
        call(plugin, "OfxImageEffectActionGetClipPreferences", &*effect as *const Effect as *const c_void, None, Some(&preferences));
        let label = effect.props.text("OfxPropLabel").unwrap_or_else(|| uid.to_string());
        let mut instance = OfxInstance { plugin, effect, label, depth, multires, exposed: Vec::new(), _module: module };
        instance.expose();
        Ok(instance)
    }

    fn expose(&mut self) {
        let list = self.effect.params.list.lock().unwrap();
        for (index, param) in list.iter().enumerate() {
            let (kind, count) = param.shape();
            if kind == 0 || kind == 3 || param.props.number("OfxParamPropSecret").unwrap_or(0.0) != 0.0 {
                continue;
            }
            let label = param.props.text("OfxPropLabel").filter(|l| !l.is_empty()).unwrap_or_else(|| param.name.clone());
            let defaults = param.numbers.lock().unwrap().clone();
            let choices = param.props.texts("OfxParamPropChoiceOption").len();
            for component in 0..count {
                let suffix = match (param.kind.as_str(), count) {
                    (_, 1) => String::new(),
                    ("OfxParamTypeRGB" | "OfxParamTypeRGBA", _) => [" R", " G", " B", " A"][component].to_string(),
                    _ => [" X", " Y", " Z"][component].to_string(),
                };
                let default = defaults.get(component).copied().unwrap_or(0.0);
                let colour = param.kind.starts_with("OfxParamTypeRGB");
                let (min, max) = if param.kind == "OfxParamTypeBoolean" {
                    (0.0, 1.0)
                } else if param.kind == "OfxParamTypeChoice" {
                    (0.0, choices.saturating_sub(1).max(1) as f64)
                } else if let Some(found) = range(&param.props, "OfxParamPropDisplayMin", "OfxParamPropDisplayMax")
                    .or_else(|| range(&param.props, "OfxParamPropMin", "OfxParamPropMax"))
                {
                    found
                } else if colour {
                    (0.0, 1.0)
                } else {
                    let reach = (default.abs() * 2.0).max(if kind == 2 { 100.0 } else { 1.0 });
                    ((default - reach).min(0.0), default + reach)
                };
                self.exposed.push(Exposed {
                    param: index,
                    component,
                    name: format!("{label}{suffix}"),
                    min: min.min(max),
                    max: max.max(min),
                    default,
                    stepped: kind == 2,
                });
            }
        }
    }

    pub fn name(&self) -> String {
        self.label.clone()
    }

    pub fn params(&self) -> Vec<Param> {
        let list = self.effect.params.list.lock().unwrap();
        self.exposed
            .iter()
            .map(|e| Param {
                id: (e.param * 4 + e.component) as u32,
                name: e.name.clone(),
                min: e.min,
                max: e.max,
                default: e.default,
                value: list[e.param].numbers.lock().unwrap().get(e.component).copied().unwrap_or(0.0),
                stepped: e.stepped,
            })
            .collect()
    }

    fn changed(&self, names: &[String]) {
        if names.is_empty() {
            return;
        }
        let handle = &*self.effect as *const Effect as *const c_void;
        let reason = Props::default();
        reason.s("OfxPropChangeReason", "OfxChangeUserEdited");
        call(self.plugin, "OfxActionBeginInstanceChanged", handle, Some(&reason), None);
        for name in names {
            let inputs = Props::default();
            inputs.s("OfxPropType", "OfxTypeParameter");
            inputs.s("OfxPropName", name);
            inputs.s("OfxPropChangeReason", "OfxChangeUserEdited");
            inputs.d("OfxPropTime", &[0.0]);
            inputs.d("OfxImageEffectPropRenderScale", &[1.0, 1.0]);
            call(self.plugin, "OfxActionInstanceChanged", handle, Some(&inputs), None);
        }
        call(self.plugin, "OfxActionEndInstanceChanged", handle, Some(&reason), None);
    }

    pub fn set_params(&mut self, values: &[(u32, f64)]) {
        let mut names = Vec::new();
        {
            let list = self.effect.params.list.lock().unwrap();
            for (id, value) in values {
                let Some(exposed) = self.exposed.iter().find(|e| (e.param * 4 + e.component) as u32 == *id) else { continue };
                let param = &list[exposed.param];
                let value = value.clamp(exposed.min, exposed.max);
                let value = if exposed.stepped { value.round() } else { value };
                let mut numbers = param.numbers.lock().unwrap();
                if numbers.len() <= exposed.component {
                    numbers.resize(exposed.component + 1, 0.0);
                }
                numbers[exposed.component] = value;
                if !names.contains(&param.name) {
                    names.push(param.name.clone());
                }
            }
        }
        self.changed(&names);
    }

    /// Every parameter's values by name, text ones included, as JSON.
    pub fn save_state(&self) -> Vec<u8> {
        let mut values = Map::new();
        for param in self.effect.params.list.lock().unwrap().iter() {
            match param.shape().0 {
                1 | 2 => {
                    values.insert(param.name.clone(), json!(*param.numbers.lock().unwrap()));
                }
                3 => {
                    let texts: Vec<String> = param.texts.lock().unwrap().iter().map(|t| t.to_string_lossy().into_owned()).collect();
                    values.insert(param.name.clone(), json!({"text": texts}));
                }
                _ => {}
            }
        }
        serde_json::to_vec(&json!({"ofx": 1, "params": values})).unwrap_or_default()
    }

    pub fn load_state(&mut self, data: &[u8]) -> bool {
        let Ok(state) = serde_json::from_slice::<Value>(data) else { return false };
        let Some(saved) = state["params"].as_object() else { return false };
        let mut names = Vec::new();
        for param in self.effect.params.list.lock().unwrap().iter() {
            let Some(value) = saved.get(&param.name) else { continue };
            if let Some(numbers) = value.as_array() {
                *param.numbers.lock().unwrap() = numbers.iter().filter_map(Value::as_f64).collect();
            } else if let Some(texts) = value["text"].as_array() {
                *param.texts.lock().unwrap() =
                    texts.iter().filter_map(Value::as_str).map(|t| CString::new(t).unwrap_or_default()).collect();
            }
            names.push(param.name.clone());
        }
        self.changed(&names);
        true
    }

    /// One frame: straight RGBA floats, top row first, at the start of the mapped file; the result after them.
    pub fn render(&mut self, file: &Path, width: usize, height: usize, time: f64, scale: f64) -> Result<(), String> {
        let pixels = width * height * 4;
        let handle = OpenOptions::new().read(true).write(true).open(file).map_err(|e| format!("no frame file: {e}"))?;
        // SAFETY: the engine owns the file and waits for this reply before it reads or writes it again
        let mut map = unsafe { memmap2::MmapMut::map_mut(&handle) }.map_err(|e| format!("cannot map the frame: {e}"))?;
        if map.len() < pixels * 8 {
            return Err("the frame file is smaller than the frame".into());
        }
        let size = depth_bytes(self.depth);
        let row = width * 4 * size;
        let source_floats: &[f32] = unsafe { std::slice::from_raw_parts(map.as_ptr() as *const f32, pixels) };
        let mut source = vec![0u8; row * height];
        // OFX rows run from the bottom up
        for y in 0..height {
            let from = &source_floats[(height - 1 - y) * width * 4..(height - y) * width * 4];
            let to = &mut source[y * row..(y + 1) * row];
            write_row(from, to, self.depth);
        }
        let mut output = vec![0u8; row * height];
        let scale = if self.multires { scale.clamp(0.01, 1.0) } else { 1.0 };
        let (source_ptr, output_ptr) = (source.as_mut_ptr() as usize, output.as_mut_ptr() as usize);
        for clip in self.effect.clips.lock().unwrap().iter() {
            let data = match clip.name.as_str() {
                "Source" => source_ptr,
                "Output" => output_ptr,
                _ => continue,
            };
            *clip.image.lock().unwrap() = Some((data, width as i32, height as i32, row as i32));
            clip.props.d("FormcutRenderScale", &[scale, scale]);
        }
        let handle = &*self.effect as *const Effect as *const c_void;
        let sequence = Props::default();
        sequence.d("OfxImageEffectPropFrameRange", &[time, time]);
        sequence.d("OfxImageEffectPropFrameStep", &[1.0]);
        sequence.i("OfxPropIsInteractive", &[0]);
        sequence.d("OfxImageEffectPropRenderScale", &[scale, scale]);
        sequence.i("OfxImageEffectPropSequentialRenderStatus", &[0]);
        sequence.i("OfxImageEffectPropInteractiveRenderStatus", &[0]);
        call(self.plugin, "OfxImageEffectActionBeginSequenceRender", handle, Some(&sequence), None);
        let inputs = Props::default();
        inputs.d("OfxPropTime", &[time]);
        inputs.s("OfxImageEffectPropFieldToRender", "OfxFieldNone");
        inputs.i("OfxImageEffectPropRenderWindow", &[0, 0, width as c_int, height as c_int]);
        inputs.d("OfxImageEffectPropRenderScale", &[scale, scale]);
        inputs.i("OfxImageEffectPropSequentialRenderStatus", &[0]);
        inputs.i("OfxImageEffectPropInteractiveRenderStatus", &[0]);
        inputs.i("OfxImageEffectPropRenderQualityDraft", &[0]);
        let status = call(self.plugin, "OfxImageEffectActionRender", handle, Some(&inputs), None);
        call(self.plugin, "OfxImageEffectActionEndSequenceRender", handle, Some(&sequence), None);
        for clip in self.effect.clips.lock().unwrap().iter() {
            *clip.image.lock().unwrap() = None;
        }
        if !succeeded(status) {
            return Err(format!("the effect failed to render ({status})"));
        }
        let target: &mut [f32] = unsafe { std::slice::from_raw_parts_mut(map.as_mut_ptr().add(pixels * 4) as *mut f32, pixels) };
        for y in 0..height {
            let from = &output[y * row..(y + 1) * row];
            let to = &mut target[(height - 1 - y) * width * 4..(height - y) * width * 4];
            read_row(from, to, self.depth);
        }
        // the engine maps the same pages, so the result is not written back to the disk
        drop(map);
        Ok(())
    }
}

fn write_row(from: &[f32], to: &mut [u8], depth: &str) {
    match depth {
        FLOAT => {
            for (i, value) in from.iter().enumerate() {
                to[i * 4..i * 4 + 4].copy_from_slice(&value.to_ne_bytes());
            }
        }
        SHORT => {
            for (i, value) in from.iter().enumerate() {
                let v = (value.clamp(0.0, 1.0) * 65535.0).round() as u16;
                to[i * 2..i * 2 + 2].copy_from_slice(&v.to_ne_bytes());
            }
        }
        _ => {
            for (i, value) in from.iter().enumerate() {
                to[i] = (value.clamp(0.0, 1.0) * 255.0).round() as u8;
            }
        }
    }
}

fn read_row(from: &[u8], to: &mut [f32], depth: &str) {
    match depth {
        FLOAT => {
            for (i, value) in to.iter_mut().enumerate() {
                *value = f32::from_ne_bytes([from[i * 4], from[i * 4 + 1], from[i * 4 + 2], from[i * 4 + 3]]);
            }
        }
        SHORT => {
            for (i, value) in to.iter_mut().enumerate() {
                *value = u16::from_ne_bytes([from[i * 2], from[i * 2 + 1]]) as f32 / 65535.0;
            }
        }
        _ => {
            for (i, value) in to.iter_mut().enumerate() {
                *value = from[i] as f32 / 255.0;
            }
        }
    }
}

impl Drop for OfxInstance {
    fn drop(&mut self) {
        call(self.plugin, "OfxActionDestroyInstance", &*self.effect as *const Effect as *const c_void, None, None);
    }
}
