import { accelerator, addCommands, commands, MENUS, onCommands } from "../commands";
import { t } from "../i18n";
import { text } from "../i18n/text";
import { bindCommandMenu } from "./command-menu";
import { recordingUnsaved } from "./recorder";

// The window's own titlebar on Linux and Windows, the macOS menu bar, and the Window menu (CONTRACTS.md C4). Which
// titlebar the window has is decided before the first paint (index.html sets html[data-titlebar] from what the
// desktop shell injects): "own", "desktop" (Linux, by the setting), "mac", "android" or "web".

type Invoke = (command: string, args?: Record<string, unknown>) => Promise<unknown>;
const shell = (): Invoke | null => (window as unknown as { __TAURI_INTERNALS__?: { invoke: Invoke } }).__TAURI_INTERNALS__?.invoke ?? null;
const root = document.documentElement;
const EDGES: Array<[string, string]> = [["n", "North"], ["s", "South"], ["e", "East"], ["w", "West"], ["ne", "NorthEast"], ["nw", "NorthWest"], ["se", "SouthEast"], ["sw", "SouthWest"]];
const MINIMISE = `<svg viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><path d="M2 6.5h8" stroke="currentColor" stroke-width="1.2"/></svg>`;
const MAXIMISE = `<svg viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><rect x="2.5" y="2.5" width="7" height="7" fill="none" stroke="currentColor" stroke-width="1.2"/></svg>`;
const RESTORE = `<svg viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><path d="M4 2.5h5.5V8M2.5 4h5.5v5.5H2.5z" fill="none" stroke="currentColor" stroke-width="1.2"/></svg>`;
const CLOSE = `<svg viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><path d="M2.5 2.5l7 7M9.5 2.5l-7 7" stroke="currentColor" stroke-width="1.2"/></svg>`;

export const titlebarKind = (): string => root.dataset.titlebar ?? "web";

function call(command: string, args: Record<string, unknown> = {}): Promise<unknown> {
  const invoke = shell();
  return invoke ? invoke(command, args) : Promise.resolve(null);
}

const windowCall = (command: string, args: Record<string, unknown> = {}) => call(`plugin:window|${command}`, { label: "main", ...args });

function fullscreen(): Promise<unknown> {
  if (shell()) return windowCall("is_fullscreen").then((on) => windowCall("set_fullscreen", { value: !on }));
  return document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();
}

function controls(titlebar: HTMLElement): void {
  const right = titlebar.querySelector<HTMLElement>(".titlebar-right");
  if (!right || right.querySelector(".win-controls")) return;
  const box = document.createElement("div");
  box.className = "win-controls";
  box.innerHTML = `<button type="button" class="win-btn" data-win="minimize">${MINIMISE}</button><button type="button" class="win-btn" data-win="maximize">${MAXIMISE}</button><button type="button" class="win-btn win-close" data-win="close">${CLOSE}</button>`;
  const name = (button: HTMLElement, label: string) => { if (button.title !== label) { button.title = label; button.setAttribute("aria-label", label); } };
  const max = box.querySelector<HTMLElement>('[data-win="maximize"]')!;
  name(box.querySelector<HTMLElement>('[data-win="minimize"]')!, t("win.minimize"));
  name(box.querySelector<HTMLElement>('[data-win="close"]')!, t("win.close"));
  const paint = () => void windowCall("is_maximized").then((on) => {
    const svg = on ? RESTORE : MAXIMISE;
    if (max.innerHTML !== svg) max.innerHTML = svg;
    name(max, on ? t("win.restore") : t("win.maximize"));
  });
  paint();
  window.addEventListener("resize", paint);
  box.addEventListener("click", (event) => {
    const hit = (event.target as HTMLElement).closest<HTMLElement>("[data-win]");
    if (!hit) return;
    const action = hit.dataset.win;
    void windowCall(action === "maximize" ? "toggle_maximize" : action === "minimize" ? "minimize" : "close").then(paint);
  });
  right.append(box);
  for (const part of [titlebar, ...titlebar.querySelectorAll<HTMLElement>(".titlebar-left, .titlebar-center, .titlebar-right")]) part.setAttribute("data-tauri-drag-region", "");
  for (const [edge, direction] of EDGES) {
    const grip = document.createElement("div");
    grip.className = `win-edge win-edge-${edge}`;
    grip.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      event.preventDefault();
      void windowCall("start_resize_dragging", { value: direction });
    });
    document.body.append(grip);
  }
}

function dropControls(titlebar: HTMLElement): void {
  titlebar.querySelector(".win-controls")?.remove();
  for (const part of [titlebar, ...titlebar.querySelectorAll<HTMLElement>("[data-tauri-drag-region]")]) part.removeAttribute("data-tauri-drag-region");
  for (const grip of document.querySelectorAll(".win-edge")) grip.remove();
}

