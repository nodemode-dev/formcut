import { effectParameters, type ParamDeclaration } from "./effect-parameters";
import { icon } from "./icons";
import { localizeElement, text as phrase } from "../i18n/text";
import type { ProjectEngine } from "../engine/project";
import type { Clip, KeyframeProp, PluginRef } from "../engine/types";
import { SPEED_PRESETS } from "../engine/timing";
import { MOTION_PRESETS } from "../engine/motion";
import { api } from "../engine/api";
import { propPoints, propValue } from "../engine/keyframes";
import { listPlugins, pluginEntry } from "../engine/plugins";
import { installedPlugins, pluginControls, pluginOptions } from "./plugin-controls";

const TRANSITIONS = ["crossfade", "dip", "wipe-left", "wipe-right", "wipe-up", "wipe-down", "slide-left", "slide-right", "zoom", "iris", "dissolve", "push-up", "push-down", "cover-left", "cover-up", "clock-wipe", "blinds", "diagonal-wipe", "pixel-dissolve", "blur-fade", "spin", "diamond", "barn-door"];

export function buildCreatorPanel(engine: ProjectEngine): HTMLElement {
  const root = document.createElement("section");
  root.className = "section creator-panel";
  root.innerHTML = `<div class="section-head">Creator tools</div>
    <select class="wide-select" data-page data-feature="creator.page" aria-label="Creator tool"><option value="speed" data-feature="creator.speed">Speed curve</option><option value="motion" data-feature="creator.motion">Motion presets</option><option value="effects" data-feature="creator.effects">Visual effects</option><option value="audio" data-feature="creator.audio">Audio processing</option><option value="transition" data-feature="creator.transition">Transitions</option><option value="cutout" data-feature="creator.cutout">Cutout and brushes</option><option value="advanced" data-feature="creator.advanced">LUT, shader and expressions</option></select>
    <div data-group="speed"><label>Preset <select data-speed-preset>${Object.keys(SPEED_PRESETS).map(k => `<option value="${k}">${k[0].toUpperCase() + k.slice(1)}</option>`).join("")}</select></label><button class="tool-chip" data-action="speed-preset">Apply curve</button>
    <div class="speed-points"></div><button class="tool-chip" data-action="speed-add">Add point at playhead</button><button class="tool-chip" data-action="speed-clear">Constant speed</button>
    <svg class="speed-graph" viewBox="0 0 240 90" aria-label="Speed curve"><path fill="none" stroke="currentColor" stroke-width="2"/></svg></div>
    <div data-group="motion" hidden><label>Motion <select data-motion>${MOTION_PRESETS.map(k => `<option value="${k}">${k[0].toUpperCase() + k.slice(1).replace(/-/g, " ")}</option>`).join("")}</select></label><label>Seconds <input data-motion-duration type="number" value="1" min="0.1" step="0.1"></label><button class="tool-chip" data-action="motion">Apply keyframes</button></div>
    <div data-group="effects" hidden><label>Category <select data-effect-group></select></label><label>Effect <select data-effect></select></label><button class="tool-chip" data-action="effect-add">Add effect</button><div data-effect-list></div></div>
    <div data-group="audio" hidden><label>Volume <input data-volume type="range" min="0" max="2" step="0.01" value="1"></label><label>Pan <input data-pan type="range" min="-1" max="1" step="0.01" value="0"></label><label>Processor <select data-audio></select></label><button class="tool-chip" data-action="audio-add">Add processor</button><div data-audio-list></div></div>
    <div data-group="transition" hidden><label>Transition <select data-transition><option value="">None</option>${TRANSITIONS.map(k => `<option value="${k}">${k === "crossfade" ? "Crossfade" : k === "dip" ? "Dip to black" : k.replace(/-/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())}</option>`).join("")}</select></label><label>Seconds <input data-transition-duration type="number" value="0.6" min="0.1" step="0.1"></label><button class="tool-chip" data-action="transition">Apply transition</button></div>
    <div data-group="cutout" hidden>
      <!-- This is the panel people actually reach for, so the whole flow lives
           here as well: what the model is, the action that removes a
           background, and the way to say which thing was meant. "Enable cutout"
           was the only control that removed a background and its name said
           nothing about that. -->
      <div class="cut-flow">
        <div class="cut-line">
          <strong>Background removal</strong>
          <span class="cut-note" data-cut-model-state>checking for the model</span>
          <button class="tool-chip" data-action="cutout-models" hidden>Download models</button>
        </div>
        <label>Model <select data-cutout-model><option value="object-cutout">Anything (object)</option><option value="auto">Subject (Auto)</option><option value="person-cutout">A person</option><option value="sharp-cutout">Fine edges (IS-Net)</option><option value="video-matting">Video matting (people)</option><option value="click-select">Point to select (SAM 2)</option></select></label>
        <div class="cut-line">
          <button class="tool-chip is-primary" data-action="cutout">Remove background</button>
          <button class="tool-chip" data-action="cutout-pick" aria-pressed="false">Point at what to keep</button>
          <button class="tool-chip" data-action="cutout-box" aria-pressed="false">Draw a box around it</button>
          <button class="tool-chip" data-action="cutout-clear">Put it back</button>
        </div>
        <p class="cut-note" data-cut-state>Nothing removed yet.</p>
      </div>
      <label>Edge tightness <input data-cutout-threshold type="range" min="0" max="1" step="0.01" value="0.5"></label>
      <label>Edge softness <input data-cutout-feather type="range" min="0.005" max="0.5" step="0.005" value="0.1"></label>
      <label>Brush <select data-brush><option value="off">Off</option><option value="keep">Restore</option><option value="erase">Erase</option><option value="smart-keep">Smart restore</option><option value="smart-erase">Smart erase</option></select></label>
      <label>Brush radius <input data-brush-radius type="range" min="0.005" max="0.15" step="0.005" value="0.02"></label>
      <button class="tool-chip" data-action="brush-undo">Remove last stroke</button>
      <p>Paint on the preview to correct the edges. Brush edits are saved with the clip.</p>
    </div>
    <div data-group="advanced" hidden><label>3D LUT <input data-lut type="file" accept=".cube"></label><button class="tool-chip" data-action="lut-clear">Remove LUT</button><label>WGSL shader <input data-shader type="file" accept=".wgsl"></label><button class="tool-chip" data-action="shader-clear">Remove shader</button><label>Animated property <select data-expression-prop>${[["posX", "Position X"], ["posY", "Position Y"], ["scale", "Scale"], ["rotation", "Rotation"], ["opacity", "Opacity"]].map(([k, label]) => `<option value="${k}">${label}</option>`).join("")}</select></label><textarea data-expression rows="3" placeholder="value + 10 * sin(t * 2 * pi)"></textarea><button class="tool-chip" data-action="expression">Apply expression</button><p>Variables: t, duration, value, pi. Arithmetic and sin, cos, tan, abs, min, max, sqrt, floor, ceil.</p></div>
    <p class="creator-status" role="status"></p>`;
  const status = root.querySelector<HTMLElement>(".creator-status")!;
  const selected = () => engine.snapshot.selectedClipId ? engine.findClip(engine.snapshot.selectedClipId)?.clip : undefined;
  const query = <T extends HTMLElement = HTMLInputElement>(key: string) => root.querySelector<T>(`[data-${key}]`)!;
  const patch = (values: Partial<Clip>, clipId = selected()?.id) => { if (!clipId) throw new Error("Select a clip first"); engine.dispatch("clip.creator", { clipId, patch: values }); };
  const show = (message: string) => { const next = phrase(message); if (status.textContent !== next) status.textContent = next; };
  const safe = async (operation: () => unknown) => { try { await operation(); show(""); } catch (error) { show(error instanceof Error ? error.message : String(error)); } };
  const points = root.querySelector<HTMLElement>(".speed-points")!;
  const pointRows: HTMLElement[] = [];
  const stacks = new Map<string, HTMLElement[]>();
  let catalog: { video: Array<{ id: string; name: string; parameters?: Record<string, number>; declarations?: ParamDeclaration[]; plugin?: PluginRef }>; audio: Array<{ id: string; name: string; declarations?: ParamDeclaration[] }> } = { video: [], audio: [] };
  // An audio parameter re-renders the sound, so a drag is sent once it rests rather than at every step.
  const audioTimers = new Map<string, number>();
  const choosePage = () => {
    for (const page of root.querySelectorAll<HTMLElement>("[data-group]")) page.hidden = page.dataset.group !== query<HTMLSelectElement>("page").value;
  };
  query("page").addEventListener("change", choosePage);
  const setValue = (input: HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement, value: string) => { if (document.activeElement !== input && input.value !== value) input.value = value; };
  const renderStack = (kind: "effects" | "audioEffects", clip?: Clip) => {
    const entries = clip?.[kind] ?? [];
    const target = query<HTMLElement>(kind === "effects" ? "effect-list" : "audio-list");
    const rows = stacks.get(kind) ?? [];
    while (rows.length > entries.length) rows.pop()!.remove();
    entries.forEach((entry, index) => {
      if (!rows[index]) {
        const row = document.createElement("div"); row.className = "processor-row";
        // Rows are built after the panel is localised, so each label is translated here.
        row.innerHTML = `<div class="fx-title"><button type="button" class="iconbtn fx-power" data-power aria-pressed="true" title="${phrase("Turn off")}" aria-label="${phrase("Turn off")}">${icon("eye")}</button><span></span></div><input type="range" min="0" max="1" step="0.01" aria-label="${phrase("Strength")}"><button class="tool-chip" title="${phrase("Move earlier")}">${phrase("Up")}</button><button class="tool-chip">${phrase("Remove")}</button>`;
        // On and off keeps the effect and its settings; only whether it renders changes.
        row.querySelector("[data-power]")!.addEventListener("click", () => void safe(() => {
          const next = structuredClone(selected()?.[kind] ?? []);
          if (!next[index]) return;
          next[index].enabled = next[index].enabled === false;
          patch({ [kind]: next });
        }));
        row.querySelector("input")!.addEventListener("change", event => void safe(() => {
          const next = structuredClone(selected()?.[kind] ?? []); next[index].amount = Number((event.target as HTMLInputElement).value); patch({ [kind]: next });
        }));
        const buttons = row.querySelectorAll("button.tool-chip");
        buttons[0].addEventListener("click", () => void safe(() => { const next = structuredClone(selected()?.[kind] ?? []); if (index) [next[index - 1], next[index]] = [next[index], next[index - 1]]; patch({ [kind]: next }); }));
        buttons[1].addEventListener("click", () => void safe(() => { const next = structuredClone(selected()?.[kind] ?? []); next.splice(index, 1); patch({ [kind]: next }); }));
        rows[index] = row; target.append(row);
      }
      const name = rows[index].querySelector("span")!;
      const label = clip?.[kind]?.[index]?.plugin?.name ?? (kind === "effects" ? catalog.video : catalog.audio).find((e) => e.id === entry.id)?.name ?? entry.id;
      if (name.textContent !== label) name.textContent = label;
      const on = entry.enabled !== false;
      const power = rows[index].querySelector<HTMLButtonElement>("[data-power]")!;
      if (power.getAttribute("aria-pressed") !== String(on)) {
        power.setAttribute("aria-pressed", String(on));
        power.title = on ? phrase("Turn off") : phrase("Turn on");
        power.setAttribute("aria-label", power.title);
      }
      rows[index].classList.toggle("is-off", !on);
      setValue(rows[index].querySelector("input")!, String(entry.amount));
      if (kind === "effects") {
        // The text a Text burn-in writes; made once for the row and kept, hidden for every other effect.
        let words = rows[index].querySelector<HTMLInputElement>(".fx-text");
        if (!words) {
          words = document.createElement("input");
          words.type = "text";
          words.className = "fx-text";
          words.maxLength = 200;
          words.placeholder = phrase("Text to burn in");
          words.setAttribute("aria-label", phrase("Text to burn in"));
          words.addEventListener("change", () => void safe(() => {
            const next = structuredClone(selected()?.effects ?? []);
            if (!next[index]) return;
            next[index].text = words!.value;
            patch({ effects: next });
          }));
          rows[index].querySelector(".fx-title")!.after(words);
        }
        const wanted = entry.id !== "text-burn";
        if (words.hidden !== wanted) words.hidden = wanted;
        setValue(words, (entry as { text?: string }).text ?? "");
      }
      const plugged = kind === "audioEffects" ? clip?.audioEffects?.[index] : undefined;
      // 2.31.0: a plugin row shows its own window's button and its parameters in place of the declared settings
      if (kind === "audioEffects") pluginControls(rows[index], `clip:${clip?.id}:${index}`, plugged ?? entry, (plugin) => void safe(() => {
        const next = structuredClone(selected()?.audioEffects ?? []);
        if (next[index]?.id !== entry.id) return;
        next[index].plugin = plugin;
        patch({ audioEffects: next });
      }), refill);
      if (kind === "audioEffects" && !plugged?.plugin) effectParameters(rows[index], entry, catalog.audio.find((e) => e.id === entry.id)?.declarations ?? [], (name, value) => {
        const key = `${index}:${name}`;
        window.clearTimeout(audioTimers.get(key));
        audioTimers.set(key, window.setTimeout(() => void safe(() => {
          const clip = selected();
          const next = structuredClone(clip?.audioEffects ?? []);
          if (!clip || !next[index]) return;
          next[index].params = { ...next[index].params, [name]: value };
          patch({ audioEffects: next });
        }), 250));
      });
      // a row that held a built-in effect before keeps its settings panel, hidden while a plugin is there
      const declared = rows[index].querySelector<HTMLElement>(":scope > details.effect-parameters");
      const byPlugin = Boolean(clip?.[kind]?.[index]?.plugin);
      if (declared && byPlugin && !declared.hidden) declared.hidden = true;
      const pictured = kind === "effects" ? clip?.effects?.[index] : undefined;
      // 2.32.0: an OFX effect's row shows the plugin's own parameters, read from it
      if (kind === "effects") pluginControls(rows[index], `fx:${clip?.id}:${index}`, pictured ?? entry, (plugin) => void safe(() => {
        const next = structuredClone(selected()?.effects ?? []);
        if (next[index]?.id !== entry.id) return;
        next[index].plugin = plugin;
        patch({ effects: next });
      }), refill);
      if (kind === "effects" && !pictured?.plugin) effectParameters(rows[index], entry, catalog.video.find(e => e.id === entry.id)?.declarations ?? [], (name, value) => void safe(() => {
        const clip = selected();
        if (!clip) return;
        // A keyed parameter keeps its keys: the slider writes the key at the
        // playhead (adding one there), the way a keyed transform edit does.
        const prop = `fx.${index}.${name}` as KeyframeProp;
        if (propPoints(clip, prop).length) {
          const local = Math.round((engine.snapshot.playhead - clip.start) * 100) / 100;
          if (local >= 0 && local <= clip.duration) engine.dispatch("clip.keyframe", { clipId: clip.id, t: local, set: { [prop]: value } });
          return;
        }
        const next = structuredClone(clip.effects ?? []);
        if (!next[index]) return;
        next[index].params = { ...next[index].params, [name]: value };
        patch({ effects: next });
      }), {
        state: (key) => {
          const clip = selected(); if (!clip) return "none";
          const prop = `fx.${index}.${key}` as KeyframeProp;
          const points = propPoints(clip, prop);
          if (!points.length) return "none";
          const local = engine.snapshot.playhead - clip.start;
          return points.some((point) => Math.abs(point.t - local) < 0.02) ? "here" : "keyed";
        },
        value: (key, base) => {
          const clip = selected(); if (!clip) return base;
          return propValue(clip, `fx.${index}.${key}` as KeyframeProp, engine.snapshot.playhead - clip.start);
        },
        toggle: (key, value) => void safe(() => {
          const clip = selected(); if (!clip) return;
          const prop = `fx.${index}.${key}` as KeyframeProp;
          const local = Math.round((engine.snapshot.playhead - clip.start) * 100) / 100;
          if (local < 0 || local > clip.duration) return;
          const here = propPoints(clip, prop).some((point) => Math.abs(point.t - local) < 0.02);
          if (here) engine.dispatch("clip.keyframe", { clipId: clip.id, t: local, remove: prop });
          else engine.dispatch("clip.keyframe", { clipId: clip.id, t: local, set: { [prop]: value } });
        }),
      });
    });
    stacks.set(kind, rows);
  };
  const refill = () => {
    const clip = selected();
    const curve = clip?.speedCurve ?? [];
    while (pointRows.length > curve.length) pointRows.pop()!.remove();
    curve.forEach((point, index) => {
      if (!pointRows[index]) {
        const row = document.createElement("div"); row.className = "curve-point";
        row.innerHTML = `<input type="number" min="0" step="0.01" aria-label="Time in seconds"><input type="number" min="0.05" max="16" step="0.05" aria-label="Speed"><button class="tool-chip">Remove</button>`;
        row.addEventListener("change", () => void safe(() => {
          const current = selected(); if (!current) return;
          const next = structuredClone(current.speedCurve ?? []), inputs = row.querySelectorAll("input");
          next[index] = { t: Number(inputs[0].value), speed: Number(inputs[1].value) };
          engine.dispatch("clip.speed-curve", { clipId: current.id, points: next });
        }));
        row.querySelector("button")!.addEventListener("click", () => void safe(() => {
          const current = selected(); if (!current) return;
          const next = structuredClone(current.speedCurve ?? []); next.splice(index, 1);
          engine.dispatch("clip.speed-curve", { clipId: current.id, points: next });
        }));
        pointRows[index] = row; points.append(row);
      }
      const inputs = pointRows[index].querySelectorAll("input");
      setValue(inputs[0], String(point.t)); setValue(inputs[1], String(point.speed));
    });
    const max = Math.max(4, ...curve.map(p => p.speed));
    const path = curve.map((p, i) => `${i ? "L" : "M"}${p.t / (clip?.duration || 1) * 240},${90 - p.speed / max * 85}`).join(" ");
    const graph = root.querySelector(".speed-graph path")!;
    if (graph.getAttribute("d") !== path) graph.setAttribute("d", path);
    renderStack("effects", clip); renderStack("audioEffects", clip);
    setValue(query("volume"), String(clip?.volume ?? 1)); setValue(query("pan"), String(clip?.pan ?? 0));
    setValue(query<HTMLSelectElement>("transition"), clip?.transitionIn?.type ?? "");
    setValue(query("transition-duration"), String(clip?.transitionIn?.duration ?? 0.6));
    setValue(query<HTMLSelectElement>("cutout-model"), clip?.cutout?.model ?? "object-cutout");
    setValue(query("cutout-threshold"), String(clip?.cutout?.threshold ?? 0.5));
    setValue(query("cutout-feather"), String(clip?.cutout?.feather ?? 0.1));
    const prop = query<HTMLSelectElement>("expression-prop").value as KeyframeProp;
    setValue(query<HTMLTextAreaElement>("expression"), clip?.expressions?.[prop] ?? "");
    if (!clip) show("Select a clip to edit its tools");
  };
  query("expression-prop").addEventListener("change", refill);
  for (const key of ["volume", "pan"] as const) query(key).addEventListener("change", () => void safe(() => patch({ [key]: Number(query(key).value) })));
  root.addEventListener("click", event => {
    const action = (event.target as HTMLElement).closest<HTMLElement>("[data-action]")?.dataset.action;
    if (!action) return;
    void safe(async () => {
      const clip = selected(); if (!clip) throw new Error("Select a clip first");
      if (action === "speed-preset") engine.dispatch("clip.speed-curve", { clipId: clip.id, preset: query<HTMLSelectElement>("speed-preset").value });
      if (action === "speed-clear") engine.dispatch("clip.speed-curve", { clipId: clip.id, points: [] });
      if (action === "speed-add") engine.dispatch("clip.speed-curve", { clipId: clip.id, points: [...(clip.speedCurve ?? []), { t: Math.max(0, Math.min(clip.duration, engine.snapshot.playhead - clip.start)), speed: 1 }] });
      if (action === "motion") engine.dispatch("clip.motion", { clipId: clip.id, preset: query<HTMLSelectElement>("motion").value, duration: Number(query("motion-duration").value) });
      if (action === "effect-add") {
        const id = query<HTMLSelectElement>("effect").value;
        // 2.32.0: an OFX effect's entry carries its plugin
        const plugin = catalog.video.find((entry) => entry.id === id)?.plugin;
        patch({ effects: [...(clip.effects ?? []), plugin ? { id, amount: 1, plugin } : { id, amount: 1 }] });
      }
      if (action === "audio-add") {
        const id = query<HTMLSelectElement>("audio").value;
        const plugin = installedPlugins(refill).find((each) => each.id === id);
        patch({ audioEffects: [...(clip.audioEffects ?? []), plugin ? pluginEntry(plugin) : { id, amount: 1 }] });
      }
      if (action === "transition") engine.dispatch("clip.transition", { clipId: clip.id, transition: query<HTMLSelectElement>("transition").value ? { type: query<HTMLSelectElement>("transition").value, duration: Number(query("transition-duration").value) } : null });
      if (action === "cutout-models") {
        const state = root.querySelector<HTMLElement>("[data-cut-model-state]");
        if (state) state.textContent = "downloading";
        const chosen = query<HTMLSelectElement>("cutout-model").value;
        // SAM 2 follows a subject through video with its tracker, fetched with it.
        // Auto is an arbitration between person and object, both already in the
        // set, so it adds no registry id of its own.
        for (const id of new Set(["object-cutout", "person-cutout", ...(chosen === "auto" ? [] : [chosen]), ...(chosen === "click-select" ? ["click-track"] : [])])) {
          try {
            const started = await api<{ job_id?: string }>(`/api/models/${id}/download`, {});
            if (started.job_id) {
              for (let waited = 0; waited < 900; waited += 1) {
                const job = await api<{ status: string; progress?: number }>(`/api/jobs/${started.job_id}`);
                if (["done", "error", "failed"].includes(job.status)) break;
                if (state) state.textContent = `downloading ${Math.round((job.progress ?? 0) * 100)}%`;
                await new Promise((resolve) => setTimeout(resolve, 1000));
              }
            }
          } catch { /* the refresh below reports it */ }
        }
        await refreshCutoutModels();
        return;
      }
      if (action === "cutout-box") {
        const stage = document.querySelector<HTMLElement>(".stage");
        const button = root.querySelector<HTMLElement>('[data-action="cutout-box"]');
        if (!stage || !button) return;
        const on = stage.dataset.boxCutout !== "on";
        if (on) {
          stage.dataset.boxCutout = "on";
          delete stage.dataset.pickCutout;
          root.querySelector('[data-action="cutout-pick"]')?.classList.remove("is-on");
        } else delete stage.dataset.boxCutout;
        button.classList.toggle("is-on", on);
        button.setAttribute("aria-pressed", String(on));
        const state = root.querySelector<HTMLElement>("[data-cut-state]");
        if (state && on) state.textContent = phrase("Drag a box around what to keep");
        return;
      }
      if (action === "cutout-pick") {
        const stage = document.querySelector<HTMLElement>(".stage");
        const button = root.querySelector<HTMLElement>('[data-action="cutout-pick"]');
        if (!stage || !button) return;
        const on = stage.dataset.pickCutout !== "on";
        if (on) stage.dataset.pickCutout = "on"; else delete stage.dataset.pickCutout;
        button.classList.toggle("is-on", on);
        button.setAttribute("aria-pressed", String(on));
        const state = root.querySelector<HTMLElement>("[data-cut-state]");
        if (state && on) state.textContent = "Click the thing you want to keep in the preview.";
        return;
      }
      if (action === "cutout") {
        const model = query<HTMLSelectElement>("cutout-model").value;
        const models = await api<Array<{ id: string; ready: boolean }>>("/api/models");
        if (!models.find(m => m.id === model)?.ready) throw new Error("Download this model using Studio > Local models first");
        const state = root.querySelector<HTMLElement>("[data-cut-state]");
        if (state) state.textContent = "Looking at this frame...";
        patch({ cutout: { model, threshold: Number(query("cutout-threshold").value), feather: Number(query("cutout-feather").value), strokes: clip.cutout?.strokes ?? [] } }, clip.id);
        // Say what the model actually found, rather than leaving a person to
        // guess from a picture that may not have changed much.
        try {
          const reply = await api<{ kept: number; regions: number; seconds: number; empty: boolean }>(
            `/api/media/${clip.mediaId}/cutout-preview`,
            { project: engine.snapshot, time: engine.snapshot.playhead, model });
          if (state) {
            state.textContent = reply.empty
              ? "Found nothing to keep in this frame."
              : `Kept ${Math.round(reply.kept * 100)}% of the frame in ${reply.seconds}s` +
                (reply.regions > 1 ? ` · ${reply.regions} things found, point at one` : "");
          }
        } catch (error) {
          if (state) state.textContent = error instanceof Error ? error.message : "Could not run the model.";
        }
        return;
      }
      if (action === "cutout-clear") patch({ cutout: undefined });
      if (action === "brush-undo" && clip.cutout) patch({ cutout: { ...clip.cutout, strokes: clip.cutout.strokes.slice(0, -1) } });
      if (action === "lut-clear") patch({ lutId: undefined });
      if (action === "shader-clear") patch({ shaderId: undefined });
      if (action === "expression") {
        const prop = query<HTMLSelectElement>("expression-prop").value as KeyframeProp;
        patch({ expressions: { ...clip.expressions, [prop]: query<HTMLTextAreaElement>("expression").value.trim() } });
      }
    });
  });
  query("lut").addEventListener("change", () => void safe(async () => {
    const file = query("lut").files?.[0], clipId = selected()?.id; if (!file || !clipId) return;
    const body = new FormData(); body.append("file", file);
    patch({ lutId: (await api("/api/assets/lut", body)).id }, clipId);
  }));
  query("shader").addEventListener("change", () => void safe(async () => {
    const file = query("shader").files?.[0], clipId = selected()?.id; if (!file || !clipId) return;
    patch({ shaderId: (await api("/api/assets/shader", { name: file.name, source: await file.text() })).id }, clipId);
  }));
  // Model readiness, reported where the cutout is used.
  const refreshCutoutModels = async () => {
    const state = root.querySelector<HTMLElement>("[data-cut-model-state]");
    const get = root.querySelector<HTMLElement>('[data-action="cutout-models"]');
    if (!state) return;
    try {
      const listed = await api<Array<{ id: string; ready?: boolean }>>("/api/models");
      const chosen = root.querySelector<HTMLSelectElement>("[data-cutout-model]")?.value ?? "object-cutout";
      const missing = listed.filter((m) => ["object-cutout", "person-cutout", chosen].includes(m.id) && !m.ready);
      state.textContent = missing.length ? `${missing.length} model(s) to download first` : "model ready";
      if (get) get.hidden = missing.length === 0;
    } catch {
      state.textContent = "engine unreachable";
    }
  };
  void refreshCutoutModels();
  // A click on the preview while picking chooses which thing to keep.
  document.addEventListener("formcut:stage-click", (event) => {
    const stage = document.querySelector<HTMLElement>(".stage");
    if (stage?.dataset.pickCutout !== "on") return;
    const at = (event as CustomEvent).detail as { x: number; y: number };
    const clip = selected();
    if (!clip?.cutout) return;
    engine.dispatch("clip.cutout", { clipId: clip.id, cutout: { ...clip.cutout, point: { ...at, t: Math.max(0, engine.snapshot.playhead - clip.start) } } });
    const state = root.querySelector<HTMLElement>("[data-cut-state]");
    if (state) state.textContent = "Kept what you pointed at.";
    delete stage!.dataset.pickCutout;
    root.querySelector('[data-action="cutout-pick"]')?.classList.remove("is-on");
  });
  // A box drawn on the preview tells SAM 2 what to keep, so it chooses SAM 2.
  document.addEventListener("formcut:stage-box", (event) => {
    const stage = document.querySelector<HTMLElement>(".stage");
    if (stage?.dataset.boxCutout !== "on") return;
    const box = (event as CustomEvent).detail as { x0: number; y0: number; x1: number; y1: number };
    const clip = selected();
    if (!clip) return;
    const next = { ...(clip.cutout ?? { threshold: 0.5, feather: 0.1 }), model: "click-select", box: { ...box, t: Math.max(0, engine.snapshot.playhead - clip.start) } };
    delete (next as { point?: unknown }).point;
    engine.dispatch("clip.cutout", { clipId: clip.id, cutout: next });
    // The preview never runs a model itself; it shows the mattes this job fills in.
    void api("/api/render/mattes", { clip: { ...clip, cutout: next }, fps: engine.snapshot.fps, width: engine.snapshot.width, height: engine.snapshot.height });
    const model = root.querySelector<HTMLSelectElement>("[data-cutout-model]");
    if (model) model.value = "click-select";
    const state = root.querySelector<HTMLElement>("[data-cut-state]");
    if (state) state.textContent = phrase("Kept what is in the box");
    delete stage!.dataset.boxCutout;
    const button = root.querySelector<HTMLElement>('[data-action="cutout-box"]');
    button?.classList.remove("is-on");
    button?.setAttribute("aria-pressed", "false");
  });

  void api<typeof catalog>("/api/catalogue").then(result => {
    catalog = result;
    // One flat list of eighty-odd entries is a scroll, not a choice. The
    // catalogue already says which group each effect belongs to, so the list is
    // split by it and a category picker narrows the list before it is read.
    for (const [key, entries] of [["effect", catalog.video], ["audio", catalog.audio]] as const) {
      const select = query<HTMLSelectElement>(key);
      const groups = new Map<string, typeof entries>();
      for (const entry of entries) {
        const name = (entry as { group?: string }).group || (entry as { category?: string }).category || "Other";
        groups.set(name, [...(groups.get(name) ?? []), entry]);
      }
      select.replaceChildren(...[...groups.entries()].sort((a, b) => a[0].localeCompare(b[0])).map(([name, list]) => {
        const holder = document.createElement("optgroup");
        holder.label = phrase(name);
        holder.append(...list.map((entry) => {
          const option = document.createElement("option");
          option.value = entry.id;
          option.textContent = phrase(entry.name);
          return option;
        }));
        return holder;
      }));
      const picker = root.querySelector<HTMLSelectElement>(`[data-${key}-group]`);
      if (picker) {
        picker.replaceChildren(...[["", phrase("All")], ...[...groups.keys()].sort().map((n) => [n, phrase(n)])]
          .map(([value, label]) => {
            const option = document.createElement("option");
            option.value = String(value);
            option.textContent = String(label);
            return option;
          }));
        picker.addEventListener("change", () => {
          for (const holder of select.querySelectorAll("optgroup")) {
            holder.hidden = !!picker.value && holder.label !== phrase(picker.value);
          }
          const firstVisible = select.querySelector<HTMLOptionElement>("optgroup:not([hidden]) option");
          if (firstVisible) select.value = firstVisible.value;
        });
      }
    }
    // 2.31.0: the CLAP and VST3 plugins installed here follow the built-in processors
    void listPlugins().then((result) => {
      const group = pluginOptions(result.plugins);
      if (group) query<HTMLSelectElement>("audio").append(group);
    });
  }).catch(error => show(error.message));
  root.dataset.brush = "off";
  query("brush").addEventListener("change", () => { root.dataset.brush = query<HTMLSelectElement>("brush").value; });
  engine.subscribe((_state, changed) => { if (["clips", "clip-selection", "timeline"].includes(changed)) refill(); });
  // A keyed parameter's slider reads the value at the playhead, so the rows
  // follow it; without keys on the selected clip nothing changes and the
  // refill is skipped.
  engine.subscribe((state, changed) => {
    if (changed !== "playhead") return;
    const clip = state.selectedClipId ? engine.findClip(state.selectedClipId)?.clip : null;
    if (clip?.keyframes?.some((frame) => Object.keys(frame.props).some((key) => key.startsWith("fx.")))) refill();
  });
  refill();
  localizeElement(root);
  return root;
}
