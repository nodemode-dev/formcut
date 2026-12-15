import { api } from "../engine/api";

// Android only (C5, lesson 8c): the engine there has no ONNX Runtime, so it hands each model run to the window
// (backend/app/window_infer.py). This runs the same .onnx file with onnxruntime-web (MIT), loaded the first time a
// model runs: WebGPU where the WebView offers an adapter, else WebAssembly. The desktop never loads this module.

type Tensor = { dtype: string; shape: number[]; data: string };
type Job = { id: string; kind: "open" | "run"; model: string; feeds: Record<string, Tensor>; outputs: string[] | null };
type Ort = typeof import("onnxruntime-web/webgpu");

const ARRAYS: Record<string, { new (buffer: ArrayBuffer): ArrayLike<number | bigint> & { buffer: ArrayBuffer } }> = {
  float32: Float32Array, float64: Float64Array, int32: Int32Array, int64: BigInt64Array, uint8: Uint8Array, int8: Int8Array, uint16: Uint16Array, int16: Int16Array, bool: Uint8Array,
};
const ORT_TYPES: Record<string, string> = { float32: "float32", float64: "float64", int32: "int32", int64: "int64", uint8: "uint8", int8: "int8", uint16: "uint16", int16: "int16", bool: "bool" };
const sessions = new Map<string, Promise<import("onnxruntime-web/webgpu").InferenceSession>>();
let runtime: Promise<Ort> | null = null;
let providers: string[] | null = null;

function bytes(text: string): ArrayBuffer {
  const raw = atob(text);
  const out = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
  return out.buffer;
}

function text(buffer: ArrayBufferLike, offset: number, length: number): string {
  const view = new Uint8Array(buffer, offset, length);
  let out = "";
  for (let i = 0; i < view.length; i += 0x8000) out += String.fromCharCode(...view.subarray(i, i + 0x8000));
  return btoa(out);
}

async function ort(): Promise<Ort> {
  runtime ??= Promise.all([
    import("onnxruntime-web/webgpu"),
    import("onnxruntime-web/ort-wasm-simd-threaded.jsep.mjs?url"),
    import("onnxruntime-web/ort-wasm-simd-threaded.jsep.wasm?url"),
  ]).then(([module, script, binary]) => {
    module.env.wasm.wasmPaths = { mjs: script.default, wasm: binary.default };
    module.env.wasm.numThreads = 1;
    return module;
  });
  return runtime;
}

async function session(key: string) {
  let open = sessions.get(key);
  if (!open) {
    open = (async () => {
      const module = await ort();
      const model = new Uint8Array(await (await fetch(`/api/infer/model/${encodeURIComponent(key)}`)).arrayBuffer());
      providers ??= (navigator as Navigator & { gpu?: { requestAdapter(): Promise<unknown> } }).gpu
        ? await (navigator as Navigator & { gpu: { requestAdapter(): Promise<unknown> } }).gpu.requestAdapter().then((adapter) => (adapter ? ["webgpu", "wasm"] : ["wasm"]), () => ["wasm"])
        : ["wasm"];
      return module.InferenceSession.create(model, { executionProviders: providers });
    })();
    sessions.set(key, open);
    open.catch(() => sessions.delete(key));
  }
  return open;
}

async function work(job: Job): Promise<Record<string, unknown>> {
  const opened = await session(job.model);
  if (job.kind === "open") {
    return { names: [...opened.inputNames.map((name) => ({ name, io: "input" })), ...opened.outputNames.map((name) => ({ name, io: "output" }))] };
  }
  const module = await ort();
  const feeds: Record<string, InstanceType<Ort["Tensor"]>> = {};
  for (const [name, told] of Object.entries(job.feeds)) {
    const Kind = ARRAYS[told.dtype];
    if (!Kind) throw new Error(`a ${told.dtype} input is not supported here`);
    feeds[name] = new module.Tensor(ORT_TYPES[told.dtype] as "float32", new Kind(bytes(told.data)) as unknown as Float32Array, told.shape);
  }
  const results = await opened.run(feeds, job.outputs ?? opened.outputNames);
  const outputs: Record<string, Tensor> = {};
  for (const [name, tensor] of Object.entries(results)) {
    const data = tensor.data as unknown as ArrayBufferView;
    outputs[name] = { dtype: tensor.type === "bool" ? "bool" : tensor.type, shape: [...tensor.dims], data: text(data.buffer, data.byteOffset, data.byteLength) };
  }
  return { outputs };
}

/** Takes the engine's model runs for as long as the window is open. */
export async function serveModelRuns(): Promise<void> {
  for (;;) {
    let job: Job | null = null;
    try {
      job = (await api("/api/infer/next?wait=25", {}) as { job: Job | null }).job;
    } catch {
      await new Promise((resolve) => setTimeout(resolve, 3000));
      continue;
    }
    if (!job) continue;
    const answer = await work(job).catch((error: unknown) => ({ error: error instanceof Error ? error.message : String(error) }));
    await api(`/api/infer/${job.id}`, answer).catch(() => undefined);
  }
}
