// Keys and pointer rules for the title bar's menus and every other dropdown, so all of them answer the same way.
// The buttons and menus keep their own open and close code; this presses the button and watches the menu's hidden.
const MAC = /Mac/.test(navigator.platform);
const menuOf = new Map<HTMLElement, HTMLElement>();
let armed = false;
let wantFocus = false;
let returnTo: HTMLElement | null = null;
let barBack: HTMLElement | null = null;

const isOpen = (button: HTMLElement): boolean => !menuOf.get(button)!.hidden;
const onScreen = (button: HTMLElement): boolean => {
  if (button.offsetParent === null) return false;
  const box = button.getBoundingClientRect();
  return button.contains(document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2));
};
const shown = (): HTMLElement[] => [...document.querySelectorAll<HTMLElement>(".titlebar-left .menu-item")].filter((button) => menuOf.has(button) && onScreen(button));
const openBar = (): HTMLElement | undefined => [...menuOf.keys()].find(isOpen);
const openMenu = (): HTMLElement | null => document.querySelector<HTMLElement>(".dropdown:not([hidden])");
const itemsOf = (menu: HTMLElement): HTMLElement[] => [...menu.querySelectorAll<HTMLElement>("button:not(:disabled)")].filter((item) => item.offsetParent !== null);
const letter = (button: HTMLElement): string => (button.textContent ?? "").trim().charAt(0).toLowerCase();

let word = "";
let typedAt = 0;
function byLetter(items: HTMLElement[], at: number, key: string): HTMLElement | undefined {
  const now = performance.now();
  word = now - typedAt < 700 ? word + key.toLowerCase() : key.toLowerCase();
  typedAt = now;
  const from = word.length === 1 ? at + 1 : Math.max(0, at);
  return items.map((_, k) => items[(from + k) % items.length]).find((item) => (item.textContent ?? "").trim().toLowerCase().startsWith(word));
}

function open(button: HTMLElement, keyboard = false): void {
  const from = document.activeElement;
  const now = openBar();
  if (now && now !== button) now.click();
  if (!returnTo && keyboard && from instanceof HTMLElement && from !== document.body && !from.closest(".dropdown") && !menuOf.has(from)) returnTo = from;
  wantFocus = keyboard;
  if (!isOpen(button)) button.click();
}

function leave(menu: HTMLElement, fallback: HTMLElement | null): void {
  window.setTimeout(() => {
    if (!menu.hidden || openMenu()) return;
    const back = returnTo ?? fallback;
    returnTo = null;
    const now = document.activeElement;
    if (back?.isConnected && (now === document.body || menu.contains(now))) back.focus();
  }, 0);
}

export function barMenu(button: HTMLElement, menu: HTMLElement): void {
  menuOf.set(button, menu);
  button.setAttribute("aria-haspopup", "menu");
  button.setAttribute("aria-expanded", "false");
  menu.setAttribute("role", "menu");
  new MutationObserver(() => {
    const on = !menu.hidden;
    if (button.getAttribute("aria-expanded") === String(on)) return;
    button.setAttribute("aria-expanded", String(on));
    if (!on) return;
    for (const item of menu.querySelectorAll(".dropdown-item:not([role])")) item.setAttribute("role", "menuitem");
    for (const other of menuOf.keys()) if (other !== button && isOpen(other)) other.click();
    if (wantFocus) itemsOf(menu)[0]?.focus();
    wantFocus = false;
  }).observe(menu, { attributes: true, attributeFilter: ["hidden"] });
  arm();
}

