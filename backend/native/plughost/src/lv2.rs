//! LV2: a bundle's Turtle description read into triples, the plugin library's descriptor, one instance with its
//! ports, the features it asks for (URID map, options, block length, a worker run in step with processing), state
//! through its state interface, and its own UI from the UI library. Everything here runs on the host's main thread.

use std::cell::RefCell;
use std::collections::{HashMap, HashSet};
use std::ffi::{c_char, c_void, CStr, CString};
use std::path::{Path, PathBuf};
use std::ptr;
use std::rc::Rc;

use libloading::Library;
use oxttl::TurtleParser;
use serde_json::{json, Value};

use crate::plugin::{Param, Parent, Plugin};
use crate::runloop::RunLoop;

const LV2: &str = "http://lv2plug.in/ns/lv2core#";
const RDF_TYPE: &str = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type";
const SEE_ALSO: &str = "http://www.w3.org/2000/01/rdf-schema#seeAlso";
const DOAP_NAME: &str = "http://usefulinc.com/ns/doap#name";
const DOAP_MAINTAINER: &str = "http://usefulinc.com/ns/doap#maintainer";
const FOAF_NAME: &str = "http://xmlns.com/foaf/0.1/name";
const ATOM_PORT: &str = "http://lv2plug.in/ns/ext/atom#AtomPort";
const ATOM_SEQUENCE: &str = "http://lv2plug.in/ns/ext/atom#Sequence";
const ATOM_CHUNK: &str = "http://lv2plug.in/ns/ext/atom#Chunk";
const ATOM_INT: &str = "http://lv2plug.in/ns/ext/atom#Int";
const ATOM_FLOAT: &str = "http://lv2plug.in/ns/ext/atom#Float";
const URID_MAP: &str = "http://lv2plug.in/ns/ext/urid#map";
const URID_UNMAP: &str = "http://lv2plug.in/ns/ext/urid#unmap";
const OPTIONS: &str = "http://lv2plug.in/ns/ext/options#options";
const BUF_SIZE: &str = "http://lv2plug.in/ns/ext/buf-size#";
const SAMPLE_RATE: &str = "http://lv2plug.in/ns/ext/parameters#sampleRate";
const STATE_INTERFACE: &str = "http://lv2plug.in/ns/ext/state#interface";
const WORKER_SCHEDULE: &str = "http://lv2plug.in/ns/ext/worker#schedule";
const WORKER_INTERFACE: &str = "http://lv2plug.in/ns/ext/worker#interface";
const UI: &str = "http://lv2plug.in/ns/extensions/ui#";
const INSTANCE_ACCESS: &str = "http://lv2plug.in/ns/ext/instance-access";

/// Features this host gives every instance, and flags it honours; a plugin requiring anything else is refused.
const SUPPORTED: &[&str] = &[
    URID_MAP,
    URID_UNMAP,
    OPTIONS,
    WORKER_SCHEDULE,
    "http://lv2plug.in/ns/ext/buf-size#boundedBlockLength",
    "http://lv2plug.in/ns/ext/buf-size#fixedBlockLength",
    "http://lv2plug.in/ns/ext/buf-size#powerOf2BlockLength",
    "http://lv2plug.in/ns/lv2core#isLive",
    "http://lv2plug.in/ns/lv2core#hardRTCapable",
    "http://lv2plug.in/ns/lv2core#inPlaceBroken",
];

#[derive(Clone, Debug, PartialEq)]
enum Node {
    Iri(String),
    Blank(String),
    Text(String),
}

impl Node {
    fn iri(&self) -> Option<&str> {
        match self {
            Node::Iri(value) => Some(value),
            _ => None,
        }
    }
    fn text(&self) -> Option<&str> {
        match self {
            Node::Text(value) | Node::Iri(value) => Some(value),
            _ => None,
        }
    }
    fn key(&self) -> String {
        match self {
            Node::Iri(value) => value.clone(),
            Node::Blank(value) => format!("_:{value}"),
            Node::Text(value) => value.clone(),
        }
    }
}

/// The triples of one bundle, by subject.
#[derive(Default)]
struct Graph {
    by_subject: HashMap<String, Vec<(String, Node)>>,
}

impl Graph {
    fn objects<'a>(&'a self, subject: &str, predicate: &'a str) -> impl Iterator<Item = &'a Node> + 'a {
        self.by_subject.get(subject).into_iter().flatten().filter(move |(p, _)| p == predicate).map(|(_, o)| o)
    }
    fn first(&self, subject: &str, predicate: &str) -> Option<&Node> {
        self.by_subject.get(subject)?.iter().find(|(p, _)| p == predicate).map(|(_, o)| o)
    }
    fn has(&self, subject: &str, predicate: &str, object: &str) -> bool {
        self.objects(subject, predicate).any(|o| o.iri() == Some(object))
    }
    fn subjects_of_type(&self, kind: &str) -> Vec<String> {
        let mut found: Vec<String> = self
            .by_subject
            .iter()
            .filter(|(_, pairs)| pairs.iter().any(|(p, o)| p == RDF_TYPE && o.iri() == Some(kind)))
            .map(|(s, _)| s.clone())
            .collect();
        found.sort();
        found
    }
    fn number(&self, subject: &str, predicate: &str) -> Option<f64> {
        self.first(subject, predicate)?.text()?.trim().parse().ok()
    }
}

fn path_iri(path: &Path) -> String {
    let mut text = path.to_string_lossy().replace('\\', "/");
    if !text.ends_with('/') && path.is_dir() {
        text.push('/');
    }
    let mut out = String::from(if text.starts_with('/') { "file://" } else { "file:///" });
    for byte in text.bytes() {
        match byte {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'.' | b'_' | b'~' | b'/' | b':' => out.push(byte as char),
            _ => out.push_str(&format!("%{byte:02X}")),
        }
    }
    out
}

