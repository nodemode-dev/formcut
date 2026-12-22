import { installWorkspaceLayout } from "./ui/workspace-layout";
import { loadExtraLocales, applyDirection } from "./i18n";
import { LiveMixer } from "./engine/live-mix";
import { primeInterfaceMode, applyInterfaceProfile, observeInterfaceFeatures, activeProfile } from "./ui/interface-mode";
import { installAccordions } from "./ui/accordion";
import { installEditorActions } from "./ui/editor-actions";
import "./engine/local-transport";
import { localizeElement } from "./i18n/text";
import "./styles/tokens.css";
import "./styles/creator.css";
import { installStudioTools } from "./ui/studio-tools";
import { installSettingsPopout } from "./ui/settings-popout";
import { installBehaviours } from "./ui/appearance";
import "./styles/app.css";
import "./styles/themes.css";
import "./styles/containers.css";
import "./styles/home-start.css";
import "./styles/focus.css";
import "./styles/device.css";
import "./styles/settings.css";
import "./styles/extensions.css";
import { installDock, toggleDock } from "./dock-adapter";
import { installExtensionsMenu } from "./ui/extensions";
import { installHelpMenu } from "./ui/help-menu";
import { openRepoDemo } from "./demos";
import { ProjectEngine } from "./engine/project";
import { MediaBin } from "./engine/media";
import { newProject, openProject, saveProject } from "./engine/persistence";
import { api } from "./engine/api";
import { buildTitlebar } from "./ui/titlebar";
import { buildMediaPane } from "./ui/media-pane";
import { buildPreviewPane } from "./ui/render-preview";
import { buildInspectorPane } from "./ui/inspector-pane";
import { t } from "./i18n";
import { buildTimelinePane } from "./ui/timeline-pane";
import { buildMixerPane } from "./ui/mixer-pane";
import { buildGraphicsPane } from "./ui/graphics-pane";
import { buildToolTray } from "./ui/tool-tray";
import { buildStartScreen } from "./ui/start-screen";
import { announceEntry } from "./ui/desktop-entry";
import { bootScale, syncScale, zoomIn, zoomOut, zoomReset } from "./ui/ui-scale";
import { commands, runCommand } from "./commands";
import { installWindowChrome } from "./ui/window-chrome";
import { installAndroidSaves, onAndroid } from "./android";

bootScale();
installAndroidSaves();

if ("serviceWorker" in navigator) {
  void navigator.serviceWorker.register("/sw.js").catch(() => {});
}

const engine = new ProjectEngine();
const bin = new MediaBin();
document.addEventListener("formcut:media-changed", () => void bin.load());

const app = document.getElementById("app")!;
const workspace = document.createElement("main");
workspace.className = "workspace";
const timelinePane = buildTimelinePane(engine, bin);
timelinePane.prepend(buildToolTray(engine));
workspace.append(
  buildMediaPane(bin, engine),
  buildPreviewPane(engine, bin),
  buildInspectorPane(engine, bin),
  timelinePane,
  buildMixerPane(engine),
  buildGraphicsPane(engine, bin),
);
const mobileBar = document.createElement("nav");
mobileBar.className = "mobile-bar";
mobileBar.innerHTML = `
  <button data-sheet="media">${t("mobile.media")}</button>
  <button data-sheet="inspector">${t("mobile.edit")}</button>`;
mobileBar.addEventListener("click", (ev) => {
  const btn = (ev.target as HTMLElement).closest<HTMLElement>("[data-sheet]");
  if (!btn) return;
  const pane = document.querySelector<HTMLElement>(`.pane-${btn.dataset.sheet}`);
  if (!pane) return;
  const open = pane.classList.toggle("is-mobile-open");
  for (const other of document.querySelectorAll<HTMLElement>(".pane.is-mobile-open")) {
    if (other !== pane) other.classList.remove("is-mobile-open");
  }
  for (const b of mobileBar.querySelectorAll("button")) {
    b.classList.toggle("is-on", b === btn && open);
  }
});
app.append(mobileBar);

