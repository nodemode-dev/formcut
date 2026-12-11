import { t } from "../i18n";

export interface EntryStatus { outcome: string; appimage: boolean; enabled: boolean; path: string }

type Shell = { invoke: <T>(command: string, args?: Record<string, unknown>) => Promise<T> };

let known: EntryStatus | null = null;
let asked: Promise<EntryStatus | null> | null = null;

async function ask(command: string, args?: Record<string, unknown>): Promise<EntryStatus | null> {
  const shell = (window as unknown as { __TAURI_INTERNALS__?: Shell }).__TAURI_INTERNALS__;
  if (!shell) return null;
  try {
    known = await shell.invoke<EntryStatus>(command, args);
  } catch {
    return known;
  }
  return known;
}

export const entryStatus = (): Promise<EntryStatus | null> => (asked ??= ask("desktop_entry_status"));

export const setEntry = (on: boolean): Promise<EntryStatus | null> => ask("desktop_entry_set", { on });

export async function announceEntry(): Promise<void> {
  const status = await entryStatus();
  if (status?.outcome !== "added") return;
  document.dispatchEvent(new CustomEvent("formcut:toast", { detail: { message: t("desk.added"), action: { label: t("desk.remove"), run: () => void setEntry(false) } } }));
}
