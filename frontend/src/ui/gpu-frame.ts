/// <reference types="@webgpu/types" />
// Android only (C5, W7): the engine's frame executor in the window's WebGPU (backend/app/window_gpu.py). The engine
// records a frame (uploads, its WGSL passes, copies, the blend and the pack) and the window runs it with the same
// semantics as the desktop's executor: one bind layout (0 read, 1 write, 2 params, 3 aux, 4 held), one command buffer,
// a dispatch of ceil(w/16) by ceil(h/16), one readback. The kernels are the engine's own WGSL, sent once and kept here by
// hash. Without WebGPU the window says so and the engine renders on its CPU path. Loaded only on Android.

type Step =
  | { kind: "upload"; picture: number; width: number; height: number; kernel: string; data: number }
  | { kind: "pass"; kernel: string; src: number; dst: number; held: number; width: number; height: number; params: number[]; aux: number | null }
  | { kind: "copy"; source: number; target: number; bytes: number }
  | { kind: "clear"; picture: number; bytes: number }
  | { kind: "download"; picture: number; kernel: string; width: number; height: number; bytes: number; held: number; params: number[] };
type Job = { id: string; pictureBytes: number; pictures: number; sources: Record<string, string>; steps: Step[]; blobs: Array<[number, number]> };

const STORAGE = 0x80, COPY_SRC = 0x04, COPY_DST = 0x08, MAP_READ = 0x01, COMPUTE = 0x4, READ = 0x1;

const headers = (): Record<string, string> => ({ "Content-Type": "application/octet-stream" });

class Executor {
  private pictures: GPUBuffer[] = [];
  private size = 0;
  private readonly pipelines = new Map<string, GPUComputePipeline>();
  private readonly sources = new Map<string, string>();
  private readonly layout: GPUBindGroupLayout;
  private readonly pipelineLayout: GPUPipelineLayout;

  constructor(private readonly device: GPUDevice) {
    const entry = (binding: number): GPUBindGroupLayoutEntry => ({ binding, visibility: COMPUTE, buffer: { type: binding === 1 ? "storage" : "read-only-storage" } });
    this.layout = device.createBindGroupLayout({ entries: [0, 1, 2, 3, 4].map(entry) });
    this.pipelineLayout = device.createPipelineLayout({ bindGroupLayouts: [this.layout] });
  }

  private ensure(bytes: number, count: number): void {
    if (bytes <= this.size && count <= this.pictures.length) return;
    for (const picture of this.pictures) picture.destroy();
    this.size = Math.max(16, bytes);
    this.pictures = Array.from({ length: count }, () => this.device.createBuffer({ size: this.size, usage: STORAGE | COPY_SRC | COPY_DST }));
  }

  private data(bytes: Uint8Array): GPUBuffer {
    const padded = Math.max(16, Math.ceil(bytes.byteLength / 4) * 4);
    const buffer = this.device.createBuffer({ size: padded, usage: STORAGE, mappedAtCreation: true });
    new Uint8Array(buffer.getMappedRange()).set(bytes);
    buffer.unmap();
    return buffer;
  }

  private params(values: number[]): GPUBuffer {
    const padded = new Float32Array(Math.max(32, values.length));
    padded.set(values);
    return this.data(new Uint8Array(padded.buffer));
  }

  private async pipeline(hash: string): Promise<GPUComputePipeline> {
    let made = this.pipelines.get(hash);
    if (!made) {
      const code = this.sources.get(hash);
      if (code === undefined) throw new Error(`kernel ${hash} was never sent`);
      const module = this.device.createShaderModule({ code });
      made = await this.device.createComputePipelineAsync({ layout: this.pipelineLayout, compute: { module, entryPoint: "main" } });
      this.pipelines.set(hash, made);
    }
    return made;
  }

  private dispatch(encoder: GPUCommandEncoder, pipeline: GPUComputePipeline, bindings: GPUBuffer[], width: number, height: number): void {
    const group = this.device.createBindGroup({ layout: this.layout, entries: bindings.map((buffer, binding) => ({ binding, resource: { buffer } })) });
    const step = encoder.beginComputePass();
    step.setPipeline(pipeline);
    step.setBindGroup(0, group);
    step.dispatchWorkgroups(Math.ceil(width / 16), Math.ceil(height / 16));
    step.end();
  }

