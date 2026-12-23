// Appearance: the family's 26 looks, formcut's own and a free accent, applied by writing custom
// properties on the root element. Nothing re-renders, so a theme change cannot
// flash, rebuild a container or lose focus. The palettes live in themes.css as
// [data-theme] blocks; this module owns the choice, its persistence and the two
// profiles that are behaviours rather than palettes.

export interface Profile {
  id: string;
  label: string;
  light?: boolean;
  oled?: boolean;
  behaviour?: "click" | "cycle";
  kept?: boolean;
}

const OWN: Profile[] = [
  { id: "form-dark", label: "FORM-DARK", oled: true },
  { id: "studio", label: "Studio" },
  { id: "formcut-dark", label: "formcut Dark" },
  { id: "high-contrast", label: "High Contrast" },
  { id: "amoled", label: "AMOLED Black", oled: true },
  { id: "obsidian", label: "Obsidian" },
  { id: "graphite", label: "Graphite" },
  { id: "mono-ink", label: "Mono Ink" },
  { id: "github-dark", label: "GitHub Dark" },
  { id: "slate", label: "Slate" },
  { id: "rose-noir", label: "Rose Noir" },
  { id: "crimson", label: "Crimson" },
  { id: "ember", label: "Ember", kept: true },
  { id: "copper", label: "Copper" },
  { id: "amber", label: "Amber" },
  { id: "olive", label: "Olive" },
  { id: "forest", label: "Forest", kept: true },
  { id: "terminal-green", label: "Terminal Green", kept: true },
  { id: "aurora", label: "Aurora", kept: true },
  { id: "deep-ocean", label: "Deep Ocean", kept: true },
  { id: "arctic", label: "Arctic" },
  { id: "midnight-blue", label: "Midnight Blue", kept: true },
  { id: "indigo", label: "Indigo" },
  { id: "violet-haze", label: "Violet Haze", kept: true },
  { id: "plum", label: "Plum" },
  { id: "crazy-click-random", label: "Crazy Click Random", behaviour: "click" },
  { id: "crazy-cycle-random", label: "Crazy Cycle Random", behaviour: "cycle" },
  { id: "light", label: "Light", light: true },
  { id: "sand", label: "Sand", light: true },
  { id: "linen", label: "Linen", light: true },
  { id: "mist", label: "Mist", light: true },
  { id: "pearl", label: "Pearl", light: true },
  { id: "dove-grey", label: "Dove Grey", light: true },
];

/** The looks every form app has, in the family's order. Where formcut already used a name for colours of its own, a saved
 * choice keeps them and the family's version is family-[name]. */
export const FAMILY_LOOKS: Profile[] = [
  { id: "form-dark", label: "FORM-DARK", oled: true },
  { id: "studio", label: "Studio Dark" },
  { id: "nodemode-dark", label: "NodeMode Dark" },
  { id: "family-light", label: "Light", light: true },
  { id: "family-github-dark", label: "GitHub Dark" },
  { id: "midnight", label: "Midnight Blue" },
  { id: "family-forest", label: "Forest" },
  { id: "family-ember", label: "Ember" },
  { id: "violet", label: "Violet Haze" },
  { id: "family-slate", label: "Slate" },
  { id: "mono", label: "Mono Ink" },
  { id: "family-sand", label: "Sand", light: true },
  { id: "ocean", label: "Deep Ocean" },
  { id: "rose", label: "Rose Noir" },
  { id: "terminal", label: "Terminal Green" },
  { id: "contrast", label: "High Contrast" },
  { id: "amoled", label: "AMOLED Black", oled: true },
  { id: "paper", label: "Paper", light: true },
  { id: "family-mist", label: "Mist", light: true },
  { id: "sage", label: "Sage", light: true },
  { id: "blossom", label: "Blossom", light: true },
  { id: "family-graphite", label: "Graphite" },
  { id: "dusk", label: "Dusk" },
  { id: "fjord", label: "Fjord" },
  { id: "family-aurora", label: "Aurora" },
  { id: "cocoa", label: "Cocoa" },
];
const SHARED = new Set(FAMILY_LOOKS.map((profile) => profile.id));
export const MORE_LOOKS = OWN.filter((profile) => !profile.kept && !SHARED.has(profile.id));
const PROFILES: Profile[] = [...FAMILY_LOOKS, ...OWN.filter((profile) => !SHARED.has(profile.id))];
export const DEFAULT_THEME = "form-dark";

