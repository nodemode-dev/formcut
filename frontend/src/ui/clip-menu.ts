import type { ProjectEngine } from "../engine/project";
import { commands, runCommand } from "../commands";
import { fitMenu, openUnder } from "./menu-fit";

const ROWS = ["edit.copy-clip", "edit.duplicate", "edit.split", "edit.detach-audio", "edit.sync-sound", "edit.delete"];
const RULED = new Set(["edit.sync-sound", "edit.delete"]);

/** The menu a right-click on a timeline clip opens: rows of the one command list, run on the selection. */
export function installClipMenu(host: HTMLElement, engine: ProjectEngine): void {
  const menu = document.createElement("div");
  menu.className = "dropdown clip-menu";
  menu.setAttribute("role", "menu");
  menu.hidden = true;
  const rows = ROWS.map((id) => {
    const row = document.createElement("button");
    row.type = "button";
    row.className = "dropdown-item";
    row.classList.toggle("has-rule", RULED.has(id));
    row.setAttribute("role", "menuitem");
    row.dataset.cmd = id;
    menu.append(row);
    return row;
  });
  fitMenu(menu);
  document.body.append(menu);
  const fill = () => {
    const listed = new Map(commands("edit").map((command) => [command.id, command]));
    for (const row of rows) {
      const command = listed.get(row.dataset.cmd!);
      const label = command?.label() ?? "";
      const reason = command?.reason?.() ?? null;
      if (row.hidden === !!command) row.hidden = !command;
      if (row.textContent !== label) row.textContent = label;
      if (row.disabled !== !!reason) row.disabled = !!reason;
      if (row.title !== (reason ?? "")) row.title = reason ?? "";
    }
  };
  host.addEventListener("contextmenu", (event) => {
    const node = (event.target as HTMLElement).closest<HTMLElement>(".clip[data-clip]");
    if (!node) return;
    event.preventDefault();
    const id = node.dataset.clip!;
    if (!engine.snapshot.selection.includes(id)) engine.dispatch("clip.select", id);
    fill();
    const box = node.getBoundingClientRect();
    const pointed = event.clientX >= box.left && event.clientX <= box.right && event.clientY >= box.top && event.clientY <= box.bottom;
    const x = pointed ? event.clientX : Math.max(box.left, host.getBoundingClientRect().left);
    const y = pointed ? event.clientY : box.bottom;
    openUnder(menu, x, y, false, pointed ? y : box.top);
    if (document.activeElement === node && event.button !== 2) rows.find((row) => !row.disabled && !row.hidden)?.focus();
  });
  menu.addEventListener("click", (event) => {
    const row = (event.target as HTMLElement).closest<HTMLElement>("[data-cmd]");
    if (!row) return;
    menu.hidden = true;
    void runCommand(row.dataset.cmd!).catch((error: unknown) => window.alert(error instanceof Error ? error.message : String(error)));
  });
  document.addEventListener("pointerdown", (event) => { if (!menu.hidden && !menu.contains(event.target as Node)) menu.hidden = true; });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || menu.hidden) return;
    event.stopPropagation();
    menu.hidden = true;
  });
}
