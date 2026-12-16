// Help: the three demo films, each opened as a new unsaved project, from the one command list (commands.ts), so the
// window's Help menu, the macOS menu bar and the Assistant offer the same items.
import { addCommands } from "../commands";
import { REPO_DEMOS } from "../demos";
import { t } from "../i18n";
import { bindCommandMenu } from "./command-menu";

export function installHelpMenu(openDemo: (id: string) => Promise<void>): void {
  addCommands(...REPO_DEMOS.map((demo) => ({ id: `help.demo.${demo.id}`, menu: "help" as const, label: () => `${t("demos.title")}: ${demo.title}`, run: () => openDemo(demo.id) })));
  const button = document.querySelector<HTMLButtonElement>('.titlebar-left .menu-item[data-ref="help"]');
  if (button) bindCommandMenu(button, "help").dataset.ref = "help-menu";
}
