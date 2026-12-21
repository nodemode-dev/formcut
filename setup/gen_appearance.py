#!/usr/bin/env python3
"""Generate frontend/src/styles/themes.css: the appearance profiles.

One ladder table drives formcut's own profiles but the fixed Studio, FORM-DARK and AMOLED Black ones, so those 31 palettes
keep the same contrast relationships between page, panel, field and text. FAMILY holds the other 23 of the form family's
26 shared looks. Edit a table and regenerate; do not hand-tune a single value in the output.

    python3 setup/gen_appearance.py frontend/src/styles/themes.css
"""

import colorsys
import pathlib
import sys


def hexed(h, s, lightness):
    lightness = max(0, min(100, lightness))
    r, g, b = colorsys.hls_to_rgb(h / 360.0, lightness / 100.0, s / 100.0)
    return "#{:02x}{:02x}{:02x}".format(*(round(v * 255) for v in (r, g, b)))


DARK = [
    ("form-dark", "FORM-DARK", 0, 0, "form-dark", "#ffae2b"),
    ("studio", "Studio", 0, 0, "studio", "#f97316"),
    ("formcut-dark", "formcut Dark", 188, 12, "dark", "#ffae2b"),
    ("high-contrast", "High Contrast", 0, 0, "hard", "#ffffff"),
    ("amoled", "AMOLED Black", 0, 0, "amoled", "#f97316"),
    ("obsidian", "Obsidian", 220, 8, "deep", "#7dd3fc"),
    ("graphite", "Graphite", 210, 6, "dark", "#67e8f9"),
    ("mono-ink", "Mono Ink", 0, 0, "dark", "#e5e5e5"),
    ("github-dark", "GitHub Dark", 215, 12, "dark", "#58a6ff"),
    ("slate", "Slate", 215, 14, "dark", "#94a3b8"),
    ("rose-noir", "Rose Noir", 345, 18, "deep", "#fda4af"),
    ("crimson", "Crimson", 0, 24, "deep", "#f87171"),
    ("ember", "Ember", 22, 24, "deep", "#fb923c"),
    ("copper", "Copper", 28, 20, "dark", "#fdba74"),
    ("amber", "Amber", 45, 22, "dark", "#fbbf24"),
    ("olive", "Olive", 70, 18, "dark", "#bef264"),
    ("forest", "Forest", 150, 20, "deep", "#4ade80"),
    ("terminal-green", "Terminal Green", 130, 30, "hard", "#86efac"),
    ("aurora", "Aurora", 165, 22, "deep", "#5eead4"),
    ("deep-ocean", "Deep Ocean", 205, 26, "deep", "#38bdf8"),
    ("arctic", "Arctic", 200, 16, "dark", "#a5f3fc"),
    ("midnight-blue", "Midnight Blue", 225, 28, "deep", "#818cf8"),
    ("indigo", "Indigo", 245, 26, "deep", "#a5b4fc"),
    ("violet-haze", "Violet Haze", 270, 24, "deep", "#c4b5fd"),
    ("plum", "Plum", 295, 22, "deep", "#f0abfc"),
]
LIGHT = [
    # Light, Sand and Mist darkened within their hue (from #65a30d, #a16207 and
    # #0369a1) so the accent reads at 4.5:1 or more as text on every surface and
    # under white text.
    ("light", "Light", 45, 8, "light", "#3f6212"),
    ("sand", "Sand", 40, 22, "light", "#854d0e"),
    ("linen", "Linen", 35, 16, "semi", "#9a3412"),
    ("mist", "Mist", 210, 14, "semi", "#075985"),
    ("pearl", "Pearl", 220, 6, "light", "#4f46e5"),
    ("dove-grey", "Dove Grey", 220, 4, "semi", "#334155"),
]
LADDER = {
    "dark": [8, 10, 13, 17, 20, 24, 28],
    "deep": [6, 8, 11, 15, 19, 23, 27],
    "hard": [0, 2, 5, 9, 13, 18, 23],
    "light": [92, 96, 98, 100, 88, 83, 78],
    "semi": [86, 90, 94, 97, 82, 77, 72],
}
# Main, soft and faint text lightness per ladder. Each soft and faint step is the
# smallest that gives at least 4.5:1 (WCAG AA) against every surface text sits
# on, input fields included, in every profile of that ladder, with soft and faint
# kept at least 12 steps apart; the earlier faint steps measured 2.4 to 2.9:1.
TEXT = {"dark": [96, 73, 61], "deep": [95, 72, 60], "hard": [100, 78, 58], "light": [14, 25, 37], "semi": [16, 22, 34]}
# Studio is the form family's shared profile (formvfx and formvis): its surfaces are fixed values rather than a ladder,
# so the family reads the same in every app. Soft and faint text are lifted from the family's #a4a4a4 and #717072 to
# keep this file's rule: at least 4.5:1 on every surface text sits on, and 12 steps apart.
FIXED = {
    "studio": dict(
        light=False,
        page="#0a0a0a",
        well="#0e0e0e",
        panel="#111111",
        raised="#17151b",
        field="#222127",
        hover="#2a2930",
        active="#34333a",
        fg="#f7f7f7",
        muted="#adadb0",
        dim="#8e8d91",
        accent_hover="#fb8f4e",
        line="rgb(255 255 255 / 0.1)",
        strong="rgb(255 255 255 / 0.2)",
        lane="#141414",
        lane_alt="#161616",
        ruler="#0d0d0d",
        stage="#000000",
        scrim="rgb(0 0 0 / 0.6)",
        on_accent="#271407",
    ),
    "form-dark": dict(
        light=False,
        page="#000000",
        well="#000000",
        panel="#000000",
        raised="#000000",
        field="#141414",
        hover="#1f1f1f",
        active="#2a2a2a",
        fg="#ededed",
        muted="#a6a6a6",
        dim="#858585",
        accent_hover="#ffc15e",
        line="#262626",
        strong="#3a3a3a",
        lane="#000000",
        lane_alt="#000000",
        ruler="#000000",
        stage="#000000",
        scrim="rgb(0 0 0 / 0.6)",
        on_accent="#000000",
    ),
    "amoled": dict(
        light=False,
        page="#000000",
        well="#000000",
        panel="#000000",
        raised="#000000",
        field="#0d0d0d",
        hover="#1a1a1a",
        active="#262626",
        fg="#f2f2f2",
        muted="#a6a6a6",
        dim="#858585",
        accent_hover="#fb8f4e",
        line="#1f1f1f",
        strong="#333333",
        lane="#000000",
        lane_alt="#000000",
        ruler="#000000",
        stage="#000000",
        scrim="rgb(0 0 0 / 0.6)",
        on_accent="#000000",
    ),
}


