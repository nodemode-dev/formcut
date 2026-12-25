import { fileMenu } from "./file-menu";
import { fitMenu, openUnder } from "./menu-fit";
import { barMenu } from "./menu-bar";
import { text } from "../i18n/text";
import { escapeHtml } from "./safe-text";
import type { ProjectEngine } from "../engine/project";
import { listProjects, newProject, openProject, saveProject, installAutosave, keepMyCopy, storedCopy, fileErrors, noteFileError, SAVE_CONFLICT, SAVE_FILE_ERROR } from "../engine/persistence";
import { exportProject } from "./export-job";
import { api } from "../engine/api";
import { icon } from "./icons";
import { showMissingMedia, type MissingItem } from "./missing-media";
import { t } from "../i18n";
import { buildModePanel } from "./mode-popout";
import { openTikTok } from "./tiktok-dialog";
import { openInstagram } from "./instagram";
import { openCloudUpload } from "./cloud";
import { activeProfile, onInterfaceMode, type InterfaceProfile } from "./interface-mode";
import { addCommands, runCommand } from "../commands";
import { onAndroid, openThroughPicker, saveThroughSheet } from "../android";

export interface AppActions {
  save: () => void;
  newProject: () => void;
}

export function buildTitlebar(engine: ProjectEngine, actions?: AppActions): HTMLElement {
  const s = engine.snapshot;
  const el = document.createElement("header");
  el.className = "titlebar";
  el.innerHTML = `
    <div class="titlebar-left">
      <button class="titlebar-logo" data-ref="home" title="${t("home.title")}" aria-label="${t("home.title")}">${icon("logo")}</button>
      <button class="menu-item" data-ref="file" data-feature="menu.file">${t("menu.file")}</button>
      <button class="menu-item" data-ref="edit" data-feature="menu.edit">${t("menu.edit")}</button>
      <button class="menu-item" data-ref="view" data-feature="menu.view">${t("menu.view")}</button>
      <button class="menu-item" data-ref="extensions" data-feature="menu.extensions">${t("menu.extensions")}</button>
      <button class="menu-item" data-ref="window" data-feature="menu.window">${t("menu.window")}</button>
      <button class="menu-item" data-ref="help" data-feature="menu.help">${t("menu.help")}</button>
    </div>
    <div class="titlebar-center">
      <span class="project-title" data-ref="title" title="Click to rename">${escapeHtml(s.title)}</span>
      <input class="project-title-input" data-ref="title-input" hidden />
      <span class="save-state" data-ref="saved">${s.saved ? "saved" : "edited"}</span>
    </div>
    <div class="titlebar-right">
      <button class="iconbtn" title="${t('layout.focus')}" data-ref="focus-preview" data-feature="titlebar.focus">${icon("pip")}</button>
      <button class="iconbtn" title="${t('layout.panels')}" data-ref="panels" data-feature="titlebar.panels">${icon("sliders")}</button>
      <button class="iconbtn" title="${text("Agent terminal")}" aria-label="${text("Agent terminal")}" data-ref="dock" data-feature="titlebar.dock">${icon("terminal")}</button>
      <button class="iconbtn mode-chip" data-ref="mode" data-feature="titlebar.mode" aria-expanded="false" aria-label="${t("layout.mode")}">${icon("layout")}<span class="sr-only" data-ref="mode-name"></span></button>
      <button class="iconbtn" title="${t('set.title')}" aria-label="${t('set.title')}" aria-haspopup="dialog" aria-expanded="false" data-prefs-open data-ref="settings" data-feature="titlebar.settings">${icon("settings")}</button>
      <button class="btn-export" data-ref="export" data-feature="titlebar.export">${icon("export")}${t("btn.export")}</button>
    </div>`;
  const saved = el.querySelector<HTMLElement>('[data-ref="saved"]')!;
  const title = el.querySelector<HTMLElement>('[data-ref="title"]')!;
  const titleInput = el.querySelector<HTMLInputElement>('[data-ref="title-input"]')!;
  const modeChip = el.querySelector<HTMLButtonElement>('[data-ref="mode"]')!;
  const modeName = el.querySelector<HTMLElement>('[data-ref="mode-name"]')!;
  const modePopout = document.createElement("div");
  modePopout.className = "mode-popout";
  modePopout.hidden = true;
  modePopout.append(buildModePanel());
  el.append(modePopout);
  const paintMode = (profile: InterfaceProfile) => {
    const name = profile.id === "easy" ? t("mode.easy") : profile.id === "advanced" ? t("mode.advanced") : profile.name;
    if (modeName.textContent !== name) modeName.textContent = name;
    // The chip shows only its icon now, so the mode's name lives in the tooltip
    // and the accessible label rather than beside it.
    const label = `${t("layout.mode")}: ${name}`;
    if (modeChip.title !== label) { modeChip.title = label; modeChip.setAttribute("aria-label", label); }
  };
  paintMode(activeProfile());
  onInterfaceMode(paintMode);
  const closeMode = () => { if (!modePopout.hidden) { modePopout.hidden = true; modeChip.setAttribute("aria-expanded", "false"); } };
  modeChip.addEventListener("click", () => {
    const open = modePopout.hidden;
    modePopout.hidden = !open;
    modeChip.setAttribute("aria-expanded", String(open));
  });
  document.addEventListener("pointerdown", (event) => {
    if (modePopout.hidden) return;
    const target = event.target as HTMLElement;
    if (!modePopout.contains(target) && !modeChip.contains(target)) closeMode();
  });
  document.addEventListener("keydown", (event) => { if (event.key === "Escape") closeMode(); });
  let shownProject: string | null | undefined;
  engine.subscribe((state) => {
    if (state.projectId !== shownProject) {
      shownProject = state.projectId;
      saved.title = (shownProject && fileErrors()[shownProject]) || "";
    }
    const next = text(state.saved ? "saved" : "edited");
    if (saved.textContent !== next) saved.textContent = next;
    if (title.textContent !== state.title) title.textContent = state.title;
  });
  const conflictBar = document.createElement("div");
  conflictBar.className = "conflict-bar";
  conflictBar.hidden = true;
  conflictBar.innerHTML = `<span>${t("save.conflict")}</span><button class="tool-chip" data-ref="conflict-reload">${t("save.reload")}</button><button class="tool-chip" data-ref="conflict-keep">${t("save.keep")}</button>`;
  el.append(conflictBar);
  conflictBar.querySelector('[data-ref="conflict-reload"]')!.addEventListener("click", () => {
    conflictBar.hidden = true;
    const id = engine.snapshot.projectId;
    if (id) void openProject(engine, id);
  });
  const keep = conflictBar.querySelector<HTMLButtonElement>('[data-ref="conflict-keep"]')!;
  keep.title = t("save.keep.hint");
  keep.addEventListener("click", () => {
    conflictBar.hidden = true;
    void keepMyCopy(engine).then((saved) => { if (!saved) conflictBar.hidden = false; });
  });
  // what changed outside, in a few words: when, and the title there if it differs from this window's
  const conflictSaid = conflictBar.querySelector("span")!;
  let asking = false;
  const showConflict = async () => {
    if (!conflictBar.hidden || asking) return;
    asking = true;
    const id = engine.snapshot.projectId;
    const theirs = id ? await storedCopy(id) : null;
    asking = false;
    if (engine.snapshot.projectId !== id) return;
    const at = theirs?.updated ? new Date(theirs.updated * 1000) : null;
    const clock: Intl.DateTimeFormatOptions = { hour: "2-digit", minute: "2-digit" };
    const when = at && (at.toDateString() === new Date().toDateString() ? at.toLocaleTimeString([], clock) : at.toLocaleString([], { month: "short", day: "numeric", ...clock }));
    let said = when ? t("save.conflict.at").replace("{time}", () => when) : t("save.conflict");
    if (theirs && theirs.title !== engine.snapshot.title) said += `. ${t("save.conflict.title").replace("{title}", () => theirs.title)}`;
    if (conflictSaid.textContent !== said) conflictSaid.textContent = said;
    conflictBar.hidden = false;
  };
  window.addEventListener(SAVE_CONFLICT, () => void showConflict());
  installAutosave(engine, (state) => {
    if (state === "conflict") { void showConflict(); return; }
    if (state === "saving") { const label = text("Saving"); if (saved.textContent !== label) saved.textContent = label; }
  });
  title.addEventListener("click", () => {
    titleInput.value = engine.snapshot.title;
    title.hidden = true;
    titleInput.hidden = false;
    titleInput.focus();
    titleInput.select();
  });
  const closeRename = (commit: boolean) => {
    if (titleInput.hidden) return;
    if (commit) engine.dispatch("project.rename", titleInput.value);
    titleInput.hidden = true;
    title.hidden = false;
  };
  titleInput.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") closeRename(true);
    if (ev.key === "Escape") closeRename(false);
  });
  titleInput.addEventListener("blur", () => closeRename(true));

  const toastRoot = document.createElement("div");
  toastRoot.className = "toast-root";
  const toast = document.createElement("div");
  toast.className = "toast";
  toast.hidden = true;
  const toastText = document.createElement("span");
  const toastAct = document.createElement("button");
  toastAct.type = "button";
  toastAct.className = "tool-chip toast-act";
  toastAct.hidden = true;
  toast.append(toastText, toastAct);
  toastRoot.append(toast);
  document.body.append(toastRoot);
  type ToastAction = { label: string; run: () => void };
  let toastRun: (() => void) | null = null;
  toastAct.addEventListener("click", () => {
    const run = toastRun;
    toastRun = null;
    toast.hidden = true;
    run?.();
  });
  const showToast = (text: string, action?: ToastAction) => {
    if (toastText.textContent !== text) toastText.textContent = text;
    toastRun = action?.run ?? null;
    if (action && toastAct.textContent !== action.label) toastAct.textContent = action.label;
    if (toastAct.hidden !== !action) toastAct.hidden = !action;
    if (toast.hidden) toast.hidden = false;
  };
  let hideTimer = 0;
  const hideToastSoon = (ms: number) => {
    window.clearTimeout(hideTimer);
    hideTimer = window.setTimeout(() => {
      toast.hidden = true;
    }, ms);
  };
  document.addEventListener("formcut:toast", (event) => {
    const detail = (event as CustomEvent<{ message?: string; action?: ToastAction }>).detail;
    if (!detail?.message) return;
    showToast(detail.message, detail.action);
    hideToastSoon(detail.action ? 12000 : 4000);
  });
  // the project file that could not be written: said once, and kept on the save state until a write works
  window.addEventListener(SAVE_FILE_ERROR, (event) => {
    const message = (event as CustomEvent<string>).detail;
    if (saved.title === message) return;
    saved.title = message;
    if (!message) return;
    showToast(message);
    hideToastSoon(8000);
  });

  const fileBtn = el.querySelector<HTMLElement>('[data-ref="file"]')!;
  const menu = document.createElement("div");
  menu.className = "dropdown";
  menu.hidden = true;
  document.body.append(menu);
  const rows = fitMenu(menu);
  queueMicrotask(() => barMenu(fileBtn, menu));
  // The logo is the way back to the start screen.
  el.querySelector('[data-ref="home"]')!.addEventListener("click", () => {
    document.dispatchEvent(new CustomEvent("formcut:home"));
  });

  // Save as project file: the project written to a .fmc of the person's choosing; every save after follows it there
  const saveAs = async () => {
    try {
      const saved = await saveProject(engine);
      if (!saved) { showToast(t("toast.savefail")); hideToastSoon(2500); return; }
      if (onAndroid()) {
        // Android: the project file is written where the engine can serve it, then saved through the save sheet
        const place = await api<{ path: string; url: string }>("/api/save-sheet/place", { name: `${saved.title || "Untitled"}.fmc` });
        await api("/api/project-files/save", { projectId: saved.id, path: place.path });
        if (await saveThroughSheet(place.url, decodeURIComponent(place.url.split("/").pop() ?? "project.fmc"))) showToast(t("toast.saved"));
        hideToastSoon(2500);
        return;
      }
      const chosen = await api<{ paths: string[] }>("/api/system/choose", { kind: "save", title: t("file.saveAs"), defaultName: `${saved.title || "Untitled"}.fmc` });
      if (!chosen.paths.length) return;
      const written = await api<{ path: string }>("/api/project-files/save", { projectId: saved.id, path: chosen.paths[0] });
      noteFileError(saved.id);
      saved.title = "";
      showToast(`${t("file.savedTo")} ${written.path}`);
    } catch (error) {
      showToast(error instanceof Error ? error.message : t("toast.savefail"));
    }
    hideToastSoon(4000);
  };
  const waitCollect = async (jobId: string) => {
    for (;;) {
      const status = await fetch(`/api/jobs/${jobId}`).then((r) => r.json());
      if (status.status === "done") return status.result as { path: string; folder: string; files: number; missing: string[] };
      if (status.status !== "running") throw new Error(status.error ?? status.status);
      await new Promise((resolve) => setTimeout(resolve, 500));
    }
  };
  // Save: to the store and, for a project kept in a .fmc, its file (the engine writes it); a project not yet in a file
  // is offered Save as once, as After Effects asks where an unsaved project goes
  const offered = new Set<string>();
  const doSave = async (fromKeys = false) => {
    const result = await saveProject(engine);
    if (result && fromKeys && !offered.has(result.id)) {
      offered.add(result.id);
      const kept = await fetch(`/api/project-files/of/${result.id}`).then((r) => r.json()).catch(() => ({ path: "unknown" }));
      if (!kept.path) {
        const dialogs = await fetch("/api/system/dialogs").then((r) => r.json()).catch(() => ({ available: false }));
        if (dialogs.available) { await saveAs(); return; }
      }
    }
    showToast(result ? result.fileError || t("toast.saved") : t("toast.savefail"));
    hideToastSoon(result?.fileError ? 8000 : 2500);
  };
  if (actions) {
    actions.save = () => void doSave();
    actions.newProject = () => {
      newProject(engine, undefined, activeProfile().behaviour.magneticMain);
      showToast(t("toast.new"));
      hideToastSoon(2000);
    };
  }

  const fillMenu = async () => {
    const projects = await listProjects();
    fileMenu(rows, projects);
  };

  fileBtn.addEventListener("click", async (ev) => {
    ev.stopPropagation();
    if (!menu.hidden) {
      menu.hidden = true;
      return;
    }
    await fillMenu();
    const rect = fileBtn.getBoundingClientRect();
    openUnder(menu, rect.left, rect.bottom + 4);
  });
  window.addEventListener("pointerdown", (ev) => {
    if (!menu.hidden && !menu.contains(ev.target as Node) && ev.target !== fileBtn) {
      menu.hidden = true;
    }
  });
  // Escape closes it, as it closes Edit and View, and focus returns to File.
  window.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && !menu.hidden) {
      menu.hidden = true;
      fileBtn.focus();
    }
  });
  const startNew = () => {
    newProject(engine, undefined, activeProfile().behaviour.magneticMain);
    showToast(t("toast.new"));
    hideToastSoon(2000);
  };
  const collect = async () => {
      // Collect Files: a folder with the project file and a copy of all its footage, to move or hand over whole
      try {
        const saved = await saveProject(engine);
        if (!saved) { showToast(t("toast.savefail")); hideToastSoon(2500); return; }
        const chosen = await api<{ paths: string[] }>("/api/system/choose", { kind: "folder", title: t("file.collect") });
        if (!chosen.paths.length) return;
        showToast(t("file.collecting"));
        const started = await api<{ job_id: string }>("/api/project-files/collect", { projectId: saved.id, folder: chosen.paths[0] });
        const done = await waitCollect(started.job_id);
        showToast(`${t("file.collected")} ${done.folder}${done.missing.length ? ` (${done.missing.join(", ")}: ${t("missing.title").toLowerCase()})` : ""}`);
        void api("/api/project-files/reveal", { path: done.path });
      } catch (error) {
        showToast(error instanceof Error ? error.message : String(error));
      }
      hideToastSoon(5000);
  };
  const openFile = async () => {
      // a .fmc file: its project into the editor, its media linked back where found, the rest offered to Locate
      try {
        const chosen = onAndroid()
          ? { paths: await openThroughPicker(["*/*"]) }
          : await api<{ paths: string[] }>("/api/system/choose", { kind: "open", title: t("file.openFile"), types: ["fc", "fmc"] });
        if (!chosen.paths.length) return;
        const opened = await api<{ project: { id: string }; missing: MissingItem[] }>("/api/project-files/open", { path: chosen.paths[0] });
        const ok = await openProject(engine, opened.project.id);
        showToast(ok ? t("file.opened") : "Open failed");
        hideToastSoon(2500);
        if (opened.missing.length) showMissingMedia(opened.missing, () => void openProject(engine, opened.project.id));
      } catch (error) {
        showToast(error instanceof Error ? error.message : "Open failed");
        hideToastSoon(4000);
      }
  };
  addCommands(
    { id: "file.new", menu: "file", label: () => t("file.new"), keys: "mod+n", native: true, run: startNew },
    { id: "file.open", menu: "file", label: () => t("file.openFile"), run: openFile },
    { id: "file.save", menu: "file", label: () => t("file.save"), keys: "mod+s", native: true, run: () => doSave() },
    { id: "file.save-as", menu: "file", label: () => t("file.saveAs"), keys: "mod+shift+s", run: saveAs },
    { id: "file.collect", menu: "file", label: () => t("file.collect"), run: collect, reason: () => (onAndroid() ? t("file.collectAndroid") : null) },
    { id: "file.export", menu: "file", label: () => t("btn.export"), separator: true, run: () => exportBtn.click() },
  );
  menu.addEventListener("click", async (ev) => {
    const hit = (ev.target as HTMLElement).closest<HTMLElement>(".dropdown-item");
    if (!hit) return;
    menu.hidden = true;
    if (hit.dataset.cmd) {
      await runCommand(hit.dataset.cmd);
    } else if (hit.dataset.open) {
      const ok = await openProject(engine, hit.dataset.open);
      showToast(ok ? "Project opened" : "Open failed");
      hideToastSoon(2500);
    }
  });
  window.addEventListener("keydown", (ev) => {
    const target = ev.target as HTMLElement;
    if (target.tagName === "INPUT" || target.tagName === "TEXTAREA") return;
    if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === "s") {
      ev.preventDefault();
      void (ev.shiftKey ? saveAs() : doSave(true));  // Shift: Save as project file
    }
    if ((ev.metaKey || ev.ctrlKey) && !ev.shiftKey && ev.key.toLowerCase() === "n") {
      ev.preventDefault();
      startNew();
    }
  });

  const exportBtn = el.querySelector<HTMLButtonElement>('[data-ref="export"]')!;
  const modal = document.createElement("div");
  modal.className = "modal-scrim";
  modal.hidden = true;
  modal.innerHTML = `
    <div class="modal-panel export-panel">
      <div class="modal-title">${t("export.title")}</div>
      <div class="modal-row">
        <span>${t("export.format")}</span>
        <div class="seg" data-ref="fmt">
          <button class="is-active" data-val="mp4">MP4</button>
          <button data-val="webm">WebM</button>
          <button data-val="gif">GIF</button>
        </div>
      </div>
      <p class="modal-note" data-ref="h264-note" hidden></p>
      <div class="modal-row">
        <span>${t("export.quality")}</span>
        <div class="seg" data-ref="quality">
          <button class="is-active" data-val="high">High</button>
          <button data-val="medium">Medium</button>
          <button data-val="low">Low</button>
        </div>
      </div>
      <div class="modal-row" data-ref="codec-row">
        <span>${t("export.codec")}</span>
        <div class="seg" data-ref="codec"><button class="is-active" data-val="">${t("export.codec.auto")}</button></div>
      </div>
      <div class="modal-row export-estimate export-encoder" data-ref="encoder" aria-live="polite"></div>
      <div class="modal-row">
        <span>${t("export.size")}</span>
        <div class="seg" data-ref="size">
          <button class="is-active" data-val="">${t("export.size.timeline")}</button>
          <button data-val="720p">720p</button><button data-val="1080p">1080p</button>
          <button data-val="1440p">1440p</button><button data-val="2160p">2160p</button>
        </div>
      </div>
      <div class="modal-row">
        <span>${t("export.tenbit")}</span>
        <button class="toggle" data-ref="tenbit" aria-label="10-bit"></button>
      </div>
      <div class="modal-row">
        <span>${text("Output colour")}</span>
        <div class="seg" data-ref="colour">
          <button class="is-active" data-val="bt709">Rec.709</button>
          <button data-val="hlg">HLG</button>
          <button data-val="pq">PQ (HDR10)</button>
        </div>
      </div>
      <p class="modal-note" data-ref="hdr-note" hidden>${text("HLG and PQ export in ten bits with the BT.2020 transform applied on the way out; they need an encoder that carries ten bits (HEVC, AV1 or VP9), and a Rec.709 file is written otherwise.")}</p>
      <div class="modal-row">
        <span>${t("export.exact")}</span>
        <button class="toggle" data-ref="exact" aria-label="${t("export.exact")}"></button>
      </div>
      <div class="modal-row">
        <span>${t("export.transparent")}</span>
        <button class="toggle" data-ref="transparent" aria-label="${t("export.transparent")}"></button>
      </div>
      <p class="modal-note" data-ref="png-note" hidden>${t("export.png.note")}</p>
      <div class="modal-row export-estimate" data-ref="estimate"></div>
      <div class="modal-actions export-actions">
        <div class="export-share">
          <button class="tool-chip" data-ref="post" hidden title="${t("tiktok.lastExport")}" aria-label="${t("tiktok.lastExport")}">${icon("export")}TikTok</button>
          <button class="tool-chip" data-ref="post-ig" hidden title="${t("instagram.lastExport")}" aria-label="${t("instagram.lastExport")}">${icon("pip")}Instagram</button>
          <button class="tool-chip" data-ref="save-cloud" hidden title="${t("cloud.lastExport")}" aria-label="${t("cloud.lastExport")}">${icon("grid")}${t("share.cloud")}</button>
        </div>
        <button class="tool-chip" data-ref="cancel">${t("export.cancel")}</button>
        <button class="tool-chip" data-ref="queue-add">${icon("plus")}${t("queue.add")}</button>
        <button class="btn-export" data-ref="start">${icon("export")}${t("export.start")}</button>
      </div>
      <div class="render-queue" data-ref="queue" hidden>
        <div class="render-queue-head"><span>${t("queue.title")}</span><span class="spacer"></span><button class="tool-chip" data-ref="queue-clear">${t("queue.clear")}</button><button class="btn-export" data-ref="queue-run">${icon("play")}${t("queue.run")}</button></div>
        <div class="render-queue-list" data-ref="queue-list"></div>
      </div>
    </div>`;
  document.body.append(modal);
  const segValue = (ref: string): string =>
    modal.querySelector<HTMLElement>(`[data-ref="${ref}"] .is-active`)?.dataset.val ?? "";
  // the HLG/PQ note only when HLG or PQ is chosen: it says what they need, which Rec.709 does not
  modal.querySelector('[data-ref="colour"]')!.addEventListener("click", () => requestAnimationFrame(() => {
    modal.querySelector<HTMLElement>('[data-ref="hdr-note"]')!.hidden = segValue("colour") === "bt709";
  }));
  // X5: fill the codec choices this machine can actually encode, and keep a
  // live size estimate under the options as they change.
  const estimateRow = modal.querySelector<HTMLElement>('[data-ref="estimate"]')!;
  const codecSeg = modal.querySelector<HTMLElement>('[data-ref="codec"]')!;
  let available: Record<string, string[]> = {};
  let encoders: Record<string, { encoder?: string | null; installed?: boolean }> = {};
  void fetch("/api/render/status").then((r) => r.json()).then((status) => {
    available = status.encoders?.containers ?? {};
    encoders = status.encoders?.codecs ?? {};
    paintCodecs();
    void refreshEstimate();
  }).catch(() => {});
  const CODEC_NAMES: Record<string, string> = { h264: "H.264", hevc: "HEVC", av1: "AV1", vp9: "VP9", mpeg4: "MPEG-4 Part 2" };
  const encoderRow = modal.querySelector<HTMLElement>('[data-ref="encoder"]')!;
  // What Auto, or the codec picked, will actually encode with; and a warning
  // when MP4 can only be MPEG-4 Part 2 here, which Instagram refuses.
  const paintEncoder = () => {
    const list = available[segValue("fmt")] ?? [];
    const codec = segValue("codec") || list[0] || "";
    const encoder = encoders[codec]?.encoder;
    // No MP4 encoder here: Auto saves WebM (render_api), and MPEG-4 Part 2 only
    // when picked by name, which is when its own warning applies.
    const noMp4 = segValue("fmt") === "mp4" && !list.some((name) => name === "h264" || name === "hevc" || name === "av1");
    const fallback = noMp4 && codec === "mpeg4";
    const fetchesFirst = encoder === "libopenh264" && encoders[codec]?.installed === false;
    const text = noMp4 && !segValue("codec") ? t("export.webmWarning") : !codec || !encoder ? "" : fallback ? t("export.mpeg4Warning")
      : fetchesFirst ? t("export.openh264First")
      : t("export.encoderUses").replace("{codec}", CODEC_NAMES[codec] ?? codec.toUpperCase()).replace("{encoder}", encoder);
    if (encoderRow.textContent !== text) encoderRow.textContent = text;
    encoderRow.classList.toggle("is-warning", fallback);
  };
  const paintCodecs = () => {
    const format = segValue("fmt");
    // A GIF has no codec or bit depth to choose: its rows hide rather than
    // offering an empty choice, and the encoder note stays quiet.
    const isGif = format === "gif";
    modal.querySelector<HTMLElement>('[data-ref="codec-row"]')!.hidden = isGif;
    modal.querySelector<HTMLElement>('[data-ref="tenbit"]')!.closest<HTMLElement>(".modal-row")!.hidden = isGif;
    const list = available[format] ?? [];
    codecSeg.innerHTML = `<button class="is-active" data-val="">${t("export.codec.auto")}</button>` +
      list.map((codec) => `<button data-val="${codec}">${CODEC_NAMES[codec] ?? codec.toUpperCase()}</button>`).join("");
    paintEncoder();
  };
  const refreshEstimate = async () => {
    // An empty project has nothing to estimate and the engine rightly refuses
    // to validate it, so asking would only log a 422 the person cannot act on.
    const hasClips = engine.snapshot.timelines.some((timeline) =>
      timeline.tracks.some((track) => track.clips.length > 0));
    if (!hasClips) { estimateRow.textContent = ""; return; }
    try {
      const body = {
        project: structuredClone(engine.snapshot),
        format: segValue("fmt"),
        quality: segValue("quality"),
        codec: segValue("codec") || null,
        size: segValue("size") || null,
      };
      const reply = await api("/api/render/estimate", body);
      const bytes = reply.tiers[segValue("quality")].bytes as number;
      const mb = bytes / (1024 * 1024);
      estimateRow.textContent = `${t("export.estimate")}: ${mb < 1 ? `${Math.round(bytes / 1024)} kB` : `${mb.toFixed(1)} MB`} · ${reply.width}x${reply.height}`;
    } catch {
      estimateRow.textContent = "";
    }
  };
  modal.querySelector('[data-ref="tenbit"]')?.addEventListener("click", (ev) => {
    (ev.currentTarget as HTMLElement).classList.toggle("is-on");
  });
  modal.querySelector('[data-ref="exact"]')?.addEventListener("click", (ev) => {
    (ev.currentTarget as HTMLElement).classList.toggle("is-on");
  });
  // a transparent GIF choice comes out as a zip: the sheet says what is in it
  const paintPngNote = () => {
    const zip = segValue("fmt") === "gif" && modal.querySelector('[data-ref="transparent"]')!.classList.contains("is-on");
    modal.querySelector<HTMLElement>('[data-ref="png-note"]')!.hidden = !zip;
  };
  modal.querySelector('[data-ref="transparent"]')?.addEventListener("click", (ev) => {
    (ev.currentTarget as HTMLElement).classList.toggle("is-on");
    paintPngNote();
  });
  modal.querySelector('[data-ref="fmt"]')!.addEventListener("click", () => requestAnimationFrame(paintPngNote));
  modal.addEventListener("click", (ev) => {
    if (!(ev.target as HTMLElement).closest(".seg, [data-ref=tenbit]")) return;
    if ((ev.target as HTMLElement).closest('[data-ref="fmt"]')) paintCodecs();
    else if ((ev.target as HTMLElement).closest('[data-ref="codec"]')) paintEncoder();
    void refreshEstimate();
  });

  for (const seg of modal.querySelectorAll<HTMLElement>(".seg")) {
    seg.addEventListener("click", (ev) => {
      const hit = (ev.target as HTMLElement).closest("button");
      if (!hit || !seg.contains(hit)) return;
      seg.querySelector(".is-active")?.classList.remove("is-active");
      hit.classList.add("is-active");
    });
  }
  modal.querySelector('[data-ref="cancel"]')!.addEventListener("click", () => {
    modal.hidden = true;
  });
  modal.addEventListener("pointerdown", (ev) => {
    if (ev.target === modal) modal.hidden = true;
  });

  let exporting = false;
  let exportController: AbortController;
  const cancelExport = document.createElement("button");
  cancelExport.className = "tool-chip export-cancel";
  cancelExport.textContent = t("export.cancel");
  cancelExport.hidden = true;
  cancelExport.addEventListener("click", () => exportController.abort());
  toastRoot.append(cancelExport);
  exportBtn.addEventListener("click", () => {
    if (exporting) return;
    const state = engine.snapshot;
    const hasClips = state.timelines[state.activeTimeline].tracks.some((track) =>
      track.clips.some((c) => c.mediaId || c.kind === "text" || c.kind === "device" || c.kind === "graphic" || c.kind === "timeline"),
    );
    if (!hasClips) {
      showToast("Nothing to export: add media clips first");
      hideToastSoon(3000);
      return;
    }
    modal.hidden = false;
    // The H.264 situation on the sheet, the first time and every time: a
    // computer with no H.264 encoder either downloads Cisco's OpenH264 once
    // (its licence in Settings) or exports WebM when MP4 was asked for.
    void (async () => {
      const note = modal.querySelector<HTMLElement>('[data-ref="h264-note"]')!;
      try {
        const codec = await (await fetch("/api/codecs/openh264")).json() as { needed: boolean; installed: boolean; enabled: boolean; supported: boolean };
        let line = "";
        if (codec.needed && !(codec.installed && codec.enabled)) {
          line = codec.supported
            ? text("This computer has no H.264 encoder. MP4 will download Cisco's OpenH264 once on the first export (its licence is in Settings, Advanced); otherwise the file comes out as WebM.")
            : text("This computer has no H.264 encoder and OpenH264 is not available for it: an MP4 export comes out as WebM.");
        } else if (codec.needed && codec.installed && codec.enabled) {
          line = text("MP4 encodes through Cisco's OpenH264 on this computer (its licence is in Settings, Advanced).");
        }
        if (note.textContent !== line) note.textContent = line;
        if (note.hidden !== !line) note.hidden = !line;
      } catch { /* the note is a courtesy */ }
    })();
    // The estimate must reflect the project as it is when the sheet opens, not
    // as it was when the sheet was built.
    void refreshEstimate();
  });
  let lastExport: { jobId: string; name: string } | null = null;
  const postLast = modal.querySelector<HTMLButtonElement>('[data-ref="post"]')!;
  postLast.addEventListener("click", () => {
    if (!lastExport) return;
    modal.hidden = true;
    openTikTok(lastExport);
  });
  const postLastIg = modal.querySelector<HTMLButtonElement>('[data-ref="post-ig"]')!;
  postLastIg.addEventListener("click", () => {
    if (!lastExport) return;
    modal.hidden = true;
    openInstagram(lastExport);
  });
  const saveLast = modal.querySelector<HTMLButtonElement>('[data-ref="save-cloud"]')!;
  saveLast.addEventListener("click", () => {
    if (!lastExport) return;
    modal.hidden = true;
    openCloudUpload(lastExport);
  });
  // what the sheet is set to, with the project as it is now: one export, or one entry of the render queue
  const exportRequest = () => {
    const format = segValue("fmt");
    const colour = (segValue("colour") || "bt709") as "bt709" | "hlg" | "pq";
    const transparent = modal.querySelector('[data-ref="transparent"]')!.classList.contains("is-on");
    return {
      format,
      project: { ...structuredClone(engine.snapshot), outputColour: colour },
      sent: transparent ? ({ mp4: "mov", gif: "png" } as Record<string, string>)[format] ?? format : format,
      quality: segValue("quality"),
      options: {
        transparent,
        codec: transparent ? null : segValue("codec") || null,
        tenBit: modal.querySelector('[data-ref="tenbit"]')!.classList.contains("is-on"),
        exact: modal.querySelector('[data-ref="exact"]')!.classList.contains("is-on"),
        size: segValue("size") || null,
      },
    };
  };
  // 2.34.0: the render queue: entries added from the sheet, each holding the project as it was when added, rendered
  // one after another in the engine when Render queue is pressed; each row says where it stands
  type Queued = ReturnType<typeof exportRequest> & { id: string; row: HTMLElement; state: "waiting" | "rendering" | "done" | "failed" };
  const queued: Queued[] = [];
  const queueBox = modal.querySelector<HTMLElement>('[data-ref="queue"]')!;
  const queueList = modal.querySelector<HTMLElement>('[data-ref="queue-list"]')!;
  const sayRow = (entry: Queued, said: string) => {
    const status = entry.row.querySelector<HTMLElement>("[data-status]")!;
    if (status.textContent !== said) status.textContent = said;
    entry.row.dataset.state = entry.state;
  };
  modal.querySelector('[data-ref="queue-add"]')!.addEventListener("click", () => {
    const request = exportRequest();
    const row = document.createElement("div");
    row.className = "render-queue-row";
    row.innerHTML = `<span class="render-queue-name"></span><span class="render-queue-format" translate="no"></span><span class="render-queue-status" data-status></span>`;
    row.querySelector(".render-queue-name")!.textContent = request.project.title;
    row.querySelector(".render-queue-format")!.textContent = `${request.sent.toUpperCase()} · ${request.quality}`;
    const entry: Queued = { ...request, id: crypto.randomUUID(), row, state: "waiting" };
    queued.push(entry);
    queueList.append(row);
    sayRow(entry, t("queue.waiting"));
    if (queueBox.hidden) queueBox.hidden = false;
  });
  modal.querySelector('[data-ref="queue-clear"]')!.addEventListener("click", () => {
    for (const entry of [...queued]) {
      if (entry.state === "rendering") continue;
      entry.row.remove();
      queued.splice(queued.indexOf(entry), 1);
    }
    if (!queued.length) queueBox.hidden = true;
  });
  modal.querySelector('[data-ref="queue-run"]')!.addEventListener("click", async () => {
    if (exporting) return;
    exporting = true;
    exportController = new AbortController();
    cancelExport.hidden = false;
    try {
      for (const entry of queued) {
        if (entry.state !== "waiting") continue;
        if (exportController.signal.aborted) break;
        entry.state = "rendering";
        sayRow(entry, t("queue.rendering"));
        try {
          const done = await exportProject(entry.project, entry.sent, entry.quality, (said) => { sayRow(entry, said); showToast(`${entry.project.title}: ${said}`); }, exportController.signal, entry.options);
          entry.state = "done";
          sayRow(entry, t("queue.done"));
          lastExport = { jobId: done.jobId, name: done.result?.name ?? `formcut-export.${entry.format}` };
        } catch (error) {
          entry.state = "failed";
          sayRow(entry, error instanceof Error ? error.message : t("queue.failed"));
        }
      }
      showToast(t("queue.finished"));
    } finally {
      exporting = false;
      cancelExport.hidden = true;
      hideToastSoon(5000);
    }
  });
  modal.querySelector('[data-ref="start"]')!.addEventListener("click", async () => {
    if (exporting) return;
    modal.hidden = true;
    const request = exportRequest();
    const format = request.format;
    exporting = true;
    exportController = new AbortController();
    cancelExport.hidden = false;
    showToast("Exporting 0%");
    try {
      const done = await exportProject(request.project, request.sent, request.quality, showToast, exportController.signal, request.options);
      showToast(done.result?.fellBackTo === "webm" ? t("export.webmFallback") : "Export complete");
      lastExport = { jobId: done.jobId, name: done.result?.name ?? `formcut-export.${format}` };
      // TikTok and Instagram post the last export as a video, which a GIF is
      // not; the cloud takes any file, so its button stays.
      const isGif = format === "gif";
      postLast.hidden = isGif;
      postLastIg.hidden = isGif;
      saveLast.hidden = false;
    } catch (error) {
      showToast(error instanceof Error ? error.message : "Export failed");
    } finally {
      exporting = false;
      cancelExport.hidden = true;
      hideToastSoon(5000);
    }
  });
  return el;
}
