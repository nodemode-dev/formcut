export type ScopeMode = "waveform" | "parade" | "vectorscope" | "histogram";
export const SCOPE_MODES: ScopeMode[] = ["waveform", "parade", "vectorscope", "histogram"];

/** Draws one scope of the picture on `source` into `scope`, sampling through `sampler` (a small offscreen canvas). */
export function drawScope(scope: HTMLCanvasElement, source: HTMLCanvasElement | null, sampler: HTMLCanvasElement, mode: ScopeMode): void {
  const sctx = sampler.getContext("2d", { willReadFrequently: true });
  const ctx = scope.getContext("2d");
  if (!source || !sctx || !ctx || !source.width) return;
  sctx.drawImage(source, 0, 0, sampler.width, sampler.height);
  const pixels = sctx.getImageData(0, 0, sampler.width, sampler.height).data;
  const w = scope.width;
  const h = scope.height;
  const out = ctx.createImageData(w, h);
  const add = (x: number, y: number, r: number, g: number, b: number) => {
    if (x < 0 || y < 0 || x >= w || y >= h) return;
    const i = (Math.floor(y) * w + Math.floor(x)) * 4;
    out.data[i] = Math.min(255, out.data[i] + r);
    out.data[i + 1] = Math.min(255, out.data[i + 1] + g);
    out.data[i + 2] = Math.min(255, out.data[i + 2] + b);
    out.data[i + 3] = 255;
  };
  const sw = sampler.width;
  for (let i = 0; i < pixels.length; i += 4) {
    const r = pixels[i] / 255;
    const g = pixels[i + 1] / 255;
    const b = pixels[i + 2] / 255;
    const column = (i / 4) % sw;
    const luma = 0.2126 * r + 0.7152 * g + 0.0722 * b;
    if (mode === "waveform") add((column / sw) * w, (1 - luma) * (h - 1), 22, 34, 22);
    else if (mode === "parade") {
      const third = w / 3;
      add((column / sw) * third, (1 - r) * (h - 1), 48, 10, 10);
      add(third + (column / sw) * third, (1 - g) * (h - 1), 10, 48, 10);
      add(2 * third + (column / sw) * third, (1 - b) * (h - 1), 12, 12, 52);
    } else if (mode === "vectorscope") {
      const cb = (b - luma) / 1.8556;
      const cr = (r - luma) / 1.5748;
      add(w / 2 + cb * h * 1.6, h / 2 - cr * h * 1.6, 30, 34, 30);
    }
  }
  if (mode === "histogram") {
    const counts = [new Uint32Array(256), new Uint32Array(256), new Uint32Array(256)];
    for (let i = 0; i < pixels.length; i += 4) for (let c = 0; c < 3; c++) counts[c][pixels[i + c]]++;
    const peak = Math.max(1, ...counts.flatMap((row) => Array.from(row.subarray(2, 254))));
    counts.forEach((row, c) => {
      for (let v = 0; v < 256; v++) {
        const x = (v / 255) * (w - 1);
        const top = h - Math.min(h, (row[v] / peak) * h);
        for (let y = h - 1; y >= top; y--) add(x, y, c === 0 ? 90 : 0, c === 1 ? 90 : 0, c === 2 ? 110 : 0);
      }
    });
  }
  ctx.putImageData(out, 0, 0);
  ctx.strokeStyle = "rgba(255, 255, 255, 0.14)";
  ctx.lineWidth = 1;
  ctx.beginPath();
  if (mode === "vectorscope") {
    ctx.arc(w / 2, h / 2, h * 0.45, 0, Math.PI * 2);
    ctx.moveTo(w / 2, h / 2);
    const angle = (123 * Math.PI) / 180;
    ctx.lineTo(w / 2 + Math.cos(angle) * h * 0.45, h / 2 - Math.sin(angle) * h * 0.45);
  } else if (mode !== "histogram") {
    for (const level of [0.25, 0.5, 0.75]) {
      ctx.moveTo(0, level * h);
      ctx.lineTo(w, level * h);
    }
  }
  ctx.stroke();
}
