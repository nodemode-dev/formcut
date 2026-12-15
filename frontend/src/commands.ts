import { chord } from "./ui/editor-actions";

// formcut's one command list (CONTRACTS.md C4). The window's menus, the macOS menu bar, the shortcuts shown beside
// each item, the Assistant's tools and the Android menu row all read it; a command is defined once, where its code is.

export type MenuId = "file" | "edit" | "view" | "extensions" | "window" | "help";
export const MENUS: readonly MenuId[] = ["file", "edit", "view", "extensions", "window", "help"];

export interface Command {
  id: string;
  menu: MenuId;
  label: () => string;
  keys?: string;
  reason?: () => string | null;
  run: () => unknown;
  separator?: boolean;
  native?: boolean;
}

const LIST: Command[] = [];
const watchers = new Set<() => void>();
let queued = false;

function changed(): void {
  if (queued) return;
  queued = true;
  queueMicrotask(() => {
    queued = false;
    for (const watcher of watchers) watcher();
  });
}

export function addCommands(...items: Command[]): void {
  for (const item of items) {
    const at = LIST.findIndex((known) => known.id === item.id);
    if (at >= 0) LIST[at] = item; else LIST.push(item);
  }
  changed();
}

export function commands(menu?: MenuId): Command[] {
  return menu ? LIST.filter((item) => item.menu === menu) : [...LIST];
}

export function onCommands(watcher: () => void): void {
  watchers.add(watcher);
}

export async function runCommand(id: string): Promise<boolean> {
  const item = LIST.find((known) => known.id === id);
  if (!item || item.reason?.()) return false;
  await item.run();
  return true;
}

/** A command's keys as Tauri's accelerator wants them (mod+shift+z becomes CmdOrCtrl+Shift+Z). */
export function accelerator(keys?: string): string | undefined {
  if (!keys || keys.includes(" ")) return undefined;
  const names: Record<string, string> = { mod: "CmdOrCtrl", shift: "Shift", alt: "Alt", ctrl: "Ctrl", delete: "Delete", backspace: "Backspace", space: "Space", home: "Home", end: "End", "=": "=", "-": "-" };
  return keys.split("+").map((part) => names[part] ?? part.toUpperCase()).join("+");
}

/** The keys as this system writes them, for a menu row. */
export function keyText(keys?: string): string {
  return keys ? chord(keys) : "";
}
