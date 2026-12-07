// Trims on one clip of one track: roll, slip, slide and ripple, by a delta in seconds. The engine's twin is
// backend/app/trim_edits.py (project.edit's edit.roll, edit.slip, edit.slide and edit.ripple); tests/test_trim_edits.py
// runs both and compares them, so keep them in step.
// Roll moves the edit point after the clip; slip moves which part of its source it plays; slide moves it between its
// neighbours; ripple moves one edge (in or out) and everything after it on the track by the same amount. A refused trim
// throws with a sentence saying why and changes nothing. An audio clip's times land on the 48 kHz sample grid, every
// other clip's on the millisecond grid.

import type { Clip } from "./types";
import { sourceDelta, speedAt } from "./timing";

export type TrimOperation = "roll" | "slip" | "slide" | "ripple";
export type TrimEdge = "in" | "out";

export const MIN = 0.05;
export const SAMPLE_RATE = 48000;
const NEAR = 0.01;
const EPSILON = 1e-6;
const OPERATIONS: TrimOperation[] = ["roll", "slip", "slide", "ripple"];

function grid(value: number, clip: Clip): number {
  const step = clip.kind === "audio" ? SAMPLE_RATE : 1000;
  return Math.floor(value * step + 0.5) / step;
}

/** Whether the clip plays from a source (media or a sequence); a text, graphic or device clip has none to run out of. */
function hasSource(clip: Clip): boolean {
  const named = clip as unknown as { mediaId?: string; timelineId?: string };
  return clip.sourceIn !== undefined || !!named.mediaId || !!named.timelineId;
}

/** The clip with its first `offset` clip seconds taken off (or, when negative, that much more source before it). */
function headMoved(clip: Clip, offset: number): Clip {
  const moved: Clip = structuredClone(clip);
  if (hasSource(clip)) moved.sourceIn = (clip.sourceIn ?? 0) + sourceDelta(clip, offset);
  if (clip.speedCurve?.length) {
    moved.speedCurve = [{ t: 0, speed: speedAt(clip, offset) }, ...clip.speedCurve.filter((p) => p.t > offset).map((p) => ({ t: p.t - offset, speed: p.speed }))];
  }
  if (clip.keyframes?.length) moved.keyframes = clip.keyframes.map((k) => ({ ...structuredClone(k), t: k.t - offset }));
  return moved;
}

const touching = (a?: Clip, b?: Clip) => !!a && !!b && Math.abs(a.start + a.duration - b.start) < NEAR;
const sourceOk = (clip: Clip) => (clip.sourceIn ?? 0) >= -EPSILON;

function snapped(clip: Clip): Clip {
  // the start and the end are snapped and the length taken between them, so two clips that touched still touch
  const start = grid(clip.start, clip);
  const out: Clip = { ...clip, start, duration: grid(clip.start + clip.duration, clip) - start };
  if (clip.sourceIn !== undefined) out.sourceIn = Math.max(0, grid(clip.sourceIn, clip));
  return out;
}

function roll(ordered: Clip[], at: number, delta: number): Map<number, Clip> {
  const clip = ordered[at];
  const after = touching(clip, ordered[at + 1]) ? ordered[at + 1] : undefined;
  if (!after) throw new Error("a roll needs a clip touching this one's end");
  if (clip.duration + delta < MIN || after.duration - delta < MIN) throw new Error("a clip would fall under 0.05 s");
  const moved = headMoved(after, delta);
  if (!sourceOk(moved)) throw new Error("the next clip would read from before its source starts");
  return new Map([
    [at, { ...clip, duration: clip.duration + delta }],
    [at + 1, { ...moved, start: after.start + delta, duration: after.duration - delta }],
  ]);
}

function slip(ordered: Clip[], at: number, delta: number): Map<number, Clip> {
  const clip = ordered[at];
  if (!hasSource(clip)) throw new Error("the clip plays no source to slip");
  const sourceIn = (clip.sourceIn ?? 0) + delta;
  if (sourceIn < -EPSILON) throw new Error("the clip would read from before its source starts");
  return new Map([[at, { ...clip, sourceIn }]]);
}

function slide(ordered: Clip[], at: number, delta: number): Map<number, Clip> {
  const clip = ordered[at];
  const previous = ordered[at - 1];
  const following = ordered[at + 1];
  const before = touching(previous, clip) ? previous : undefined;
  const after = touching(clip, following) ? following : undefined;
  const roomStart = previous && !before ? previous.start + previous.duration : 0;
  const roomEnd = following && !after ? following.start : Infinity;
  if (clip.start + delta < roomStart - EPSILON || clip.start + clip.duration + delta > roomEnd + EPSILON) throw new Error("the clip would run into its neighbour");
  if ((before && before.duration + delta < MIN) || (after && after.duration - delta < MIN)) throw new Error("a neighbour would fall under 0.05 s");
  const changed = new Map<number, Clip>([[at, { ...clip, start: clip.start + delta }]]);
  if (before) changed.set(at - 1, { ...before, duration: before.duration + delta });
  if (after) {
    const moved = headMoved(after, delta);
    if (!sourceOk(moved)) throw new Error("the next clip would read from before its source starts");
    changed.set(at + 1, { ...moved, start: after.start + delta, duration: after.duration - delta });
  }
  return changed;
}

