import type { ProjectEngine } from "../engine/project";
import type { MediaBin } from "../engine/media";
import type { Clip, GraphicControl, GraphicLayer, GraphicSpec } from "../engine/types";
import { api } from "../engine/api";
import { EXPOSABLE } from "../engine/graphics";
import { t } from "../i18n";
import { text as phrase } from "../i18n/text";
import { icon } from "./icons";

interface Template { id: string; name: string; builtIn: boolean; graphic: GraphicSpec }

// name -> [min, max, step]; places and sizes are percent of the frame, as backend/app/graphics.py holds them
const RANGES: Record<string, [number, number, number]> = {
  x: [-50, 150, 0.5], y: [-50, 150, 0.5], w: [0, 200, 0.5], h: [0, 200, 0.5], size: [0.5, 40, 0.1], weight: [100, 900, 100],
  opacity: [0, 1, 0.01], fillOpacity: [0, 1, 0.01], strokeWidth: [0, 20, 0.05], radius: [0, 50, 0.1],
};
const COLOURS = new Set(["color", "fill", "stroke"]);
const FIELDS: Record<GraphicLayer["type"], string[]> = {
  text: ["content", "x", "y", "size", "weight", "color", "align", "italic", "opacity"],
  shape: ["shape", "x", "y", "w", "h", "fill", "fillOpacity", "stroke", "strokeWidth", "radius", "pin", "opacity"],
  image: ["mediaId", "x", "y", "w", "h", "fit", "opacity"],
};
const DEFAULTS: Record<string, unknown> = { x: 0, y: 0, w: 10, h: 10, size: 6, weight: 700, opacity: 1, fillOpacity: 1, strokeWidth: 0, radius: 0, color: "#ffffff", fill: "", stroke: "", align: "left", shape: "rect", fit: "contain" };

/**
 * 2.30.0: the Essential Graphics panel. Browse lists the graphics templates as cards the engine draws, and a click
 * adds one at the playhead on a new top track. Edit shows the selected graphic clip's exposed controls; Layers, for
 * its author, lists every layer with its settings, each with a switch that exposes it, and saves the graphic as a
 * template. The controls and the layer rows are made when the graphic's shape changes (its controls, its layers, the
 * chosen layer) and their values are written in place otherwise.
 */
