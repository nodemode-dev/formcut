import type { Clip, ProjectState, TrackKind } from "./types";
import { insertIndexFor, linkedPartner, trackKind } from "./tracks";
import { SAMPLE_RATE } from "./trim-edits";
import { duplicateTimeline, nestClips } from "./sequences";
import { mixerCommand } from "./mixer";
import { graphicCommand } from "./graphics";
import { motionKeys } from "./motion";
import { exactRate } from "./rates";
import { SPEED_PRESETS, speedPoints, sourceTime, shiftedCurve, retimedKeys, endsAtCut, startsAtCut } from "./timing";

/** A cut or a move lands on the frame grid, and on the 48 kHz sample grid for sound. */
export function cutTime(time: number, fps: number, clip?: Clip): number {
  const step = clip?.kind === "audio" ? SAMPLE_RATE : exactRate(fps) || fps;
  return Math.floor(time * step + 0.5) / step;
}

export const CREATOR_COMMANDS = new Set(["timeline.import", "clip.device", "clip.speed-curve", "clip.motion", "clip.creator", "clip.detach", "clip.reattach", "clip.ripple-delete", "clip.rejoin", "clip.freeze-insert", "clip.link", "clip.unlink", "timeline.nest", "timeline.duplicate", "timeline.update", "mixer.set", "bus.add", "bus.remove", "graphic.set", "track.add", "track.insert", "track.remove", "track.update", "timeline.add", "timeline.remove", "project.settings", "marker.add", "marker.remove", "marker.update"]);

/** Whether the given clips form a rejoinable chain; the reason key names why not. */
export function rejoinEligibility(state: ProjectState, clipIds: string[]): { ok: true; ordered: Clip[]; trackIndex: number } | { ok: false, reason: string } {
  if (clipIds.length < 2) return { ok: false, reason: "rejoin.need-two" };
  const timeline = state.timelines[state.activeTimeline];
  const spots = clipIds.map((id) => {
    const trackIndex = timeline.tracks.findIndex((track) => track.clips.some((c) => c.id === id));
    return trackIndex < 0 ? null : { trackIndex, clip: timeline.tracks[trackIndex].clips.find((c) => c.id === id)! };
  });
  if (spots.some((s) => !s)) return { ok: false, reason: "rejoin.need-two" };
  const trackIndex = spots[0]!.trackIndex;
  if (spots.some((s) => s!.trackIndex !== trackIndex)) return { ok: false, reason: "rejoin.one-track" };
  if (timeline.tracks[trackIndex].locked) return { ok: false, reason: "rejoin.locked" };
  const ordered = spots.map((s) => s!.clip).sort((a, b) => a.start - b.start);
  const media = ordered[0].mediaId;
  if (ordered.some((c) => c.mediaId !== media)) return { ok: false, reason: "rejoin.same-media" };
  const shape = JSON.stringify([ordered[0].speed ?? 1]);
  if (ordered.some((c) => c.speedCurve?.length || JSON.stringify([c.speed ?? 1]) !== shape)) return { ok: false, reason: "rejoin.same-speed" };
  for (let i = 1; i < ordered.length; i += 1) {
    const prev = ordered[i - 1], next = ordered[i];
    if (Math.abs(prev.start + prev.duration - next.start) > 0.02) return { ok: false, reason: "rejoin.adjacent" };
    if (Math.abs(sourceTime(prev, prev.duration) - (next.sourceIn ?? 0)) > 0.02) return { ok: false, reason: "rejoin.contiguous" };
  }
  return { ok: true, ordered, trackIndex };
}