fn iri_path(iri: &str) -> Option<PathBuf> {
    let rest = iri.strip_prefix("file://")?;
    let rest = if cfg!(windows) { rest.trim_start_matches('/') } else { rest };
    let bytes = rest.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut at = 0;
    while at < bytes.len() {
        if bytes[at] == b'%' && at + 2 < bytes.len() {
            if let Ok(value) = u8::from_str_radix(std::str::from_utf8(&bytes[at + 1..at + 3]).ok()?, 16) {
                out.push(value);
                at += 3;
                continue;
            }
        }
        out.push(bytes[at]);
        at += 1;
    }
    Some(PathBuf::from(String::from_utf8(out).ok()?))
}

fn read_into(graph: &mut Graph, file: &Path, tag: usize) -> Result<(), String> {
    let data = std::fs::read(file).map_err(|e| format!("cannot read {}: {e}", file.display()))?;
    let parser = TurtleParser::new().with_base_iri(path_iri(file)).map_err(|e| e.to_string())?;
    for triple in parser.for_slice(&data) {
        let triple = triple.map_err(|e| format!("{}: {e}", file.display()))?;
        let subject = match &triple.subject {
            oxrdf::NamedOrBlankNode::NamedNode(node) => node.as_str().to_string(),
            oxrdf::NamedOrBlankNode::BlankNode(node) => format!("_:{tag}.{}", node.as_str()),
        };
        let object = match &triple.object {
            oxrdf::Term::NamedNode(node) => Node::Iri(node.as_str().to_string()),
            oxrdf::Term::BlankNode(node) => Node::Blank(format!("{tag}.{}", node.as_str())),
            oxrdf::Term::Literal(literal) => Node::Text(literal.value().to_string()),
            #[allow(unreachable_patterns)]
            _ => continue,
        };
        graph.by_subject.entry(subject).or_default().push((triple.predicate.as_str().to_string(), object));
    }
    Ok(())
}

/// manifest.ttl and every file in the bundle it points to.
fn bundle_graph(bundle: &Path) -> Result<Graph, String> {
    let mut graph = Graph::default();
    let manifest = bundle.join("manifest.ttl");
    read_into(&mut graph, &manifest, 0)?;
    let mut seen: HashSet<PathBuf> = HashSet::from([manifest]);
    let mut pending: Vec<PathBuf> =
        graph.by_subject.values().flatten().filter(|(p, _)| p == SEE_ALSO).filter_map(|(_, o)| o.iri().and_then(iri_path)).collect();
    let mut tag = 1;
    while let Some(file) = pending.pop() {
        if !seen.insert(file.clone()) || !file.starts_with(bundle) || !file.is_file() {
            continue;
        }
        read_into(&mut graph, &file, tag)?;
        tag += 1;
        pending.extend(graph.by_subject.values().flatten().filter(|(p, _)| p == SEE_ALSO).filter_map(|(_, o)| o.iri().and_then(iri_path)));
    }
    Ok(graph)
}

#[derive(Clone, Debug, PartialEq)]
enum PortKind {
    Audio,
    Control,
    Cv,
    Atom,
    Other,
}

#[derive(Clone, Debug)]
struct PortInfo {
    index: u32,
    symbol: String,
    name: String,
    kind: PortKind,
    input: bool,
    optional: bool,
    default: f64,
    min: f64,
    max: f64,
    stepped: bool,
    latency: bool,
    hidden: bool,
}

struct Info {
    uri: String,
    name: String,
    vendor: String,
    binary: PathBuf,
    ports: Vec<PortInfo>,
    required: Vec<String>,
    uis: Vec<(String, String, PathBuf)>,
}

fn lv2(term: &str) -> String {
    format!("{LV2}{term}")
}

fn info(graph: &Graph, uri: &str) -> Result<Info, String> {
    let binary = graph.first(uri, &lv2("binary")).and_then(|n| n.iri()).and_then(iri_path).ok_or("the plugin names no binary")?;
    let name = graph.first(uri, DOAP_NAME).and_then(|n| n.text()).unwrap_or(uri).to_string();
    let vendor =
        graph.first(uri, DOAP_MAINTAINER).and_then(|m| graph.first(&m.key(), FOAF_NAME)).and_then(|n| n.text()).unwrap_or("").to_string();
    let mut ports = Vec::new();
    for port in graph.objects(uri, &lv2("port")) {
        let key = port.key();
        let index = graph.number(&key, &lv2("index")).ok_or("a port without an index")? as u32;
        let is = |kind: &str| graph.has(&key, RDF_TYPE, kind);
        let property = |p: &str| graph.has(&key, &lv2("portProperty"), &lv2(p));
        let kind = if is(&lv2("AudioPort")) {
            PortKind::Audio
        } else if is(&lv2("ControlPort")) {
            PortKind::Control
        } else if is(&lv2("CVPort")) {
            PortKind::Cv
        } else if is(ATOM_PORT) {
            PortKind::Atom
        } else {
            PortKind::Other
        };
        let designation = graph.first(&key, &lv2("designation")).and_then(|n| n.iri()).unwrap_or("").to_string();
        let min = graph.number(&key, &lv2("minimum")).unwrap_or(0.0);
        let max = graph.number(&key, &lv2("maximum")).unwrap_or(1.0);
        ports.push(PortInfo {
            index,
            symbol: graph.first(&key, &lv2("symbol")).and_then(|n| n.text()).unwrap_or("").to_string(),
            name: graph.first(&key, &lv2("name")).and_then(|n| n.text()).unwrap_or("").to_string(),
            kind,
            input: is(&lv2("InputPort")),
            optional: property("connectionOptional"),
            default: graph.number(&key, &lv2("default")).unwrap_or(min).clamp(min.min(max), max.max(min)),
            min,
            max,
            stepped: property("integer") || property("toggled") || property("enumeration"),
            latency: property("reportsLatency") || designation == lv2("latency"),
            hidden: designation == lv2("freeWheeling") || designation == lv2("enabled") || property("notOnGUI"),
        });
    }
    ports.sort_by_key(|p| p.index);
    let required = graph.objects(uri, &lv2("requiredFeature")).filter_map(|n| n.iri()).map(str::to_string).collect();
    let mut uis = Vec::new();
    for ui in graph.objects(uri, &format!("{UI}ui")) {
        let key = ui.key();
        let kind = ["X11UI", "CocoaUI", "WindowsUI"].into_iter().find(|kind| graph.has(&key, RDF_TYPE, &format!("{UI}{kind}")));
        let binary = graph.first(&key, &format!("{UI}binary")).and_then(|n| n.iri()).and_then(iri_path);
        if let (Some(kind), Some(binary)) = (kind, binary) {
            uis.push((key, kind.to_string(), binary));
        }
    }
    Ok(Info { uri: uri.to_string(), name, vendor, binary, ports, required, uis })
}

