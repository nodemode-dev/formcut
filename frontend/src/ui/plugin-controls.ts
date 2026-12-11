import { PLUGINS_EVENT, listPlugins, openPluginWindow, pluginParams, type PluginInfo, type PluginParam } from "../engine/plugins";
import type { PluginRef } from "../engine/types";
import { t } from "../i18n";
import { effectParameters, type ParamDeclaration } from "./effect-parameters";

const params = new Map<string, PluginParam[]>();
const windows = new Map<string, () => Promise<void>>();
let installed: PluginInfo[] | null = null;
let loaded = false;
const timers = new Map<string, number>();
/** 2.36.0: the values moved in a row and not yet sent, sent together onto the row's latest settings (issue #66). */
const pending = new Map<string, Record<string, number>>();
const latest = new Map<string, { plugin: PluginRef; update: (next: PluginRef) => void }>();
/** 2.36.0: why a row's window did not open, kept until the next try so a repaint does not wipe it. */
const failures = new Map<string, string>();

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

// 2.36.0: a scan in Settings replaces the list the rows check their plugins against
document.addEventListener(PLUGINS_EVENT, (event) => {
  installed = (event as CustomEvent<{ plugins: PluginInfo[] }>).detail.plugins;
  loaded = true;
});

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
  latest.set(key, { plugin, update });
  const found = installedPlugins(repaint).find((each) => each.id === entry.id);
  const problem = failures.get(key) ?? (loaded && !found ? t("plug.missing") : found?.problem ? `${t("plug.offline")}: ${found.problem}` : "");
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
    failures.delete(key);
    try {
      const stop = await openPluginWindow(entry.id, plugin, (next) => (latest.get(key)?.update ?? update)(next), (crashed) => {
        windows.delete(key);
        if (crashed) failures.set(key, t("plug.crashed"));
        repaint();
      });
      windows.set(key, stop);
    } catch (error) {
      failures.set(key, error instanceof Error ? error.message : String(error));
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
  // A plugin re-renders the sound, so a drag is sent once it rests. Every value moved meanwhile goes with it, onto the
  // row's settings as they are then, so moving one slider never puts back another (issue #66). A value the project
  // has not set shows the plugin's own, not the parameter's default.
  const shown: Record<string, number> = {};
  for (const param of cached ?? []) if (typeof param.value === "number") shown[String(param.id)] = param.value;
  effectParameters(box, { id: entry.id, amount: entry.amount, params: { ...shown, ...plugin.params, ...pending.get(key) } }, declarations(cached ?? []), (name, value) => {
    pending.set(key, { ...pending.get(key), [name]: value });
    window.clearTimeout(timers.get(key));
    timers.set(key, window.setTimeout(() => {
      const moved = pending.get(key);
      const now = latest.get(key);
      pending.delete(key);
      // moves made on one plugin are never sent to another the row was switched to meanwhile
      if (moved && now && now.plugin.uid === plugin.uid && now.plugin.path === plugin.path) now.update({ ...now.plugin, params: { ...now.plugin.params, ...moved } });
    }, 250));
  });
}
