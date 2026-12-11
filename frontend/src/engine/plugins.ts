import { api } from "./api";
import type { PluginRef } from "./types";

/**
 * 2.31.0: the CLAP and VST3 plugins the engine found (backend/app/plugin_host.py). The engine runs them in
 * formcut-plughost, a process of its own, so a plugin that crashes costs one insert, played dry, and never the app.
 */
export interface PluginInfo {
  id: string;
  format: "clap" | "vst3" | "lv2" | "ofx" | "au";
  uid: string;
  path: string;
  name: string;
  vendor: string;
  effect: boolean;
  /** 2.32.0: OFX effects work on the picture, the rest on the sound */
  kind: "audio" | "video";
  problem?: string;
  /** 2.36.0: why the scan found it unusable, when it did */
  reason?: string;
}

/** `value` is what the plugin holds when loaded with no settings of the project's (2.36.0: shown until one is set). */
export interface PluginParam { id: number; name: string; min: number; max: number; default: number; stepped: boolean; value?: number }

/** 2.36.0: `skipped` names the plugin files the scan could not use, with the reason */
export interface PluginListing { plugins: PluginInfo[]; host: boolean; skipped?: Array<{ path: string; reason: string }> }

let listed: Promise<PluginListing> | null = null;
const described = new Map<string, Promise<PluginParam[]>>();

/** The plugins installed here; asked once, and again after rescan. */
export function listPlugins(rescan = false): Promise<PluginListing> {
  if (!listed || rescan) {
    listed = (rescan ? api("/api/plugins/scan", { force: true }) : api("/api/plugins")).catch(() => ({ plugins: [], host: false }));
  }
  return listed;
}

/** 2.36.0: a scan made elsewhere (Settings) becomes the list, and the panels that show plugins hear of it. */
export const PLUGINS_EVENT = "formcut:plugins";
export function pluginsScanned(result: PluginListing): void {
  listed = Promise.resolve(result);
  document.dispatchEvent(new CustomEvent<PluginListing>(PLUGINS_EVENT, { detail: result }));
}

/** A plugin effect entry for a plugin from the list, at full mix. */
export function pluginEntry(plugin: PluginInfo): { id: string; amount: number; plugin: PluginRef } {
  return { id: plugin.id, amount: 1, plugin: { format: plugin.format, path: plugin.path, uid: plugin.uid, name: plugin.name } };
}

/** A plugin's parameters, read once per plugin file. */
export function pluginParams(id: string, plugin: PluginRef): Promise<PluginParam[]> {
  const key = `${id}|${plugin.path}`;
  let found = described.get(key);
  if (!found) {
    found = api<{ params: PluginParam[] }>("/api/plugins/describe", { id, plugin: { format: plugin.format, path: plugin.path, uid: plugin.uid, name: plugin.name } })
      .then((result) => result.params ?? [])
      .catch(() => []);
    described.set(key, found);
  }
  return found;
}

/**
 * The plugin's own window, open in a host of its own. While it is open the engine is asked once a second for the
 * plugin's state and values, and `changed` hears each new one, so what is set in the window is saved with the project.
 */
export async function openPluginWindow(
  id: string,
  plugin: PluginRef,
  changed: (next: PluginRef) => void,
  closed: (crashed: boolean) => void,
): Promise<() => Promise<void>> {
  const session = await api<{ session: string }>("/api/plugins/editor", { id, plugin });
  let last = `${plugin.state ?? ""}|${JSON.stringify(plugin.params ?? {})}`;
  let timer = 0;
  let done = false;
  const take = (reply: { state?: string; params?: Record<string, number> }) => {
    if (reply.state === undefined) return;
    const seen = `${reply.state}|${JSON.stringify(reply.params ?? {})}`;
    if (seen === last) return;
    last = seen;
    changed({ ...plugin, state: reply.state, params: reply.params });
  };
  const finish = (crashed: boolean) => {
    if (done) return;
    done = true;
    window.clearTimeout(timer);
    closed(crashed);
  };
  const poll = async () => {
    try {
      const reply = await api<{ open: boolean; crashed?: boolean; state?: string; params?: Record<string, number> }>(`/api/plugins/editor/${session.session}`);
      take(reply);
      if (!reply.open) return finish(Boolean(reply.crashed));
    } catch {
      return finish(true);
    }
    if (!done) timer = window.setTimeout(() => void poll(), 1000);
  };
  timer = window.setTimeout(() => void poll(), 1000);
  return async () => {
    if (done) return;
    window.clearTimeout(timer);
    try { take(await api(`/api/plugins/editor/${session.session}`, undefined, "DELETE")); } catch { /* the host already went */ }
    finish(false);
  };
}
