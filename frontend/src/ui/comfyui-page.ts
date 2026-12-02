import { text } from "../i18n/text";
import type { MediaBin, MediaItem } from "../engine/media";
import { api } from "../engine/api";

type Slot = { name: string; type: string; required?: boolean; default?: unknown; min?: number; max?: number; step?: number; choices?: string[]; description?: string };
type Workflow = { id: string; title?: string; media?: string; description?: string; slots: Slot[]; ready: boolean; missing: string[] };
type Handshake = { ok: boolean; message?: string; pack?: { version?: string }; comfyui?: { version?: string }; device?: { name?: string } };
type Ran = { media?: Array<{ name: string }>; caption?: string; cached?: boolean };
type Deps = {
  bin: MediaBin;
  job: (path: string, data?: unknown) => Promise<any>;
  say: (value: string) => void;
  run: (work: () => unknown) => Promise<void>;
  reconcileOptions: (select: HTMLSelectElement, entries: Array<{ id: string; name: string }>) => void;
};

const MEDIA = new Set(["image", "mask", "frames", "movie", "video", "media"]);
const UNSENT = new Set(["points", "keyframes", "size"]);

function accepts(type: string, item: MediaItem): boolean {
  if (type === "image" || type === "mask") return item.kind === "image";
  if (type === "media") return item.kind === "image" || item.kind === "video";
  return item.kind === "video" && type !== "frames";
}

