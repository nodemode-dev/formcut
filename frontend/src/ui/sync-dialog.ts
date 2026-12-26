import { api } from "../engine/api";
import { adoptProject, holdAutosave, saveProject } from "../engine/persistence";
import type { ProjectEngine } from "../engine/project";
import { trackLabels } from "../engine/tracks";
import type { Clip, Track } from "../engine/types";
import { t } from "../i18n";
import { text } from "../i18n/text";
import { icon } from "./icons";
import { escapeHtml } from "./safe-text";
import "../styles/upscale.css";
import "../styles/sync-dialog.css";

interface SyncItem {
  clipId: string;
  matched: boolean;
  offset: number;
  confidence: number;
  driftPpm: number | null;
  corrected: boolean;
  reason: string | null;
  /** The match may be another playing of the same sound: to be checked by ear. */
  doubtful: boolean;
  /** How far a doubtful match would have moved the clip, which was left where it is. */
  suggested: number | null;
}

interface SyncResult {
  items: SyncItem[];
  /** How much later everything starts, when a clip belonged before the timeline's start. */
  shift?: number;
}

interface SyncStatus {
  state: "running" | "done" | "failed" | "cancelled";
  progress: number;
  message?: string;
  result?: SyncResult;
}

/** The engine's job record: its own words (state, message) or those of every other job (status, error). */
interface JobRecord extends Partial<Omit<SyncStatus, "state">> {
  state?: string;
  status?: string;
  error?: string;
}

interface Spot {
  clip: Clip;
  track: Track;
  where: string;
}

type Scope = "selected" | "all";

const POLL_MS = 400;
const LOST_AFTER = 5;

const fill = (template: string, values: Record<string, string | number>) => template.replace(/\{(\w+)\}/g, (whole, name: string) => String(values[name] ?? whole));
const signed = (value: number, digits: number) => {
  const shown = value.toFixed(digits);
  return Number(shown) === 0 ? (0).toFixed(digits) : value > 0 ? `+${shown}` : shown;
};
const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;
const pause = (ms: number) => new Promise<void>((resolve) => window.setTimeout(resolve, ms));

async function rpc<T>(method: string, params: Record<string, unknown>): Promise<T> {
  const reply = await api<{ result?: T; error?: { message: string } }>("/api/rpc", { jsonrpc: "2.0", id: Date.now(), method, params });
  if (reply.error) throw new Error(reply.error.message);
  return reply.result as T;
}

const job = (jobId: string) => ({ jobId, id: jobId });

async function syncStatus(jobId: string): Promise<SyncStatus> {
  const record = await rpc<JobRecord>("sync.status", job(jobId));
  const word = record.state ?? record.status ?? "";
  const state = word === "done" || word === "cancelled" ? word : word === "failed" || word === "error" ? "failed" : "running";
  return { state, progress: record.progress ?? 0, message: record.message || record.error, result: record.result };
}

const HELD = new Set(["locked", "magnetic", "before-start"]);
const DEAF = new Set(["missing", "unreadable", "reversed", "live", "too-short"]);
const QUIET = new Set(["silent", "no-sound", "no sound"]);
const stayed = (item: SyncItem) => item.suggested !== null && item.suggested !== undefined;
const moved = (item: SyncItem) => item.matched && !stayed(item) && !HELD.has(item.reason ?? "");
const why = (item: SyncItem) => {
  const reason = item.reason ?? "";
  if (item.matched) return t("sync.held");
  return t(QUIET.has(reason) ? "sync.silent" : DEAF.has(reason) ? "sync.cannot" : "sync.noMatch");
};

function soundSpots(engine: ProjectEngine): Spot[] {
  const state = engine.snapshot;
  const tracks = state.timelines[state.activeTimeline].tracks;
  const labels = trackLabels(tracks);
  return tracks.flatMap((track, index) => track.clips
    .filter((clip) => (clip.kind === "video" || clip.kind === "audio") && clip.mediaId)
    .map((clip) => ({ clip, track, where: labels[index] })));
}

let current: { busy: () => boolean; close: () => void; focus: () => void } | null = null;

