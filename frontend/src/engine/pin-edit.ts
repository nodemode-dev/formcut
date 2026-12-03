// Hand edits of an applied corner pin: one corner moved on one frame. The engine's twin is backend/app/pin_edit.py
// (project.edit's clip.pin-corner); tests/test_pin_edit.py runs both and compares them, so keep them in step.
// A pin is four fixed corners or a track of samples timed in the clip's own seconds. A moved corner is written into the
// sample on that frame, or a new sample there when none is within half a frame, so the frames either side keep their
// tracked corners. `edits` keeps the value each moved corner replaced, so it can be reset.

export interface PinEdit { t?: number; corner: number; was: number[] }
export interface EditablePin { points: number[][]; times?: number[]; edits?: PinEdit[]; mesh?: unknown; [key: string]: unknown }

const REACH = 4;
const FOLDED = "the four corners would fold or cross there; move this corner less far";
const round6 = (v: number) => Math.round(v * 1e6) / 1e6;

function check(pin: EditablePin | null | undefined, corner: number): EditablePin {
  if (!pin || !Array.isArray(pin.points)) throw new Error("that clip has no corner pin: apply a track as a corner pin first");
  if (pin.mesh) throw new Error("a mesh pin is shaped in the Track workspace, not by its four corners");
  if (!Number.isInteger(corner) || corner < 0 || corner > 3) throw new Error("corner is 0 (top left), 1 (top right), 2 (bottom right) or 3 (bottom left)");
  return pin;
}

/** Whether four corners in order around make a convex quadrilateral, the only kind a corner pin can draw. */
function convex(flat: number[]): boolean {
  const signs = new Set<boolean>();
  for (let k = 0; k < 4; k++) {
    const [ax, ay] = [flat[2 * k], flat[2 * k + 1]], [bx, by] = [flat[(2 * k + 2) % 8], flat[(2 * k + 3) % 8]], [cx, cy] = [flat[(2 * k + 4) % 8], flat[(2 * k + 5) % 8]];
    const cross = (bx - ax) * (cy - by) - (by - ay) * (cx - bx);
    if (Math.abs(cross) < 1e-9) return false;
    signs.add(cross > 0);
  }
  return signs.size === 1;
}

function point(x: number, y: number): [number, number] {
  if (!Number.isFinite(x) || !Number.isFinite(y)) throw new Error("a corner's x and y are finite numbers");
  if (x < -REACH || x > 1 + REACH || y < -REACH || y > 1 + REACH) throw new Error(`a corner stays within ${REACH} canvas widths of the canvas`);
  return [round6(x), round6(y)];
}

/** The pin's corners at a local time, as the renderer reads them (renderer.pin_at): eight numbers, or null. */
export function pinCornersAt(pin: EditablePin, local: number): number[] | null {
  const { points, times } = pin;
  if (!times || !times.length) return points.length === 4 ? points.flatMap((p) => [p[0], p[1]]) : null;
  if (times.length !== points.length) return null;
  if (local <= times[0]) return [...points[0]];
  if (local >= times[times.length - 1]) return [...points[points.length - 1]];
  let i = 0;
  while (i + 1 < times.length && times[i + 1] <= local) i++;
  const t0 = times[i], t1 = times[i + 1], f = t1 > t0 ? (local - t0) / (t1 - t0) : 0;
  return points[i].map((a, k) => a + (points[i + 1][k] - a) * f);
}

function sample(pin: EditablePin, local: number, fps: number, insert: boolean): { out: EditablePin; index: number | null } {
  const out = structuredClone(pin) as EditablePin;
  const times = out.times!;
  const reach = 0.5 / Math.max(1e-6, fps) + 1e-9;
  let nearest: number | null = null;
  times.forEach((t, i) => { if (nearest === null || Math.abs(t - local) < Math.abs(times[nearest] - local)) nearest = i; });
  if (nearest !== null && Math.abs(times[nearest] - local) <= reach) return { out, index: nearest };
  if (!insert) return { out, index: null };
  const corners = pinCornersAt(pin, local);
  if (!corners) throw new Error("that clip's corner pin cannot be read at that time");
  let at = 0;
  while (at < times.length && times[at] < local) at++;
  out.times = [...times.slice(0, at), round6(local), ...times.slice(at)];
  out.points = [...out.points.slice(0, at), corners.map(round6), ...out.points.slice(at)];
  return { out, index: at };
}

/** The pin with one corner at (x, y), canvas fractions, on the frame at local seconds; the pin given is not changed. */
export function editPinCorner(pin: EditablePin | null | undefined, local: number, corner: number, x: number, y: number, fps: number): EditablePin {
  const base = check(pin, corner);
  const [px, py] = point(x, y);
  const edits = [...(base.edits ?? [])];
  if (!base.times || !base.times.length) {
    const out = structuredClone(base) as EditablePin;
    const was = [...out.points[corner]];
    out.points[corner] = [px, py];
    if (!convex(out.points.flatMap((p) => [p[0], p[1]]))) throw new Error(FOLDED);
    if (!edits.some((e) => e.corner === corner && e.t === undefined)) edits.push({ corner, was });
    return { ...out, edits };
  }
  const { out, index } = sample(base, local, fps, true);
  const flat = [...out.points[index!]];
  const was = [flat[2 * corner], flat[2 * corner + 1]];
  flat[2 * corner] = px;
  flat[2 * corner + 1] = py;
  if (!convex(flat)) throw new Error(FOLDED);
  out.points[index!] = flat;
  const t = round6(out.times![index!]);
  if (!edits.some((e) => e.t === t && e.corner === corner)) edits.push({ t, corner, was });
  edits.sort((a, b) => (a.t ?? -1) - (b.t ?? -1) || a.corner - b.corner);
  return { ...out, edits };
}

/** The pin with a hand-moved corner on the frame at local seconds put back where the track had it. */
export function resetPinCorner(pin: EditablePin | null | undefined, local: number, corner: number, fps: number): EditablePin {
  const base = check(pin, corner);
  const edits = [...(base.edits ?? [])];
  let out: EditablePin, record: PinEdit | undefined;
  if (!base.times || !base.times.length) {
    record = edits.find((e) => e.corner === corner && e.t === undefined);
    out = structuredClone(base) as EditablePin;
    if (record) out.points[corner] = [...record.was];
  } else {
    const found = sample(base, local, fps, false);
    out = found.out;
    const t = found.index !== null ? round6(out.times![found.index]) : null;
    record = edits.find((e) => t !== null && e.t === t && e.corner === corner);
    if (record && found.index !== null) {
      const flat = [...out.points[found.index]];
      flat[2 * corner] = record.was[0];
      flat[2 * corner + 1] = record.was[1];
      out.points[found.index] = flat;
    }
  }
  const rest = edits.filter((e) => e !== record);
  delete out.edits;
  return rest.length ? { ...out, edits: rest } : out;
}

/** Whether a corner of the pin was moved by hand on the frame at local seconds. */
export function pinCornerEdited(pin: EditablePin, local: number, corner: number, fps: number): boolean {
  const reach = 0.5 / Math.max(1e-6, fps) + 1e-9;
  return (pin.edits ?? []).some((e) => e.corner === corner && (e.t === undefined || Math.abs(e.t - local) <= reach));
}
