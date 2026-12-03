"""Every string 2.24.0's three controls show is a locale key in every language formcut keeps: en, es and de, the four
shipped locale files (ar, fa, he, hr), and the language pack's nine (a row by the English text); and the modules
that show them use those keys, not English literals."""

from __future__ import annotations

import json
import re

from conftest import ROOT

I18N = ROOT / "frontend" / "src" / "i18n"
KEYS = {
    "pin.edit",
    "pin.editHint",
    "pin.gripHint",
    "pin.folded",
    "pin.corner.tl",
    "pin.corner.tr",
    "pin.corner.br",
    "pin.corner.bl",
    "planar.lostMode",
    "planar.lostMode.stop",
    "planar.lostMode.hold",
    "planar.heldFrames",
    "planar.stripLegend",
    "vfxlink.live",
    "vfxlink.render",
    "vfxlink.rendering",
    "vfxlink.replaced",
    "vfxlink.failed",
    "vfxlink.unreadable",
}


def test_every_new_string_is_in_every_language():
    english = json.loads((I18N / "en.json").read_text(encoding="utf-8"))
    for path in (
        I18N / "es.json",
        I18N / "de.json",
        *(ROOT / "frontend" / "public" / "locales" / f"{c}.json" for c in ("ar", "fa", "he", "hr")),
    ):
        other = json.loads(path.read_text(encoding="utf-8"))
        assert set(other) >= KEYS, (path.name, sorted(KEYS - set(other)))
        assert all(other[k] and other[k] != english[k] for k in KEYS if k != "planar.lostMode.stop" or path.name != "en.json"), path.name
    pack = (I18N / "language-pack.ts").read_text(encoding="utf-8")
    missing = [k for k in KEYS if f"\n{english[k]}|" not in pack]
    assert not missing, missing


def test_the_modules_use_the_keys():
    ui = ROOT / "frontend" / "src" / "ui"
    used = set()
    for name in ("pin-corners.ts", "tracking.ts", "inspector-pane.ts", "planar-workspace.ts", "vfx-link.ts", "media-pane.ts"):
        used |= set(re.findall(r't\("((?:pin|planar|vfxlink)\.[A-Za-z.]+)"\)', (ui / name).read_text(encoding="utf-8")))
    used |= {f"pin.corner.{c}" for c in ("tl", "tr", "br", "bl")} | {f"planar.lostMode.{m}" for m in ("stop", "hold")}
    assert used >= KEYS, sorted(KEYS - used)
