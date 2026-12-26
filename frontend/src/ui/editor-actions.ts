import type { ProjectEngine } from "../engine/project";
import type { MediaBin } from "../engine/media";
import type { Clip } from "../engine/types";
import { api } from "../engine/api";
import { rejoinEligibility } from "../engine/creator-commands";
import { sourceTime } from "../engine/timing";
import { t } from "../i18n";
import { installFocusMoves } from "./focus-moves";
import { addDeviceClip } from "./device-inspector";
import { installDeviceStage } from "./device-stage";
import { installKeymap } from "./keymap";
import { addCommands } from "../commands";
import { text } from "../i18n/text";
import { bindCommandMenu } from "./command-menu";
import { openSyncDialog } from "./sync-dialog";
import { scaleChord, zoomIn, zoomOut, zoomReset } from "./ui-scale";

export const editorVerbs: Record<string, () => void> = {};

export const MAC =/mac|iphone|ipad/i.test(navigator.platform || navigator.userAgent);
const KEY_NAMES: Record<string, [string, string]> = {
  mod: ["⌘", "Ctrl"], shift: ["⇧", "Shift"], alt: ["⌥", "Alt"], delete: ["⌫", "Delete"],
  space: ["Space", "Space"], home: ["Home", "Home"], end: ["End", "End"],
};

/** A key spec ("mod+shift+z") as this system writes it: symbols run together on a Mac, words joined by + elsewhere. */
export function chord(spec: string): string {
  const parts = spec.split("+").map((part) => KEY_NAMES[part]?.[MAC ? 0 : 1] ?? part.toUpperCase());
  return parts.join(MAC ? "" : "+");
}