/// Every plugin a .lv2 bundle describes, as the scan reports them; the library is opened to check each one is there.
pub fn describe(bundle: &Path) -> Result<Vec<Value>, String> {
    let graph = bundle_graph(bundle)?;
    let mut out = Vec::new();
    for uri in graph.subjects_of_type(&lv2("Plugin")) {
        let found = info(&graph, &uri)?;
        let audio_in = found.ports.iter().filter(|p| p.kind == PortKind::Audio && p.input).count();
        let audio_out = found.ports.iter().filter(|p| p.kind == PortKind::Audio && !p.input).count();
        let instrument = graph.has(&uri, RDF_TYPE, &lv2("InstrumentPlugin"));
        let unsupported: Vec<&String> = found.required.iter().filter(|f| !SUPPORTED.contains(&f.as_str())).collect();
        let library = module(&found.binary)?;
        let present = descriptor(&library, &uri).is_some();
        out.push(json!({"format": "lv2", "path": bundle.to_string_lossy(), "uid": uri, "name": found.name, "vendor": found.vendor,
                        "version": "", "effect": audio_in > 0 && audio_out > 0 && !instrument && unsupported.is_empty() && present,
                        "unsupported": unsupported}));
    }
    if out.is_empty() {
        return Err("the bundle describes no plugin".into());
    }
    Ok(out)
}

#[repr(C)]
struct Feature {
    uri: *const c_char,
    data: *mut c_void,
}

#[repr(C)]
struct Descriptor {
    uri: *const c_char,
    instantiate: Option<unsafe extern "C" fn(*const Descriptor, f64, *const c_char, *const *const Feature) -> *mut c_void>,
    connect_port: Option<unsafe extern "C" fn(*mut c_void, u32, *mut c_void)>,
    activate: Option<unsafe extern "C" fn(*mut c_void)>,
    run: Option<unsafe extern "C" fn(*mut c_void, u32)>,
    deactivate: Option<unsafe extern "C" fn(*mut c_void)>,
    cleanup: Option<unsafe extern "C" fn(*mut c_void)>,
    extension_data: Option<unsafe extern "C" fn(*const c_char) -> *const c_void>,
}

type DescriptorFn = unsafe extern "C" fn(u32) -> *const Descriptor;

#[repr(C)]
struct UridMap {
    handle: *mut c_void,
    map: unsafe extern "C" fn(*mut c_void, *const c_char) -> u32,
}

#[repr(C)]
struct UridUnmap {
    handle: *mut c_void,
    unmap: unsafe extern "C" fn(*mut c_void, u32) -> *const c_char,
}

#[repr(C)]
struct OptionEntry {
    context: u32,
    subject: u32,
    key: u32,
    size: u32,
    kind: u32,
    value: *const c_void,
}

#[repr(C)]
struct WorkerSchedule {
    handle: *mut c_void,
    schedule_work: unsafe extern "C" fn(*mut c_void, u32, *const c_void) -> u32,
}

#[repr(C)]
struct WorkerInterface {
    work: Option<unsafe extern "C" fn(*mut c_void, RespondFn, *mut c_void, u32, *const c_void) -> u32>,
    work_response: Option<unsafe extern "C" fn(*mut c_void, u32, *const c_void) -> u32>,
    end_run: Option<unsafe extern "C" fn(*mut c_void) -> u32>,
}

type RespondFn = unsafe extern "C" fn(*mut c_void, u32, *const c_void) -> u32;
type StoreFn = unsafe extern "C" fn(*mut c_void, u32, *const c_void, usize, u32, u32) -> u32;
type RetrieveFn = unsafe extern "C" fn(*mut c_void, u32, *mut usize, *mut u32, *mut u32) -> *const c_void;

#[repr(C)]
struct StateInterface {
    save: Option<unsafe extern "C" fn(*mut c_void, StoreFn, *mut c_void, u32, *const *const Feature) -> u32>,
    restore: Option<unsafe extern "C" fn(*mut c_void, RetrieveFn, *mut c_void, u32, *const *const Feature) -> u32>,
}

#[repr(C)]
struct UiDescriptor {
    uri: *const c_char,
    instantiate: Option<
        unsafe extern "C" fn(
            *const UiDescriptor,
            *const c_char,
            *const c_char,
            WriteFn,
            *mut c_void,
            *mut *mut c_void,
            *const *const Feature,
        ) -> *mut c_void,
    >,
    cleanup: Option<unsafe extern "C" fn(*mut c_void)>,
    port_event: Option<unsafe extern "C" fn(*mut c_void, u32, u32, u32, *const c_void)>,
    extension_data: Option<unsafe extern "C" fn(*const c_char) -> *const c_void>,
}

