import { t } from "../i18n";
import { SCOPE_MODES, drawScope, type ScopeMode } from "./scopes";

/**
 * The editor's panels, in the order the Panels menu lists them. Media, Inspector, Timeline, Mixer and Essential
 * Graphics are built by
 * main.ts, which has the engine and the bin they need; any other
 * panel is built here and mounted into the workspace before the layout reads it, so adding a panel is adding an
 * entry with a build function.
 */
export const PANE_IDS = ["media", "inspector", "timeline", "scopes", "mixer", "graphics"] as const;
export type Pane = (typeof PANE_IDS)[number];

const BUILDERS: Partial<Record<Pane, () => HTMLElement>> = {
  scopes: buildScopesPanel,
};

export function mountPanels(workspace: HTMLElement): void {
  for (const pane of PANE_IDS) {
    const build = BUILDERS[pane];
    if (!build || workspace.querySelector(`.pane-${pane}`)) continue;
    const node = build();
    node.classList.add("pane", `pane-${pane}`);
    node.hidden = true;
    workspace.append(node);
  }
}

function buildScopesPanel(): HTMLElement {
  const el = document.createElement("section");
  el.setAttribute("aria-label", t("layout.pane.scopes"));
  el.innerHTML = `
    <div class="scopes-head">
      <span class="scopes-title">${t("layout.pane.scopes")}</span>
      <select class="mini-select" data-ref="scopes-mode" aria-label="${t("color.scopes")}">${SCOPE_MODES.map((mode) => `<option value="${mode}">${t(`color.${mode}`)}</option>`).join("")}</select>
    </div>
    <canvas class="scopes-canvas" data-ref="scopes-canvas" width="480" height="270"></canvas>`;
  const canvas = el.querySelector<HTMLCanvasElement>('[data-ref="scopes-canvas"]')!;
  const mode = el.querySelector<HTMLSelectElement>('[data-ref="scopes-mode"]')!;
  const sampler = document.createElement("canvas");
  sampler.width = 320;
  sampler.height = 180;
  const draw = () => {
    if (el.hidden) return;
    drawScope(canvas, document.querySelector<HTMLCanvasElement>("canvas.render-canvas"), sampler, mode.value as ScopeMode);
  };
  const hook = () => {
    const source = document.querySelector<HTMLCanvasElement>("canvas.render-canvas");
    if (source && !source.dataset.panelScope) {
      source.dataset.panelScope = "1";
      source.addEventListener("frame", draw);
    }
  };
  mode.addEventListener("change", draw);
  new MutationObserver(() => { hook(); draw(); }).observe(el, { attributes: true, attributeFilter: ["hidden"] });
  return el;
}
