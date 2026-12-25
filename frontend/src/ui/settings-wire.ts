// The frame around Settings: the line from the chosen tab to the window, moving the pair by the window's head, the
// folded rail and the keys. Everything is measured from the pair, so moving it redraws nothing.
import { rootZoom } from "./ui-scale";

const SPOT = "formcut.settings.spot";
const FOLD = "formcut.settings.fold";
const kept = (key: string): string | null => { try { return localStorage.getItem(key); } catch { return null; } };
const keep = (key: string, value: string): void => { try { localStorage.setItem(key, value); } catch { /* it lasts for this run */ } };

export interface SettingsFrame { opened: () => void; redraw: () => void }

export function frameSettings(scrim: HTMLElement, foldNames: [string, string], close: () => void): SettingsFrame {
  const find = <T extends Element = HTMLElement>(name: string) => scrim.querySelector<T>(name)!;
  const pair = find(".set-pair");
  const rail = find(".set-rail");
  const tabs = find(".set-tabs");
  const frame = find(".set-window");
  const head = find(".set-head");
  const fold = find(".set-collapse");
  const port = find(".set-port");
  const [shade, line] = scrim.querySelectorAll<SVGPathElement>(".set-wire path");
  let offset = { x: 0, y: 0 };
  let drawn = "";
  let portAt = "";
  let queued = 0;

  const draw = (): void => {
    queued = 0;
    const tab = tabs.querySelector<HTMLElement>(".set-tab.is-active");
    const box = pair.getBoundingClientRect();
    if (scrim.hidden || !box.width) return;
    if (!tab || tab.offsetParent === null || getComputedStyle(port).display === "none") {
      if (drawn) { drawn = ""; shade.removeAttribute("d"); line.removeAttribute("d"); }
      return;
    }
    const scale = box.width / pair.offsetWidth || 1;
    const list = tabs.getBoundingClientRect();
    let at = tab.getBoundingClientRect();
    if (at.top < list.top || at.bottom > list.bottom) {
      tabs.scrollTop += (at.top < list.top ? at.top - list.top - 6 : at.bottom - list.bottom + 6) / scale;
      at = tab.getBoundingClientRect();
    }
    const x = (value: number): number => Math.round((value - box.left) / scale);
    const y = (value: number): number => Math.round((value - box.top) / scale);
    const edge = rail.getBoundingClientRect().right, win = frame.getBoundingClientRect().left;
    const from = x(at.right), end = x(win), trunk = Math.round(x(edge) + (end - x(edge)) * 0.45);
    const fromY = y(at.top + at.height / 2), endY = y(head.getBoundingClientRect().bottom);
    const gap = endY - fromY, r = 10, way = gap > 0 ? 1 : -1;
    const path = Math.abs(gap) < 2 * r
      ? `M ${from} ${fromY} H ${trunk} V ${endY} H ${end - 7}`
      : `M ${from} ${fromY} H ${trunk - r} a ${r} ${r} 0 0 ${way > 0 ? 1 : 0} ${r} ${way * r} V ${endY - way * r} a ${r} ${r} 0 0 ${way > 0 ? 0 : 1} ${r} ${way * r} H ${end - 7}`;
    if (path !== drawn) { drawn = path; shade.setAttribute("d", path); line.setAttribute("d", path); }
    const place = `translate(${end}px, ${endY}px)`;
    if (place !== portAt) { portAt = place; port.style.transform = place; }
  };
  const redraw = (): void => { if (!queued) queued = requestAnimationFrame(draw); };

  const move = (x: number, y: number): void => {
    const box = frame.getBoundingClientRect(), zoom = rootZoom();
    if (!box.width) return;
    const left = box.left / zoom - offset.x, top = box.top / zoom - offset.y;
    const nx = Math.min(Math.max(x, 48 - box.width / zoom - left), window.innerWidth / zoom - 48 - left);
    const ny = Math.min(Math.max(y, -top), window.innerHeight / zoom - 44 - top);
    offset = { x: nx, y: ny };
    pair.style.translate = nx || ny ? `${nx}px ${ny}px` : "";
  };
  head.addEventListener("pointerdown", (event) => {
    const zoom = rootZoom();
    if (event.button !== 0 || (event.target as Element).closest("button, input, select") || frame.offsetWidth >= window.innerWidth / zoom) return;
    const start = { ...offset }, x = event.clientX, y = event.clientY;
    head.setPointerCapture(event.pointerId);
    const drag = (next: PointerEvent): void => move(start.x + (next.clientX - x) / zoom, start.y + (next.clientY - y) / zoom);
    const done = (): void => {
      head.removeEventListener("pointermove", drag);
      head.removeEventListener("pointerup", done);
      head.removeEventListener("pointercancel", done);
      keep(SPOT, JSON.stringify(offset));
    };
    head.addEventListener("pointermove", drag);
    head.addEventListener("pointerup", done);
    head.addEventListener("pointercancel", done);
  });

  const setFold = (on: boolean): void => {
    rail.classList.toggle("is-collapsed", on);
    const name = foldNames[on ? 1 : 0];
    fold.title = name;
    fold.setAttribute("aria-label", name);
    fold.setAttribute("aria-expanded", String(!on));
    redraw();
  };
  fold.addEventListener("click", () => { const on = !rail.classList.contains("is-collapsed"); setFold(on); keep(FOLD, on ? "1" : "0"); });
  setFold(kept(FOLD) === "1");
  tabs.addEventListener("scroll", redraw, { passive: true });
  new ResizeObserver(redraw).observe(pair);
  window.addEventListener("resize", () => { if (!scrim.hidden) { move(offset.x, offset.y); redraw(); } });

  tabs.addEventListener("keydown", (event) => {
    const all = [...tabs.querySelectorAll<HTMLElement>(".set-tab")];
    const at = all.indexOf(event.target as HTMLElement);
    const next = event.key === "ArrowDown" || event.key === "ArrowRight" ? at + 1 : event.key === "ArrowUp" || event.key === "ArrowLeft" ? at - 1 : event.key === "Home" ? 0 : event.key === "End" ? all.length - 1 : -2;
    if (at < 0 || next === -2) return;
    event.preventDefault();
    const tab = all[(next + all.length) % all.length];
    tab.click();
    tab.focus();
  });
  scrim.addEventListener("keydown", (event) => {
    if (event.key === "Escape") close();
    else if (event.key === "Tab") {
      const stops = [...scrim.querySelectorAll<HTMLElement>("button, input, select, textarea, a[href]")].filter((node) => node.offsetParent !== null && node.tabIndex >= 0 && !(node as HTMLButtonElement).disabled);
      const at = stops.indexOf(document.activeElement as HTMLElement);
      if (event.shiftKey ? at <= 0 : at === stops.length - 1) { event.preventDefault(); stops[event.shiftKey ? stops.length - 1 : 0]?.focus(); }
    }
    if (!event.metaKey && !event.ctrlKey) event.stopPropagation();
  });

  return {
    opened() {
      let spot = { x: 0, y: 0 };
      try { const told = JSON.parse(kept(SPOT) ?? "{}") as { x?: unknown; y?: unknown }; if (typeof told.x === "number" && typeof told.y === "number") spot = { x: told.x, y: told.y }; } catch { /* the middle */ }
      offset = { x: 0, y: 0 };
      pair.style.translate = "";
      if (frame.offsetWidth < window.innerWidth / rootZoom()) move(spot.x, spot.y);
      draw();
    },
    redraw,
  };
}
