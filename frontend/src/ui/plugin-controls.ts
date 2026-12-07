import { listPlugins, openPluginWindow, pluginParams, type PluginInfo, type PluginParam } from "../engine/plugins";
import type { PluginRef } from "../engine/types";
import { t } from "../i18n";
import { effectParameters, type ParamDeclaration } from "./effect-parameters";

const params = new Map<string, PluginParam[]>();
const windows = new Map<string, () => Promise<void>>();
let installed: PluginInfo[] | null = null;
let loaded = false;
const timers = new Map<string, number>();

const declarations = (list: PluginParam[]): ParamDeclaration[] =>
  list.map((p) => ({
    key: String(p.id),
    labelKey: p.name,
    min: p.min,
    max: p.max,
    default: p.default,
    step: p.stepped ? 1 : (p.max - p.min) / 1000 || 0.001,
    unit: "",
    group: "",
  }));

/** Plugins to offer beside the built-in processors, as an option group for a processor select. */
export function pluginOptions(list: PluginInfo[]): HTMLOptGroupElement | null {
  const effects = list.filter((plugin) => plugin.effect && plugin.kind !== "video");
  if (!effects.length) return null;
  const group = document.createElement("optgroup");
  group.label = t("plug.group");
  group.append(...effects.map((plugin) => new Option(`${plugin.name} (${plugin.format.toUpperCase()})`, plugin.id)));
  return group;
}

/** The installed list, asked for once; `ready` hears it the first time it arrives. */
export function installedPlugins(ready: () => void): PluginInfo[] {
  if (installed === null) {
    installed = [];
    void listPlugins().then((result) => { installed = result.plugins; loaded = true; ready(); });
  }
  return installed;
}

/**
 * A plugin entry's controls inside an effect row: a line saying when it plays dry here and why, the button that
 * opens the plugin's own window, and its parameters as sliders. Made once per row and patched; `key` names the row
 * so an open window stays tied to it, `update` writes the new plugin settings, `repaint` runs when the parameters
 * first arrive.
 */
export function pluginControls(
  row: HTMLElement,
  key: string,
  entry: { id: string; amount: number; plugin?: PluginRef },
  update: (next: PluginRef) => void,
  repaint: () => void,
): void {
  let box = row.querySelector<HTMLElement>(":scope > .plugin-box");
  const plugin = entry.plugin;
  if (!plugin) {
    if (box && !box.hidden) box.hidden = true;
    return;
  }
  if (!box) {
    box = document.createElement("div");
    box.className = "plugin-box";
    box.innerHTML = `<p class="plugin-note" hidden></p><button type="button" class="tool-chip plugin-open"></button>`;
    row.append(box);
  }
  if (box.hidden) box.hidden = false;
  const note = box.querySelector<HTMLElement>(".plugin-note")!;
  const found = installedPlugins(repaint).find((each) => each.id === entry.id);
  const problem = loaded && !found ? t("plug.missing") : found?.problem ? `${t("plug.offline")}: ${found.problem}` : "";
  if (note.textContent !== problem) note.textContent = problem;
  if (note.hidden !== !problem) note.hidden = !problem;
  const open = box.querySelector<HTMLButtonElement>(".plugin-open")!;
  const label = windows.has(key) ? t("plug.close") : t("plug.open");
  if (open.textContent !== label) open.textContent = label;
  // 2.32.0: an OFX effect has no window of its own here; its settings are the sliders
  const windowless = plugin.format === "ofx";
  if (open.hidden !== windowless) open.hidden = windowless;
  if (open.disabled !== !found) open.disabled = !found;
  open.onclick = () => void (async () => {
    const close = windows.get(key);
    if (close) { await close(); return; }
    open.disabled = true;
    try {
      const stop = await openPluginWindow(entry.id, plugin, update, (crashed) => {
        windows.delete(key);
        if (crashed) { note.textContent = t("plug.crashed"); note.hidden = false; }
        repaint();
      });
      windows.set(key, stop);
    } catch (error) {
      note.textContent = error instanceof Error ? error.message : String(error);
      note.hidden = false;
    } finally {
      open.disabled = false;
      repaint();
    }
  })();
  const cached = params.get(entry.id);
  if (!cached && found) {
    params.set(entry.id, []);
    void pluginParams(entry.id, plugin).then((list) => { params.set(entry.id, list); repaint(); });
  }
  // A plugin re-renders the sound, so a drag is sent once it rests.
  effectParameters(box, { id: entry.id, amount: entry.amount, params: plugin.params }, declarations(cached ?? []), (name, value) => {
    window.clearTimeout(timers.get(`${key}:${name}`));
    timers.set(`${key}:${name}`, window.setTimeout(() => update({ ...plugin, params: { ...plugin.params, [name]: value } }), 250));
  });
}
