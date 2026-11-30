const MENU_SHARE = 0.75, MENU_PAD = 4;
const capFrom = new WeakMap<HTMLElement, number>();

export const menuCap = (top: number): number => Math.max(0, Math.min(Math.floor(window.innerHeight * MENU_SHARE), Math.floor(window.innerHeight - top - MENU_PAD)));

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

export function openUnder(menu: HTMLElement, x: number, at: number, fromRight = false): void {
  const bar = document.querySelector(".titlebar")?.getBoundingClientRect();
  const y = bar && bar.height > 0 ? Math.max(at, bar.bottom) : at;
  capFrom.set(menu, y);
  menu.style.visibility = "hidden";
  menu.hidden = false;
  menu.style.maxHeight = `${menuCap(y)}px`;
  listOf(menu).scrollTop = 0;
  const w = menu.offsetWidth;
  const left = Math.max(MENU_PAD, Math.min(fromRight ? x - w : x, window.innerWidth - w - MENU_PAD));
  menu.style.left = `${Math.round(left)}px`;
  menu.style.top = `${Math.round(y)}px`;
  showMore(menu, true);
  menu.style.visibility = "";
}