export const ACCENTS = ["#ffae2b", "#f97316", "#ef4444", "#ec4899", "#a855f7", "#6366f1", "#3b82f6", "#22d3ee", "#14b8a6", "#22c55e", "#eab308", "#f5f5f7"];

const STORE = "formcut.appearance";
const PALETTES = PROFILES.filter((profile) => !profile.behaviour).map((profile) => profile.id);

export interface Appearance {
  theme: string;
  dark?: string;
  light?: string;
  accent: string | null;
  derived: Record<string, string> | null;
  family?: number;
}

// 1: Studio, the form family's profile, became the default in 2.9.1. A store written before it carried formcut Dark as
// the default, so that one value moves to Studio once; choosing formcut Dark afterwards is kept. index.html agrees.
const FAMILY = 1;

const clamp = (value: number) => Math.max(0, Math.min(255, Math.round(value)));

function channels(hex: string): [number, number, number] {
  const value = hex.replace("#", "");
  const full = value.length === 3 ? value.split("").map((part) => part + part).join("") : value;
  return [parseInt(full.slice(0, 2), 16), parseInt(full.slice(2, 4), 16), parseInt(full.slice(4, 6), 16)];
}

// Derived values are computed once and stored, so the pre-paint boot script can
// apply them verbatim instead of repeating this arithmetic before first paint.
export function derive(hex: string): Record<string, string> {
  const [r, g, b] = channels(hex);
  const lift = (value: number) => clamp(value + (255 - value) * 0.22);
  const hover = `#${[lift(r), lift(g), lift(b)].map((value) => value.toString(16).padStart(2, "0")).join("")}`;
  return {
    "--cue": hex,
    "--cue-hover": hover,
    "--cue-wash": `rgb(${r} ${g} ${b} / 0.22)`,
    "--on-cue": accentInk(hex),
  };
}

/** Black or white, whichever reads better on the accent, by WCAG contrast. */
export function accentInk(hex: string): "#000000" | "#ffffff" {
  const [r, g, b] = channels(hex);
  if ([r, g, b].some(Number.isNaN)) return "#ffffff";
  const lin = (c: number): number => { const s = c / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; };
  const lum = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
  return (lum + 0.05) / 0.05 >= 1.05 / (lum + 0.05) ? "#000000" : "#ffffff";
}

/** P5: Automatic follows the OS setting, using the two chosen profiles. */
export const AUTOMATIC = "automatic";

export function osPrefersDark(): boolean {
  try {
    return window.matchMedia("(prefers-color-scheme: dark)").matches;
  } catch {
    return true;
  }
}

export function resolveTheme(state: Appearance): string {
  if (state.theme !== AUTOMATIC) return state.theme;
  return osPrefersDark() ? (state.dark ?? DEFAULT_THEME) : (state.light ?? "light");
}

export function read(): Appearance {
  try {
    const raw = localStorage.getItem(STORE);
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<Appearance>;
      const moved = (id: string | undefined) => (parsed.family !== FAMILY && id === "formcut-dark" ? "studio" : id);
      const theme = moved(parsed.theme);
      const dark = moved(parsed.dark);
      const state: Appearance = {
        theme: typeof theme === "string" ? theme : "studio",
        dark: typeof dark === "string" ? dark : DEFAULT_THEME,
        light: typeof parsed.light === "string" ? parsed.light : "light",
        accent: typeof parsed.accent === "string" ? parsed.accent : null,
        derived: parsed.derived && typeof parsed.derived === "object" ? parsed.derived as Record<string, string> : null,
        family: FAMILY,
      };
      if (parsed.family !== FAMILY) write(state);
      return state;
    }
  } catch {
    // A blocked or corrupt store must not stop the editor from opening.
  }
  return { theme: DEFAULT_THEME, dark: DEFAULT_THEME, light: "light", accent: null, derived: null, family: FAMILY };
}

