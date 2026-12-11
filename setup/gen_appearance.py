#!/usr/bin/env python3
"""Generate frontend/src/styles/themes.css: the appearance profiles.

One ladder table drives every profile but the fixed Studio, FORM-DARK and AMOLED Black ones, so all 31 palettes keep the same
contrast relationships between page, panel, field and text. Edit the table and
regenerate; do not hand-tune a single value in the output.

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
for spec in DARK + LIGHT:
    theme_id, label, hue, sat, kind, accent = spec
    v = values(hue, sat, kind, accent)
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
print("profiles:", len(DARK) + len(LIGHT), "| lines:", len(target.read_text().splitlines()))
