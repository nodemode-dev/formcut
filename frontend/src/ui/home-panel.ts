// The home screen's side panel: its width is dragged or stepped with the arrow keys, and a tab on the seam hides it and
// brings it back. Both are read before the screen is first shown, so it never appears at another size.
const WIDTH = "formcut.homeNav";
const HIDDEN = "formcut.homeNavHidden";
const NORMAL = 232, LEAST = 180, MOST = 420, SHUT = 120;
const kept = (key: string): string | null => { try { return localStorage.getItem(key); } catch { return null; } };
const keep = (key: string, value: string): void => { try { localStorage.setItem(key, value); } catch { /* it lasts for this run */ } };
const within = (value: number): number => Math.max(LEAST, Math.min(MOST, Math.round(value)));

export function bindHomePanel(home: HTMLElement): void {
  const seam = home.querySelector<HTMLElement>(".home-seam")!;
  const hide = home.querySelector<HTMLElement>(".home-hide")!;
  const show = home.querySelector<HTMLElement>(".home-show")!;
  let width = NORMAL;
  const size = (value: number): void => {
    width = within(value);
    home.style.setProperty("--home-rail-w", `${width}px`);
    seam.setAttribute("aria-valuenow", String(width));
  };
  const step = (value: number): void => { size(value); keep(WIDTH, `${width}px`); };
  const fold = (on: boolean): void => { home.classList.toggle("is-rail-hidden", on); keep(HIDDEN, on ? "1" : "0"); };

  size(parseFloat(kept(WIDTH) ?? "") || NORMAL);
  home.classList.toggle("is-rail-hidden", kept(HIDDEN) === "1");
  hide.addEventListener("click", () => { fold(true); show.focus(); });
  show.addEventListener("click", () => { fold(false); hide.focus(); });
  seam.addEventListener("dblclick", () => step(NORMAL));
  seam.addEventListener("keydown", (event) => {
    const by = event.shiftKey ? 32 : 8;
    const next = event.key === "ArrowLeft" ? width - by : event.key === "ArrowRight" ? width + by : event.key === "Home" ? LEAST : event.key === "End" ? MOST : event.key === "Enter" ? NORMAL : null;
    if (next === null) return;
    event.preventDefault();
    event.stopPropagation();
    step(next);
  });
  seam.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    event.preventDefault();
    const from = event.clientX, before = width;
    const way = getComputedStyle(home).direction === "rtl" ? -1 : 1;
    seam.setPointerCapture(event.pointerId);
    seam.classList.add("is-dragging");
    const move = (next: PointerEvent): void => {
      const wanted = before + (next.clientX - from) * way;
      if (wanted < SHUT) { size(before); end(); fold(true); return; }
      size(wanted);
    };
    const done = (): void => { end(); if (width !== before) keep(WIDTH, `${width}px`); };
    const end = (): void => {
      seam.classList.remove("is-dragging");
      seam.removeEventListener("pointermove", move);
      seam.removeEventListener("pointerup", done);
      seam.removeEventListener("pointercancel", done);
    };
    seam.addEventListener("pointermove", move);
    seam.addEventListener("pointerup", done);
    seam.addEventListener("pointercancel", done);
  });
}