function ripple(ordered: Clip[], at: number, delta: number, edge: TrimEdge): Map<number, Clip> {
  const clip = ordered[at];
  if (clip.duration + (edge === "out" ? delta : -delta) < MIN) throw new Error("the clip would fall under 0.05 s");
  const end = clip.start + clip.duration;
  let trimmed: Clip;
  let shift: number;
  if (edge === "out") {
    trimmed = { ...clip, duration: clip.duration + delta };
    shift = delta;
  } else {
    trimmed = { ...headMoved(clip, delta), start: clip.start, duration: clip.duration - delta };
    if (!sourceOk(trimmed)) throw new Error("the clip would read from before its source starts");
    shift = -delta;
  }
  const changed = new Map<number, Clip>([[at, trimmed]]);
  ordered.forEach((other, index) => {
    if (index !== at && other.start >= end - NEAR) changed.set(index, { ...other, start: other.start + shift });
  });
  return changed;
}

/** The track's clips after one trim, sorted by start; throws (nothing changed) when it is refused. */
export function trimClips(clips: Clip[], clipId: string, operation: TrimOperation, delta: number, edge: TrimEdge = "out"): Clip[] {
  if (!OPERATIONS.includes(operation)) throw new Error(`the trim is one of ${OPERATIONS.join(", ")}`);
  if (edge !== "in" && edge !== "out") throw new Error('a ripple edge is "in" or "out"');
  if (typeof delta !== "number" || !Number.isFinite(delta) || Math.abs(delta) < EPSILON) throw new Error("the delta is a non-zero number of seconds");
  const ordered = [...clips].sort((a, b) => a.start - b.start);
  const at = ordered.findIndex((clip) => clip.id === clipId);
  if (at < 0) throw new Error("no clip by that id on this track");
  const changed =
    operation === "roll" ? roll(ordered, at, delta) : operation === "slip" ? slip(ordered, at, delta) : operation === "slide" ? slide(ordered, at, delta) : ripple(ordered, at, delta, edge);
  return ordered.map((clip, index) => (changed.has(index) ? snapped(changed.get(index)!) : clip)).sort((a, b) => a.start - b.start);
}

/** A four-point edit's clip: source [sourceIn, sourceOut) retimed to fill timeline [start, end) by its speed. */
export function fitToFill(clip: Clip, sourceOut: number, end: number): Clip {
  if (typeof clip.start !== "number") throw new Error("a four-point edit's clip needs its start: the timeline In");
  const start = clip.start;
  const sourceIn = clip.sourceIn ?? 0;
  const length = end - start;
  const span = sourceOut - sourceIn;
  if (!Number.isFinite(length) || !Number.isFinite(span) || length < MIN || span <= EPSILON || sourceIn < 0) {
    throw new Error("a four-point edit needs a source In before its Out and a timeline In before its Out");
  }
  const speed = span / length;
  if (speed < 0.05 || speed > 16) throw new Error(`filling ${length.toFixed(3)} s with ${span.toFixed(3)} s of source needs speed ${speed.toFixed(3)}, outside 0.05 to 16`);
  const fitted: Clip = { ...structuredClone(clip), start, duration: length, speed: Math.round(speed * 1e6) / 1e6 };
  delete fitted.speedCurve;
  return snapped(fitted);
}

export interface PlacementMarks {
  sourceIn: number | null;
  sourceOut: number | null;
  sourceLength: number;
  timelineIn: number | null;
  timelineOut: number | null;
  playhead: number;
}

/**
 * Three-point editing: any three of source In, source Out, timeline In and timeline Out decide the fourth. With no
 * timeline marks the playhead is the timeline In. Both timeline marks set the length (from the source In, or backtimed
 * from the source Out when only that is marked); a timeline Out alone backtimes the edit on the timeline. With all
 * four, the timeline's length wins and the source plays from its In (fitToFill retimes it instead).
 */
export function resolvePlacement(marks: PlacementMarks): { start: number; duration: number; sourceIn: number } {
  const { sourceLength, playhead } = marks;
  let sourceIn = marks.sourceIn ?? 0;
  let start: number;
  let duration: number;
  if (marks.timelineIn !== null && marks.timelineOut !== null) {
    start = Math.min(marks.timelineIn, marks.timelineOut);
    duration = Math.abs(marks.timelineOut - marks.timelineIn);
    if (marks.sourceIn === null && marks.sourceOut !== null) sourceIn = marks.sourceOut - duration;
  } else {
    duration = (marks.sourceOut ?? sourceLength) - sourceIn;
    start = marks.timelineIn ?? (marks.timelineOut !== null ? marks.timelineOut - duration : playhead);
  }
  if (duration < MIN) throw new Error("the edit would be under 0.05 s");
  if (sourceIn < -EPSILON) throw new Error("the source has too little before its Out for the timeline range");
  if (sourceLength > 0 && sourceIn + duration > sourceLength + 0.001) throw new Error("the source runs out before the timeline range ends");
  if (start < -EPSILON) throw new Error("the edit would start before the timeline does");
  const r = (v: number) => Math.round(v * 1000) / 1000;
  return { start: r(Math.max(0, start)), duration: r(duration), sourceIn: r(Math.max(0, sourceIn)) };
}
