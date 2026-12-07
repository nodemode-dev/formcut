import type { ProjectEngine } from "../engine/project";
import type { MixerBus, MixerInsert, MixerMaster, Timeline, Track } from "../engine/types";
import { api, waitJob } from "../engine/api";
import { AudioPlayback } from "../engine/audio-playback";
import { decibels } from "../engine/mixer";
import { trackLabels } from "../engine/tracks";
import { t } from "../i18n";
import { text as phrase } from "../i18n/text";
import { effectParameters, type ParamDeclaration } from "./effect-parameters";
import { icon } from "./icons";
import { pluginEntry } from "../engine/plugins";
import { installedPlugins, pluginControls, pluginOptions } from "./plugin-controls";

const FLOOR = -60;
type Kind = "track" | "bus" | "master";
type Strip = Track | MixerBus | MixerMaster;

interface StripNodes {
  root: HTMLElement;
  name: HTMLElement;
  fader: HTMLInputElement;
  db: HTMLElement;
  pan: HTMLInputElement;
  mute?: HTMLButtonElement;
  solo?: HTMLButtonElement;
  output?: HTMLSelectElement;
  sends?: HTMLElement;
  inserts: HTMLElement;
  add: HTMLSelectElement;
  peak: HTMLElement;
  fill?: HTMLElement;
}

/**
 * 2.28.0: the Mixer panel. One strip per track, one per bus and the master, each with its fader, balance, inserts,
 * and for a track its output and sends. Every control writes through mixer.set, bus.add and bus.remove (and
 * track.update for mute and solo), so the engine's mix (audio_render.mix_graph) is what plays and what exports.
 * Strips are made once per track, bus or master and patched; Measure asks the engine for every strip's peak and
 * the master's loudness, measured on the mix itself.
 */