type WriteFn = unsafe extern "C" fn(*mut c_void, u32, u32, u32, *const c_void);
type UiDescriptorFn = unsafe extern "C" fn(u32) -> *const UiDescriptor;

#[repr(C)]
struct UiResize {
    handle: *mut c_void,
    ui_resize: unsafe extern "C" fn(*mut c_void, i32, i32) -> i32,
}

#[repr(C)]
struct UiIdle {
    idle: Option<unsafe extern "C" fn(*mut c_void) -> i32>,
}

thread_local! {
    static MODULES: RefCell<HashMap<PathBuf, Rc<Library>>> = RefCell::new(HashMap::new());
}

fn module(binary: &Path) -> Result<Rc<Library>, String> {
    if let Some(found) = MODULES.with(|m| m.borrow().get(binary).cloned()) {
        return Ok(found);
    }
    // SAFETY: loading a plugin runs its code; that is the point of this process, and why it is a process of its own.
    let library = Rc::new(unsafe { Library::new(binary) }.map_err(|e| crate::plugin::load_error(binary, &e))?);
    MODULES.with(|m| m.borrow_mut().insert(binary.to_path_buf(), library.clone()));
    Ok(library)
}

fn text(value: *const c_char) -> String {
    if value.is_null() {
        return String::new();
    }
    unsafe { CStr::from_ptr(value) }.to_string_lossy().into_owned()
}

fn descriptor(library: &Library, uri: &str) -> Option<*const Descriptor> {
    let entry = unsafe { library.get::<DescriptorFn>(b"lv2_descriptor\0") }.ok()?;
    (0..4096).map(|index| unsafe { entry(index) }).take_while(|d| !d.is_null()).find(|d| text(unsafe { (**d).uri }) == uri)
}

fn ui_descriptor(library: &Library, uri: &str) -> Option<*const UiDescriptor> {
    let entry = unsafe { library.get::<UiDescriptorFn>(b"lv2ui_descriptor\0") }.ok()?;
    (0..4096).map(|index| unsafe { entry(index) }).take_while(|d| !d.is_null()).find(|d| text(unsafe { (**d).uri }) == uri)
}

/// The URID table and the work the plugin scheduled, which the host's features point into.
#[derive(Default)]
struct HostData {
    uris: RefCell<Vec<CString>>,
    ids: RefCell<HashMap<String, u32>>,
    work: RefCell<Vec<Vec<u8>>>,
    responses: RefCell<Vec<Vec<u8>>>,
    writes: RefCell<Vec<(u32, f32)>>,
    resize: RefCell<Option<(u32, u32)>>,
}

impl HostData {
    fn map(&self, uri: &str) -> u32 {
        if let Some(id) = self.ids.borrow().get(uri) {
            return *id;
        }
        let mut uris = self.uris.borrow_mut();
        uris.push(CString::new(uri).unwrap_or_default());
        let id = uris.len() as u32;
        self.ids.borrow_mut().insert(uri.to_string(), id);
        id
    }
    fn unmap(&self, id: u32) -> Option<String> {
        self.uris.borrow().get(id.checked_sub(1)? as usize).map(|u| u.to_string_lossy().into_owned())
    }
}

unsafe extern "C" fn urid_map(handle: *mut c_void, uri: *const c_char) -> u32 {
    if uri.is_null() {
        return 0;
    }
    (*(handle as *const HostData)).map(&text(uri))
}

unsafe extern "C" fn urid_unmap(handle: *mut c_void, id: u32) -> *const c_char {
    let host = &*(handle as *const HostData);
    host.uris.borrow().get((id as usize).wrapping_sub(1)).map(|u| u.as_ptr()).unwrap_or(ptr::null())
}

unsafe extern "C" fn schedule_work(handle: *mut c_void, size: u32, data: *const c_void) -> u32 {
    let host = &*(handle as *const HostData);
    host.work.borrow_mut().push(std::slice::from_raw_parts(data as *const u8, size as usize).to_vec());
    0
}

unsafe extern "C" fn respond(handle: *mut c_void, size: u32, data: *const c_void) -> u32 {
    let host = &*(handle as *const HostData);
    host.responses.borrow_mut().push(std::slice::from_raw_parts(data as *const u8, size as usize).to_vec());
    0
}

unsafe extern "C" fn ui_write(controller: *mut c_void, port: u32, size: u32, protocol: u32, buffer: *const c_void) {
    if protocol == 0 && size == 4 && !buffer.is_null() {
        let host = &*(controller as *const HostData);
        host.writes.borrow_mut().push((port, *(buffer as *const f32)));
    }
}

unsafe extern "C" fn ui_resize(handle: *mut c_void, width: i32, height: i32) -> i32 {
    let host = &*(handle as *const HostData);
    *host.resize.borrow_mut() = Some((width.max(64) as u32, height.max(48) as u32));
    0
}

/// What a state save stores: one entry per key, kept with the key's and type's URIs so it reads back anywhere.
struct Store<'a> {
    host: &'a HostData,
    entries: Vec<(String, String, u32, Vec<u8>)>,
}

unsafe extern "C" fn state_store(handle: *mut c_void, key: u32, value: *const c_void, size: usize, kind: u32, flags: u32) -> u32 {
    let store = &mut *(handle as *mut Store);
    let (Some(key), Some(kind)) = (store.host.unmap(key), store.host.unmap(kind)) else { return 1 };
    store.entries.push((key, kind, flags, std::slice::from_raw_parts(value as *const u8, size).to_vec()));
    0
}

struct Retrieve {
    entries: HashMap<u32, (u32, u32, Vec<u8>)>,
}