def values(hue, sat, kind, accent):
    if kind in FIXED:
        rgb = " ".join(str(int(accent.lstrip("#")[i : i + 2], 16)) for i in (0, 2, 4))
        return dict(FIXED[kind], accent=accent, accent_rgb=rgb)
    ladder, text = LADDER[kind], TEXT[kind]
    light = kind in ("light", "semi")
    ss = min(sat, 18 if light else 12)
    page, well, panel, raised, field, hover, active = (hexed(hue, ss, lightness) for lightness in ladder)
    fg, muted, dim = (hexed(hue, min(sat, 12 if light else 8), lightness) for lightness in text)
    ah, al, asat = colorsys.rgb_to_hls(*(int(accent.lstrip("#")[i : i + 2], 16) / 255 for i in (0, 2, 4)))
    return dict(
        light=light,
        page=page,
        well=well,
        panel=panel,
        raised=raised,
        field=field,
        hover=hover,
        active=active,
        fg=fg,
        muted=muted,
        dim=dim,
        accent=accent,
        accent_hover=hexed(ah * 360, asat * 100, min(100, max(0, al * 100 + (-8 if light else 10)))),
        line="rgb(0 0 0 / 0.12)" if light else ("rgb(255 255 255 / 0.32)" if kind == "hard" else "rgb(255 255 255 / 0.1)"),
        strong="rgb(0 0 0 / 0.22)" if light else ("rgb(255 255 255 / 0.5)" if kind == "hard" else "rgb(255 255 255 / 0.2)"),
        lane=hexed(hue, ss, ladder[0] + (-3 if light else 3)),
        lane_alt=hexed(hue, ss, ladder[0] + (-6 if light else 4)),
        ruler=hexed(hue, ss, ladder[0] - 1),
        stage="#1b1b1f" if light else "#000000",
        scrim="rgb(40 38 32 / 0.35)" if light else "rgb(0 0 0 / 0.55)",
        on_accent="#ffffff" if light else hexed(ah * 360, min(asat * 100, 70), 9),
        accent_rgb=" ".join(str(int(accent.lstrip("#")[i : i + 2], 16)) for i in (0, 2, 4)),
    )


