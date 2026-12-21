import { commands, keyText, onCommands, runCommand, type MenuId } from "../commands";
import { barMenu } from "./menu-bar";
import { fitMenu, openUnder } from "./menu-fit";

/** A titlebar menu drawn from the command list: one row per command, kept and updated in place by its id. */
export function bindCommandMenu(button: HTMLElement, menuId: MenuId): HTMLElement {
  const menu = document.createElement("div");
  menu.className = "dropdown";
  menu.dataset.menu = menuId;
  menu.hidden = true;
  document.body.append(menu);
  const list = fitMenu(menu);
  barMenu(button, menu);
  const rows = new Map<string, HTMLButtonElement>();
  const fill = () => {
    const listed = commands(menuId);
    const ids = new Set(listed.map((item) => item.id));
    for (const [id, item] of rows) if (!ids.has(id)) { item.remove(); rows.delete(id); }
    let before: Element | null = null;
    for (const command of [...listed].reverse()) {
      let item = rows.get(command.id);
      if (!item) {
        item = document.createElement("button");
        item.className = "dropdown-item";
        item.dataset.cmd = command.id;
        const label = document.createElement("span");
        label.className = "dropdown-text";
        const kbd = document.createElement("kbd");
        kbd.className = "dropdown-keys";
        kbd.translate = false;
        item.append(label, kbd);
        rows.set(command.id, item);
      }
      if (item.nextElementSibling !== before || item.parentElement !== list) list.insertBefore(item, before);
      before = item;
      const label = item.firstElementChild as HTMLElement;
      const text = command.label();
      if (label.textContent !== text) label.textContent = text;
      const kbd = item.lastElementChild as HTMLElement;
      const keys = keyText(command.keys);
      if (kbd.textContent !== keys) kbd.textContent = keys;
      if (kbd.hidden === !!keys) kbd.hidden = !keys;
      if (item.classList.contains("has-rule") !== !!command.separator) item.classList.toggle("has-rule", !!command.separator);
      const reason = command.reason?.() ?? null;
      if (item.disabled !== !!reason) item.disabled = !!reason;
      if (item.title !== (reason ?? "")) item.title = reason ?? "";
    }
  };
  onCommands(() => { if (!menu.hidden) fill(); });
  button.addEventListener("click", () => {
    if (!menu.hidden) { menu.hidden = true; return; }
    fill();
    const rect = button.getBoundingClientRect();
    openUnder(menu, rect.left, rect.bottom);
  });
  menu.addEventListener("click", (event) => {
    const hit = (event.target as HTMLElement).closest<HTMLElement>("[data-cmd]");
    if (!hit) return;
    menu.hidden = true;
    void runCommand(hit.dataset.cmd!).catch((error: unknown) => window.alert(error instanceof Error ? error.message : String(error)));
  });
  document.addEventListener("pointerdown", (event) => { if (!menu.hidden && !menu.contains(event.target as Node) && !button.contains(event.target as Node)) menu.hidden = true; });
  document.addEventListener("keydown", (event) => { if (event.key === "Escape" && !menu.hidden) menu.hidden = true; });
  return menu;
}
