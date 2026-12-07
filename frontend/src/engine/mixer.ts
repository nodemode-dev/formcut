import type { MixerBus, MixerMaster, Timeline, Track } from "./types";

const TRACK_KEYS = new Set(["gain", "pan", "inserts", "sends", "output"]);
const BUS_KEYS = new Set(["name", "gain", "pan", "inserts", "muted"]);
const MASTER_KEYS = new Set(["gain", "pan", "inserts"]);
export const BUS_LIMIT = 16;

/** mixer.set, bus.add and bus.remove, as project.edit applies them (backend/app/automation.py). */
export function mixerCommand(timeline: Timeline, command: string, p: Record<string, unknown>): void {
  if (command === "bus.add") {
    const buses = (timeline.buses ??= []);
    if (buses.length >= BUS_LIMIT) throw new Error("A sequence has at most 16 buses");
    buses.push({ id: crypto.randomUUID(), name: String(p.name || `Bus ${buses.length + 1}`).slice(0, 40) });
    return;
  }
  if (command === "bus.remove") {
    timeline.buses = (timeline.buses ?? []).filter((bus) => bus.id !== p.bus);
    for (const track of timeline.tracks) {
      if (track.output === p.bus) delete track.output;
      if (track.sends) {
        track.sends = track.sends.filter((send) => send.bus !== p.bus);
        if (!track.sends.length) delete track.sends;
      }
    }
    if (!timeline.buses.length) delete timeline.buses;
    return;
  }
  const target = String(p.target ?? "track");
  const allowed = target === "track" ? TRACK_KEYS : target === "bus" ? BUS_KEYS : target === "master" ? MASTER_KEYS : null;
  if (!allowed) throw new Error("The mixer target is track, bus or master");
  let strip: Track | MixerBus | MixerMaster | undefined;
  if (target === "track") strip = timeline.tracks[Number(p.index)];
  else if (target === "bus") strip = (timeline.buses ?? []).find((bus) => bus.id === p.bus);
  else strip = (timeline.master ??= {});
  if (!strip) throw new Error(`No such ${target}`);
  const patch = (p.patch ?? {}) as Record<string, unknown>;
  for (const [key, value] of Object.entries(patch)) {
    if (!allowed.has(key)) throw new Error(`Unknown ${target} setting: ${key}`);
    const record = strip as unknown as Record<string, unknown>;
    if (value === null || value === undefined || (key === "output" && value === "master")) delete record[key];
    else record[key] = structuredClone(value);
  }
  if (target === "master" && !Object.keys(timeline.master ?? {}).length) delete timeline.master;
}

/** A fader position in dB as text, with the bottom of its travel as minus infinity. */
export function decibels(value: number | undefined): string {
  const db = value ?? 0;
  if (db <= -60) return "-inf";
  return `${db > 0 ? "+" : ""}${db.toFixed(1)}`;
}