# The form family's shared looks, by the family's own colours: page, panel, field, line, strong line, main, soft and
# faint text. Studio, FORM-DARK and AMOLED Black are above. A name formcut already used for colours of its own keeps
# them, so a saved choice never changes; the family's version is then family-[name]. Soft and faint text are moved
# towards the main text until they read at 4.5:1, the rule the rest of this file keeps.
FAMILY = {
    "nodemode-dark": ("#0a0a0a", "#121218", "#1a1a24", "#2a2a35", "#3a3a48", "#e8e8ee", "#a8a8b8", "#6a6a7a"),
    "family-light": ("#ecebe6", "#f7f6f1", "#e2e0d8", "#d1cdc1", "#beb9aa", "#26241d", "#4c4a40", "#8b887a"),
    "family-github-dark": ("#0d1117", "#161b22", "#21262d", "#30363d", "#3d444d", "#e6edf3", "#9198a1", "#656c76"),
    "midnight": ("#0b1020", "#101830", "#182242", "#25325c", "#324274", "#e4e9f7", "#9fabd0", "#63709a"),
    "family-forest": ("#0c130e", "#121c15", "#1a281e", "#2a4030", "#375441", "#e4efe7", "#a4bdac", "#6a8674"),
    "family-ember": ("#140d0a", "#1d1310", "#2a1c16", "#452e22", "#5a3d2e", "#f2e8e2", "#c7ab9c", "#8f7263"),
    "violet": ("#100b1c", "#171129", "#221a3c", "#382c5e", "#493b78", "#ece6f9", "#b3a6d8", "#7a6da3"),
    "family-slate": ("#101418", "#171d23", "#212a32", "#32404c", "#415260", "#e7edf2", "#a3b2bf", "#6b7a87"),
    "mono": ("#0e0e0e", "#161616", "#202020", "#333333", "#454545", "#f0f0f0", "#ababab", "#6e6e6e"),
    "family-sand": ("#efe8da", "#f8f3e9", "#e6dcc8", "#d4c7ab", "#c2b28e", "#2a2418", "#59503c", "#8d8168"),
    "ocean": ("#06131c", "#0a1c29", "#10293c", "#1d425e", "#285578", "#e2eef7", "#96b6cc", "#5b7d94"),
    "rose": ("#170b10", "#211117", "#301a22", "#4d2b38", "#653a49", "#f5e7ec", "#cfa5b3", "#966b7b"),
    "terminal": ("#050d05", "#0a140a", "#102010", "#1f3d1f", "#2b522b", "#d8f5d8", "#8fce8f", "#568a56"),
    "contrast": ("#000000", "#0a0a0a", "#161616", "#555555", "#777777", "#ffffff", "#d8d8d8", "#9a9a9a"),
    "paper": ("#f4f4f2", "#ffffff", "#ebebe8", "#dadad6", "#c6c6c1", "#1d1d1b", "#46463f", "#85857c"),
    "family-mist": ("#e6eaef", "#f3f6f9", "#dbe1e8", "#c7d0da", "#b2bcc8", "#1c232b", "#3f4955", "#7a8592"),
    "sage": ("#e5ebe2", "#f3f7f1", "#d9e1d5", "#c4cfbf", "#afbca9", "#1d261b", "#3f4b3c", "#7a8676"),
    "blossom": ("#f1e6e8", "#fbf4f5", "#e8dadd", "#dbc6cb", "#c9b0b6", "#2a1d21", "#523f44", "#8f7a80"),
    "family-graphite": ("#16171a", "#1c1d21", "#26282d", "#30333a", "#3d4048", "#eceef1", "#a3a7af", "#71757d"),
    "dusk": ("#15121c", "#1c1826", "#272236", "#352e4a", "#443b5c", "#f0ecf7", "#aaa2bd", "#776f8c"),
    "fjord": ("#1b212b", "#222936", "#2c3544", "#384356", "#465268", "#e9eef5", "#a7b2c2", "#76839a"),
    "family-aurora": ("#0a1716", "#0f1f1e", "#172d2b", "#21403d", "#2c524e", "#e7f5f3", "#9dbdb8", "#6a8c87"),
    "cocoa": ("#1a1411", "#221a16", "#2e241f", "#3d3029", "#4d3d34", "#f4ece7", "#b9a89e", "#87766c"),
}


def parts(colour):
    return [int(colour[i : i + 2], 16) for i in (1, 3, 5)]


def mixed(a, b, share):
    return "#{:02x}{:02x}{:02x}".format(*(round(x + (y - x) * share) for x, y in zip(parts(a), parts(b), strict=True)))