unsafe extern "C" fn state_retrieve(handle: *mut c_void, key: u32, size: *mut usize, kind: *mut u32, flags: *mut u32) -> *const c_void {
    let retrieve = &*(handle as *const Retrieve);
    match retrieve.entries.get(&key) {
        Some((found_kind, found_flags, value)) => {
            *size = value.len();
            *kind = *found_kind;
            *flags = *found_flags;
            value.as_ptr() as *const c_void
        }
        None => ptr::null(),
    }
}

const STATE_MAGIC: &[u8; 4] = b"FCL2";

fn put(out: &mut Vec<u8>, bytes: &[u8]) {
    out.extend_from_slice(&(bytes.len() as u32).to_le_bytes());
    out.extend_from_slice(bytes);
}

fn take<'a>(data: &'a [u8], at: &mut usize) -> Option<&'a [u8]> {
    let size = u32::from_le_bytes(data.get(*at..*at + 4)?.try_into().ok()?) as usize;
    let found = data.get(*at + 4..*at + 4 + size)?;
    *at += 4 + size;
    Some(found)
}

/// 2.36.0: the size of the X11 window an LV2 UI made inside the editor's window, so the editor fits it when the UI
/// never asks through ui:resize (DPF's do not). Read on a connection of its own, with a handler that ignores an
/// error only while it reads, since the UI's window may not have reached the server yet.
#[cfg(all(unix, not(target_os = "macos")))]
fn x11_size(window: u64) -> Option<(u32, u32)> {
    type Handler = unsafe extern "C" fn(*mut c_void, *mut c_void) -> i32;
    unsafe extern "C" fn ignore(_display: *mut c_void, _event: *mut c_void) -> i32 {
        0
    }
    // SAFETY: libX11 is the system's; every call below is a documented Xlib entry point with its own signature.
    unsafe {
        let library = Library::new("libX11.so.6").ok()?;
        let open = library.get::<unsafe extern "C" fn(*const c_char) -> *mut c_void>(b"XOpenDisplay\0").ok()?;
        let close = library.get::<unsafe extern "C" fn(*mut c_void) -> i32>(b"XCloseDisplay\0").ok()?;
        let sync = library.get::<unsafe extern "C" fn(*mut c_void, i32) -> i32>(b"XSync\0").ok()?;
        let handler = library.get::<unsafe extern "C" fn(Option<Handler>) -> Option<Handler>>(b"XSetErrorHandler\0").ok()?;
        type Geometry = unsafe extern "C" fn(*mut c_void, u64, *mut u64, *mut i32, *mut i32, *mut u32, *mut u32, *mut u32, *mut u32) -> i32;
        let geometry = library.get::<Geometry>(b"XGetGeometry\0").ok()?;
        let display = open(ptr::null());
        if display.is_null() {
            return None;
        }
        let before = handler(Some(ignore));
        let (mut root, mut x, mut y, mut width, mut height, mut border, mut depth) = (0u64, 0i32, 0i32, 0u32, 0u32, 0u32, 0u32);
        let found = geometry(display, window, &mut root, &mut x, &mut y, &mut width, &mut height, &mut border, &mut depth);
        sync(display, 0);
        handler(before);
        close(display);
        (found != 0 && width > 1 && height > 1).then_some((width, height))
    }
}

struct Ui {
    handle: *mut c_void,
    descriptor: *const UiDescriptor,
    idle: Option<*const UiIdle>,
}

pub struct Lv2Plugin {
    info: Info,
    descriptor: *const Descriptor,
    instance: *mut c_void,
    host: Box<HostData>,
    controls: Box<[f32]>,
    buffers: Vec<Box<[f32]>>,
    atoms: Vec<(u32, bool, Box<[u64]>)>,
    audio_in: Vec<usize>,
    audio_out: Vec<usize>,
    block: usize,
    _names: Vec<CString>,
    _options: Box<[OptionEntry]>,
    _option_values: Box<[i32; 4]>,
    _rate_value: Box<f32>,
    features: Vec<Feature>,
    feature_list: Vec<*const Feature>,
    _feature_data: (Box<UridMap>, Box<UridUnmap>, Box<WorkerSchedule>),
    worker: Option<*const WorkerInterface>,
    active: bool,
    ui: Option<Ui>,
    ui_kind: Option<(String, String, PathBuf)>,
    _ui_features: Vec<Feature>,
    _ui_resize: Option<Box<UiResize>>,
}