/**
 * Line up by sound: which clips, which one is the reference, then the engine's
 * job with its progress, then what moved. The question is modal; the results
 * are not, so the clip a row selects can be seen on the timeline behind them.
 */
export function openSyncDialog(engine: ProjectEngine): void {
  if (current?.busy()) { current.focus(); return; }
  current?.close();

  const timelineId = engine.snapshot.timelines[engine.snapshot.activeTimeline].id;
  const spots = soundSpots(engine);
  const chosen = new Set(engine.snapshot.selection.length ? engine.snapshot.selection : engine.snapshot.selectedClipId ? [engine.snapshot.selectedClipId] : []);
  const picked = spots.filter((spot) => chosen.has(spot.clip.id));
  const inScope = (scope: Scope) => (scope === "selected" ? picked : spots);
  const ownTracks = [...new Set(spots.map((spot) => spot.track))];
  const trackSpots = (track: Track) => spots.filter((spot) => spot.track === track);
  const length = (list: Spot[]) => list.reduce((sum, spot) => sum + spot.clip.duration, 0);
  const longest = (list: Spot[]) => [...list].sort((a, b) => b.clip.duration - a.clip.duration)[0];

  let scope: Scope = chosen.size > 1 && picked.length ? "selected" : "all";
  let unmatched: "leave" | "track" = "leave";
  let phase: "setup" | "running" | "results" = "setup";
  let jobId: string | null = null;
  let cancelling = false;
  let shown = -1;
  let unsubscribe: (() => void) | null = null;
  const back = document.activeElement instanceof HTMLElement ? document.activeElement : null;

  const option = (value: string, label: string) => `<option value="${escapeHtml(value)}">${escapeHtml(label)}</option>`;
  const choice = (group: string, value: string, label: string) => `<button type="button" class="upscale-choice" role="radio" data-${group}="${value}">${escapeHtml(label)}</button>`;
  const dialog = document.createElement("dialog");
  dialog.className = "upscale-dialog sync-dialog";
  dialog.setAttribute("aria-label", t("sync.title"));
  dialog.innerHTML = `
    <div class="upscale-head">
      <h3>${escapeHtml(t("sync.title"))}</h3>
      <button type="button" class="upscale-x" data-ref="x" aria-label="${escapeHtml(t("btn.close"))}">${icon("close")}</button>
    </div>
    <fieldset class="sync-setup" data-ref="setup">
      <div class="upscale-group" role="radiogroup" aria-label="${escapeHtml(t("sync.scope"))}" data-ref="scope">
        <span class="upscale-label">${escapeHtml(t("sync.scope"))}</span>
        ${choice("scope", "selected", fill(t("sync.scope.selected"), { n: picked.length }))}
        ${choice("scope", "all", fill(t("sync.scope.all"), { n: spots.length }))}
      </div>
      <label class="upscale-group">
        <span class="upscale-label">${escapeHtml(t("sync.reference"))}</span>
        <select class="sync-select" data-ref="reference" data-no-i18n>
          <optgroup label="${escapeHtml(t("sync.tracks"))}">${ownTracks.map((track) => option(`t:${track.id}`, `${trackSpots(track)[0].where} · ${track.name}`)).join("")}</optgroup>
          <optgroup label="${escapeHtml(t("sync.scope"))}">${spots.map((spot) => option(`c:${spot.clip.id}`, `${spot.clip.label} · ${spot.where} · ${clock(spot.clip.start)}`)).join("")}</optgroup>
        </select>
        <span class="sync-hint">${escapeHtml(t("sync.reference.hint"))}</span>
      </label>
      <div class="upscale-group">
        <label class="sync-toggle"><input type="checkbox" data-ref="drift" checked /><span>${escapeHtml(t("sync.drift"))}</span></label>
        <span class="sync-hint">${escapeHtml(t("sync.drift.hint"))}</span>
      </div>
      <div class="upscale-group" role="radiogroup" aria-label="${escapeHtml(t("sync.unmatched"))}" data-ref="unmatched">
        <span class="upscale-label">${escapeHtml(t("sync.unmatched"))}</span>
        ${choice("unmatched", "leave", t("sync.unmatched.leave"))}
        ${choice("unmatched", "track", t("sync.unmatched.track"))}
      </div>
    </fieldset>
    <div class="upscale-bar sync-bar" data-ref="bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-label="${escapeHtml(t("sync.title"))}"><span data-ref="fill"></span></div>
    <p class="sync-note" data-ref="note" role="status"></p>
    <div class="sync-results" data-ref="results" hidden></div>
    <div class="upscale-foot">
      <button type="button" class="upscale-button" data-ref="cancel">${escapeHtml(t("export.cancel"))}</button>
      <button type="button" class="upscale-button is-primary" data-ref="go">${escapeHtml(t("sync.start"))}</button>
    </div>`;
  const ref = <T extends HTMLElement = HTMLElement>(name: string) => dialog.querySelector<T>(`[data-ref="${name}"]`)!;
  const reference = ref<HTMLSelectElement>("reference");
  const go = ref<HTMLButtonElement>("go");
  const cancel = ref<HTMLButtonElement>("cancel");
  const note = (message: string, fault = false) => {
    const el = ref("note");
    if (el.textContent !== message) el.textContent = message;
    el.classList.toggle("is-fault", fault);
  };

  const suggest = () => {
    const list = inScope(scope);
    if (!list.length) return;
    const tracks = [...new Set(list.map((spot) => spot.track))].sort((a, b) => length(trackSpots(b)) - length(trackSpots(a)));
    reference.value = tracks.length > 1 ? `t:${tracks[0].id}` : `c:${longest(list).clip.id}`;
  };
  const referenceSpots = () => {
    const [kind, id] = [reference.value.slice(0, 1), reference.value.slice(2)];
    return spots.filter((spot) => (kind === "t" ? spot.track.id : spot.clip.id) === id);
  };
  const plan = () => {
    const anchors = referenceSpots();
    const others = inScope(scope).filter((spot) => !anchors.includes(spot));
    const movers = others.filter((spot) => !spot.track.locked && !spot.track.magnetic);
    let problem = "";
    let hint = "";
    if (!spots.length) problem = t("sync.noSound");
    else if (spots.length < 2) problem = t("sync.oneClip");
    else if (!others.length) problem = t("sync.onlyReference");
    else if (!movers.length) problem = t("sync.fixed");
    else if (movers.length < others.length) hint = t("sync.fixed");
    return { anchors, movers, problem, hint };
  };
  const refresh = () => {
    const running = phase === "running";
    for (const [group, value] of [["scope", scope], ["unmatched", unmatched]] as const) {
      for (const button of ref(group).querySelectorAll<HTMLButtonElement>("button")) {
        button.setAttribute("aria-checked", String((button.dataset[group] ?? "") === value));
        if (button.dataset.scope === "selected") button.disabled = !picked.length;
      }
    }
    ref<HTMLFieldSetElement>("setup").disabled = running || spots.length < 2;
    ref("bar").classList.toggle("is-on", running);
    go.disabled = running || !!plan().problem;
    cancel.disabled = cancelling;
  };
  const revise = () => {
    const { problem, hint } = plan();
    note(problem || hint, !!problem);
    refresh();
  };
  const progress = (value: number) => {
    const percent = Math.round(Math.min(1, Math.max(0, value || 0)) * 100);
    if (percent === shown) return;
    shown = percent;
    ref("fill").style.width = `${percent}%`;
    ref("bar").setAttribute("aria-valuenow", String(percent));
  };

  const finish = () => {
    if (current !== self) return;
    current = null;
    unsubscribe?.();
    dialog.close();
    dialog.remove();
    if (back?.isConnected && document.activeElement === document.body) back.focus({ preventScroll: true });
  };
  const askCancel = () => {
    if (cancelling) return;
    cancelling = true;
    refresh();
    if (jobId) void rpc("sync.cancel", job(jobId)).catch(() => { cancelling = false; refresh(); });
  };
  const leave = () => { if (phase === "running") askCancel(); else finish(); };

  const watch = async (id: string): Promise<SyncStatus> => {
    let misses = 0;
    for (;;) {
      try {
        const status = await syncStatus(id);
        misses = 0;
        progress(status.progress);
        if (status.state !== "running") return status;
      } catch (error) {
        misses += 1;
        if (misses >= LOST_AFTER) throw error;
      }
      await pause(POLL_MS);
    }
  };

  const selectClip = (clipId: string) => {
    const state = engine.snapshot;
    const index = state.timelines.findIndex((timeline) => timeline.tracks.some((track) => track.clips.some((clip) => clip.id === clipId)));
    if (index < 0) return;
    if (index !== state.activeTimeline) engine.dispatch("timeline.activate", index);
    engine.dispatch("clip.select", clipId);
    const scroller = document.querySelector<HTMLElement>(".pane-timeline .tl-scroller");
    const node = scroller?.querySelector<HTMLElement>(`.clip[data-clip="${CSS.escape(clipId)}"]`);
    if (!scroller || !node) return;
    const view = scroller.getBoundingClientRect();
    const box = node.getBoundingClientRect();
    const heads = scroller.querySelector(".tl-corner")?.getBoundingClientRect();
    const left = heads?.right ?? view.left;
    const top = heads?.bottom ?? view.top;
    if (box.left < left || box.right > view.right) scroller.scrollLeft += box.left - left - Math.max(24, (view.right - left - box.width) / 2);
    if (box.top < top) scroller.scrollTop += box.top - top;
    else if (box.bottom > view.bottom) scroller.scrollTop += box.bottom - view.bottom;
  };

  const rowHtml = (item: SyncItem) => {
    const spot = spots.find((entry) => entry.clip.id === item.clipId);
    const name = `<span class="sync-name" data-no-i18n title="${escapeHtml(spot?.clip.label ?? "")}"><span dir="auto">${escapeHtml(spot?.clip.label ?? item.clipId)}</span><small>${escapeHtml(spot?.where ?? "")}</small></span>`;
    if (!moved(item)) {
      const reason = stayed(item) ? escapeHtml(t("sync.unsure")).replace("{s}", `<bdi dir="ltr">${signed(item.suggested!, 3)}</bdi>`) : escapeHtml(why(item));
      return `<button type="button" class="sync-row is-unmatched" data-row="${escapeHtml(item.clipId)}">${name}<span class="sync-reason">${reason}</span></button>`;
    }
    const drift = item.driftPpm === null || item.driftPpm === undefined ? "" : `<bdi dir="ltr">${signed(item.driftPpm, 1)} ppm</bdi>${item.corrected ? `<small>${escapeHtml(t("sync.corrected"))}</small>` : ""}`;
    return `<button type="button" class="sync-row" data-row="${escapeHtml(item.clipId)}">${name}<span class="sync-value"><bdi dir="ltr">${signed(item.offset, 3)} s</bdi></span><span class="sync-value"><bdi dir="ltr">${Math.round(Math.min(1, Math.max(0, item.confidence || 0)) * 100)}%</bdi>${item.doubtful ?`<small>${escapeHtml(t("sync.check"))}</small>` : ""}</span><span class="sync-value">${drift}</span></button>`;
  };

  const markRows = () => {
    const state = engine.snapshot;
    const alive = new Set(state.timelines.flatMap((timeline) => timeline.tracks.flatMap((track) => track.clips.map((clip) => clip.id))));
    for (const row of ref("results").querySelectorAll<HTMLButtonElement>("[data-row]")) {
      row.disabled = !alive.has(row.dataset.row!);
      row.classList.toggle("is-selected", state.selection.includes(row.dataset.row!));
    }
  };

  const showResults = (items: SyncItem[], shift: number) => {
    const matched = items.filter(moved).length;
    const later = shift > 0 ? ` ${fill(t("sync.later"), { s: shift.toFixed(2) })}` : "";
    phase = "results";
    ref("results").innerHTML = `<div class="sync-row sync-row-head"><span>${escapeHtml(t("sync.col.clip"))}</span><span class="sync-value">${escapeHtml(t("sync.col.shift"))}</span><span class="sync-value">${escapeHtml(t("sync.col.match"))}</span><span class="sync-value">${escapeHtml(t("sync.col.drift"))}</span></div>${items.map(rowHtml).join("")}`;
    ref("setup").hidden = true;
    ref("bar").hidden = true;
    ref("results").hidden = false;
    go.hidden = true;
    cancel.textContent = t("btn.close");
    const some = fill(t("sync.some"), { n: matched, total: items.length });
    note(matched ? `${some}${later} ${t("sync.undo")}` : items.some(stayed) ? some : t("sync.none"));
    refresh();
    markRows();
    unsubscribe = engine.subscribe((_state, changed) => { if (changed === "clip-selection" || changed === "clips") markRows(); });
    dialog.close();
    dialog.classList.add("is-results");
    dialog.show();
    (dialog.querySelector<HTMLElement>("[data-row]:not(:disabled)") ?? cancel).focus({ preventScroll: true });
  };

  const start = async () => {
    const { anchors, movers, problem } = plan();
    if (phase !== "setup" || problem) return;
    phase = "running";
    cancelling = false;
    jobId = null;
    shown = -1;
    progress(0);
    note(t("sync.listening"));
    refresh();
    cancel.focus();
    const release = await holdAutosave();
    let status: SyncStatus | null = null;
    let fault = "";
    try {
      const saved = await saveProject(engine);
      if (!saved) throw new Error(text("The project could not be saved first"));
      const anchorIds = anchors.map((spot) => spot.clip.id);
      if (!cancelling) {
        const started = await rpc<{ jobId?: string; id?: string }>("sync.start", {
          id: saved.id,
          timelineId,
          clipIds: [...anchorIds, ...movers.map((spot) => spot.clip.id)],
          reference: anchorIds,
          drift: ref<HTMLInputElement>("drift").checked,
          unmatched,
        });
        jobId = started.jobId ?? started.id ?? null;
        if (!jobId) throw new Error(t("sync.failed"));
        if (cancelling) await rpc("sync.cancel", job(jobId));
        status = await watch(jobId);
        if (status.state === "failed") fault = status.message || t("sync.failed");
      }
    } catch (error) {
      fault = error instanceof Error ? error.message : String(error);
    }
    try {
      if (jobId) await adoptProject(engine);
    } catch (error) {
      fault ||= error instanceof Error ? error.message : String(error);
    } finally {
      release();
    }
    cancelling = false;
    if (status?.state === "done" && !fault) {
      const anchorIds = new Set(anchors.map((spot) => spot.clip.id));
      showResults((status.result?.items ?? []).filter((item) => !anchorIds.has(item.clipId)), status.result?.shift ?? 0);
      return;
    }
    phase = "setup";
    refresh();
    note(fault || t("sync.cancelled"), !!fault);
    go.focus();
  };

  const self = { busy: () => phase === "running", close: finish, focus: () => dialog.focus() };

  ref("scope").addEventListener("click", (event) => {
    const button = (event.target as HTMLElement).closest<HTMLButtonElement>("[data-scope]");
    if (!button || button.disabled || button.dataset.scope === scope) return;
    scope = button.dataset.scope as Scope;
    suggest();
    revise();
  });
  ref("unmatched").addEventListener("click", (event) => {
    const button = (event.target as HTMLElement).closest<HTMLButtonElement>("[data-unmatched]");
    if (!button || button.disabled) return;
    unmatched = button.dataset.unmatched as "leave" | "track";
    refresh();
  });
  reference.addEventListener("change", revise);
  ref("results").addEventListener("click", (event) => {
    const row = (event.target as HTMLElement).closest<HTMLButtonElement>("[data-row]");
    if (row && !row.disabled) selectClip(row.dataset.row!);
  });
  go.addEventListener("click", () => void start());
  cancel.addEventListener("click", leave);
  ref("x").addEventListener("click", leave);
  dialog.addEventListener("cancel", (event) => { event.preventDefault(); leave(); });
  dialog.addEventListener("keydown", (event) => {
    event.stopPropagation();
    if (event.key !== "Escape") return;
    event.preventDefault();
    leave();
  });

  suggest();
  revise();
  document.body.append(dialog);
  current = self;
  dialog.showModal();
  (go.disabled ? cancel : go).focus();
}