function arm(): void {
  if (armed) return;
  armed = true;
  const root = document.documentElement;
  const bar = document.querySelector<HTMLElement>(".titlebar-left");
  let pressed: HTMLElement | null = null;
  let altAlone = false;
  const lines = (on: boolean): void => {
    if (on) {
      const seen = new Set<string>();
      for (const button of shown()) { button.toggleAttribute("data-letter-taken", seen.has(letter(button))); seen.add(letter(button)); }
    }
    root.classList.toggle("shows-letters", on);
  };
  const buttonAt = (event: Event): HTMLElement | null => {
    const hit = (event.target as HTMLElement).closest<HTMLElement>(".menu-item");
    return hit && menuOf.has(hit) ? hit : null;
  };
  bar?.addEventListener("pointerdown", (event) => {
    const button = buttonAt(event);
    pressed = null;
    if (!button || event.button !== 0 || event.pointerType !== "mouse") return;
    pressed = button;
    button.click();
  });
  bar?.addEventListener("click", (event) => {
    if (event.detail === 0 || !pressed || buttonAt(event) !== pressed) return;
    pressed = null;
    event.preventDefault();
    event.stopImmediatePropagation();
  }, true);
  bar?.addEventListener("pointerover", (event) => {
    const button = buttonAt(event);
    const now = openBar();
    if (button && now && button !== now && event.pointerType === "mouse") open(button);
  });
  window.addEventListener("blur", () => { altAlone = false; lines(false); openBar()?.click(); });
  document.addEventListener("pointerdown", () => { altAlone = false; returnTo = null; barBack = null; }, true);
  document.addEventListener("keyup", (event) => {
    if (event.key !== "Alt") return;
    lines(false);
    if (!altAlone) return;
    altAlone = false;
    const buttons = shown();
    if (!buttons.length || openMenu()) return;
    event.preventDefault();
    const from = document.activeElement;
    barBack = from instanceof HTMLElement && from !== document.body && !buttons.includes(from) ? from : null;
    buttons[0].focus();
  }, true);
  document.addEventListener("keydown", (event) => {
    const target = event.target as HTMLElement | null;
    if (target?.closest?.(".xterm")) return;
    const stop = (): void => { event.preventDefault(); event.stopPropagation(); };
    const menu = openMenu();
    if (event.key === "Alt") {
      if (!event.repeat && !MAC && !menu && !event.ctrlKey && !event.metaKey && !event.shiftKey && shown().length) { altAlone = true; lines(true); }
      return;
    }
    altAlone = false;
    if (menu) menuKey(event, menu, stop);
    else barKey(event, stop);
  }, true);

  function barKey(event: KeyboardEvent, stop: () => void): void {
    if (event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (event.altKey && (MAC || !/^Key[A-Z]$/.test(event.code))) return;
    const focused = document.activeElement as HTMLElement | null;
    const inBar = !!focused && menuOf.has(focused);
    if (!inBar && !event.altKey && event.key !== "F10") return;
    const buttons = shown();
    if (!buttons.length) return;
    if (event.altKey) {
      const hit = buttons.find((button) => letter(button) === event.code.slice(3).toLowerCase());
      if (hit) { stop(); open(hit, true); }
      return;
    }
    if (event.key === "F10") { stop(); open(buttons[0], true); return; }
    const at = buttons.indexOf(focused!);
    const go = (index: number): void => buttons[(index + buttons.length) % buttons.length].focus();
    if (event.key === "ArrowRight") { stop(); go(at + 1); }
    else if (event.key === "ArrowLeft") { stop(); go(at - 1); }
    else if (event.key === "Home") { stop(); go(0); }
    else if (event.key === "End") { stop(); go(-1); }
    else if (["ArrowDown", "ArrowUp", "Enter", " "].includes(event.key)) { stop(); returnTo = barBack; open(buttons[at], true); }
    else if (event.key === "Escape") { stop(); if (barBack?.isConnected) barBack.focus(); else focused!.blur(); barBack = null; }
  }

  function menuKey(event: KeyboardEvent, menu: HTMLElement, stop: () => void): void {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    const button = [...menuOf.entries()].find(([, own]) => own === menu)?.[0] ?? null;
    const now = document.activeElement as HTMLElement | null;
    const inside = !!now && menu.contains(now);
    if (inside && now.matches("input, select, textarea") && event.key !== "Escape") return;
    if (!inside && !returnTo && now && now !== document.body) returnTo = now;
    const items = itemsOf(menu);
    const at = items.indexOf(now!);
    const go = (index: number): void => items[(index + items.length) % items.length]?.focus();
    const across = (by: number): void => { const buttons = shown(); open(buttons[(buttons.indexOf(button!) + by + buttons.length) % buttons.length], true); };
    if (event.key === "ArrowDown") { stop(); go(at + 1); }
    else if (event.key === "ArrowUp") { stop(); go(at < 0 ? -1 : at - 1); }
    else if (event.key === "Home") { stop(); go(0); }
    else if (event.key === "End") { stop(); go(-1); }
    else if (event.key === "ArrowRight") { stop(); if (button) across(1); else go(at + 1); }
    else if (event.key === "ArrowLeft") { stop(); if (button) across(-1); else go(at < 0 ? -1 : at - 1); }
    else if ((event.key === "Enter" || event.key === " ") && at >= 0) { stop(); items[at].click(); leave(menu, button); }
    else if (event.key === "Escape") { leave(menu, button); if (button) { stop(); button.click(); } }
    else if (event.key === "Tab") { stop(); if (button) button.click(); else document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); leave(menu, button); }
    else if (event.key.length === 1 && /\S/.test(event.key)) { stop(); byLetter(items, at, event.key)?.focus(); }
  }
}
