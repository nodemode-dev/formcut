import type { ProjectEngine } from "./project";
import type { ProjectState, Timeline } from "./types";
import { blankProject, type ProjectFormat } from "./seed";

const API = "/api/projects";
export const SAVE_CONFLICT = "formcut:save-conflict";
export const SAVE_FILE_ERROR = "formcut:save-file-error";

export interface ProjectSummary {
  id: string;
  title: string;
  fileError?: string;
}

/** Which projects' files could not be written at their last save, kept here so the home screen can say so. */
const FILE_ERRORS = "formcut.file-errors";
export function fileErrors(): Record<string, string> {
  try { return JSON.parse(localStorage.getItem(FILE_ERRORS) ?? "{}") as Record<string, string>; } catch { return {}; }
}
export function noteFileError(id: string, message = ""): void {
  const all = fileErrors();
  if ((all[id] ?? "") === message) return;
  if (message) all[id] = message;
  else delete all[id];
  try { localStorage.setItem(FILE_ERRORS, JSON.stringify(all)); } catch { return; }
}

/** The title and time of the stored copy, for saying what changed outside. */
export async function storedCopy(id: string): Promise<{ title: string; updated: number } | null> {
  try {
    const res = await fetch(`${API}/${id}`);
    if (!res.ok) return null;
    const record = (await res.json()) as ProjectRecord;
    return { title: record.title, updated: Number(record.updated) || 0 };
  } catch {
    return null;
  }
}

interface ProjectRecord {
  updated?: number;
  revision?: number;
  fileError?: string;
  id: string;
  title: string;
  width: number;
  height: number;
  fps: number;
  timelines: Timeline[];
  activeTimeline?: number;
  background?: unknown;
  syncFolder?: string;
  outputColour?: ProjectState["outputColour"];
}

export async function saveProject(engine: ProjectEngine): Promise<ProjectSummary | null> {
  const s = engine.snapshot;
  const openId = s.projectId;
  const opened = engine.loadCount;
  const key = journalKey(engine);
  const signature = JSON.stringify([s.title, engine.baseFormat, s.timelines, s.activeTimeline]);
  const body = JSON.stringify({
    title: s.title,
    width: engine.baseFormat.width,
    height: engine.baseFormat.height,
    fps: engine.baseFormat.fps,
    timelines: s.timelines,
    activeTimeline: s.activeTimeline,
    background: (s as unknown as Record<string, unknown>).background,
    syncFolder: s.syncFolder,
    outputColour: s.outputColour,
    revision: s.revision ?? 0,
  });
  const url = s.projectId ? `${API}/${s.projectId}` : API;
  try {
    const res = await fetch(url, {
      method: s.projectId ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      body,
    });
    if (res.status === 409) window.dispatchEvent(new Event(SAVE_CONFLICT));
    if (!res.ok) return null;
    const record = (await res.json()) as ProjectRecord;
    noteFileError(record.id, record.fileError);
    if (engine.snapshot.projectId === openId && engine.loadCount === opened) {
      const current = engine.snapshot;
      const unchanged = signature === JSON.stringify([current.title, engine.baseFormat, current.timelines, current.activeTimeline]);
      engine.dispatch("project.saved", { id: record.id, revision: record.revision, unchanged });
      window.dispatchEvent(new CustomEvent(SAVE_FILE_ERROR, { detail: record.fileError ?? "" }));
      void clearJournal(key);
      if (journalKey(engine) !== key) void clearJournal(journalKey(engine));
    }
    return { id: record.id, title: record.title, fileError: record.fileError };
  } catch {
    return null;
  }
}

export async function listProjects(): Promise<ProjectSummary[]> {
  try {
    const res = await fetch(API);
    if (!res.ok) return [];
    const records = (await res.json()) as ProjectRecord[];
    return records.map((r) => ({ id: r.id, title: r.title }));
  } catch {
    return [];
  }
}

export async function openProject(engine: ProjectEngine, id: string): Promise<boolean> {
  try {
    const res = await fetch(`${API}/${id}`);
    if (!res.ok) return false;
    const record = (await res.json()) as ProjectRecord;
    engine.dispatch("project.load", {
      projectId: record.id,
      revision: record.revision ?? 0,
      title: record.title,
      width: record.width,
      height: record.height,
      fps: record.fps,
      timelines: record.timelines,
      activeTimeline: record.activeTimeline ?? 0,
      background: record.background,
      syncFolder: record.syncFolder,
      outputColour: record.outputColour,
    });
    return true;
  } catch {
    return false;
  }
}

