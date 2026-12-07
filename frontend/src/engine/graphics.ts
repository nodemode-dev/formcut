import type { Clip, GraphicControl, GraphicLayer, GraphicSpec } from "./types";

/** The setting names a control may expose, as backend/app/graphics.py EXPOSABLE. */
export const EXPOSABLE = ["content", "color", "fill", "stroke", "x", "y", "w", "h", "size", "weight", "opacity", "fillOpacity", "strokeWidth", "radius", "align", "italic", "hidden"];
const HEX = /^#[0-9a-fA-F]{6}$/;

/** graphic.set as project.edit applies it: layer patches (null removes a setting), a layer added or removed, the
 * controls replaced, then control values. The engine's check (graphics.check_graphic) holds every range when the
 * project is saved; the colour and the ids are held here too, so a bad edit is refused before it is made. */
export function graphicCommand(clip: Clip, p: Record<string, unknown>): void {
  if (clip.kind !== "graphic" || !clip.graphic) throw new Error("Graphic clip not found");
  const graphic = structuredClone(clip.graphic) as GraphicSpec;
  const byId = () => new Map(graphic.layers.map((layer) => [layer.id, layer]));
  for (const [id, patch] of Object.entries((p.layers ?? {}) as Record<string, Record<string, unknown>>)) {
    const layer = byId().get(id);
    if (!layer) throw new Error(`The graphic has no layer ${id}`);
    for (const [key, value] of Object.entries(patch ?? {})) {
      if (key === "id" || key === "type") throw new Error("A layer's id and type stay as they are");
      if (value === null || value === undefined) delete layer[key];
      else layer[key] = structuredClone(value);
    }
  }
  if (p.addLayer) {
    const added = structuredClone(p.addLayer) as GraphicLayer;
    if (byId().has(added.id)) throw new Error("Each layer needs its own id");
    graphic.layers.push(added);
  }
  if (typeof p.removeLayer === "string") {
    const gone = p.removeLayer;
    if (graphic.layers.length <= 1) throw new Error("A graphic has 1 to 32 layers");
    graphic.layers = graphic.layers.filter((layer) => layer.id !== gone);
    graphic.controls = (graphic.controls ?? []).filter((control) => control.layer !== gone);
    for (const layer of graphic.layers) {
      const pin = layer.pin as { to?: string | string[] } | undefined;
      const targets = typeof pin?.to === "string" ? [pin.to] : pin?.to ?? [];
      if (targets.includes(gone)) delete layer.pin;
    }
  }
  if ("controls" in p) graphic.controls = structuredClone((p.controls ?? []) as GraphicControl[]);
  const controls = new Map((graphic.controls ?? []).map((control) => [control.id, control]));
  for (const [id, value] of Object.entries((p.values ?? {}) as Record<string, unknown>)) {
    const control = controls.get(id);
    if (!control) throw new Error(`The graphic has no control ${id}`);
    const layer = byId().get(control.layer);
    if (!layer) throw new Error(`Control ${id} names a layer that is not there`);
    layer[control.prop] = value;
  }
  for (const layer of graphic.layers) {
    for (const key of ["color", "fill", "stroke"]) {
      const value = layer[key];
      if (value !== undefined && value !== "" && !(typeof value === "string" && HEX.test(value))) throw new Error(`A layer's ${key} is a colour like #ffcc00`);
    }
  }
  clip.graphic = graphic;
}