export function creatorCommand(state: ProjectState, command: string, data: unknown): void {
  const p = data as Record<string, unknown>;
  const timeline = state.timelines[state.activeTimeline];
  if (command === "clip.rejoin") {
    const verdict = rejoinEligibility(state, p.clipIds as string[]);
    if (!verdict.ok) throw new Error(verdict.reason);
    const { ordered, trackIndex } = verdict;
    const first = ordered[0];
    const last = ordered[ordered.length - 1];
    let at = first.duration;
    const merged = [...(first.keyframes ?? [])];
    for (const piece of ordered.slice(1)) {
      for (const key of piece.keyframes ?? []) merged.push({ ...structuredClone(key), t: key.t + at });
      at += piece.duration;
    }
    first.duration = last.start + last.duration - first.start;
    first.keyframes = merged.length ? merged.sort((a, b) => a.t - b.t) : undefined;
    first.fadeOut = last.fadeOut;
    const track = timeline.tracks[trackIndex];
    const gone = new Set(ordered.slice(1).map((c) => c.id));
    track.clips = track.clips.filter((c) => !gone.has(c.id));
    state.selection = [first.id];
    state.selectedClipId = first.id;
    state.saved = false;
    return;
  }
  const clip = timeline.tracks.flatMap(t => t.clips).find(c => c.id === p.clipId);
  if (command.startsWith("clip.") && !clip) throw new Error("Select a clip first");
  if (command === "clip.freeze-insert") {
    const source = clip!;
    const track = timeline.tracks.find((t) => t.clips.includes(source))!;
    if (track.locked) throw new Error("The track is locked");
    const hold = Math.max(0.1, Number(p.hold ?? 3));
    const at = Number(p.time);
    const offset = cutTime(at, state.fps, source) - source.start;
    if (offset < 0.1 - 1e-6 || offset > source.duration - 0.1 + 1e-6) throw new Error("Place the playhead inside the clip");
    const tail = startsAtCut({
      ...structuredClone(source),
      sourceIn: sourceTime(source, offset),
      speedCurve: shiftedCurve(source, offset, source.duration - offset),
      keyframes: retimedKeys(source.keyframes, offset, source.duration - offset),
      id: crypto.randomUUID(),
      start: cutTime(source.start + offset + hold, state.fps, source),
      duration: source.duration - offset,
    });
    source.duration = offset;
    endsAtCut(source);
    const cut = source.start + source.duration;
    for (const other of track.clips) if (other !== source && other.start >= cut - 0.005) other.start = cutTime(other.start + hold, state.fps, other);
    const still: Clip = {
      id: crypto.randomUUID(),
      kind: "image",
      label: String(p.label || "Freeze frame"),
      mediaId: String(p.mediaId),
      start: cut,
      duration: cutTime(cut + hold, state.fps, source) - cut,
      transform: structuredClone(source.transform),
    };
    track.clips.splice(track.clips.indexOf(source) + 1, 0, tail);
    track.clips.splice(track.clips.indexOf(source) + 1, 0, still);
    state.selection = [still.id];
    state.selectedClipId = still.id;
    state.saved = false;
    return;
  }
  if (command === "clip.ripple-delete") {
    const item = clip!, track = timeline.tracks.find(track => track.clips.includes(item))!;
    const end = item.start + item.duration;
    const linked = p.follow ? linkedPartner(timeline.tracks, item) : null;
    track.clips = track.clips.filter(other => other !== item);
    for (const other of track.clips) if (other.start >= end - 1e-6) other.start = cutTime(other.start - item.duration, state.fps, other);
    const beside = linked ? timeline.tracks[linked.trackIndex] : null;
    if (linked && beside && beside !== track && !beside.locked) {
      beside.clips = beside.clips.filter(other => other !== linked.clip);
      for (const other of beside.clips) if (other.start >= linked.clip.start - 1e-6) other.start = Math.max(0, cutTime(other.start - item.duration, state.fps, other));
      state.selection = state.selection.filter(id => id !== linked.clip.id);
    }
    state.selectedClipId = null; state.saved = false;
    return;
  }
  if (command === "clip.speed-curve") {
    const c = clip!;
    if (p.preset) {
      const preset = SPEED_PRESETS[String(p.preset)];
      if (!preset) throw new Error("Unknown speed preset");
      c.speedCurve = preset.map(([t, speed]) => ({ t: t * c.duration, speed }));
    } else {
      const points = p.points as Clip["speedCurve"];
      if (!Array.isArray(points) || points.length > 256 || points.some(k => !Number.isFinite(k.t) || !Number.isFinite(k.speed) || k.t < 0 || k.t > c.duration || k.speed < 0.05 || k.speed > 16)) throw new Error("Speed points need valid times and rates from 0.05 to 16");
      c.speedCurve = points.length ? speedPoints({ ...c, speedCurve: points }) : undefined;
    }
  } else if (command === "clip.motion") {
    const keys = motionKeys(clip!, String(p.preset), Number(p.duration ?? 1));
    const props = new Set(keys.flatMap(k => Object.keys(k.props)));
    const retained = (clip!.keyframes ?? []).map(k => ({ ...k, props: Object.fromEntries(Object.entries(k.props).filter(([key]) => !props.has(key))) })).filter(k => Object.keys(k.props).length);
    clip!.keyframes = [...retained, ...keys].sort((a, b) => a.t - b.t);
  } else if (command === "clip.creator") {
    const values = p.patch as Partial<Clip>;
    const allowed = ["effects", "lutId", "shaderId", "expressions", "cutout", "volume", "pan", "audioEffects", "sourceIn", "reversed", "crop", "colour", "pitchFollowsSpeed", "audioStream", "lutIntensity", "volumeKeys", "animations", "inputColour", "lutInterpolation"] as const;
    for (const key of allowed) if (key in values) Object.assign(clip!, { [key]: structuredClone(values[key]) });
  } else if (command === "clip.detach") {
    const audio = structuredClone(clip!);
    audio.id = crypto.randomUUID(); audio.kind = "audio"; audio.mediaId = String(p.mediaId); audio.label = String(p.label);
    audio.muted = false; audio.effects = undefined; audio.effectId = undefined; audio.cutout = undefined; audio.shaderId = undefined; audio.lutId = undefined;
    audio.detachedFrom = clip!.id;
    let target = timeline.tracks.find(t => trackKind(t) === "audio" && !t.locked);
    if (!target) { target = { id: crypto.randomUUID(), name: "Audio", clips: [], ...(timeline.tracks.some(t => t.kind) ? { kind: "audio" as const } : {}) }; timeline.tracks.push(target); }
    target.clips.push(audio); clip!.muted = true;
  } else if (command === "clip.reattach") {
    const picked = clip!;
    let audio: Clip | undefined;
    let video: Clip | undefined;
    if (picked.detachedFrom) {
      audio = picked;
      video = timeline.tracks.flatMap(t => t.clips).find(c => c.id === picked.detachedFrom);
    } else {
      video = picked;
      audio = timeline.tracks.flatMap(t => t.clips).find(c => c.detachedFrom === picked.id);
    }
    if (!audio || !video) throw new Error("reattach.no-partner");
    const home = timeline.tracks.find(t => t.clips.includes(audio!))!;
    if (home.locked || timeline.tracks.find(t => t.clips.includes(video!))!.locked) throw new Error("rejoin.locked");
    home.clips = home.clips.filter(c => c !== audio);
    delete video.muted;
    state.selection = [video.id];
    state.selectedClipId = video.id;
    state.saved = false;
    return;
  } else if (command === "track.update") {
    const target = timeline.tracks[Number(p.index)]; if (!target) throw new Error("Track not found");
    const patch = p.patch as { name?: string; locked?: boolean; hidden?: boolean; muted?: boolean; magnetic?: boolean; solo?: boolean; kind?: TrackKind | null };
    if (patch.name !== undefined) target.name = patch.name.trim().slice(0, 120) || "Track";
    for (const key of ["locked", "hidden", "muted", "magnetic", "solo"] as const) if (key in patch) target[key] = Boolean(patch[key]);
    if (patch.kind === null) delete target.kind;
    else if (patch.kind !== undefined) {
      if (patch.kind !== "video" && patch.kind !== "audio") throw new Error("A track is video or audio");
      if (target.clips.some((c) => (c.kind === "audio") !== (patch.kind === "audio"))) throw new Error("Audio goes on an audio track and pictures on a video track");
      target.kind = patch.kind;
    }
  } else if (command === "clip.link" || command === "clip.unlink") {
    const sound = clip!.detachedFrom ? clip! : timeline.tracks.flatMap(t => t.clips).find(c => c.detachedFrom === clip!.id);
    if (!sound) throw new Error("reattach.no-partner");
    if (command === "clip.unlink") sound.unlinked = true;
    else delete sound.unlinked;
  } else if (command === "clip.device") {
    // as the engine's clip.device edit: camera, pose and screens merge key by key, null removes a key
    const clip = timeline.tracks.flatMap((track) => track.clips).find((c) => c.id === p.clipId);
    if (!clip || clip.kind !== "device" || !clip.device) throw new Error("Device clip not found");
    const block = structuredClone(clip.device) as unknown as Record<string, unknown>;
    for (const [key, value] of Object.entries((p.patch ?? {}) as Record<string, unknown>)) {
      if ((key === "camera" || key === "pose" || key === "screens" || key === "motion") && value && typeof value === "object") {
        const part = { ...((block[key] as Record<string, unknown>) ?? {}) };
        for (const [name, item] of Object.entries(value as Record<string, unknown>)) {
          if (item === null) delete part[name];
          else part[name] = item;
        }
        block[key] = part;
      } else if (value === null) delete block[key];
      else block[key] = value;
    }
    clip.device = block as unknown as typeof clip.device;
    if (typeof block.id === "string" && clip.label !== block.id) clip.label = block.id;
  } else if (command === "track.add") {
    const kind: TrackKind | undefined = p.kind === "video" || p.kind === "audio" ? p.kind : undefined;
    const made = { id: crypto.randomUUID(), name: String(p.name || `Track ${timeline.tracks.length + 1}`), clips: [], ...(kind ? { kind } : {}) };
    if (kind) timeline.tracks.splice(insertIndexFor(timeline.tracks, kind), 0, made);
    else timeline.tracks.push(made);
  } else if (command === "marker.add") {
    const markers = (timeline.markers ??= []);
    if (markers.length >= 512) throw new Error("Marker limit reached");
    const t = Math.max(0, Math.round((Number(p.t) || 0) * 1000) / 1000);
    markers.push({ id: crypto.randomUUID(), t, colour: typeof p.colour === "string" ? p.colour.slice(0, 16) : undefined, note: typeof p.note === "string" ? p.note.slice(0, 400) : undefined });
    markers.sort((a, b) => a.t - b.t);
  } else if (command === "marker.remove") {
    timeline.markers = (timeline.markers ?? []).filter((marker) => marker.id !== p.id);
  } else if (command === "marker.update") {
    const marker = (timeline.markers ?? []).find((entry) => entry.id === p.id);
    if (!marker) throw new Error("No such marker");
    if (p.t !== undefined) marker.t = Math.max(0, Math.round((Number(p.t) || 0) * 1000) / 1000);
    if (typeof p.colour === "string") marker.colour = p.colour.slice(0, 16);
    if (typeof p.note === "string") marker.note = p.note.slice(0, 400);
    timeline.markers!.sort((a, b) => a.t - b.t);
  } else if (command === "track.insert") {
    // A track at a given place. Track 0 draws on top, so a title or caption track
    // added with track.add (at the end) would sit beneath the footage.
    const index = Math.max(0, Math.min(timeline.tracks.length, Math.round(Number(p.index) || 0)));
    timeline.tracks.splice(index, 0, { id: crypto.randomUUID(), name: String(p.name || `Track ${timeline.tracks.length + 1}`), clips: [] });
  } else if (command === "track.remove") {
    const index = Number(p.index);
    if (timeline.tracks.length < 2 || !timeline.tracks[index]) throw new Error("Keep at least one track");
    timeline.tracks.splice(index, 1);
  } else if (command === "timeline.add") {
    // A ceiling of thirteen. Past that the strip is a scroll with no end and
    // the tabs stop being a way to find anything.
    if (state.timelines.length >= 13) throw new Error("Thirteen timelines is the limit");
    state.timelines.push({ id: crypto.randomUUID(), name: String(p.name || `Timeline ${state.timelines.length + 1}`), tracks: [{ id: crypto.randomUUID(), name: "Video", clips: [] }, { id: crypto.randomUUID(), name: "Audio", clips: [] }] });
    state.activeTimeline = state.timelines.length - 1;
    state.selectedClipId = null;
  } else if (command === "timeline.import") {
    // A timeline read from an OpenTimelineIO or EDL file (the Pro tab's Interchange), added beside the others with
    // fresh ids for it, its tracks and its clips, and opened.
    if (state.timelines.length >= 13) throw new Error("Thirteen timelines is the limit");
    const incoming = p.timeline as { name?: string; tracks?: Array<{ name?: string; clips?: unknown[] }> } | undefined;
    if (!incoming || !Array.isArray(incoming.tracks) || !incoming.tracks.length) throw new Error("The file holds no tracks");
    state.timelines.push({
      ...(incoming as object),
      id: crypto.randomUUID(),
      name: String(incoming.name || `Timeline ${state.timelines.length + 1}`),
      tracks: incoming.tracks.map((track) => ({
        ...(track as object),
        id: crypto.randomUUID(),
        name: String(track.name || "Track"),
        clips: (track.clips || []).map((clip) => ({ ...(clip as object), id: crypto.randomUUID() })),
      })),
    } as never);
    state.activeTimeline = state.timelines.length - 1;
    state.selectedClipId = null;
  } else if (command === "mixer.set" || command === "bus.add" || command === "bus.remove") {
    mixerCommand(timeline, command, p);
  } else if (command === "graphic.set") {
    const clip = timeline.tracks.flatMap((track) => track.clips).find((c) => c.id === p.clipId);
    if (!clip) throw new Error("Graphic clip not found");
    graphicCommand(clip, p);
  } else if (command === "timeline.nest") {
    nestClips(state, Array.isArray(p.clipIds) ? (p.clipIds as string[]) : state.selection, typeof p.name === "string" ? p.name : undefined, Boolean(p.follow));
  } else if (command === "timeline.duplicate") {
    duplicateTimeline(state, p.index === undefined ? state.activeTimeline : Number(p.index));
  } else if (command === "timeline.update") {
    const target = state.timelines[p.index === undefined ? state.activeTimeline : Number(p.index)];
    if (!target) throw new Error("No such timeline");
    const patch = (p.patch ?? {}) as { name?: string; folder?: string | null };
    if (typeof patch.name === "string" && patch.name.trim()) target.name = patch.name.trim().slice(0, 18);
    if ("folder" in patch) {
      const folder = typeof patch.folder === "string" ? patch.folder.trim().slice(0, 40) : "";
      if (folder) target.folder = folder;
      else delete target.folder;
    }
  } else if (command === "timeline.remove") {
    const index = Number(p.index);
    if (state.timelines.length < 2 || !state.timelines[index]) throw new Error("Keep at least one timeline");
    state.timelines.splice(index, 1);
    state.activeTimeline = Math.min(state.activeTimeline, state.timelines.length - 1);
    state.selectedClipId = null;
  } else if (command === "project.settings") {
    const own = timeline as { width?: number; height?: number; fps?: number };
    for (const key of ["width", "height", "fps"] as const) {
      if (p[key] === undefined) continue;
      const value = key === "fps" ? exactRate(Number(p[key])) : Number(p[key]);
      if (key !== "fps" && (!Number.isInteger(value) || value < 16 || value > 7680)) throw new Error(`Invalid ${key}`);
      if (key === "fps" && Number.isNaN(value)) throw new Error("Invalid fps");
      if (state.timelines.length > 1) own[key] = value;
      else state[key] = value;
      state[key] = value;
    }
    state.aspect = `${state.width}:${state.height}`;
  }
  state.saved = false;
}