export function newProject(engine: ProjectEngine, format?: ProjectFormat, magneticMain?: boolean): void {
  const blank = blankProject(format);
  if (magneticMain) {
    const main = blank.timelines[0]?.tracks.find((track) => /video/i.test(track.name)) ?? blank.timelines[0]?.tracks[0];
    if (main) main.magnetic = true;
  }
  engine.dispatch("project.load", {
    projectId: null,
    title: blank.title,
    width: blank.width,
    height: blank.height,
    fps: blank.fps,
    timelines: blank.timelines,
    duration: blank.duration,
  });
}

// --- autosave and the recovery journal (S1, S2) --------------------------------

const AUTOSAVE_STORE = "formcut.autosave";
const AUTOSAVE_DEBOUNCE_MS = 2000;
const AUTOSAVE_MAX_WAIT_MS = 30000;

export const autosaveEnabled = (): boolean => {
  try { return localStorage.getItem(AUTOSAVE_STORE) !== "off"; } catch { return true; }
};
export const setAutosaveEnabled = (on: boolean): void => {
  try { localStorage.setItem(AUTOSAVE_STORE, on ? "on" : "off"); } catch { return; }
};

const autosave = { held: 0, running: null as Promise<void> | null, resume: () => undefined as void };

/** Holds autosave while a job edits the saved project, after waiting for a save on its way; the returned call lets it go on. */
export async function holdAutosave(): Promise<() => void> {
  autosave.held += 1;
  await autosave.running;
  let released = false;
  return () => {
    if (released) return;
    released = true;
    autosave.held -= 1;
    if (!autosave.held) autosave.resume();
  };
}

/** Takes the project as a finished job left it on disk, as one undo step; nothing changes when the job saved nothing. */
export async function adoptProject(engine: ProjectEngine): Promise<void> {
  const id = engine.snapshot.projectId;
  const res = await fetch(`${API}/${id}`);
  if (!res.ok) throw new Error(`Request failed (${res.status})`);
  const record = (await res.json()) as ProjectRecord;
  if (engine.snapshot.projectId !== id || (record.revision ?? 0) === (engine.snapshot.revision ?? 0)) return;
  engine.dispatch("project.adopt", { timelines: record.timelines, revision: record.revision ?? 0 });
}

export interface JournalSummary { key: string; written: number; revision: number; title: string }

const journalKey = (engine: ProjectEngine) => engine.snapshot.projectId ?? "unsaved";

function journalDocument(engine: ProjectEngine) {
  const s = engine.snapshot;
  return { title: s.title, width: engine.baseFormat.width, height: engine.baseFormat.height, fps: engine.baseFormat.fps, timelines: s.timelines, activeTimeline: s.activeTimeline, background: (s as unknown as Record<string, unknown>).background, syncFolder: s.syncFolder, outputColour: s.outputColour };
}

export async function listJournals(): Promise<JournalSummary[]> {
  try {
    const res = await fetch("/api/recovery");
    return res.ok ? ((await res.json()) as JournalSummary[]) : [];
  } catch {
    return [];
  }
}

export async function clearJournal(key: string): Promise<void> {
  try { await fetch(`/api/recovery/${key}`, { method: "DELETE", headers: { "x-formcut-local": "1" } }); } catch { return; }
}

export async function restoreJournal(engine: ProjectEngine, key: string): Promise<boolean> {
  try {
    const res = await fetch(`/api/recovery/${key}`);
    if (!res.ok) return false;
    const record = (await res.json()) as { revision: number; document: ProjectRecord };
    const doc = record.document;
    engine.dispatch("project.load", {
      projectId: key === "unsaved" ? null : key,
      revision: record.revision,
      title: doc.title,
      width: doc.width,
      height: doc.height,
      fps: doc.fps,
      timelines: doc.timelines,
      activeTimeline: doc.activeTimeline ?? 0,
      background: doc.background,
      syncFolder: doc.syncFolder,
      outputColour: doc.outputColour,
      saved: false,
    });
    return true;
  } catch {
    return false;
  }
}