impl Lv2Plugin {
    pub fn load(bundle: &Path, uri: &str, rate: f64, block: u32) -> Result<Lv2Plugin, String> {
        let graph = bundle_graph(bundle)?;
        let info = info(&graph, uri)?;
        if let Some(missing) = info.required.iter().find(|f| !SUPPORTED.contains(&f.as_str())) {
            return Err(format!("the plugin needs a feature this host does not offer: {missing}"));
        }
        let library = module(&info.binary)?;
        let descriptor = descriptor(&library, uri).ok_or("the library does not hold this plugin")?;
        let block = block as usize;
        let host = Box::new(HostData::default());
        let handle = &*host as *const HostData as *mut c_void;
        let map = Box::new(UridMap { handle, map: urid_map });
        let unmap = Box::new(UridUnmap { handle, unmap: urid_unmap });
        let schedule = Box::new(WorkerSchedule { handle, schedule_work });
        let option_values = Box::new([block as i32, block as i32, block as i32, 65536]);
        let rate_value = Box::new(rate as f32);
        let int = host.map(ATOM_INT);
        let float = host.map(ATOM_FLOAT);
        let entry = |key: &str, kind: u32, size: u32, value: *const c_void| OptionEntry {
            context: 0,
            subject: 0,
            key: host.map(key),
            size,
            kind,
            value,
        };
        let options: Box<[OptionEntry]> = vec![
            entry(&format!("{BUF_SIZE}maxBlockLength"), int, 4, &option_values[0] as *const i32 as *const c_void),
            entry(&format!("{BUF_SIZE}minBlockLength"), int, 4, &option_values[1] as *const i32 as *const c_void),
            entry(&format!("{BUF_SIZE}nominalBlockLength"), int, 4, &option_values[2] as *const i32 as *const c_void),
            entry(&format!("{BUF_SIZE}sequenceSize"), int, 4, &option_values[3] as *const i32 as *const c_void),
            entry(SAMPLE_RATE, float, 4, &*rate_value as *const f32 as *const c_void),
            OptionEntry { context: 0, subject: 0, key: 0, size: 0, kind: 0, value: ptr::null() },
        ]
        .into_boxed_slice();
        let uris: Vec<CString> = SUPPORTED.iter().map(|u| CString::new(*u).unwrap()).collect();
        let mut features: Vec<Feature> = Vec::with_capacity(uris.len());
        for uri in &uris {
            let text = uri.to_str().unwrap_or("");
            let data: *mut c_void = match text {
                URID_MAP => &*map as *const UridMap as *mut c_void,
                URID_UNMAP => &*unmap as *const UridUnmap as *mut c_void,
                WORKER_SCHEDULE => &*schedule as *const WorkerSchedule as *mut c_void,
                OPTIONS => options.as_ptr() as *mut c_void,
                _ => ptr::null_mut(),
            };
            features.push(Feature { uri: uri.as_ptr(), data });
        }
        // the list points into `features`, which is not grown again
        let mut feature_list: Vec<*const Feature> = features.iter().map(|f| f as *const Feature).collect();
        feature_list.push(ptr::null());
        let bundle_text = CString::new(format!("{}/", bundle.to_string_lossy().trim_end_matches('/'))).map_err(|e| e.to_string())?;
        let instantiate = unsafe { (*descriptor).instantiate }.ok_or("the plugin cannot be instantiated")?;
        let instance = unsafe { instantiate(descriptor, rate, bundle_text.as_ptr(), feature_list.as_ptr()) };
        if instance.is_null() {
            return Err("the plugin refused to start".into());
        }
        let size = info.ports.iter().map(|p| p.index as usize + 1).max().unwrap_or(0);
        let mut controls = vec![0f32; size].into_boxed_slice();
        for port in &info.ports {
            controls[port.index as usize] = port.default as f32;
        }
        let mut plugin = Lv2Plugin {
            info,
            descriptor,
            instance,
            host,
            controls,
            buffers: Vec::new(),
            atoms: Vec::new(),
            audio_in: Vec::new(),
            audio_out: Vec::new(),
            block,
            _names: Vec::new(),
            _options: options,
            _option_values: option_values,
            _rate_value: rate_value,
            features,
            feature_list,
            _feature_data: (map, unmap, schedule),
            worker: None,
            active: false,
            ui: None,
            ui_kind: None,
            _ui_features: Vec::new(),
            _ui_resize: None,
        };
        // the feature URIs live as long as the instance; moving the list leaves the strings where they are
        plugin._names = uris;
        plugin.connect()?;
        plugin.worker = plugin.extension::<WorkerInterface>(WORKER_INTERFACE);
        plugin.activate();
        Ok(plugin)
    }

    fn extension<T>(&self, uri: &str) -> Option<*const T> {
        let get = unsafe { (*self.descriptor).extension_data }?;
        let uri = CString::new(uri).ok()?;
        let found = unsafe { get(uri.as_ptr()) } as *const T;
        (!found.is_null()).then_some(found)
    }

    fn connect(&mut self) -> Result<(), String> {
        let connect = unsafe { (*self.descriptor).connect_port }.ok_or("the plugin has no connect_port")?;
        for port in self.info.ports.clone() {
            let target: *mut c_void = match port.kind {
                PortKind::Control => &mut self.controls[port.index as usize] as *mut f32 as *mut c_void,
                PortKind::Audio | PortKind::Cv => {
                    let mut buffer = vec![0f32; self.block].into_boxed_slice();
                    let target = buffer.as_mut_ptr() as *mut c_void;
                    if port.kind == PortKind::Audio {
                        if port.input {
                            self.audio_in.push(self.buffers.len());
                        } else {
                            self.audio_out.push(self.buffers.len());
                        }
                    }
                    self.buffers.push(buffer);
                    target
                }
                PortKind::Atom => {
                    let mut buffer = vec![0u64; 8192].into_boxed_slice();
                    let target = buffer.as_mut_ptr() as *mut c_void;
                    self.atoms.push((port.index, port.input, buffer));
                    target
                }
                PortKind::Other if port.optional => ptr::null_mut(),
                PortKind::Other => return Err(format!("the port {} is of a kind this host does not know", port.symbol)),
            };
            unsafe { connect(self.instance, port.index, target) };
        }
        Ok(())
    }

    fn activate(&mut self) {
        if !self.active {
            if let Some(activate) = unsafe { (*self.descriptor).activate } {
                unsafe { activate(self.instance) };
            }
            self.active = true;
        }
    }

    fn prepare_atoms(&mut self) {
        let sequence = self.host.map(ATOM_SEQUENCE);
        let chunk = self.host.map(ATOM_CHUNK);
        for (_, input, buffer) in &mut self.atoms {
            let words = buffer.as_mut_ptr() as *mut u32;
            let capacity = (buffer.len() * 8) as u32;
            unsafe {
                if *input {
                    *words = 8;
                    *words.add(1) = sequence;
                    *words.add(2) = 0;
                    *words.add(3) = 0;
                } else {
                    *words = capacity - 8;
                    *words.add(1) = chunk;
                }
            }
        }
    }