  async run(job: Job, body: Uint8Array, start: number): Promise<Uint8Array> {
    for (const [hash, code] of Object.entries(job.sources)) this.sources.set(hash, code);
    this.ensure(job.pictureBytes, job.pictures);
    const blob = (index: number) => body.subarray(start + job.blobs[index][0], start + job.blobs[index][0] + job.blobs[index][1]);
    const pipelines = new Map<string, GPUComputePipeline>();
    for (const step of job.steps) if ("kernel" in step && !pipelines.has(step.kernel)) pipelines.set(step.kernel, await this.pipeline(step.kernel));
    const temporary: GPUBuffer[] = [];
    const hold = (buffer: GPUBuffer) => { temporary.push(buffer); return buffer; };
    this.device.pushErrorScope("validation");
    const encoder = this.device.createCommandEncoder();
    let readback: { buffer: GPUBuffer; bytes: number } | null = null;
    for (const step of job.steps) {
      if (step.kind === "upload") {
        const other = step.picture === 0 ? 1 : 0;
        this.dispatch(encoder, pipelines.get(step.kernel)!, [this.pictures[other], this.pictures[step.picture], hold(this.params([step.width, step.height])), hold(this.data(blob(step.data))), this.pictures[other]], step.width, step.height);
      } else if (step.kind === "pass") {
        const aux = hold(step.aux === null ? this.data(new Uint8Array(16)) : this.data(blob(step.aux)));
        this.dispatch(encoder, pipelines.get(step.kernel)!, [this.pictures[step.src], this.pictures[step.dst], hold(this.params([step.width, step.height, ...step.params])), aux, this.pictures[step.held]], step.width, step.height);
      } else if (step.kind === "clear") {
        encoder.clearBuffer(this.pictures[step.picture], 0, Math.min(this.size, Math.ceil(step.bytes / 4) * 4));
      } else if (step.kind === "copy") {
        encoder.copyBufferToBuffer(this.pictures[step.source], 0, this.pictures[step.target], 0, step.bytes);
      } else {
        const size = Math.max(16, Math.ceil(step.bytes / 4) * 4);
        const packed = hold(this.device.createBuffer({ size, usage: STORAGE | COPY_SRC }));
        const params = hold(this.params([step.width, step.height, ...step.params]));
        this.dispatch(encoder, pipelines.get(step.kernel)!, [this.pictures[step.picture], packed, params, params, this.pictures[step.held]], step.width, step.height);
        const read = hold(this.device.createBuffer({ size, usage: MAP_READ | COPY_DST }));
        encoder.copyBufferToBuffer(packed, 0, read, 0, size);
        readback = { buffer: read, bytes: step.bytes };
      }
    }
    this.device.queue.submit([encoder.finish()]);
    const failed = await this.device.popErrorScope();
    try {
      if (failed) throw new Error(failed.message);
      if (!readback) return new Uint8Array(0);
      await readback.buffer.mapAsync(READ);
      const out = new Uint8Array(readback.buffer.getMappedRange().slice(0, readback.bytes));
      readback.buffer.unmap();
      return out;
    } finally {
      for (const buffer of temporary) buffer.destroy();
    }
  }
}

async function device(): Promise<{ device: GPUDevice; adapter: string; fallback: boolean } | null> {
  const gpu = (navigator as Navigator & { gpu?: GPU }).gpu;
  const adapter = gpu ? await gpu.requestAdapter({ powerPreference: "high-performance" }).catch(() => null) : null;
  if (!adapter) return null;
  const limits = adapter.limits;
  const made = await adapter.requestDevice({ requiredLimits: { maxStorageBufferBindingSize: limits.maxStorageBufferBindingSize, maxBufferSize: limits.maxBufferSize } }).catch(() => null);
  if (!made) return null;
  const info = (adapter as GPUAdapter & { info?: { description?: string; vendor?: string; architecture?: string; isFallbackAdapter?: boolean } }).info;
  const name = [info?.vendor, info?.architecture, info?.description].filter(Boolean).join(" ") || "WebGPU";
  return { device: made, adapter: name, fallback: info?.isFallbackAdapter === true };
}

/** Says what the window has, then runs the engine's frames for as long as the window is open. */
export async function serveFrames(): Promise<void> {
  let session = crypto.randomUUID();
  const found = await device();
  const say = () => fetch("/api/gpu/hello", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ webgpu: !!found, adapter: found?.adapter ?? "", fallback: found?.fallback ?? false, session }) });
  await say().catch(() => undefined);
  if (!found) return;
  let executor = new Executor(found.device);
  void found.device.lost.then(() => void say().catch(() => undefined));
  for (;;) {
    let reply: Response;
    try {
      reply = await fetch("/api/gpu/next?wait=25", { method: "POST" });
    } catch {
      await new Promise((resolve) => setTimeout(resolve, 3000));
      continue;
    }
    if (reply.status !== 200) {
      if (reply.status !== 204) await new Promise((resolve) => setTimeout(resolve, 3000));
      continue;
    }
    const body = new Uint8Array(await reply.arrayBuffer());
    const length = new DataView(body.buffer, body.byteOffset, 4).getUint32(0, true);
    const job = JSON.parse(new TextDecoder().decode(body.subarray(4, 4 + length))) as Job;
    try {
      const out = await executor.run(job, body, 4 + length);
      await fetch(`/api/gpu/${job.id}`, { method: "POST", headers: headers(), body: new Blob([out as Uint8Array<ArrayBuffer>]) });
    } catch (error) {
      executor = new Executor(found.device);
      session = crypto.randomUUID();
      await say().catch(() => undefined);
      const reason = error instanceof Error ? error.message : String(error);
      await fetch(`/api/gpu/${job.id}?error=${encodeURIComponent(reason.slice(0, 280) || "failed")}`, { method: "POST", headers: headers(), body: new Uint8Array(0) }).catch(() => undefined);
    }
  }
}