def contrast(a, b):
    def light(colour):
        linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in (v / 255 for v in parts(colour))]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    high, low = sorted((light(a), light(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def readable(colour, towards, surfaces, least=4.6):
    return next(tried for step in range(101) if min(contrast(tried := mixed(colour, towards, step / 100), s) for s in surfaces) >= least)


def family(theme_id):
    page, panel, field, line, strong, fg, soft, faint = FAMILY[theme_id]
    light = sum(parts(page)) > 384
    accent, on_accent = ("#9a3412", "#ffffff") if light else ("#ffae2b", "#1a1206")
    surfaces = (page, panel, field)
    return dict(
        light=light,
        page=page,
        well=page,
        panel=panel,
        raised=panel,
        field=field,
        hover=mixed(field, line, 0.6),
        active=line,
        fg=fg,
        muted=readable(soft, fg, surfaces),
        dim=readable(faint, fg, surfaces),
        accent=accent,
        accent_hover="#7c2d12" if light else "#ffc15e",
        line=line,
        strong=strong,
        lane=mixed(page, field, 0.45),
        lane_alt=mixed(page, field, 0.65),
        ruler=page,
        stage="#1b1b1f" if light else "#000000",
        scrim="rgb(40 38 32 / 0.35)" if light else "rgb(0 0 0 / 0.55)",
        on_accent=on_accent,
        accent_rgb=" ".join(str(v) for v in parts(accent)),
    )


out = [
    """/* Appearance profiles. Each block overrides the semantic tokens in tokens.css;
   nothing else in the app knows a colour. The accent a profile names is its
   default: a user's accent choice is written as an inline custom property on
   the root, which wins over these blocks, and clearing it falls back here.
   Generated by setup/gen_appearance.py from one ladder table so every profile keeps
   the same contrast relationships; regenerate rather than hand-tuning a value. */
"""
]
previews = [
    """
/* Card previews. Each swatch paints in its own profile's colours regardless of
   the active theme, so a preview cannot drift from the theme it names. */
"""
]
looks = [(theme_id, values(hue, sat, kind, accent)) for theme_id, _label, hue, sat, kind, accent in DARK + LIGHT]
looks += [(theme_id, family(theme_id)) for theme_id in FAMILY]
for theme_id, v in looks:
    out.append(f''':root[data-theme="{theme_id}"] {{
  color-scheme: {"light" if v["light"] else "dark"};
  --ground: {v["page"]};
  --inset: {v["well"]};
  --pane: {v["panel"]};
  --float: {v["raised"]};
  --control: {v["field"]};
  --control-hover: {v["hover"]};
  --control-press: {v["active"]};
  --edge: {v["line"]};
  --edge-strong: {v["strong"]};
  --ink: {v["fg"]};
  --ink-soft: {v["muted"]};
  --ink-faint: {v["dim"]};
  --cue: {v["accent"]};
  --cue-hover: {v["accent_hover"]};
  --cue-wash: rgb({v["accent_rgb"]} / 0.22);
  --on-cue: {v["on_accent"]};
  --track-bed: {v["lane"]};
  --track-bed-alt: {v["lane_alt"]};
  --timescale: {v["ruler"]};
  --screen: {v["stage"]};
  --veil: {v["scrim"]};
}}
''')
    previews.append(f'''.theme-swatch[data-theme-preview="{theme_id}"] {{ background: {v["page"]}; }}
.theme-swatch[data-theme-preview="{theme_id}"] i {{ background: {v["fg"]}; }}
.theme-swatch[data-theme-preview="{theme_id}"] i:nth-child(2) {{ background: {v["muted"]}; }}
.theme-swatch[data-theme-preview="{theme_id}"] i:nth-child(3) {{ background: {v["accent"]}; }}
''')
previews.append(""".theme-swatch[data-theme-preview="crazy-click-random"] i:nth-child(1) { background: #f87171; }
.theme-swatch[data-theme-preview="crazy-click-random"] i:nth-child(2) { background: #60a5fa; }
.theme-swatch[data-theme-preview="crazy-click-random"] i:nth-child(3) { background: #4ade80; }
.theme-swatch[data-theme-preview="crazy-cycle-random"] i:nth-child(1) { background: #c4b5fd; }
.theme-swatch[data-theme-preview="crazy-cycle-random"] i:nth-child(2) { background: #5eead4; }
.theme-swatch[data-theme-preview="crazy-cycle-random"] i:nth-child(3) { background: #fbbf24; }
""")
target = pathlib.Path(sys.argv[1])
target.write_text("\n".join(out) + "\n".join(previews))
print("profiles:", len(looks), "| lines:", len(target.read_text().splitlines()))
