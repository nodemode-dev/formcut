import { t } from "../i18n";
import { activeProfile, onInterfaceMode } from "./interface-mode";
import { icon } from "./icons";

/** A layout as workspace-layout.ts keeps it: pane visibility, slots, sizes and floating places. */
export type LayoutSettings = Record<string, unknown> & { slots: Record<string, string>; front: Record<string, string> };

interface Workspace {
  name: string;
  layout: LayoutSettings;
  /** The media pane's tab and the inspector's group to bring forward with it. */
  tab?: string;
  group?: string;
}

interface Host {
  current: () => LayoutSettings;
  defaults: () => LayoutSettings;
  use: (layout: LayoutSettings) => void;
}

const BUILT_IN: Array<{ id: string; tab?: string; group?: string; shape: (base: LayoutSettings) => LayoutSettings }> = [
  { id: "edit", tab: "Media", group: "video", shape: (base) => base },
  {
    id: "color",
    group: "color",
    shape: (base) => ({ ...base, media: false, scopes: true, height: 30, slots: { ...base.slots, scopes: "left" }, front: { ...base.front, left: "scopes" } }),
  },
  { id: "audio", tab: "Media", group: "audio", shape: (base) => ({ ...base, mixer: true, height: 55, front: { ...base.front, right: "mixer" } }) },
  { id: "graphics", tab: "Text", group: "video", shape: (base) => ({ ...base, graphics: true, height: 30, front: { ...base.front, right: "graphics" } }) },
  { id: "effects", tab: "Effects", group: "effects", shape: (base) => base },
];

const storeKey = () => `formcut.workspaces.${activeProfile().id}`;

function readSaved(): Workspace[] {
  try {
    const parsed = JSON.parse(localStorage.getItem(storeKey()) ?? "[]");
    return Array.isArray(parsed) ? parsed.filter((entry) => entry && typeof entry.name === "string" && entry.layout && typeof entry.layout === "object") : [];
  } catch {
    return [];
  }
}

function writeSaved(list: Workspace[]): void {
  try { localStorage.setItem(storeKey(), JSON.stringify(list)); } catch { /* kept for this session only */ }
}

function bringForward(tab?: string, group?: string): void {
  if (tab) document.querySelector<HTMLButtonElement>(`.pane-media .pane-tab[data-tab="${tab}"]`)?.click();
  if (group) document.querySelector<HTMLButtonElement>(`.pane-inspector button[data-group="${group}"]`)?.click();
}

/** The Workspaces section of the Panels menu: the built-in five, then the person's own, and a field to save one. */
export function installWorkspaces(menu: HTMLElement, host: Host): void {
  const head = document.createElement("div");
  head.className = "dropdown-label";
  head.textContent = t("ws.title");
  const list = document.createElement("div");
  list.className = "ws-list";
  const form = document.createElement("form");
  form.className = "ws-save";
  const field = document.createElement("input");
  field.type = "text";
  field.maxLength = 32;
  field.placeholder = t("ws.name");
  field.setAttribute("aria-label", t("ws.name"));
  const save = document.createElement("button");
  save.type = "submit";
  save.className = "chip";
  save.textContent = t("ws.save");
  form.append(field, save);
  menu.append(head, list, form);
  const rows = new Map<string, HTMLElement>();

  const row = (key: string, label: string, own: boolean) => {
    let node = rows.get(key);
    if (!node) {
      node = document.createElement("div");
      node.className = "ws-row";
      node.dataset.ws = key;
      const pick = document.createElement("button");
      pick.type = "button";
      pick.className = "dropdown-item ws-pick";
      node.append(pick);
      if (own) {
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "iconbtn ws-remove";
        remove.title = t("ws.delete");
        remove.setAttribute("aria-label", t("ws.delete"));
        remove.innerHTML = icon("close");
        node.append(remove);
      }
      rows.set(key, node);
    }
    const pick = node.querySelector<HTMLButtonElement>(".ws-pick")!;
    if (pick.textContent !== label) pick.textContent = label;
    return node;
  };

  const paint = () => {
    const saved = readSaved();
    const wanted = [
      ...BUILT_IN.map((entry) => row(`built:${entry.id}`, t(`ws.${entry.id}`), false)),
      ...saved.map((entry) => row(`own:${entry.name}`, entry.name, true)),
    ];
    const keep = new Set(wanted);
    for (const [key, node] of rows) if (!keep.has(node)) { node.remove(); rows.delete(key); }
    wanted.forEach((node, index) => { if (list.children[index] !== node) list.insertBefore(node, list.children[index] ?? null); });
  };

  list.addEventListener("click", (event) => {
    const target = event.target as HTMLElement;
    const node = target.closest<HTMLElement>(".ws-row");
    if (!node) return;
    const key = node.dataset.ws ?? "";
    if (target.closest(".ws-remove")) {
      writeSaved(readSaved().filter((entry) => `own:${entry.name}` !== key));
      paint();
      return;
    }
    if (key.startsWith("built:")) {
      const entry = BUILT_IN.find((each) => `built:${each.id}` === key);
      if (!entry) return;
      host.use(entry.shape(host.defaults()));
      bringForward(entry.tab, entry.group);
    } else {
      const entry = readSaved().find((each) => `own:${each.name}` === key);
      if (!entry) return;
      host.use(entry.layout);
      bringForward(entry.tab, entry.group);
    }
    menu.hidden = true;
  });

  list.addEventListener("dblclick", (event) => {
    const node = (event.target as HTMLElement).closest<HTMLElement>(".ws-row");
    const key = node?.dataset.ws ?? "";
    if (!key.startsWith("own:")) return;
    field.value = key.slice(4);
    field.dataset.renaming = key.slice(4);
    field.focus();
    field.select();
  });

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const name = field.value.trim().slice(0, 32);
    if (!name) return;
    const tab = document.querySelector<HTMLElement>(".pane-media .pane-tab.is-active")?.dataset.tab;
    const group = document.querySelector<HTMLElement>(".pane-inspector button[data-group].is-active")?.dataset.group;
    const renaming = field.dataset.renaming;
    const kept = readSaved().filter((entry) => entry.name !== name && entry.name !== renaming);
    const previous = renaming ? readSaved().find((entry) => entry.name === renaming) : undefined;
    kept.push(previous ? { ...previous, name } : { name, layout: host.current(), tab, group });
    writeSaved(kept.slice(-24));
    delete field.dataset.renaming;
    field.value = "";
    paint();
  });
  field.addEventListener("keydown", (event) => {
    event.stopPropagation();
    if (event.key === "Escape") { delete field.dataset.renaming; field.value = ""; }
  });

  onInterfaceMode(paint);
  paint();
}
