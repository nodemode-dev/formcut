import type { Clip, Track, TrackKind } from "./types";

export function trackKind(track: Track): TrackKind {
  if (track.kind) return track.kind;
  if (track.clips.length) return track.clips.every((clip) => clip.kind === "audio") ? "audio" : "video";
  return /audio/i.test(track.name) ? "audio" : "video";
}

export function fitsTrack(clip: Pick<Clip, "kind">, track: Track): boolean {
  if (!track.kind || clip.kind === "timeline") return true;
  return (clip.kind === "audio") === (track.kind === "audio");
}

export function trackLabels(tracks: Track[]): string[] {
  const kinds = tracks.map(trackKind);
  const videos = kinds.filter((kind) => kind === "video").length;
  let v = 0, a = 0;
  return kinds.map((kind) => (kind === "video" ? `V${videos - v++}` : `A${++a}`));
}

export function insertIndexFor(tracks: Track[], kind: TrackKind): number {
  return kind === "audio" ? tracks.length : 0;
}

export function linkedPartner(tracks: Track[], clip: Clip): { clip: Clip; trackIndex: number } | null {
  for (const [trackIndex, track] of tracks.entries()) {
    for (const other of track.clips) {
      if (other === clip) continue;
      if (clip.detachedFrom && !clip.unlinked && other.id === clip.detachedFrom) return { clip: other, trackIndex };
      if (other.detachedFrom === clip.id && !other.unlinked) return { clip: other, trackIndex };
    }
  }
  return null;
}

export function anySolo(tracks: Track[]): boolean {
  return tracks.some((track) => track.solo);
}