    fn run_work(&mut self) {
        let Some(worker) = self.worker else {
            self.host.work.borrow_mut().clear();
            return;
        };
        let handle = &*self.host as *const HostData as *mut c_void;
        loop {
            let jobs: Vec<Vec<u8>> = self.host.work.borrow_mut().drain(..).collect();
            if jobs.is_empty() {
                break;
            }
            for job in jobs {
                if let Some(work) = unsafe { (*worker).work } {
                    unsafe { work(self.instance, respond, handle, job.len() as u32, job.as_ptr() as *const c_void) };
                }
            }
            let answers: Vec<Vec<u8>> = self.host.responses.borrow_mut().drain(..).collect();
            for answer in answers {
                if let Some(work_response) = unsafe { (*worker).work_response } {
                    unsafe { work_response(self.instance, answer.len() as u32, answer.as_ptr() as *const c_void) };
                }
            }
            if let Some(end_run) = unsafe { (*worker).end_run } {
                unsafe { end_run(self.instance) };
            }
        }
    }

    fn run(&mut self, frames: usize) {
        self.prepare_atoms();
        if let Some(run) = unsafe { (*self.descriptor).run } {
            unsafe { run(self.instance, frames as u32) };
        }
        self.run_work();
    }

    fn param_ports(&self) -> impl Iterator<Item = &PortInfo> {
        self.info.ports.iter().filter(|p| p.kind == PortKind::Control && p.input && !p.hidden)
    }

    fn apply_writes(&mut self) {
        let writes: Vec<(u32, f32)> = self.host.writes.borrow_mut().drain(..).collect();
        for (port, value) in writes {
            if self.info.ports.iter().any(|p| p.index == port && p.kind == PortKind::Control && p.input) {
                self.controls[port as usize] = value;
            }
        }
    }
}

impl Plugin for Lv2Plugin {
    fn name(&self) -> String {
        self.info.name.clone()
    }

    fn params(&mut self) -> Vec<Param> {
        self.apply_writes();
        self.param_ports()
            .map(|p| Param {
                id: p.index,
                name: if p.name.is_empty() { p.symbol.clone() } else { p.name.clone() },
                min: p.min,
                max: p.max,
                default: p.default,
                value: self.controls[p.index as usize] as f64,
                stepped: p.stepped,
            })
            .collect()
    }

    fn set_params(&mut self, values: &[(u32, f64)]) {
        for (id, value) in values {
            let found = self.param_ports().find(|p| p.index == *id).cloned();
            if let Some(port) = found {
                self.controls[port.index as usize] = value.clamp(port.min.min(port.max), port.max.max(port.min)) as f32;
            }
        }
    }

    fn latency(&mut self) -> u32 {
        let Some(port) = self.info.ports.iter().find(|p| p.latency && p.kind == PortKind::Control && !p.input).map(|p| p.index) else {
            return 0;
        };
        // the latency port is written when the plugin runs, so it runs once on silence and starts again clean
        for &at in self.audio_in.clone().iter() {
            self.buffers[at].fill(0.0);
        }
        self.run(self.block);
        let latency = self.controls[port as usize].max(0.0).round() as u32;
        if let (Some(deactivate), Some(activate)) = unsafe { ((*self.descriptor).deactivate, (*self.descriptor).activate) } {
            unsafe {
                deactivate(self.instance);
                activate(self.instance);
            }
        }
        latency
    }

    fn process(&mut self, input: &[Vec<f32>; 2], output: &mut [Vec<f32>; 2], frames: usize) {
        self.apply_writes();
        let block = self.block;
        let ins = self.audio_in.clone();
        let outs = self.audio_out.clone();
        // every run is a whole block (fixed and power-of-two block lengths are honoured); a short last block is padded
        for (number, &at) in ins.iter().enumerate() {
            let buffer = &mut self.buffers[at];
            buffer.fill(0.0);
            if ins.len() == 1 {
                for i in 0..frames {
                    buffer[i] = (input[0][i] + input[1][i]) * 0.5;
                }
            } else if number < 2 {
                buffer[..frames].copy_from_slice(&input[number][..frames]);
            }
        }
        self.run(block);
        for (channel, out) in output.iter_mut().enumerate() {
            match outs.get(channel.min(outs.len().saturating_sub(1))) {
                Some(&at) => out[..frames].copy_from_slice(&self.buffers[at][..frames]),
                None => out[..frames].fill(0.0),
            }
        }
    }

    fn save_state(&mut self) -> Option<Vec<u8>> {
        let state = self.extension::<StateInterface>(STATE_INTERFACE)?;
        let save = unsafe { (*state).save }?;
        let mut store = Store { host: &self.host, entries: Vec::new() };
        let status =
            unsafe { save(self.instance, state_store, &mut store as *mut Store as *mut c_void, 1 | 2, self.feature_list.as_ptr()) };
        if status != 0 {
            return None;
        }
        let mut out = STATE_MAGIC.to_vec();
        out.extend_from_slice(&(store.entries.len() as u32).to_le_bytes());
        for (key, kind, flags, value) in &store.entries {
            put(&mut out, key.as_bytes());
            put(&mut out, kind.as_bytes());
            out.extend_from_slice(&flags.to_le_bytes());
            put(&mut out, value);
        }
        Some(out)
    }