function syncMacMenu(): void {
  const labels: Record<string, string> = { file: t("menu.file"), edit: t("menu.edit"), view: t("menu.view"), extensions: t("menu.extensions"), window: t("menu.window"), help: t("menu.help") };
  const menus = MENUS.map((id) => ({
    id,
    label: labels[id],
    items: commands(id).flatMap((item) => [
      ...(item.separator ? [{ id: `${item.id}.rule`, label: "", separator: true }] : []),
      { id: item.id, label: item.label(), accelerator: item.native ? accelerator(item.keys) : undefined, enabled: !item.reason?.() },
    ]),
  })).filter((menu) => menu.items.length);
  void call("menu_set", { menus }).catch(() => undefined);
}

/** Linux only: whether the window keeps the desktop's titlebar; null where the setting does not apply. */
export async function desktopTitlebar(): Promise<boolean | null> {
  const told = await call("titlebar_get").catch(() => null) as { kind: string; setting: boolean } | null;
  return told?.setting ? told.kind === "desktop" : null;
}

export async function setDesktopTitlebar(on: boolean, titlebar = document.querySelector<HTMLElement>(".titlebar")): Promise<void> {
  const told = await call("titlebar_set", { desktop: on }) as { kind: string } | null;
  if (!told || !titlebar) return;
  if (root.dataset.titlebar !== told.kind) root.dataset.titlebar = told.kind;
  if (told.kind === "own") controls(titlebar); else dropControls(titlebar);
}

function confirmClose(): Promise<boolean> {
  if (!recordingUnsaved()) return Promise.resolve(true);
  return new Promise((resolve) => {
    const dialog = document.createElement("dialog");
    dialog.className = "post-dialog";
    dialog.style.margin = "auto";
    dialog.innerHTML = `<div class="post-head"><h3></h3></div><p class="post-note"></p><div class="post-foot"><button type="button" class="post-button" data-act="close"></button><button type="button" class="post-button is-primary" data-act="stay" autofocus></button></div>`;
    const part = (css: string) => dialog.querySelector<HTMLElement>(css)!;
    part("h3").textContent = t("win.unsavedTake");
    part(".post-note").textContent = t("win.unsavedTake.hint");
    part('[data-act="close"]').textContent = t("win.close");
    part('[data-act="stay"]').textContent = t("export.cancel");
    dialog.setAttribute("aria-label", t("win.unsavedTake"));
    part('[data-act="close"]').addEventListener("click", () => dialog.close("close"));
    part('[data-act="stay"]').addEventListener("click", () => dialog.close());
    dialog.addEventListener("keydown", (event) => event.stopPropagation());
    dialog.addEventListener("close", () => {
      dialog.remove();
      resolve(dialog.returnValue === "close");
    });
    document.body.append(dialog);
    dialog.showModal();
    void call("close_guard", { action: "ask" }).catch(() => undefined);
  });
}

function guardClose(): void {
  const internals = (window as unknown as { __TAURI_INTERNALS__?: { transformCallback: (callback: () => void) => number } }).__TAURI_INTERNALS__;
  if (!internals) return;
  let asking = false;
  const handler = internals.transformCallback(() => {
    if (asking) return;
    asking = true;
    void confirmClose()
      .then((ok) => call("close_guard", { action: ok ? "close" : "stay" }))
      .catch(() => call("close_guard", { action: "stay" }))
      .catch(() => undefined)
      .finally(() => { asking = false; });
  });
  void call("plugin:event|listen", { event: "formcut-close-requested", target: { kind: "Any" }, handler })
    .then(() => call("close_guard", { action: "ready" }))
    .catch(() => undefined);
}

export function installWindowChrome(titlebar: HTMLElement, toggleTerminal: () => void, openSettings: () => void): void {
  const desktop = !!shell();
  guardClose();
  addCommands(
    ...(desktop ? [
      { id: "window.minimize", menu: "window" as const, label: () => t("win.minimize"), run: () => windowCall("minimize") },
      { id: "window.maximize", menu: "window" as const, label: () => t("win.maximize"), run: () => windowCall("toggle_maximize") },
    ] : []),
    { id: "window.fullscreen", menu: "window", label: () => text("Fullscreen"), run: fullscreen },
    { id: "window.terminal", menu: "window", label: () => text("Agent terminal"), keys: "mod+j", separator: true, run: toggleTerminal },
    { id: "window.settings", menu: "window", label: () => t("set.title"), run: openSettings },
  );
  const button = titlebar.querySelector<HTMLElement>('.menu-item[data-ref="window"]');
  if (button) bindCommandMenu(button, "window");
  const kind = titlebarKind();
  if (kind === "own") controls(titlebar);
  if (kind === "mac") {
    onCommands(syncMacMenu);
    document.addEventListener("formcut:locales", syncMacMenu);
    syncMacMenu();
  }
}