export function installEditorActions(engine: ProjectEngine, bin: MediaBin): void {
  let copied: Array<{ trackIndex: number; clip: Clip }> = [];
  const selection = () => engine.snapshot.selectedClipId ? engine.findClip(engine.snapshot.selectedClipId) : null;
  const selectedSet = (): string[] => {
    const s = engine.snapshot;
    return s.selection.length ? s.selection : s.selectedClipId ? [s.selectedClipId] : [];
  };
  const duplicate = () => {
    const ids = selectedSet();
    if (ids.length > 1) { engine.dispatch("clips.duplicate", ids); return; }
    const found = selection(); if (!found) return;
    const clip = structuredClone(found.clip); clip.id = crypto.randomUUID(); clip.start += clip.duration;
    engine.dispatch("clip.add", { trackIndex: found.trackIndex, clip });
    engine.dispatch("clip.select", clip.id);
  };
  const copy = () => {
    copied = selectedSet()
      .map((id) => engine.findClip(id))
      .filter((m): m is NonNullable<typeof m> => !!m)
      .map((m) => ({ trackIndex: m.trackIndex, clip: structuredClone(m.clip) }));
  };
  const paste = () => {
    if (!copied.length) return;
    const anchor = Math.min(...copied.map((entry) => entry.clip.start));
    const at = engine.snapshot.playhead;
    const entries = copied.map((entry) => {
      const clip = structuredClone(entry.clip);
      clip.id = crypto.randomUUID();
      clip.start = at + (entry.clip.start - anchor);
      return { trackIndex: entry.trackIndex, clip };
    });
    engine.dispatch("clips.add", { entries });
  };
  const freeze = async () => {
    const s = engine.snapshot;
    const found = s.selectedClipId ? engine.findClip(s.selectedClipId) : null;
    const source = found?.clip;
    if (!source || source.kind !== "video" || !source.mediaId) throw new Error("Select a video clip first");
    const at = s.playhead;
    if (at <= source.start + 0.1 || at >= source.start + source.duration - 0.1) throw new Error("Place the playhead inside the clip");
    const item = await api(`/api/media/${source.mediaId}/freeze`, { time: sourceTime(source, at - source.start) });
    await bin.load();
    if (!engine.findClip(source.id)) return;
    engine.dispatch("clip.freeze-insert", { clipId: source.id, time: at, mediaId: item.id, label: item.name, hold: 3 });
  };
  editorVerbs.freeze = () => void freeze().catch(error => window.alert(error instanceof Error ? error.message : String(error)));
  editorVerbs.split = () => {
    const s = engine.snapshot;
    const ids = selectedSet();
    engine.dispatch("clips.split", { clipIds: ids, time: s.playhead });
  };
  editorVerbs.duplicate = () => duplicate();
  editorVerbs.remove = () => { const ids = selectedSet(); if (ids.length > 1) engine.dispatch("clips.remove", ids); else if (ids[0]) engine.dispatch("clip.remove", ids[0]); };

  const detach = async () => {
    const found = selection(); if (!found?.clip.mediaId || found.clip.kind !== "video") return;
    const source = found.clip;
    const item = await api(`/api/media/${source.mediaId}/detach`, {});
    await bin.load();
    if (!engine.findClip(source.id)) return;
    engine.dispatch("clip.detach", { clipId: source.id, mediaId: item.id, label: item.name });
  };
  const typing = () => !!document.activeElement?.matches("input, textarea, [contenteditable=true]");
  const history = (step: "undo" | "redo") => { if (typing()) document.execCommand(step); else engine.dispatch(`history.${step}`); };
  addCommands(
    { id: "edit.undo", menu: "edit", label: () => text("Undo"), keys: "mod+z", native: true, run: () => history("undo") },
    { id: "edit.redo", menu: "edit", label: () => text("Redo"), keys: "mod+shift+z", native: true, run: () => history("redo") },
    { id: "edit.copy-clip", menu: "edit", label: () => text("Copy clip"), keys: "mod+c", separator: true, run: copy },
    { id: "edit.paste-clip", menu: "edit", label: () => text("Paste clip"), keys: "mod+v", run: paste },
    { id: "edit.duplicate", menu: "edit", label: () => text("Duplicate clip"), keys: "mod+d", run: duplicate },
    { id: "edit.select-all", menu: "edit", label: () => t("edit.selectAll"), keys: "mod+a", run: () => engine.dispatch("clip.select-all", {}) },
    { id: "edit.marker", menu: "edit", label: () => t("marker.add"), keys: "m", run: () => engine.dispatch("marker.add", { t: engine.snapshot.playhead }) },
    { id: "edit.split", menu: "edit", label: () => text("Split at playhead"), keys: "s", run: () => { const ids = selectedSet(); if (ids.length) engine.dispatch("clips.split", { clipIds: ids, time: engine.snapshot.playhead }); } },
    { id: "edit.rejoin", menu: "edit", label: () => text("Rejoin"), run: () => engine.dispatch("clip.rejoin", { clipIds: selectedSet() }), reason: () => {
      const verdict = rejoinEligibility(engine.snapshot, selectedSet());
      return verdict.ok ? null : t(verdict.reason);
    } },
    { id: "edit.freeze", menu: "edit", label: () => text("Freeze frame"), keys: "f", run: () => freeze() },
    { id: "edit.detach-audio", menu: "edit", label: () => text("Detach audio"), run: detach },
    { id: "edit.reattach-audio", menu: "edit", label: () => text("Reattach audio"), run: () => { const id = engine.snapshot.selectedClipId; if (id) engine.dispatch("clip.reattach", { clipId: id }); }, reason: () => {
      const id = engine.snapshot.selectedClipId;
      const found = id ? engine.findClip(id) : null;
      if (!found) return t("rejoin.need-two");
      const clips = engine.snapshot.timelines[engine.snapshot.activeTimeline].tracks.flatMap((track) => track.clips);
      const paired = found.clip.detachedFrom ? clips.some((c) => c.id === found.clip.detachedFrom) : clips.some((c) => c.detachedFrom === found.clip.id);
      return paired ? null : t("reattach.no-partner");
    } },
    { id: "edit.sync-sound", menu: "edit", label: () => t("sync.title"), run: () => openSyncDialog(engine) },
    { id: "edit.delete", menu: "edit", label: () => text("Delete clip"), keys: "delete", run: () => { const ids = selectedSet(); if (ids.length > 1) engine.dispatch("clips.remove", ids); else if (ids[0]) engine.dispatch("clip.remove", ids[0]); } },
    { id: "view.zoom-in", menu: "view", label: () => t("scale.in"), keys: "mod+=", native: true, run: () => zoomIn() },
    { id: "view.zoom-out", menu: "view", label: () => t("scale.out"), keys: "mod+-", native: true, run: () => zoomOut() },
    { id: "view.zoom-reset", menu: "view", label: () => t("scale.reset"), keys: "mod+0", native: true, run: () => zoomReset() },
    { id: "view.play", menu: "view", label: () => t("key.play"), keys: "space", separator: true, run: () => engine.dispatch("transport.toggle") },
    { id: "view.start", menu: "view", label: () => text("Start"), keys: "home", run: () => engine.dispatch("transport.home") },
    { id: "view.end", menu: "view", label: () => text("End"), keys: "end", run: () => engine.dispatch("transport.end") },
  );
  const editBtn = document.querySelector<HTMLButtonElement>('.titlebar-left .menu-item[data-ref="edit"]');
  const viewBtn = document.querySelector<HTMLButtonElement>('.titlebar-left .menu-item[data-ref="view"]');
  if (editBtn) bindCommandMenu(editBtn, "edit");
  if (viewBtn) bindCommandMenu(viewBtn, "view");
  const menuBarZooms = MAC && "__TAURI_INTERNALS__" in window;
  window.addEventListener("keydown", (event) => {
    if (!menuBarZooms && scaleChord(event)) event.preventDefault();
  });
  // A card that is a button for the keyboard (the effect, look, template and
  // media cards carry role="button" and a tabindex) fires its click on Enter
  // or Space; native buttons already do, the timeline's clips have their own.
  document.addEventListener("keydown", event => {
    const target = event.target as HTMLElement;
    if (!(target instanceof HTMLElement) || target.getAttribute("role") !== "button" || target.matches("button, a, input, select, textarea, .clip")) return;
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    event.stopPropagation();
    target.click();
  }, true);
  document.addEventListener("keydown", event => {
    const target = event.target as HTMLElement;
    if (target.closest("input,textarea,select,[contenteditable=true]") || document.querySelector(".modal-scrim:not([hidden]),.start-overlay:not([hidden])")) return;
    const modifier = event.metaKey || event.ctrlKey;
    const key = event.key.toLowerCase();
    if (modifier && ["c", "v", "d"].includes(key)) { event.preventDefault(); ({ c: copy, v: paste, d: duplicate })[key as "c" | "v" | "d"](); }
    const underPlayhead = (): string[] => {
      const s = engine.snapshot;
      const tracks = s.timelines[s.activeTimeline].tracks;
      return tracks.filter((track) => !track.locked).flatMap((track) => track.clips.filter((c) => s.playhead > c.start && s.playhead < c.start + c.duration).map((c) => c.id));
    };
    if (modifier && key === "b") {
      event.preventDefault();
      engine.dispatch("clips.split", { clipIds: underPlayhead(), time: engine.snapshot.playhead });
      return;
    }
    if (!modifier && key === "s") {
      event.preventDefault();
      const ids = selectedSet();
      engine.dispatch("clips.split", { clipIds: ids.length ? ids : underPlayhead().slice(0, 1), time: engine.snapshot.playhead });
      return;
    }
    if (!modifier && key === "f") {
      event.preventDefault();
      void freeze().catch(error => window.alert(error instanceof Error ? error.message : String(error)));
      return;
    }
    if (!modifier && [" ", "k", "j", "l", "arrowleft", "arrowright", "home", "end"].includes(key)) {
      event.preventDefault();
      if (key === " " || key === "k") engine.dispatch("transport.toggle");
      if (key === "l") engine.play();
      if (key === "j" || key === "arrowleft") { engine.pause(); engine.dispatch("transport.step", event.shiftKey ? -10 : -1); }
      if (key === "arrowright") { engine.pause(); engine.dispatch("transport.step", event.shiftKey ? 10 : 1); }
      if (key === "home" || key === "end") engine.dispatch(`transport.${key}`);
    }
  });
  const toolbar = document.querySelector(".pane-timeline") ?? document;
  const control = (ref: string) => toolbar.querySelector<HTMLButtonElement>(`[data-ref="${ref}"]`);
  control("act-ripple")?.addEventListener("click", () => { const found = selection(); if (found) engine.dispatch("clip.ripple-delete", { clipId: found.clip.id }); });
  control("act-detach")?.addEventListener("click", () => { void detach().catch(error => window.alert(error.message)); });
  control("chip-captions")?.addEventListener("click", () => { document.querySelector<HTMLButtonElement>('[data-tab="Text"]')?.click(); document.querySelector<HTMLElement>('[data-ref="transcribe"]')?.focus(); });
  const speak = control("chip-speak");
  if (speak) { speak.disabled = false; speak.addEventListener("click", () => { document.querySelector<HTMLButtonElement>(".titlebar-right .tool-chip")?.click(); document.querySelector<HTMLButtonElement>('[data-page="speech"]')?.click(); }); }
  const focusChip = control("chip-focus");
  if (focusChip) installFocusMoves(focusChip, engine, bin);
  control("chip-device")?.addEventListener("click", () => { void addDeviceClip(engine).catch((error) => window.alert(error.message)); });
  installDeviceStage(engine);
  installKeymap(engine);
  control("chip-detach")?.addEventListener("click", () => { void detach().catch(error => window.alert(error.message)); });
}