export function buildGraphicsPane(engine: ProjectEngine, bin: MediaBin): HTMLElement {
  const el = document.createElement("section");
  el.className = "pane pane-graphics";
  el.hidden = true;
  el.setAttribute("aria-label", t("gfx.title"));
  el.innerHTML = `
    <div class="gfx-head">
      <span class="gfx-title">${t("gfx.title")}</span>
      <div class="seg gfx-tabs" role="tablist">
        <button type="button" class="is-active" data-gfx-tab="browse">${t("gfx.browse")}</button>
        <button type="button" data-gfx-tab="edit">${t("gfx.edit")}</button>
      </div>
    </div>
    <div class="gfx-body" data-ref="browse"><div class="gfx-cards" data-ref="cards"></div></div>
    <div class="gfx-body" data-ref="edit" hidden>
      <p class="gfx-note" data-ref="empty">${t("gfx.empty")}</p>
      <div class="gfx-controls" data-ref="controls"></div>
      <p class="gfx-note" data-ref="none" hidden>${t("gfx.noControls")}</p>
      <details class="gfx-author" data-ref="author">
        <summary>${t("gfx.layers")}</summary>
        <div class="gfx-layer-list" data-ref="layers"></div>
        <div class="gfx-add">
          <span>${t("gfx.add")}</span>
          <button type="button" class="chip" data-gfx-add="text">${t("gfx.addText")}</button>
          <button type="button" class="chip" data-gfx-add="rect">${t("gfx.addRect")}</button>
          <button type="button" class="chip" data-gfx-add="ellipse">${t("gfx.addEllipse")}</button>
          <button type="button" class="chip" data-gfx-add="image">${t("gfx.addImage")}</button>
        </div>
        <div class="gfx-props" data-ref="props"></div>
        <div class="gfx-save">
          <input type="text" maxlength="80" data-ref="save-name" placeholder="${t("gfx.templateName")}" aria-label="${t("gfx.templateName")}" />
          <button type="button" class="chip" data-ref="save">${t("gfx.save")}</button>
        </div>
        <p class="gfx-note" data-ref="status" role="status"></p>
      </details>
    </div>`;
  const ref = <T extends HTMLElement = HTMLElement>(name: string) => el.querySelector<T>(`[data-ref="${name}"]`)!;
  const cards = ref("cards"), browse = ref("browse"), edit = ref("edit"), empty = ref("empty");
  const controlsBox = ref("controls"), none = ref("none"), author = ref<HTMLDetailsElement>("author");
  const layersBox = ref("layers"), propsBox = ref("props"), status = ref("status");
  let previewVersion = "";
  let chosen = "";
  let shapeOfControls = "", shapeOfLayers = "", shapeOfProps = "";

  const selected = (): Clip | null => {
    const id = engine.snapshot.selectedClipId;
    const found = id ? engine.findClip(id) : null;
    return found && found.clip.kind === "graphic" && found.clip.graphic ? found.clip : null;
  };
  const say = (message: string) => { if (status.textContent !== message) status.textContent = message; };
  const run = (work: () => void) => { try { work(); say(""); } catch (error) { say(error instanceof Error ? error.message : String(error)); } };
  const setGraphic = (p: Record<string, unknown>) => run(() => {
    const clip = selected();
    if (clip) engine.dispatch("graphic.set", { clipId: clip.id, ...p });
  });
  const showTab = (tab: string) => {
    for (const button of el.querySelectorAll<HTMLButtonElement>("[data-gfx-tab]")) {
      const on = button.dataset.gfxTab === tab;
      button.classList.toggle("is-active", on);
      button.setAttribute("aria-selected", String(on));
    }
    if (browse.hidden !== (tab !== "browse")) browse.hidden = tab !== "browse";
    if (edit.hidden !== (tab !== "edit")) edit.hidden = tab !== "edit";
  };
  el.querySelector(".gfx-tabs")!.addEventListener("click", (event) => {
    const tab = (event.target as HTMLElement).closest<HTMLElement>("[data-gfx-tab]")?.dataset.gfxTab;
    if (tab) showTab(tab);
  });

  // Browse
  const loadTemplates = async () => {
    const listed = await api<{ templates: Template[]; previewVersion: string }>("/api/graphics/templates");
    previewVersion = listed.previewVersion;
    const wanted = listed.templates.map((item) => item.id).join("|");
    if (cards.dataset.ids === wanted) return listed.templates;
    cards.dataset.ids = wanted;
    cards.replaceChildren(...listed.templates.map((item) => {
      const card = document.createElement("div");
      card.className = "effect-card gfx-card";
      card.dataset.template = item.id;
      card.tabIndex = 0;
      card.setAttribute("role", "button");
      const label = phrase(item.name);
      card.setAttribute("aria-label", label);
      card.innerHTML = `<div class="effect-thumb has-image"><img src="/api/catalogue/preview/graphic/${encodeURIComponent(item.id)}?v=${previewVersion}" alt="" decoding="async" draggable="false" /></div><div class="effect-name"></div>`;
      card.querySelector(".effect-name")!.textContent = item.builtIn ? label : `${label} · ${t("gfx.yours")}`;
      if (!item.builtIn) {
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "iconbtn gfx-delete";
        remove.dataset.gfxDelete = item.id;
        remove.title = t("gfx.deleteTemplate");
        remove.setAttribute("aria-label", t("gfx.deleteTemplate"));
        remove.innerHTML = icon("close");
        card.append(remove);
      }
      return card;
    }));
    return listed.templates;
  };
  const addTemplate = async (id: string) => {
    const templates = await loadTemplates();
    const item = templates.find((entry) => entry.id === id);
    if (!item) return;
    engine.dispatch("track.insert", { index: 0, name: t("gfx.track") });
    const clip = {
      id: crypto.randomUUID(),
      kind: "graphic",
      label: phrase(item.name),
      start: engine.snapshot.playhead,
      duration: 5,
      graphic: { ...structuredClone(item.graphic), template: item.id, name: item.name },
    } as unknown as Clip;
    engine.dispatch("clip.add", { trackIndex: 0, clip });
    engine.dispatch("clip.select", clip.id);
    showTab("edit");
  };
  cards.addEventListener("click", (event) => {
    const target = event.target as HTMLElement;
    const remove = target.closest<HTMLElement>("[data-gfx-delete]");
    if (remove) {
      event.stopPropagation();
      void api(`/api/graphics/templates/${encodeURIComponent(remove.dataset.gfxDelete!)}`, undefined, "DELETE").then(loadTemplates).catch(() => undefined);
      return;
    }
    const card = target.closest<HTMLElement>("[data-template]");
    if (card) void addTemplate(card.dataset.template!);
  });
  cards.addEventListener("keydown", (event) => {
    const card = (event.target as HTMLElement).closest<HTMLElement>("[data-template]");
    if (card && (event.key === "Enter" || event.key === " ")) { event.preventDefault(); void addTemplate(card.dataset.template!); }
  });

  // One editor for a setting: a text box, a colour, a choice, a switch or a slider with its number.
  const editor = (prop: string, commit: (value: unknown) => void, layers: GraphicLayer[] = []): HTMLElement => {
    let input: HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;
    if (prop === "content") {
      input = document.createElement("textarea");
      (input as HTMLTextAreaElement).rows = 2;
      input.maxLength = 2000;
    } else if (COLOURS.has(prop)) {
      input = document.createElement("input");
      input.type = "color";
    } else if (prop === "align" || prop === "shape" || prop === "fit" || prop === "pin" || prop === "mediaId") {
      input = document.createElement("select");
      const options: Array<[string, string]> =
        prop === "align" ? [["left", t("gfx.left")], ["center", t("gfx.center")], ["right", t("gfx.right")]]
        : prop === "shape" ? (["rect", "ellipse", "line", "polygon", "path"] as const).map((s) => [s, t(`gfx.shape.${s}`)])
        : prop === "fit" ? [["contain", t("gfx.contain")], ["cover", t("gfx.cover")]]
        : prop === "pin" ? [["", t("gfx.none")], ...layers.map((layer): [string, string] => [layer.id, layer.id])]
        : [["", t("gfx.none")], ...bin.all.filter((item) => item.kind === "image").map((item): [string, string] => [item.id, item.name])];
      input.append(...options.map(([value, label]) => new Option(label, value)));
    } else if (prop === "italic" || prop === "hidden") {
      input = document.createElement("input");
      input.type = "checkbox";
    } else {
      input = document.createElement("input");
      input.type = "range";
      const [min, max, step] = RANGES[prop] ?? [0, 100, 1];
      Object.assign(input, { min: String(min), max: String(max), step: String(step) });
    }
    input.className = "gfx-input";
    input.dataset.prop = prop;
    const readout = document.createElement("span");
    readout.className = "gfx-value";
    input.addEventListener("input", () => { if ((input as HTMLInputElement).type === "range") readout.textContent = input.value; });
    input.addEventListener("change", () => {
      const box = input as HTMLInputElement;
      commit(box.type === "checkbox" ? box.checked : box.type === "range" ? Number(box.value) : box.value);
    });
    const wrap = document.createElement("span");
    wrap.className = "gfx-editor";
    wrap.append(input);
    if ((input as HTMLInputElement).type === "range") wrap.append(readout);
    return wrap;
  };
  const write = (wrap: HTMLElement, value: unknown) => {
    const input = wrap.querySelector<HTMLInputElement>(".gfx-input")!;
    if (document.activeElement === input) return;
    if (input.type === "checkbox") { if (input.checked !== Boolean(value)) input.checked = Boolean(value); return; }
    const shown = value === undefined || value === null ? "" : typeof value === "object" ? String((value as { to?: unknown }).to ?? "") : String(value);
    const next = input.type === "color" && !shown ? "#000000" : shown;
    if (input.value !== next) input.value = next;
    const readout = wrap.querySelector<HTMLElement>(".gfx-value");
    if (readout && readout.textContent !== next) readout.textContent = next;
  };
  const valueOf = (layer: GraphicLayer | undefined, prop: string) => layer?.[prop] ?? DEFAULTS[prop];

  // Edit: the exposed controls
  const paintControls = (clip: Clip) => {
    const graphic = clip.graphic!;
    const controls = graphic.controls ?? [];
    const shape = `${clip.id}|${controls.map((control) => `${control.id}:${control.layer}.${control.prop}`).join("|")}`;
    if (shape !== shapeOfControls) {
      shapeOfControls = shape;
      controlsBox.replaceChildren(...controls.map((control) => {
        const row = document.createElement("label");
        row.className = "gfx-row";
        row.dataset.control = control.id;
        const name = document.createElement("span");
        name.className = "gfx-label";
        name.textContent = phrase(control.label || control.id);
        row.append(name, editor(control.prop, (value) => setGraphic({ values: { [control.id]: value } })));
        return row;
      }));
    }
    const layers = new Map(graphic.layers.map((layer) => [layer.id, layer]));
    for (const control of controls) {
      const row = controlsBox.querySelector<HTMLElement>(`[data-control="${CSS.escape(control.id)}"] .gfx-editor`);
      if (row) write(row, valueOf(layers.get(control.layer), control.prop));
    }
    if (none.hidden !== controls.length > 0) none.hidden = controls.length > 0;
  };

  // Layers: the list, the chosen layer's settings, each with its expose switch
  const paintLayers = (clip: Clip) => {
    const graphic = clip.graphic!;
    if (!graphic.layers.some((layer) => layer.id === chosen)) chosen = graphic.layers[graphic.layers.length - 1]?.id ?? "";
    const shape = `${clip.id}|${graphic.layers.map((layer) => `${layer.id}:${layer.type}`).join("|")}`;
    if (shape !== shapeOfLayers) {
      shapeOfLayers = shape;
      layersBox.replaceChildren(...[...graphic.layers].reverse().map((layer) => {
        const row = document.createElement("div");
        row.className = "gfx-layer";
        row.dataset.layer = layer.id;
        row.innerHTML = `<button type="button" class="gfx-layer-pick"></button><button type="button" class="iconbtn" data-gfx-remove title="${t("gfx.remove")}" aria-label="${t("gfx.remove")}">${icon("trash")}</button>`;
        row.querySelector(".gfx-layer-pick")!.textContent = `${layer.id} · ${t(`gfx.type.${layer.type}`)}`;
        return row;
      }));
    }
    for (const row of layersBox.querySelectorAll<HTMLElement>("[data-layer]")) row.classList.toggle("is-active", row.dataset.layer === chosen);
    const layer = graphic.layers.find((entry) => entry.id === chosen);
    const exposed = new Set((graphic.controls ?? []).filter((control) => control.layer === chosen).map((control) => control.prop));
    const propShape = layer ? `${clip.id}|${layer.id}|${layer.type}|${graphic.layers.map((entry) => entry.id).join(",")}` : "";
    if (propShape !== shapeOfProps) {
      shapeOfProps = propShape;
      propsBox.replaceChildren(...(layer ? FIELDS[layer.type] : []).map((prop) => {
        const row = document.createElement("div");
        row.className = "gfx-row";
        row.dataset.prop = prop;
        const name = document.createElement("span");
        name.className = "gfx-label";
        name.textContent = t(`gfx.p.${prop}`);
        const commit = (value: unknown) => {
          if (prop === "pin") setGraphic({ layers: { [chosen]: { pin: value ? { to: value, padX: 1.5, padY: 1 } : null } } });
          else setGraphic({ layers: { [chosen]: { [prop]: value === "" && !COLOURS.has(prop) ? null : value } } });
        };
        row.append(name, editor(prop, commit, graphic.layers.filter((entry) => entry.id !== chosen)));
        if (EXPOSABLE.includes(prop)) {
          const expose = document.createElement("button");
          expose.type = "button";
          expose.className = "iconbtn gfx-expose";
          expose.dataset.expose = prop;
          expose.title = t("gfx.expose");
          expose.setAttribute("aria-label", t("gfx.expose"));
          expose.innerHTML = icon("eye");
          row.append(expose);
        }
        return row;
      }));
    }
    for (const row of propsBox.querySelectorAll<HTMLElement>(":scope > .gfx-row")) {
      const prop = row.dataset.prop!;
      write(row.querySelector<HTMLElement>(".gfx-editor")!, valueOf(layer, prop));
      const expose = row.querySelector<HTMLElement>(".gfx-expose");
      if (expose && expose.getAttribute("aria-pressed") !== String(exposed.has(prop))) {
        expose.setAttribute("aria-pressed", String(exposed.has(prop)));
        expose.classList.toggle("is-accent", exposed.has(prop));
      }
    }
  };
  layersBox.addEventListener("click", (event) => {
    const row = (event.target as HTMLElement).closest<HTMLElement>("[data-layer]");
    if (!row) return;
    if ((event.target as HTMLElement).closest("[data-gfx-remove]")) setGraphic({ removeLayer: row.dataset.layer });
    else { chosen = row.dataset.layer!; paint(); }
  });
  propsBox.addEventListener("click", (event) => {
    const prop = (event.target as HTMLElement).closest<HTMLElement>("[data-expose]")?.dataset.expose;
    const clip = selected();
    if (!prop || !clip) return;
    const controls = [...(clip.graphic!.controls ?? [])];
    const at = controls.findIndex((control) => control.layer === chosen && control.prop === prop);
    if (at >= 0) controls.splice(at, 1);
    else controls.push({ id: `${chosen}-${prop}`, label: `${chosen} ${t(`gfx.p.${prop}`)}`, layer: chosen, prop } as GraphicControl);
    setGraphic({ controls });
  });
  el.querySelector(".gfx-add")!.addEventListener("click", (event) => {
    const kind = (event.target as HTMLElement).closest<HTMLElement>("[data-gfx-add]")?.dataset.gfxAdd;
    const clip = selected();
    if (!kind || !clip) return;
    const taken = new Set(clip.graphic!.layers.map((layer) => layer.id));
    let n = 1;
    while (taken.has(`${kind}${n}`)) n += 1;
    const id = `${kind}${n}`;
    const layer: GraphicLayer =
      kind === "text" ? { id, type: "text", content: t("gfx.addText"), x: 10, y: 40, size: 6, color: "#ffffff" }
      : kind === "image" ? { id, type: "image", x: 70, y: 10, w: 20, h: 20 }
      : { id, type: "shape", shape: kind, x: 40, y: 40, w: 20, h: 20, fill: "#ffc83d" };
    chosen = id;
    setGraphic({ addLayer: layer });
  });
  ref("save").addEventListener("click", () => {
    const clip = selected();
    const name = ref<HTMLInputElement>("save-name").value.trim();
    if (!clip || !name) { say(t("gfx.templateName")); return; }
    void api("/api/graphics/templates", { name, graphic: clip.graphic })
      .then(() => { say(t("gfx.saved")); ref<HTMLInputElement>("save-name").value = ""; return loadTemplates(); })
      .catch((error) => say(error instanceof Error ? error.message : String(error)));
  });

  const paint = () => {
    const clip = selected();
    if (empty.hidden !== Boolean(clip)) empty.hidden = Boolean(clip);
    if (author.hidden !== !clip) author.hidden = !clip;
    if (!clip) {
      if (controlsBox.childElementCount) { controlsBox.replaceChildren(); shapeOfControls = ""; }
      if (!none.hidden) none.hidden = true;
      return;
    }
    paintControls(clip);
    paintLayers(clip);
  };
  engine.subscribe((_state, changed) => {
    if (changed === "clip-selection" && selected()) showTab("edit");
    if (changed === "clips" || changed === "clip-selection" || changed === "timeline" || changed === "project") paint();
  });
  new MutationObserver(() => { if (!el.hidden && !cards.childElementCount) void loadTemplates().catch(() => undefined); })
    .observe(el, { attributes: true, attributeFilter: ["hidden"] });
  paint();
  return el;
}