export function mountComfyPage(section: HTMLElement, deps: Deps): { show: () => Promise<void> } {
  const { bin, job, say, run, reconcileOptions } = deps;
  section.innerHTML = `
    <div class="panel-section"><div class="panel-section-head"><span>${text("ComfyUI")}</span><small>${text("Runs the FormBridge pack's workflows on your own ComfyUI server. Install Comfy-FormBridge-Suite in ComfyUI's custom_nodes folder, then press Check.")}</small></div><div class="panel-rows">
      <label>${text("Address")} <input data-cf-base type="url" spellcheck="false" autocomplete="off" value="http://127.0.0.1:8188"></label>
      <div class="studio-actions"><button class="tool-chip" type="button" data-cf-check>${text("Check")}</button></div>
      <p class="stock-note" data-cf-state></p>
    </div></div>
    <div class="panel-section"><div class="panel-section-head"><span>${text("Workflow")}</span><small data-cf-about></small></div><div class="panel-rows">
      <label>${text("Workflow")} <select data-cf-workflow></select></label>
      <p class="stock-note" data-cf-missing></p>
      <div data-cf-slots></div>
      <div class="studio-actions"><button class="tool-chip is-primary" type="button" data-cf-go disabled>${text("Run in ComfyUI")}</button><label><input type="checkbox" data-cf-reuse checked> ${text("Reuse an identical earlier result")}</label></div>
      <label data-cf-caption-row hidden>${text("Caption")} <textarea data-cf-caption rows="4" readonly></textarea></label>
    </div></div>`;
  const q = <T extends HTMLElement = HTMLInputElement>(name: string) => section.querySelector<T>(`[data-cf-${name}]`)!;
  const setText = (node: HTMLElement, value: string) => { if (node.textContent !== value) node.textContent = value; };
  const flows = new Map<string, Workflow>();
  const rows = new Map<string, { row: HTMLElement; field: HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement; slot: Slot }>();
  let checked = false;

  const mediaChoices = (slot: Slot) => [
    ...(slot.required ? [] : [{ id: "", name: text("None") }]),
    ...bin.all.filter((item) => accepts(slot.type, item)).map((item) => ({ id: item.id, name: item.name })),
  ];
  const paintMedia = () => {
    for (const { field, slot } of rows.values()) if (MEDIA.has(slot.type)) reconcileOptions(field as HTMLSelectElement, mediaChoices(slot));
  };

  const fieldFor = (slot: Slot): HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement => {
    if (MEDIA.has(slot.type)) {
      const select = document.createElement("select");
      reconcileOptions(select, mediaChoices(slot));
      return select;
    }
    if (slot.type === "choice") {
      const select = document.createElement("select");
      reconcileOptions(select, (slot.choices ?? []).map((choice) => ({ id: choice, name: choice })));
      if (slot.default !== undefined) select.value = String(slot.default);
      return select;
    }
    if (slot.type === "text") {
      const area = document.createElement("textarea");
      area.rows = 3;
      area.value = typeof slot.default === "string" ? slot.default : "";
      return area;
    }
    const input = document.createElement("input");
    if (slot.type === "bool") {
      input.type = "checkbox";
      input.checked = slot.default === true;
      return input;
    }
    input.type = "number";
    if (slot.min !== undefined) input.min = String(slot.min);
    if (slot.max !== undefined) input.max = String(slot.max);
    input.step = slot.type === "float" ? String(slot.step ?? "any") : String(slot.step ?? 1);
    input.value = slot.type === "seed" ? String(slot.default ?? -1) : slot.default === undefined || slot.default === null ? "" : String(slot.default);
    return input;
  };

  const ensureRows = (flow: Workflow) => {
    for (const slot of flow.slots) {
      const key = `${flow.id}\u0000${slot.name}`;
      if (rows.has(key) || UNSENT.has(slot.type)) continue;
      const row = document.createElement("label");
      row.dataset.cfFlow = flow.id;
      row.hidden = true;
      row.title = slot.description ?? "";
      const field = fieldFor(slot);
      row.append(document.createTextNode(`${slot.name} `), field);
      q("slots").append(row);
      rows.set(key, { row, field, slot });
    }
  };

  const unsendable = (flow: Workflow) => flow.slots.filter((slot) => slot.required && UNSENT.has(slot.type)).map((slot) => slot.name);

  const showFlow = () => {
    const flow = flows.get(q<HTMLSelectElement>("workflow").value);
    if (!flow) {
      for (const { row } of rows.values()) row.hidden = true; setText(q("about"), ""); setText(q("missing"), ""); q<HTMLButtonElement>("go").disabled = true; return; }
    ensureRows(flow);
    for (const { row } of rows.values()) row.hidden = row.dataset.cfFlow !== flow.id;
    setText(q("about"), flow.description ?? "");
    const blocked = unsendable(flow);
    const missing = blocked.length
      ? `${text("formcut cannot fill these slots yet:")} ${blocked.join(", ")}`
      : flow.ready ? "" : `${text("Not ready. Missing:")} ${flow.missing.join("; ")}`;
    setText(q("missing"), missing);
    q<HTMLButtonElement>("go").disabled = !flow.ready || blocked.length > 0;
  };

  const loadFlows = async () => {
    const listed = (await api<{ workflows: Workflow[] }>("/api/formbridge/workflows")).workflows;
    flows.clear();
    for (const flow of listed) flows.set(flow.id, flow);
    reconcileOptions(q<HTMLSelectElement>("workflow"), listed.map((flow) => ({ id: flow.id, name: `${flow.title ?? flow.id}${flow.ready ? "" : ` (${text("not ready")})`}` })));
    showFlow();
  };

  const check = async () => {
    const saved = await api<{ base: string }>("/api/formbridge", { base: q("base").value.trim() }, "PUT");
    if (document.activeElement !== q("base")) q("base").value = saved.base;
    const found = await api<Handshake>("/api/formbridge/handshake");
    if (!found.ok) { setText(q("state"), found.message ?? ""); return; }
    setText(q("state"), `${text("Connected")}: ComfyUI ${found.comfyui?.version ?? ""}, FormBridge ${found.pack?.version ?? ""}, ${found.device?.name ?? ""}`);
    checked = true;
    await loadFlows();
  };

  const values = (flow: Workflow) => {
    const slots: Record<string, unknown> = {}, media: Record<string, string> = {};
    for (const { row, field, slot } of rows.values()) {
      if (row.dataset.cfFlow !== flow.id) continue;
      if (MEDIA.has(slot.type)) { if (field.value) media[slot.name] = field.value; continue; }
      if (slot.type === "bool") { slots[slot.name] = (field as HTMLInputElement).checked; continue; }
      if (slot.type === "text" || slot.type === "choice") { if (field.value !== "" || slot.required) slots[slot.name] = field.value; continue; }
      if (field.value !== "") slots[slot.name] = Number(field.value);
    }
    return { slots, media };
  };

  q("check").addEventListener("click", () => void run(check));
  q("workflow").addEventListener("change", showFlow);
  q("go").addEventListener("click", () => void run(async () => {
    const flow = flows.get(q<HTMLSelectElement>("workflow").value);
    if (!flow) return;
    const { slots, media } = values(flow);
    const ran = await job("/api/formbridge/run", { workflow: flow.id, slots, media, reuse: q("reuse").checked }) as Ran;
    await bin.load();
    const names = (ran.media ?? []).map((item) => item.name);
    if (ran.caption) {
      q<HTMLTextAreaElement>("caption").value = ran.caption;
      q("caption-row").hidden = false;
    }
    say(names.length ? `${text("Added to the media bin")}: ${names.join(", ")}` : ran.caption ? text("Caption ready.") : text("Done."));
  }));
  bin.subscribe(paintMedia);

  return {
    show: async () => {
      const stored = await api<{ base: string }>("/api/formbridge");
      if (document.activeElement !== q("base")) q("base").value = stored.base;
      if (!checked) await check().catch((error) => setText(q("state"), error instanceof Error ? error.message : String(error)));
    },
  };
}
