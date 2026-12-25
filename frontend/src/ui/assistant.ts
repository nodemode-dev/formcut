import type { DockChatPane, DockOwnChat } from "../dock/adapter";
import { commands, runCommand } from "../commands";
import { api } from "../engine/api";
import { t } from "../i18n";

// The Assistant (C2): a chat in the terminal panel that answers through the provider chosen in Settings, AI
// providers, and runs formcut's own commands (commands.ts) when the model asks for them. Off until turned on there.

type Turn = { role: "user" | "assistant"; text: string };
type Reply = { text: string; commands: string[]; provider: string; model: string };

let enabled = false;
const watchers = new Set<() => void>();

export const assistantOn = (): boolean => enabled;
export function onAssistant(watcher: () => void): void { watchers.add(watcher); }

function setEnabled(on: boolean): void {
  if (on === enabled) return;
  enabled = on;
  for (const watcher of watchers) watcher();
}

document.addEventListener("formcut:assistant", (event) => setEnabled((event as CustomEvent<{ enabled: boolean }>).detail?.enabled === true));
void api("/api/providers/models", undefined, "GET").then((state) => setEnabled((state as { assistant: { enabled: boolean } }).assistant.enabled)).catch(() => undefined);

const toolName = (id: string) => id.replace(/[^A-Za-z0-9_-]/g, "_");

export function assistantPane(): DockChatPane {
  return {
    ask: "line",
    pane: (host: HTMLElement): DockOwnChat => {
      const log = document.createElement("div");
      log.className = "fc-assistant";
      const empty = document.createElement("p");
      empty.className = "fc-assistant-empty";
      empty.textContent = t("assist.empty");
      log.append(empty);
      host.append(log);
      const turns: Turn[] = [];
      let busy = false;
      const line = (role: string, text: string) => {
        const row = document.createElement("p");
        row.className = `fc-assistant-row is-${role}`;
        row.textContent = text;
        if (!empty.hidden) empty.hidden = true;
        log.append(row);
        log.scrollTop = log.scrollHeight;
        return row;
      };
      const send = async (said: string): Promise<boolean> => {
        const text = said.trim();
        if (!text || busy) return false;
        busy = true;
        line("user", text);
        turns.push({ role: "user", text });
        const waiting = line("note", t("assist.working"));
        const offered = commands().filter((item) => !item.reason?.());
        const names = new Map(offered.map((item) => [toolName(item.id), item]));
        try {
          const reply = await api("/api/providers/models/chat", {
            messages: turns,
            tools: offered.map((item) => ({ name: toolName(item.id), description: item.label() })),
          }) as Reply;
          waiting.remove();
          const ran: string[] = [];
          for (const name of reply.commands) {
            const item = names.get(name);
            if (item && await runCommand(item.id)) ran.push(item.label());
          }
          const answer = [reply.text, ran.length ? t("assist.ran").replace("{commands}", ran.join(", ")) : ""].filter(Boolean).join("\n");
          if (answer) line("assistant", answer);
          turns.push({ role: "assistant", text: answer || "" });
        } catch (error) {
          waiting.remove();
          line("note", error instanceof Error ? error.message : String(error));
          turns.pop();
          return false;
        } finally {
          busy = false;
        }
        return true;
      };
      return { send, busy: () => busy };
    },
  };
}
