import type { Clip, ProjectState, Timeline, Track } from "./types";
import { linkedPartner } from "./tracks";

export const TIMELINE_LIMIT = 13;

export function nestClips(state: ProjectState, clipIds: string[], name: string | undefined, follow: boolean): Clip {
  if (state.timelines.length >= TIMELINE_LIMIT) throw new Error("Thirteen timelines is the limit");
  const timeline = state.timelines[state.activeTimeline];
  const members: Array<{ clip: Clip; trackIndex: number }> = [];
  for (const id of clipIds) {
    const trackIndex = timeline.tracks.findIndex((track) => track.clips.some((clip) => clip.id === id));
    if (trackIndex < 0) continue;
    const clip = timeline.tracks[trackIndex].clips.find((each) => each.id === id)!;
    if (!members.some((m) => m.clip === clip)) members.push({ clip, trackIndex });
  }
  if (follow) {
    for (const member of [...members]) {
      const partner = linkedPartner(timeline.tracks, member.clip);
      if (partner && !members.some((m) => m.clip === partner.clip)) members.push(partner);
    }
  }
  if (!members.length) throw new Error("Select the clips to nest");
  if (members.some((m) => timeline.tracks[m.trackIndex].locked)) throw new Error("rejoin.locked");
  const start = Math.min(...members.map((m) => m.clip.start));
  const end = Math.max(...members.map((m) => m.clip.start + m.clip.duration));
  const used = [...new Set(members.map((m) => m.trackIndex))].sort((a, b) => a - b);
  const tracks: Track[] = used.map((index) => {
    const source = timeline.tracks[index];
    return {
      id: crypto.randomUUID(),
      name: source.name,
      ...(source.kind ? { kind: source.kind } : {}),
      ...(source.hidden ? { hidden: true } : {}),
      ...(source.muted ? { muted: true } : {}),
      clips: [],
    };
  });
  for (const member of members) {
    const from = timeline.tracks[member.trackIndex].clips;
    from.splice(from.indexOf(member.clip), 1);
    member.clip.start = Math.round((member.clip.start - start) * 100) / 100;
    tracks[used.indexOf(member.trackIndex)].clips.push(member.clip);
  }
  const label = (name ?? "").trim().slice(0, 18) || `Nest ${state.timelines.length + 1}`;
  const inner: Timeline = {
    id: crypto.randomUUID(),
    name: label,
    tracks,
    ...(timeline.width ? { width: timeline.width } : {}),
    ...(timeline.height ? { height: timeline.height } : {}),
    ...(timeline.fps ? { fps: timeline.fps } : {}),
    ...(timeline.folder ? { folder: timeline.folder } : {}),
  };
  state.timelines.push(inner);
  const nested: Clip = { id: crypto.randomUUID(), kind: "timeline", timelineId: inner.id, label, start, duration: Math.round((end - start) * 100) / 100 };
  timeline.tracks[used[0]].clips.push(nested);
  state.selection = [nested.id];
  state.selectedClipId = nested.id;
  return nested;
}

export function duplicateTimeline(state: ProjectState, index: number): Timeline {
  const source = state.timelines[index];
  if (!source) throw new Error("No such timeline");
  if (state.timelines.length >= TIMELINE_LIMIT) throw new Error("Thirteen timelines is the limit");
  const copy = structuredClone(source);
  copy.id = crypto.randomUUID();
  copy.name = `${source.name.slice(0, 13)} copy`;
  const ids = new Map<string, string>();
  for (const track of copy.tracks) {
    track.id = crypto.randomUUID();
    for (const clip of track.clips) {
      const next = crypto.randomUUID();
      ids.set(clip.id, next);
      clip.id = next;
    }
  }
  for (const clip of copy.tracks.flatMap((track) => track.clips)) if (clip.detachedFrom && ids.has(clip.detachedFrom)) clip.detachedFrom = ids.get(clip.detachedFrom);
  if (copy.markers) for (const marker of copy.markers) marker.id = crypto.randomUUID();
  state.timelines.splice(index + 1, 0, copy);
  if (state.activeTimeline > index) state.activeTimeline += 1;
  return copy;
}