function write(state: Appearance): void {
  try {
    localStorage.setItem(STORE, JSON.stringify(state));
  } catch {
    // Nothing to do: the choice simply does not survive the session.
  }
}

export function randomPalette(exclude?: string): string {
  const pool = PALETTES.filter((id) => id !== exclude);
  return pool[Math.floor(Math.random() * pool.length)];
}

let cycleTimer: number | undefined;

function stopCycle(): void {
  if (cycleTimer !== undefined) {
    window.clearInterval(cycleTimer);
    cycleTimer = undefined;
  }
}

function paint(themeId: string): void {
  const root = document.documentElement;
  if (root.dataset.theme !== themeId) root.dataset.theme = themeId;
  const oled = PROFILES.some((entry) => entry.id === themeId && entry.oled);
  if (oled !== root.hasAttribute("data-oled")) root.toggleAttribute("data-oled", oled);
}

function paintAccent(accent: string | null, derived: Record<string, string> | null): void {
  const style = document.documentElement.style;
  const values = accent ? (derived && derived["--cue"] ? derived : derive(accent)) : null;
  for (const name of ["--cue", "--cue-hover", "--cue-wash", "--on-cue"]) {
    if (values) style.setProperty(name, values[name]);
    else style.removeProperty(name);
  }
  for (const legacy of ["--accent", "--accent-hover", "--accent-soft", "--on-accent"]) style.removeProperty(legacy);
}

// Applying a behaviour profile keeps the stored choice as the behaviour, while
// what gets painted is a palette: the behaviour is how the palette is chosen.
let osWatch: MediaQueryList | null = null;

export function apply(state: Appearance, persist = true): void {
  // P5: Automatic resolves to a palette and re-resolves when the OS flips, so
  // the change is one paint rather than a reload.
  const resolved = resolveTheme(state);
  const profile = PROFILES.find((entry) => entry.id === resolved);
  stopCycle();
  if (state.theme === AUTOMATIC && !osWatch) {
    try {
      osWatch = window.matchMedia("(prefers-color-scheme: dark)");
      osWatch.addEventListener("change", () => {
        const current = read();
        if (current.theme === AUTOMATIC) apply(current, false);
      });
    } catch {
      osWatch = null;
    }
  }
  if (profile?.behaviour === "cycle") {
    paint(randomPalette());
    cycleTimer = window.setInterval(() => paint(randomPalette(document.documentElement.dataset.theme)), 20000);
  } else if (profile?.behaviour === "click") {
    paint(randomPalette());
  } else {
    paint(profile ? profile.id : DEFAULT_THEME);
  }
  paintAccent(state.accent, state.derived);
  if (persist) write(state);
}

export function setTheme(themeId: string): Appearance {
  const current = read();
  const next: Appearance = { ...current, theme: themeId };
  apply(next);
  return next;
}

export function setAccent(hex: string | null): Appearance {
  const current = read();
  const next: Appearance = { ...current, accent: hex, derived: hex ? derive(hex) : null };
  apply(next);
  return next;
}

export function currentBehaviour(): Profile["behaviour"] {
  return PROFILES.find((entry) => entry.id === read().theme)?.behaviour;
}

// Crazy Click Random repaints on any click in the app, which is the behaviour
// its name promises; the listener is installed once and checks the stored
// choice, so switching away costs nothing.
export function installBehaviours(): void {
  document.addEventListener("click", () => {
    if (currentBehaviour() === "click") paint(randomPalette(document.documentElement.dataset.theme));
  });
  apply(read(), false);
}