/** Watches the engine: journals every change, autosaves quietly, and reports state for the titlebar. */
export function installAutosave(engine: ProjectEngine, onState: (state: "idle" | "saving" | "saved" | "conflict") => void): void {
  let debounce = 0;
  let oldest = 0;
  let saving = false;
  let dirtyWhileSaving = false;

  const writeJournal = () => {
    void fetch("/api/recovery", {
      method: "PUT",
      headers: { "Content-Type": "application/json", "x-formcut-local": "1" },
      body: JSON.stringify({ key: journalKey(engine), revision: engine.snapshot.revision ?? 0, document: journalDocument(engine) }),
    }).catch(() => undefined);
  };

  const run = async () => {
    debounce = 0;
    oldest = 0;
    if (autosave.held) return;
    if (saving) { dirtyWhileSaving = true; return; }
    saving = true;
    onState("saving");
    const key = journalKey(engine);
    const result = await saveProjectChecked(engine);
    saving = false;
    if (result === "conflict") { onState("conflict"); return; }
    if (result === "saved") {
      void clearJournal(key);
      if (journalKey(engine) !== key) void clearJournal(journalKey(engine));
      onState("saved");
    } else {
      onState("idle");
    }
    if (dirtyWhileSaving) { dirtyWhileSaving = false; schedule(); }
  };

  const schedule = () => {
    if (!autosaveEnabled()) return;
    const now = performance.now();
    if (!oldest) oldest = now;
    window.clearTimeout(debounce);
    const wait = Math.min(AUTOSAVE_DEBOUNCE_MS, Math.max(0, oldest + AUTOSAVE_MAX_WAIT_MS - now));
    debounce = window.setTimeout(() => {
      const turn = run();
      if (saving && autosave.running === null) autosave.running = turn.finally(() => { autosave.running = null; });
    }, wait);
  };
  autosave.resume = () => { if (!engine.snapshot.saved) schedule(); };

  engine.subscribe((state, changed) => {
    if (changed !== "clips" && changed !== "timeline" && changed !== "project") return;
    if (state.saved) return;
    writeJournal();
    schedule();
  });
}

/** The save path with the conflict made visible: "saved", "conflict" (local copy kept) or "failed". */
export async function saveProjectChecked(engine: ProjectEngine, over?: number): Promise<"saved" | "conflict" | "failed"> {
  const s = engine.snapshot;
  const openId = s.projectId;
  const opened = engine.loadCount;
  const signature = JSON.stringify([s.title, engine.baseFormat, s.timelines, s.activeTimeline]);
  const body = JSON.stringify({
    title: s.title, width: engine.baseFormat.width, height: engine.baseFormat.height, fps: engine.baseFormat.fps,
    timelines: s.timelines, activeTimeline: s.activeTimeline, revision: over ?? s.revision ?? 0,
    background: (s as unknown as Record<string, unknown>).background, syncFolder: s.syncFolder, outputColour: s.outputColour,
  });
  const url = s.projectId ? `${API}/${s.projectId}` : API;
  try {
    const res = await fetch(url, { method: s.projectId ? "PUT" : "POST", headers: { "Content-Type": "application/json" }, body });
    if (res.status === 409) return "conflict";
    if (!res.ok) return "failed";
    const record = (await res.json()) as ProjectRecord;
    noteFileError(record.id, record.fileError);
    if (engine.snapshot.projectId === openId && engine.loadCount === opened) {
      const current = engine.snapshot;
      const unchanged = signature === JSON.stringify([current.title, engine.baseFormat, current.timelines, current.activeTimeline]);
      engine.dispatch("project.saved", { id: record.id, revision: record.revision, unchanged });
      window.dispatchEvent(new CustomEvent(SAVE_FILE_ERROR, { detail: record.fileError ?? "" }));
    }
    return "saved";
  } catch {
    return "failed";
  }
}

/** Saves the window's document over the stored one, whatever revision the store has reached. */
export async function keepMyCopy(engine: ProjectEngine): Promise<boolean> {
  const id = engine.snapshot.projectId;
  if (!id) return false;
  try {
    const res = await fetch(`${API}/${id}`);
    if (!res.ok || engine.snapshot.projectId !== id) return false;
    const theirs = (await res.json()) as ProjectRecord;
    if ((await saveProjectChecked(engine, theirs.revision ?? 0)) !== "saved") return false;
    void clearJournal(id);
    return true;
  } catch {
    return false;
  }
}