applyDirection();
const liveMix = new LiveMixer();
const actions = {
  save: () => void saveProject(engine),
  newProject: () => newProject(engine, undefined, activeProfile().behaviour.magneticMain),
  // a repository demo (edit, grade, deliver) as a new unsaved project; Help, the start screen and the native Help menu
  openDemo: async (id: string) => {
    await openRepoDemo(engine, bin, id);
    const start = document.querySelector<HTMLElement>(".start-overlay");
    if (start && !start.hidden) start.hidden = true;
  },
  zoomIn: () => void zoomIn(),
  zoomOut: () => void zoomOut(),
  zoomReset: () => void zoomReset(),
};
const titlebar = buildTitlebar(engine, actions);
localizeElement(titlebar);
localizeElement(workspace);
const modeProfile = primeInterfaceMode();
applyInterfaceProfile(titlebar, modeProfile);
applyInterfaceProfile(workspace, modeProfile);
app.append(titlebar, workspace);
const dock = installDock(app);
const dockButton = titlebar.querySelector<HTMLElement>('[data-ref="dock"]');
dockButton?.addEventListener("click", toggleDock);
dock.onChange = () => dockButton?.classList.toggle("is-active", dock.isOpen());
dock.onChange();
observeInterfaceFeatures(app);
installStudioTools(engine, bin);
installBehaviours();
const settingsButton = titlebar.querySelector<HTMLElement>('[data-ref="settings"]');
if (settingsButton) installSettingsPopout(engine, bin, settingsButton);
installEditorActions(engine, bin);
installWindowChrome(titlebar, toggleDock, () => settingsButton?.click());
installExtensionsMenu();
installHelpMenu((id) => actions.openDemo(id).catch((error: unknown) => {
  document.dispatchEvent(new CustomEvent("formcut:toast", { detail: { message: error instanceof Error ? error.message : String(error) } }));
}));
installWorkspaceLayout();
// the web view's own menu (Back, Forward, Reload) is never formcut's: it stays only where text is edited or copied
document.addEventListener("contextmenu", (event) => {
  const target = event.target instanceof Element ? event.target : null;
  if (target?.closest("input, textarea, [contenteditable='true'], .xterm")) return;
  event.preventDefault();
});
installAccordions(workspace);
workspace.querySelector(".pane-inspector")?.dispatchEvent(new Event("formcut:fit-tabs"));
app.append(buildStartScreen(engine, bin));
localizeElement(document.body);
// Arabic, Persian, Hebrew and Croatian ship as locale files, loaded here: until
// this call they never loaded at all. A saved choice among them takes effect,
// right to left included, as its file arrives (loadExtraLocales).
void loadExtraLocales().then(() => document.dispatchEvent(new CustomEvent("formcut:locales")));
void bin.load();
if (onAndroid()) {
  void import("./ui/infer").then((module) => module.serveModelRuns());
  void import("./ui/gpu-frame").then((module) => module.serveFrames());
  // files shared to formcut or opened with it (content: only, copied into its inbox by the shell): projects open, media join the library
  Object.defineProperty(window, "__formcutAndroidOpen", {
    value: async (paths: string[]) => {
      const project = /\.(fc|fmc)$/i;
      try {
        for (const path of paths.filter((item) => project.test(item))) {
          const opened = await api<{ project: { id: string } }>("/api/project-files/open", { path });
          await openProject(engine, opened.project.id);
        }
        const media = paths.filter((item) => !project.test(item));
        if (media.length) {
          await api("/api/media/link", { paths: media });
          await bin.load();
        }
      } catch (error) {
        document.dispatchEvent(new CustomEvent("formcut:toast", { detail: { message: error instanceof Error ? error.message : String(error) } }));
      }
    },
  });
}
Object.defineProperty(window, "formcut", { value: { engine, bin, actions, liveMix, loadExtraLocales, commands: { run: runCommand, list: commands } } });
requestAnimationFrame(() => requestAnimationFrame(() => {
  const shell = (window as unknown as { __TAURI_INTERNALS__?: { invoke: (command: string) => Promise<unknown> } }).__TAURI_INTERNALS__;
  if (shell) requestAnimationFrame(() => void shell.invoke("app_ready").catch(() => undefined));
  void announceEntry();
}));
void syncScale();
