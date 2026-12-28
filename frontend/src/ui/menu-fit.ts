import { rootZoom } from "./ui-scale";

const MENU_SHARE = 0.75, MENU_PAD = 4;
const capFrom = new WeakMap<HTMLElement, number>();

export const menuCap = (top: number): number => { const high = window.innerHeight / rootZoom(); return Math.max(0, Math.min(Math.floor(high * MENU_SHARE), Math.floor(high - top - MENU_PAD))); };

const listOf = (menu: HTMLElement): HTMLElement => menu.querySelector<HTMLElement>(":scope > .dropdown-list") ?? menu;

export function showMore(menu: HTMLElement, instant = false): void {
  const list = listOf(menu);
  const more = !menu.hidden && list.scrollHeight - list.clientHeight - list.scrollTop > 1;
  if (instant) menu.classList.add("no-fade");
  menu.classList.toggle("has-more", more);
  if (instant) { void getComputedStyle(menu.lastElementChild ?? menu).opacity; menu.classList.remove("no-fade"); }
}

export function fitMenu(menu: HTMLElement): HTMLElement {
  const list = document.createElement("div");
  list.className = "dropdown-list";
  list.setAttribute("role", "none");
  list.append(...menu.childNodes);
  const more = document.createElement("div");
  more.className = "dropdown-more";
  more.setAttribute("aria-hidden", "true");
  more.innerHTML = '<svg viewBox="0 0 12 8"><path d="M1.5 1.5 6 6l4.5-4.5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  menu.append(list, more);
  list.addEventListener("scroll", () => showMore(menu), { passive: true });
  window.addEventListener("resize", () => {
    if (menu.hidden) return;
    menu.style.maxHeight = `${menuCap(capFrom.get(menu) ?? MENU_PAD)}px`;
    showMore(menu, true);
  });
  return list;
}

/** Opens a menu at `at`; with `above`, a menu that does not fit below goes over that line when there is more room there. */
export function openUnder(menu: HTMLElement, x: number, at: number, fromRight = false, above?: number): void {
  const zoom = rootZoom(), wide = window.innerWidth / zoom, high = window.innerHeight / zoom;
  x /= zoom;
  at /= zoom;
  if (above !== undefined) above /= zoom;
  const bar = document.querySelector(".titlebar")?.getBoundingClientRect();
  const floor = bar && bar.height > 0 ? bar.bottom / zoom : 0;
  let y = Math.max(at, floor);
  menu.style.visibility = "hidden";
  menu.hidden = false;
  menu.style.maxHeight = `${menuCap(0)}px`;
  const tall = menu.offsetHeight;
  let cap = menuCap(y);
  if (above !== undefined && tall > cap && above - floor - MENU_PAD > high - y - MENU_PAD) {
    cap = Math.min(menuCap(0), Math.floor(above - floor - MENU_PAD));
    y = above - Math.min(tall, cap);
  }
  capFrom.set(menu, y);
  menu.style.maxHeight = `${cap}px`;
  listOf(menu).scrollTop = 0;
  const w = menu.offsetWidth;
  const left = Math.max(MENU_PAD, Math.min(fromRight ? x - w : x, wide - w - MENU_PAD));
  menu.style.left = `${Math.round(left)}px`;
  menu.style.top = `${Math.round(y)}px`;
  showMore(menu, true);
  menu.style.visibility = "";
}