    fn load_state(&mut self, data: &[u8]) -> bool {
        let Some(state) = self.extension::<StateInterface>(STATE_INTERFACE) else { return false };
        let Some(restore) = (unsafe { (*state).restore }) else { return false };
        if data.get(..4) != Some(STATE_MAGIC.as_slice()) {
            return false;
        }
        let mut at = 8;
        let count = data.get(4..8).and_then(|b| b.try_into().ok()).map(u32::from_le_bytes).unwrap_or(0);
        let mut entries = HashMap::new();
        for _ in 0..count {
            let (Some(key), Some(kind)) = (take(data, &mut at), take(data, &mut at)) else { return false };
            let Some(flags) = data.get(at..at + 4).and_then(|b| b.try_into().ok()).map(u32::from_le_bytes) else { return false };
            at += 4;
            let Some(value) = take(data, &mut at) else { return false };
            let key = self.host.map(&String::from_utf8_lossy(key));
            let kind = self.host.map(&String::from_utf8_lossy(kind));
            entries.insert(key, (kind, flags, value.to_vec()));
        }
        let retrieve = Retrieve { entries };
        let status = unsafe {
            restore(self.instance, state_retrieve, &retrieve as *const Retrieve as *mut c_void, 1 | 2, self.feature_list.as_ptr())
        };
        self.run_work();
        status == 0
    }

    fn editor_size(&mut self) -> Option<(u32, u32)> {
        let wanted = if cfg!(target_os = "macos") {
            "CocoaUI"
        } else if cfg!(windows) {
            "WindowsUI"
        } else {
            "X11UI"
        };
        let found = self.info.uis.iter().find(|(_, kind, _)| kind == wanted)?.clone();
        self.ui_kind = Some(found);
        Some((640, 400))
    }

    fn open_editor(&mut self, parent: Parent, _runloop: &RunLoop) -> bool {
        let Some((uri, _, binary)) = self.ui_kind.clone() else { return false };
        let Ok(library) = module(&binary) else { return false };
        let Some(descriptor) = ui_descriptor(&library, &uri) else { return false };
        let Some(instantiate) = (unsafe { (*descriptor).instantiate }) else { return false };
        let parent_data = match parent {
            Parent::X11(window) => window as usize as *mut c_void,
            Parent::Cocoa(view) => view,
            Parent::Win32(hwnd) => hwnd,
        };
        let handle = &*self.host as *const HostData as *mut c_void;
        let resize = Box::new(UiResize { handle, ui_resize });
        // 2.36.0: ui:idleInterface is offered as a feature too (its data is null), which is how a UI learns the host
        // calls its idle; a UI that does not see it may wait for events that never come and stay blank
        let names: Vec<CString> = [format!("{UI}parent"), format!("{UI}resize"), INSTANCE_ACCESS.to_string(), format!("{UI}idleInterface")]
            .into_iter()
            .map(|u| CString::new(u).unwrap())
            .collect();
        let ui_features = vec![
            Feature { uri: names[0].as_ptr(), data: parent_data },
            Feature { uri: names[1].as_ptr(), data: &*resize as *const UiResize as *mut c_void },
            Feature { uri: names[2].as_ptr(), data: self.instance },
            Feature { uri: names[3].as_ptr(), data: ptr::null_mut() },
        ];
        self._names.extend(names);
        let mut list: Vec<*const Feature> = self.features.iter().chain(ui_features.iter()).map(|f| f as *const Feature).collect();
        list.push(ptr::null());
        let plugin_uri = CString::new(self.info.uri.clone()).unwrap_or_default();
        let bundle = binary.parent().map(|p| format!("{}/", p.to_string_lossy())).unwrap_or_default();
        let bundle = CString::new(bundle).unwrap_or_default();
        let mut widget: *mut c_void = ptr::null_mut();
        let ui = unsafe { instantiate(descriptor, plugin_uri.as_ptr(), bundle.as_ptr(), ui_write, handle, &mut widget, list.as_ptr()) };
        if ui.is_null() {
            return false;
        }
        let idle = unsafe { (*descriptor).extension_data }
            .map(|get| unsafe { get(CString::new(format!("{UI}idleInterface")).unwrap().as_ptr()) } as *const UiIdle)
            .filter(|p| !p.is_null());
        if let Some(port_event) = unsafe { (*descriptor).port_event } {
            for port in self.info.ports.iter().filter(|p| p.kind == PortKind::Control) {
                let value = self.controls[port.index as usize];
                unsafe { port_event(ui, port.index, 4, 0, &value as *const f32 as *const c_void) };
            }
        }
        #[cfg(all(unix, not(target_os = "macos")))]
        if let Parent::X11(_) = parent {
            if !widget.is_null() && self.host.resize.borrow().is_none() {
                if let Some(size) = x11_size(widget as usize as u64) {
                    *self.host.resize.borrow_mut() = Some(size);
                }
            }
        }
        self._ui_features = ui_features;
        self._ui_resize = Some(resize);
        self.ui = Some(Ui { handle: ui, descriptor, idle });
        true
    }

    fn editor_resized(&mut self, _width: u32, _height: u32) {}

    fn take_resize(&mut self) -> Option<(u32, u32)> {
        self.host.resize.borrow_mut().take()
    }

    fn close_editor(&mut self) {
        if let Some(ui) = self.ui.take() {
            if let Some(cleanup) = unsafe { (*ui.descriptor).cleanup } {
                unsafe { cleanup(ui.handle) };
            }
        }
    }

    fn idle(&mut self) {
        self.apply_writes();
        if let Some(ui) = &self.ui {
            if let Some(idle) = ui.idle.and_then(|i| unsafe { (*i).idle }) {
                unsafe { idle(ui.handle) };
            }
        }
    }
}

impl Drop for Lv2Plugin {
    fn drop(&mut self) {
        self.close_editor();
        unsafe {
            if self.active {
                if let Some(deactivate) = (*self.descriptor).deactivate {
                    deactivate(self.instance);
                }
            }
            if let Some(cleanup) = (*self.descriptor).cleanup {
                cleanup(self.instance);
            }
        }
    }
}