export function buildMixerPane(engine: ProjectEngine): HTMLElement {
  const el = document.createElement("section");
  el.className = "pane pane-mixer";
  el.hidden = true;
  el.setAttribute("aria-label", t("layout.pane.mixer"));
  el.innerHTML = `
    <div class="mixer-head">
      <span class="mixer-title">${t("layout.pane.mixer")}</span>
      <span class="mixer-loudness" data-ref="loudness"></span>
      <button type="button" class="chip" data-ref="measure">${t("mix.measure")}</button>
      <button type="button" class="chip" data-ref="add-bus">${icon("plus")}${t("mix.addBus")}</button>
    </div>
    <div class="mixer-editor" data-ref="editor" hidden>
      <div class="mixer-editor-head">
        <span class="mixer-editor-name" data-ref="editor-name"></span>
        <button type="button" class="chip" data-ref="editor-remove">${t("mix.removeInsert")}</button>
        <button type="button" class="iconbtn" data-ref="editor-close" title="${t("btn.close")}" aria-label="${t("btn.close")}">${icon("close")}</button>
      </div>
      <div class="mixer-editor-params" data-ref="editor-params"></div>
    </div>
    <div class="mixer-strips" data-ref="strips"></div>`;
  const stripsEl = el.querySelector<HTMLElement>('[data-ref="strips"]')!;
  const loudness = el.querySelector<HTMLElement>('[data-ref="loudness"]')!;
  const measure = el.querySelector<HTMLButtonElement>('[data-ref="measure"]')!;
  const strips = new Map<string, StripNodes>();
  let effects: Array<{ id: string; name: string; declarations?: ParamDeclaration[] }> = [];
  const editor = el.querySelector<HTMLElement>('[data-ref="editor"]')!;
  const editorName = el.querySelector<HTMLElement>('[data-ref="editor-name"]')!;
  const editorParams = el.querySelector<HTMLElement>('[data-ref="editor-params"]')!;
  let editing: { key: string; kind: Kind; ref: string; index: number } | null = null;
  let editTimer = 0;
  let peaks: Record<string, number | null> = {};

  const timeline = (): Timeline => engine.snapshot.timelines[engine.snapshot.activeTimeline];
  const set = (kind: Kind, ref: string, patch: Record<string, unknown>) => {
    const where = kind === "track" ? { index: timeline().tracks.findIndex((track) => track.id === ref) } : kind === "bus" ? { bus: ref } : {};
    engine.dispatch("mixer.set", { target: kind, ...where, patch });
  };

  const make = (key: string, kind: Kind, ref: string): StripNodes => {
    const root = document.createElement("div");
    root.className = `mixer-strip is-${kind}`;
    root.dataset.strip = key;
    root.innerHTML = `
      <div class="mixer-name"></div>
      <div class="mixer-inserts"></div>
      <select class="mini-select mixer-add" aria-label="${t("mix.insert")}"><option value="">${t("mix.insert")}</option></select>
      ${kind === "track" ? `<div class="mixer-sends"></div>` : ""}
      <input type="range" class="mixer-pan" min="-1" max="1" step="0.05" aria-label="${t("mix.pan")}" />
      <div class="mixer-body">
        <div class="mixer-meter"><div class="mixer-meter-fill"></div></div>
        <input type="range" class="mixer-fader" min="${FLOOR}" max="12" step="0.5" aria-label="${t("mix.fader")}" />
      </div>
      <span class="mixer-db"></span>
      <span class="mixer-peak"></span>
      <div class="mixer-buttons">
        ${kind !== "master" ? `<button type="button" class="iconbtn mixer-mute" aria-pressed="false" title="${t("mix.mute")}" aria-label="${t("mix.mute")}">${icon("speaker")}</button>` : ""}
        ${kind === "track" ? `<button type="button" class="iconbtn mixer-solo" aria-pressed="false" title="${t("av.solo")}" aria-label="${t("av.solo")}">${icon("solo")}</button>` : ""}
        ${kind === "bus" ? `<button type="button" class="iconbtn mixer-remove" title="${t("mix.removeBus")}" aria-label="${t("mix.removeBus")}">${icon("trash")}</button>` : ""}
      </div>
      ${kind === "track" ? `<select class="mini-select mixer-output" aria-label="${t("mix.output")}"></select>` : ""}`;
    const nodes: StripNodes = {
      root,
      name: root.querySelector(".mixer-name")!,
      fader: root.querySelector(".mixer-fader")!,
      db: root.querySelector(".mixer-db")!,
      pan: root.querySelector(".mixer-pan")!,
      mute: root.querySelector<HTMLButtonElement>(".mixer-mute") ?? undefined,
      solo: root.querySelector<HTMLButtonElement>(".mixer-solo") ?? undefined,
      output: root.querySelector<HTMLSelectElement>(".mixer-output") ?? undefined,
      sends: root.querySelector<HTMLElement>(".mixer-sends") ?? undefined,
      inserts: root.querySelector(".mixer-inserts")!,
      add: root.querySelector(".mixer-add")!,
      peak: root.querySelector(".mixer-peak")!,
      fill: kind === "master" ? root.querySelector<HTMLElement>(".mixer-meter-fill")! : undefined,
    };
    nodes.fader.addEventListener("input", () => { nodes.db.textContent = decibels(Number(nodes.fader.value)); });
    nodes.fader.addEventListener("change", () => {
      const value = Number(nodes.fader.value);
      set(kind, ref, { gain: value <= FLOOR ? -96 : value === 0 ? null : value });
    });
    nodes.pan.addEventListener("change", () => set(kind, ref, { pan: Number(nodes.pan.value) || null }));
    nodes.pan.addEventListener("dblclick", () => set(kind, ref, { pan: null }));
    nodes.fader.addEventListener("dblclick", () => set(kind, ref, { gain: null }));
    nodes.mute?.addEventListener("click", () => {
      if (kind === "bus") set(kind, ref, { muted: !(timeline().buses ?? []).find((bus) => bus.id === ref)?.muted || null });
      else {
        const index = timeline().tracks.findIndex((track) => track.id === ref);
        engine.dispatch("track.update", { index, patch: { muted: !timeline().tracks[index]?.muted } });
      }
    });
    nodes.solo?.addEventListener("click", () => {
      const index = timeline().tracks.findIndex((track) => track.id === ref);
      engine.dispatch("track.update", { index, patch: { solo: !timeline().tracks[index]?.solo } });
    });
    root.querySelector(".mixer-remove")?.addEventListener("click", () => engine.dispatch("bus.remove", { bus: ref }));
    nodes.output?.addEventListener("change", () => set("track", ref, { output: nodes.output!.value || null }));
    nodes.add.addEventListener("change", () => {
      const id = nodes.add.value;
      nodes.add.value = "";
      if (!id) return;
      const current = stripOf(kind, ref)?.inserts ?? [];
      if (current.length >= 8) return;
      const plugin = installedPlugins(paint).find((each) => each.id === id);
      set(kind, ref, { inserts: [...current, plugin ? pluginEntry(plugin) : { id, amount: 1 }] });
    });
    nodes.inserts.addEventListener("click", (event) => {
      const chip = (event.target as HTMLElement).closest<HTMLElement>("[data-insert]");
      if (!chip) return;
      // 2.29.0: a click opens the insert's settings above the strips; a second click closes them
      const index = Number(chip.dataset.insert);
      editing = editing?.key === key && editing.index === index ? null : { key, kind, ref, index };
      paintEditor();
    });
    nodes.sends?.addEventListener("change", (event) => {
      const input = (event.target as HTMLElement).closest<HTMLInputElement>("input[data-bus]");
      if (!input) return;
      const level = Number(input.value);
      const others = ((stripOf("track", ref) as Track | undefined)?.sends ?? []).filter((send) => send.bus !== input.dataset.bus);
      const next = level <= FLOOR ? others : [...others, { bus: input.dataset.bus!, level }];
      set("track", ref, { sends: next.length ? next : null });
    });
    return nodes;
  };

  const stripOf = (kind: Kind, ref: string): Strip | undefined => {
    const line = timeline();
    if (kind === "track") return line.tracks.find((track) => track.id === ref);
    if (kind === "bus") return (line.buses ?? []).find((bus) => bus.id === ref);
    return line.master ?? {};
  };

  const fillInserts = (nodes: StripNodes, inserts: MixerInsert[] | undefined) => {
    const text = (inserts ?? []).map((entry) => entry.id).join("|");
    if (nodes.inserts.dataset.list === text) return;
    nodes.inserts.dataset.list = text;
    nodes.inserts.replaceChildren(...(inserts ?? []).map((entry, index) => {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "mixer-insert";
      chip.dataset.insert = String(index);
      chip.title = t("fx.parameters");
      chip.textContent = entry.plugin?.name ?? effects.find((effect) => effect.id === entry.id)?.name ?? entry.id;
      return chip;
    }));
  };

  const paintEditor = () => {
    const inserts = editing ? (stripOf(editing.kind, editing.ref)?.inserts ?? []) : [];
    const entry = editing ? inserts[editing.index] : undefined;
    if (!entry) editing = null;
    if (editor.hidden !== !entry) editor.hidden = !entry;
    if (!entry || !editing) return;
    const label = entry.plugin?.name ?? effects.find((effect) => effect.id === entry.id)?.name ?? entry.id;
    if (editorName.textContent !== label) editorName.textContent = label;
    const { kind, ref, index } = editing;
    if (editorParams.dataset.for !== `${editing.key}:${index}:${entry.id}`) {
      editorParams.dataset.for = `${editing.key}:${index}:${entry.id}`;
      editorParams.replaceChildren();
    }
    if (entry.plugin) {
      // 2.31.0: a plugin insert shows its own window's button and its parameters; both write the plugin's settings
      pluginControls(editorParams, `${editing.key}:${index}`, entry, (plugin) => {
        const next = structuredClone(stripOf(kind, ref)?.inserts ?? []);
        if (next[index]?.id !== entry.id) return;
        next[index].plugin = plugin;
        set(kind, ref, { inserts: next });
      }, paint);
      return;
    }
    effectParameters(editorParams, entry, effects.find((effect) => effect.id === entry.id)?.declarations ?? [], (name, value) => {
      window.clearTimeout(editTimer);
      editTimer = window.setTimeout(() => {
        const next = structuredClone(stripOf(kind, ref)?.inserts ?? []);
        if (!next[index]) return;
        next[index].params = { ...next[index].params, [name]: value };
        set(kind, ref, { inserts: next });
      }, 250);
    });
  };
  el.querySelector('[data-ref="editor-close"]')!.addEventListener("click", () => { editing = null; paintEditor(); });
  el.querySelector('[data-ref="editor-remove"]')!.addEventListener("click", () => {
    if (!editing) return;
    const current = [...(stripOf(editing.kind, editing.ref)?.inserts ?? [])];
    current.splice(editing.index, 1);
    const { kind, ref } = editing;
    editing = null;
    set(kind, ref, { inserts: current.length ? current : null });
  });

  const paintStrip = (nodes: StripNodes, kind: Kind, strip: Strip, label: string, peakKey: string) => {
    if (nodes.name.textContent !== label) { nodes.name.textContent = label; nodes.name.title = label; }
    const gain = strip.gain ?? 0;
    if (document.activeElement !== nodes.fader) {
      const position = String(Math.max(FLOOR, Math.min(12, gain)));
      if (nodes.fader.value !== position) nodes.fader.value = position;
      const shown = decibels(gain);
      if (nodes.db.textContent !== shown) nodes.db.textContent = shown;
    }
    if (document.activeElement !== nodes.pan) {
      const pan = String(strip.pan ?? 0);
      if (nodes.pan.value !== pan) nodes.pan.value = pan;
    }
    fillInserts(nodes, strip.inserts);
    const plugins = installedPlugins(paint);
    if (nodes.add.dataset.count !== `${effects.length}:${plugins.length}`) {
      nodes.add.dataset.count = `${effects.length}:${plugins.length}`;
      const group = pluginOptions(plugins);
      nodes.add.replaceChildren(new Option(t("mix.insert"), ""), ...effects.map((effect) => new Option(effect.name, effect.id)), ...(group ? [group] : []));
    }
    const muted = kind === "bus" ? Boolean((strip as MixerBus).muted) : Boolean((strip as Track).muted);
    if (nodes.mute && nodes.mute.getAttribute("aria-pressed") !== String(muted)) { nodes.mute.setAttribute("aria-pressed", String(muted)); nodes.mute.classList.toggle("is-accent", muted); }
    const solo = Boolean((strip as Track).solo);
    if (nodes.solo && nodes.solo.getAttribute("aria-pressed") !== String(solo)) { nodes.solo.setAttribute("aria-pressed", String(solo)); nodes.solo.classList.toggle("is-accent", solo); }
    const peak = peakKey in peaks ? (peaks[peakKey] === null ? "-inf" : `${peaks[peakKey]} dB`) : "";
    if (nodes.peak.textContent !== peak) nodes.peak.textContent = peak;
  };

  const paintRouting = (nodes: StripNodes, track: Track, buses: MixerBus[]) => {
    if (nodes.output) {
      const options = `master|${buses.map((bus) => `${bus.id}:${bus.name}`).join("|")}`;
      if (nodes.output.dataset.options !== options) {
        nodes.output.dataset.options = options;
        nodes.output.replaceChildren(new Option(t("mix.master"), ""), ...buses.map((bus) => new Option(bus.name, bus.id)));
      }
      const value = track.output ?? "";
      if (nodes.output.value !== value) nodes.output.value = value;
    }
    if (nodes.sends) {
      const ids = buses.map((bus) => bus.id).join("|");
      if (nodes.sends.dataset.ids !== ids) {
        nodes.sends.dataset.ids = ids;
        nodes.sends.replaceChildren(...buses.map((bus) => {
          const row = document.createElement("label");
          row.className = "mixer-send";
          const name = document.createElement("span");
          name.textContent = bus.name;
          const input = document.createElement("input");
          input.type = "range";
          input.min = String(FLOOR);
          input.max = "6";
          input.step = "0.5";
          input.dataset.bus = bus.id;
          input.setAttribute("aria-label", `${t("mix.send")} ${bus.name}`);
          row.append(name, input);
          return row;
        }));
      }
      for (const input of nodes.sends.querySelectorAll<HTMLInputElement>("input[data-bus]")) {
        if (document.activeElement === input) continue;
        const level = String(track.sends?.find((send) => send.bus === input.dataset.bus)?.level ?? FLOOR);
        if (input.value !== level) input.value = level;
      }
    }
  };

  const paint = () => {
    const line = timeline();
    const labels = trackLabels(line.tracks);
    const buses = line.buses ?? [];
    const wanted: Array<[string, Kind, string]> = [
      ...line.tracks.map((track) => [`track:${track.id}`, "track", track.id] as [string, Kind, string]),
      ...buses.map((bus) => [`bus:${bus.id}`, "bus", bus.id] as [string, Kind, string]),
      ["master", "master", ""],
    ];
    const keep = new Set(wanted.map(([key]) => key));
    for (const [key, nodes] of strips) if (!keep.has(key)) { nodes.root.remove(); strips.delete(key); }
    wanted.forEach(([key, kind, ref], index) => {
      let nodes = strips.get(key);
      if (!nodes) { nodes = make(key, kind, ref); strips.set(key, nodes); }
      if (stripsEl.children[index] !== nodes.root) stripsEl.insertBefore(nodes.root, stripsEl.children[index] ?? null);
      if (kind === "track") {
        const at = line.tracks.findIndex((track) => track.id === ref);
        const track = line.tracks[at];
        paintStrip(nodes, kind, track, `${labels[at]} ${track.name}`, String(at));
        paintRouting(nodes, track, buses);
      } else if (kind === "bus") {
        const bus = buses.find((each) => each.id === ref)!;
        paintStrip(nodes, kind, bus, bus.name, `bus:${bus.id}`);
      } else paintStrip(nodes, kind, line.master ?? {}, t("mix.master"), "master");
    });
    paintEditor();
  };

  el.querySelector('[data-ref="add-bus"]')!.addEventListener("click", () => {
    try { engine.dispatch("bus.add", { name: `${t("mix.bus")} ${(timeline().buses?.length ?? 0) + 1}` }); }
    catch (error) { window.alert(error instanceof Error ? error.message : String(error)); }
  });
  measure.addEventListener("click", () => void (async () => {
    measure.disabled = true;
    loudness.textContent = t("mix.measuring");
    try {
      const started = await api<{ job_id: string }>("/api/render/meter", { project: engine.snapshot, format: "mp4", quality: "low" });
      const result = (await waitJob(started.job_id)) as { tracks: Record<string, number | null>; buses: Record<string, number | null>; master: number | null; loudness: { integrated: number; true_peak: number } | null };
      peaks = { ...result.tracks, master: result.master };
      for (const [id, value] of Object.entries(result.buses ?? {})) peaks[`bus:${id}`] = value;
      loudness.textContent = result.loudness ? `${result.loudness.integrated.toFixed(1)} LUFS · ${result.loudness.true_peak.toFixed(1)} dBTP` : t("mix.silent");
      paint();
    } catch (error) {
      loudness.textContent = error instanceof Error ? error.message : String(error);
    } finally {
      measure.disabled = false;
    }
  })());

  let frame = 0;
  const meter = () => {
    frame = 0;
    const master = strips.get("master");
    const level = AudioPlayback.current?.level() ?? 0;
    if (master?.fill) {
      const db = level > 0 ? 20 * Math.log10(level) : FLOOR;
      master.fill.style.transform = `scaleY(${Math.max(0, Math.min(1, (db - FLOOR) / -FLOOR))})`;
      master.fill.classList.toggle("is-over", level >= 1);
    }
    if (!el.hidden && engine.snapshot.playing) frame = requestAnimationFrame(meter);
    else if (master?.fill) master.fill.style.transform = "scaleY(0)";
  };

  engine.subscribe((_state, changed) => {
    if (changed === "clips" || changed === "timeline" || changed === "project") { peaks = {}; paint(); }
    if (changed === "transport" && !frame) frame = requestAnimationFrame(meter);
  });
  new MutationObserver(() => { if (!el.hidden && !frame) frame = requestAnimationFrame(meter); }).observe(el, { attributes: true, attributeFilter: ["hidden"] });
  void api<{ audio?: Array<{ id: string; name: string; declarations?: ParamDeclaration[] }> }>("/api/catalogue").then((result) => {
    effects = (result.audio ?? []).map((entry) => ({ id: entry.id, name: phrase(entry.name), declarations: entry.declarations }));
    paint();
  }).catch(() => undefined);
  paint();
  return el;
}
