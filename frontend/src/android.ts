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

export function termuxProbe(): Promise<TermuxState> {
  return ask<TermuxState>((id, bridge) => bridge.termuxProbe(id));
}

export function termuxStart(agent: string): boolean {
  return shell()?.termuxStart(agent) ?? false;
}
