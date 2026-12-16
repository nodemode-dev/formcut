import { commands, keyText } from "../commands";
import { t } from "../i18n";

export function fileMenu(menu: HTMLElement, projects: Array<{ id: string; title: string }>): void {
  if (!menu.dataset.initialized) {
    menu.dataset.initialized = "true";
    // the File commands from the one command list (commands.ts): New, Open project file, Save, Save as, Collect, Export
    for (const command of commands("file")) {
      const item = document.createElement("button");
      item.className = command.separator ? "dropdown-item has-rule" : "dropdown-item";
      item.dataset.cmd = command.id;
      const label = document.createElement("span");
      label.className = "dropdown-text";
      label.textContent = command.label();
      item.append(label);
      if (command.keys) {
        const kbd = document.createElement("kbd");
        kbd.className = "dropdown-keys";
        kbd.translate = false;
        kbd.textContent = keyText(command.keys);
        item.append(kbd);
      }
      menu.append(item);
    }
    const title = document.createElement("div"); title.className = "dropdown-label"; title.textContent = t("start.recent"); menu.append(title);
  }
  const ids = new Set(projects.map(p => p.id));
  for (const item of menu.querySelectorAll<HTMLElement>("[data-open]")) if (!ids.has(item.dataset.open!)) item.remove();
  for (const project of projects) {
    let item = [...menu.querySelectorAll<HTMLButtonElement>("[data-open]")].find(i => i.dataset.open === project.id);
    if (!item) { item = document.createElement("button"); item.className = "dropdown-item"; item.dataset.open = project.id; menu.append(item); }
    if (item.textContent !== project.title) item.textContent = project.title;
  }
}
