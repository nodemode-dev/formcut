// Whether the agent dock's short tour was shown. The engine keeps it, so a new port or an update does not bring it back.
const ROUTE = "/api/window/dock-tour";
let layout = "";
let seen: boolean | null = null;

const local = (): Record<string, unknown> => {
  try {
    const kept: unknown = JSON.parse(localStorage.getItem(layout) ?? "null");
    return kept && typeof kept === "object" ? kept as Record<string, unknown> : {};
  } catch {
    return {};
  }
};

export async function setDockTourSeen(on: boolean): Promise<void> {
  seen = on;
  if (!on) {
    const { seen: _old, ...rest } = local();
    try { localStorage.setItem(layout, JSON.stringify(rest)); } catch { /* the engine's copy decides */ }
  }
  await fetch(ROUTE, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ seen: on }) }).catch(() => undefined);
}

/** `key` is where the dock keeps its own layout; an earlier formcut kept this flag there. */
export async function loadDockTour(key: string): Promise<void> {
  layout = key;
  try {
    const reply = await fetch(ROUTE);
    if (!reply.ok) return;
    const kept = (await reply.json() as { seen?: boolean }).seen === true;
    if (!kept && local().seen === true) await setDockTourSeen(true);
    else seen = kept;
  } catch { /* unknown, so the tour waits for the next opening */ }
}

/** Asked last, only when the dock is about to start the tour: starting it is what counts as having seen it. */
export function startDockTour(): boolean {
  if (seen !== false) return false;
  void setDockTourSeen(true);
  return true;
}
