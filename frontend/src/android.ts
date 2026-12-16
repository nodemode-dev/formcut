// The Android shell's bridge (android/app/.../MainActivity.kt, the FormcutShell JavaScript interface), and where the
// window takes it instead of a desktop path: every save goes through the system's save sheet (ACTION_CREATE_DOCUMENT),
// files are opened through the system's picker, and agents start in Termux (C3, C5).

interface Shell {
  saveFile(id: string, url: string, name: string, mime: string): void;
  openFiles(id: string, accept: string, multiple: boolean): void;
  termuxProbe(id: string): void;
  termuxStart(agent: string): boolean;
}

export type TermuxState = { ready: boolean; missing: "" | "termux" | "permission" | "external"; found: string[] };

const pending = new Map<string, (value: unknown) => void>();
let counter = 0;

export const onAndroid = (): boolean => document.documentElement.dataset.platform === "android";

function shell(): Shell | null {
  return onAndroid() ? (window as unknown as { FormcutShell?: Shell }).FormcutShell ?? null : null;
}

function ask<T>(start: (id: string, bridge: Shell) => void): Promise<T> {
  const bridge = shell();
  if (!bridge) return Promise.reject(new Error("the Android shell is not here"));
  const id = `a${++counter}`;
  return new Promise<T>((resolve) => {
    pending.set(id, resolve as (value: unknown) => void);
    start(id, bridge);
  });
}

/** The shell answers each request by calling this with the request's id. */
Object.defineProperty(window, "__formcutShellAnswer", {
  value: (id: string, value: unknown) => {
    const done = pending.get(id);
    pending.delete(id);
    done?.(value);
  },
});

/** A file the engine serves (an export, a project file), saved where the person chooses with the save sheet. */
export function saveThroughSheet(url: string, name: string, mime = "application/octet-stream"): Promise<boolean> {
  return ask<boolean>((id, bridge) => bridge.saveFile(id, new URL(url, location.href).href, name, mime));
}

/** Files the person picks with the system's picker, copied into formcut's inbox by the shell; their paths there. */
export function openThroughPicker(accept: string[], multiple = false): Promise<string[]> {
  return ask<string[]>((id, bridge) => bridge.openFiles(id, accept.join(","), multiple));
}

/** A file the window made (a blob), held by the engine and then saved through the save sheet. */
export async function saveBlobThroughSheet(blob: Blob, name: string): Promise<boolean> {
  const held = await fetch(`/api/save-sheet/hold?name=${encodeURIComponent(name)}`, { method: "POST", body: blob });
  if (!held.ok) throw new Error(((await held.json().catch(() => ({}))) as { detail?: string }).detail ?? `Request failed (${held.status})`);
  return saveThroughSheet(((await held.json()) as { url: string }).url, name, blob.type || "application/octet-stream");
}

/** Android: a link that would download (an export, captions, a preset, a template) goes to the save sheet instead. */
export function installAndroidSaves(): void {
  if (!onAndroid()) return;
  const route = (link: HTMLAnchorElement): boolean => {
    if (!link.hasAttribute("download") || !link.href) return false;
    const name = link.download || link.href.split("/").pop() || "formcut-file";
    const saved = link.href.startsWith("blob:")
      ? fetch(link.href).then((reply) => reply.blob()).then((blob) => saveBlobThroughSheet(blob, name))
      : saveThroughSheet(link.href, name);
    void saved.catch((error: unknown) => document.dispatchEvent(new CustomEvent("formcut:toast", { detail: { message: error instanceof Error ? error.message : String(error) } })));
    return true;
  };
  const click = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function (this: HTMLAnchorElement) {
    if (!route(this)) click.call(this);
  };
  document.addEventListener("click", (event) => {
    const link = (event.target as Element | null)?.closest?.("a[download]");
    if (link instanceof HTMLAnchorElement && route(link)) event.preventDefault();
  }, true);
}

export function termuxProbe(): Promise<TermuxState> {
  return ask<TermuxState>((id, bridge) => bridge.termuxProbe(id));
}

export function termuxStart(agent: string): boolean {
  return shell()?.termuxStart(agent) ?? false;
}
