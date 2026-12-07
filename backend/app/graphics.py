"""2.30.0: graphic clips. One clip on the timeline holds a stack of layers (text, shapes, images) drawn into one
frame-sized picture, and a list of controls: the layer properties its author exposed, which the Essential Graphics
panel shows. A graphic saved with its controls is a FormCut graphics template.

Every place and size is a share of the frame (x and w of its width, y, h, sizes and distances of its height), so the
preview, which renders smaller, draws the same picture as the export. A layer may be pinned to others: its box then
follows their measured bounds plus padding, on both axes or one, which is how a bar grows with the name written on
it. Layers draw in list order, the first at the back.
"""

from __future__ import annotations

import copy
import json
import math
import re
import threading
import uuid
from pathlib import Path

import cv2
import numpy as np
from fastapi import APIRouter, HTTPException
from PIL import Image, ImageDraw

from .paths import DATA_DIR

router = APIRouter(prefix="/api/graphics", tags=["graphics"])
TEMPLATE_DIR = DATA_DIR / "graphics"
FORMAT = "formcut-graphic"
SHAPES = ("rect", "ellipse", "line", "polygon", "path")
LAYER_TYPES = ("text", "shape", "image")
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
SUPERSAMPLE = 3
REFERENCE = 1080
_lock = threading.Lock()

# name -> (min, max) for the numbers a layer may carry
NUMBERS = {
    "x": (-50, 150),
    "y": (-50, 150),
    "w": (0, 200),
    "h": (0, 200),
    "size": (0.5, 40),
    "weight": (100, 900),
    "wrapWidth": (0, 100),
    "lineHeight": (0.5, 3),
    "opacity": (0, 1),
    "fillOpacity": (0, 1),
    "strokeWidth": (0, 20),
    "radius": (0, 50),
    "sides": (3, 12),
    "rotation": (-180, 180),
}
COLOURS = ("color", "fill", "stroke")
TEXTS = {
    "content": 2000,
    "label": 80,
    "align": 8,
    "shape": 8,
    "fit": 8,
    "mediaId": 80,
    "fontId": 80,
}
FLAGS = ("italic", "hidden", "closed")
EXPOSABLE = set(NUMBERS) | set(COLOURS) | {"content", "align", "italic", "hidden"}


def _number(value, name: str) -> float:
    low, high = NUMBERS[name]
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"A layer's {name} is a number from {low} to {high}")
    return float(value)


def check_graphic(graphic) -> None:
    """Every layer, pin and control of a graphic clip, refused by name when out of bounds."""
    if not isinstance(graphic, dict):
        raise ValueError("A graphic clip needs its graphic")
    layers = graphic.get("layers")
    if not isinstance(layers, list) or not 1 <= len(layers) <= 32:
        raise ValueError("A graphic has 1 to 32 layers")
    ids = set()
    for layer in layers:
        if not isinstance(layer, dict) or not isinstance(layer.get("id"), str) or not layer["id"] or layer["id"] in ids:
            raise ValueError("Each layer needs its own id")
        ids.add(layer["id"])
        if layer.get("type") not in LAYER_TYPES:
            raise ValueError("A layer is text, shape or image")
        for key, value in layer.items():
            if key in ("id", "type"):
                continue
            if key in NUMBERS:
                _number(value, key)
            elif key in COLOURS:
                if value not in ("", None) and not (isinstance(value, str) and HEX.match(value)):
                    raise ValueError(f"A layer's {key} is a colour like #ffcc00, or empty for none")
            elif key in TEXTS:
                if not isinstance(value, str) or len(value) > TEXTS[key]:
                    raise ValueError(f"A layer's {key} is text of at most {TEXTS[key]} characters")
            elif key in FLAGS:
                if not isinstance(value, bool):
                    raise ValueError(f"A layer's {key} is true or false")
            elif key == "points":
                if (
                    not isinstance(value, list)
                    or len(value) > 64
                    or not all(
                        isinstance(p, list) and len(p) == 2 and all(isinstance(v, (int, float)) and -1 <= v <= 2 for v in p) for p in value
                    )
                ):
                    raise ValueError("A path's points are up to 64 pairs, shares of its box")
            elif key == "shadow":
                _check_shadow(value)
            elif key == "pin":
                _check_pin(value)
            else:
                raise ValueError(f"A layer has no setting {key}")
        if layer.get("align", "left") not in ("left", "center", "right"):
            raise ValueError("A text layer aligns left, center or right")
        if layer["type"] == "shape" and layer.get("shape", "rect") not in SHAPES:
            raise ValueError("A shape is rect, ellipse, line, polygon or path")
        if layer.get("fit", "contain") not in ("contain", "cover"):
            raise ValueError("An image fits by contain or cover")
    for layer in layers:
        for target in _targets(layer):
            if target not in ids or target == layer["id"]:
                raise ValueError(f"Layer {layer['id']} is pinned to a layer that is not there")
    controls = graphic.get("controls") or []
    if not isinstance(controls, list) or len(controls) > 24:
        raise ValueError("A graphic exposes at most 24 controls")
    seen = set()
    for control in controls:
        if not isinstance(control, dict) or not isinstance(control.get("id"), str) or control["id"] in seen:
            raise ValueError("Each control needs its own id")
        seen.add(control["id"])
        if control.get("layer") not in ids or control.get("prop") not in EXPOSABLE:
            raise ValueError(f"Control {control['id']} names a layer or a setting that is not there")
        if not isinstance(control.get("label", ""), str) or len(control.get("label", "")) > 60:
            raise ValueError("A control's label is at most 60 characters")
    for key in ("name", "template"):
        if graphic.get(key) is not None and (not isinstance(graphic[key], str) or len(graphic[key]) > 80):
            raise ValueError(f"A graphic's {key} is at most 80 characters")


def _check_shadow(value) -> None:
    if not isinstance(value, dict):
        raise ValueError("A layer's shadow is an object")
    limits = {
        "opacity": (0, 1),
        "distance": (0, 20),
        "angle": (-180, 180),
        "softness": (0, 10),
    }
    for key, item in value.items():
        if key == "color":
            if not (isinstance(item, str) and HEX.match(item)):
                raise ValueError("A shadow's color is a colour like #000000")
        elif key in limits:
            low, high = limits[key]
            if not isinstance(item, (int, float)) or isinstance(item, bool) or not low <= item <= high:
                raise ValueError(f"A shadow's {key} is a number from {low} to {high}")
        else:
            raise ValueError(f"A shadow has no setting {key}")


def _check_pin(value) -> None:
    if not isinstance(value, dict) or not _targets({"pin": value}):
        raise ValueError("A pin names the layer or layers it follows in to")
    for key, item in value.items():
        if key == "to":
            continue
        if key == "axes":
            if item not in ("both", "x", "y"):
                raise ValueError("A pin follows on both axes, x or y")
        elif key in ("padX", "padY"):
            if not isinstance(item, (int, float)) or isinstance(item, bool) or not -20 <= item <= 40:
                raise ValueError("A pin's padding is a number from -20 to 40")
        else:
            raise ValueError(f"A pin has no setting {key}")


def _targets(layer: dict) -> list[str]:
    to = (layer.get("pin") or {}).get("to")
    if isinstance(to, str):
        return [to]
    if isinstance(to, list) and all(isinstance(item, str) for item in to) and 0 < len(to) <= 8:
        return list(to)
    return []


def _colour(value: str | None, opacity: float = 1.0) -> tuple[int, int, int, int] | None:
    if not value:
        return None
    return (
        int(value[1:3], 16),
        int(value[3:5], 16),
        int(value[5:7], 16),
        round(255 * max(0.0, min(1.0, opacity))),
    )


def _font(layer: dict, size: float):
    from .fonts import title_font

    style = {
        "content": layer.get("content", ""),
        "weight": int(layer.get("weight", 700)),
        "italic": bool(layer.get("italic")),
    }
    if layer.get("fontId"):
        style["fontId"] = layer["fontId"]
    try:
        return title_font(style, size)
    except OSError:
        return title_font({"content": style["content"], "weight": style["weight"]}, size)


def _text_setup(layer: dict, width: int, height: int):
    """A text layer's font, wrapped content, line spacing, its box in pixels and where its text is drawn from.

    The wrap and the box are worked out at a 1080-line reference and scaled, so a preview at any size wraps the same
    words and pins the same box as the export; the font is hinted differently at each size, and measured at the
    frame's own size the half-size preview's box came out up to 3 percent wider than the export's, a pinned bar with it.
    """
    from .renderer import wrap_text

    scale = height / REFERENCE
    share = float(layer.get("size", 6)) / 100
    reference = _font(layer, max(1.0, share * REFERENCE))
    content = str(layer.get("content", ""))
    if layer.get("wrapWidth"):
        content = wrap_text(content, reference, max(1.0, width / scale * float(layer["wrapWidth"]) / 100))
    line_height = float(layer.get("lineHeight", 1.2)) - 1
    align = layer.get("align", "left")
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    left, top, right, bottom = probe.multiline_textbbox(
        (0, 0), content or " ", font=reference, spacing=share * REFERENCE * line_height, align=align
    )
    w, h = (right - left) * scale, (bottom - top) * scale
    x = float(layer.get("x", 0)) / 100 * width
    x0 = x - w / 2 if align == "center" else x - w if align == "right" else x
    y0 = float(layer.get("y", 0)) / 100 * height
    size = max(1.0, share * height)
    font = _font(layer, size)
    spacing = size * line_height
    left, top, right, _ = probe.multiline_textbbox((0, 0), content or " ", font=font, spacing=spacing, align=align)
    slack = w - (right - left)
    shift = slack / 2 if align == "center" else slack if align == "right" else 0
    return font, content, spacing, (x0, y0, x0 + w, y0 + h), (x0 + shift - left, y0 - top)


def layout(graphic: dict, width: int, height: int) -> dict[str, tuple[float, float, float, float]]:
    """Every layer's box in pixels (left, top, right, bottom): text as measured, the rest from x, y, w and h, and a
    pinned layer from the union of what it is pinned to, padded, on the axes it follows."""
    boxes: dict[str, tuple[float, float, float, float]] = {}
    layers = {layer["id"]: layer for layer in graphic["layers"]}
    for layer in graphic["layers"]:
        if layer["type"] == "text":
            boxes[layer["id"]] = _text_setup(layer, width, height)[3]
        else:
            x, y = (
                float(layer.get("x", 0)) / 100 * width,
                float(layer.get("y", 0)) / 100 * height,
            )
            boxes[layer["id"]] = (
                x,
                y,
                x + float(layer.get("w", 10)) / 100 * width,
                y + float(layer.get("h", 10)) / 100 * height,
            )
    pinned = [layer for layer in graphic["layers"] if _targets(layer) and layer["type"] != "text"]
    done: set[str] = set()
    for _ in range(len(pinned) + 1):
        for layer in pinned:
            targets = _targets(layer)
            if layer["id"] in done or any(
                t in layers and t not in done and _targets(layers[t]) and layers[t]["type"] != "text" for t in targets
            ):
                continue
            found = [boxes[t] for t in targets if t in boxes]
            if not found:
                done.add(layer["id"])
                continue
            pin = layer["pin"]
            pad_x, pad_y = (
                float(pin.get("padX", 0)) / 100 * height,
                float(pin.get("padY", 0)) / 100 * height,
            )
            union = (
                min(b[0] for b in found) - pad_x,
                min(b[1] for b in found) - pad_y,
                max(b[2] for b in found) + pad_x,
                max(b[3] for b in found) + pad_y,
            )
            own = boxes[layer["id"]]
            axes = pin.get("axes", "both")
            boxes[layer["id"]] = (
                union[0] if axes in ("both", "x") else own[0],
                union[1] if axes in ("both", "y") else own[1],
                union[2] if axes in ("both", "x") else own[2],
                union[3] if axes in ("both", "y") else own[3],
            )
            done.add(layer["id"])
    return boxes


def _shape_masks(layer: dict, box, width: int, height: int) -> tuple[np.ndarray, np.ndarray]:
    """The fill and the stroke of a shape as coverage (0..1), drawn at three times the size and reduced, so edges
    are smooth."""
    s = SUPERSAMPLE
    # drawn only over the shape's own region of the frame (its box, the stroke and a margin), which is where the cost is
    margin = float(layer.get("strokeWidth", 0)) / 100 * height + 2
    rx0 = max(0, math.floor(min(box[0], box[2]) - margin))
    ry0 = max(0, math.floor(min(box[1], box[3]) - margin))
    rx1 = min(width, math.ceil(max(box[0], box[2]) + margin))
    ry1 = min(height, math.ceil(max(box[1], box[3]) + margin))
    full_fill, full_line = (
        np.zeros((height, width), np.float32),
        np.zeros((height, width), np.float32),
    )
    if rx1 <= rx0 or ry1 <= ry0:
        return full_fill, full_line
    rw, rh = rx1 - rx0, ry1 - ry0
    fill, line = Image.new("L", (rw * s, rh * s)), Image.new("L", (rw * s, rh * s))
    df, dl = ImageDraw.Draw(fill), ImageDraw.Draw(line)
    x0, y0, x1, y1 = (
        (box[0] - rx0) * s,
        (box[1] - ry0) * s,
        (box[2] - rx0) * s,
        (box[3] - ry0) * s,
    )
    x0, x1 = min(x0, x1), max(x0, x1)
    y0, y1 = min(y0, y1), max(y0, y1)
    stroke = round(float(layer.get("strokeWidth", 0)) / 100 * height * s)
    kind = layer.get("shape", "rect")
    if kind == "rect":
        radius = min(
            float(layer.get("radius", 0)) / 100 * height * s,
            (x1 - x0) / 2,
            (y1 - y0) / 2,
        )
        df.rounded_rectangle((x0, y0, x1, y1), radius=radius, fill=255)
        if stroke:
            dl.rounded_rectangle((x0, y0, x1, y1), radius=radius, outline=255, width=stroke)
    elif kind == "ellipse":
        df.ellipse((x0, y0, x1, y1), fill=255)
        if stroke:
            dl.ellipse((x0, y0, x1, y1), outline=255, width=stroke)
    elif kind == "line":
        dl.line((x0, y0, x1, y1), fill=255, width=max(1, stroke or s))
    else:
        if kind == "polygon":
            sides = int(layer.get("sides", 6))
            cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
            points = [
                (
                    cx + rx * math.cos(-math.pi / 2 + 2 * math.pi * i / sides),
                    cy + ry * math.sin(-math.pi / 2 + 2 * math.pi * i / sides),
                )
                for i in range(sides)
            ]
            closed = True
        else:
            points = [(x0 + (x1 - x0) * px, y0 + (y1 - y0) * py) for px, py in layer.get("points") or []]
            closed = bool(layer.get("closed", True))
        if len(points) >= 2:
            if closed and len(points) >= 3:
                df.polygon(points, fill=255)
                if stroke:
                    dl.line([*points, points[0]], fill=255, width=stroke, joint="curve")
            else:
                dl.line(points, fill=255, width=max(1, stroke or s), joint="curve")
    full_fill[ry0:ry1, rx0:rx1] = cv2.resize(np.asarray(fill, np.float32) / 255, (rw, rh), interpolation=cv2.INTER_AREA)
    full_line[ry0:ry1, rx0:rx1] = cv2.resize(np.asarray(line, np.float32) / 255, (rw, rh), interpolation=cv2.INTER_AREA)
    return full_fill, full_line


def _over(canvas: np.ndarray, rgb: np.ndarray, alpha: np.ndarray) -> None:
    """Straight-alpha RGB at the given coverage over the canvas (float, straight alpha), in place, over only the
    region the coverage reaches."""
    x, y, w, h = cv2.boundingRect((alpha > 0).astype(np.uint8))
    if not w or not h:
        return
    region = canvas[y : y + h, x : x + w]
    below = region[:, :, 3:4]
    cover = alpha[y : y + h, x : x + w, None]
    out = cover + below * (1 - cover)
    colour = (rgb[y : y + h, x : x + w] * cover + region[:, :, :3] * below * (1 - cover)) / np.maximum(out, 1e-6)
    region[:, :, :3] = np.where(out > 0, colour, region[:, :, :3])
    region[:, :, 3:4] = out


def _layer_picture(layer: dict, box, width: int, height: int, picture) -> tuple[np.ndarray, np.ndarray] | None:
    """One layer as straight colour (h, w, 3, 0..1) and coverage (h, w)."""
    opacity = float(layer.get("opacity", 1))
    if layer["type"] == "text":
        font, content, spacing, _, origin = _text_setup(layer, width, height)
        if not content.strip():
            return None
        mask = Image.new("L", (width, height))
        ImageDraw.Draw(mask).multiline_text(
            origin,
            content,
            font=font,
            fill=255,
            spacing=spacing,
            align=layer.get("align", "left"),
        )
        colour = _colour(layer.get("color", "#ffffff"))
        if colour is None:
            return None
        rgb = np.empty((height, width, 3), np.float32)
        rgb[:] = np.array(colour[:3], np.float32) / 255
        return rgb, np.asarray(mask, np.float32) / 255 * opacity
    if layer["type"] == "image":
        if picture is None or not layer.get("mediaId"):
            return None
        source = picture(layer["mediaId"])
        if source is None:
            return None
        source = source.astype(np.float32) / (65535.0 if source.dtype == np.uint16 else 255.0)
        x0, y0, x1, y1 = box
        bw, bh = max(1, round(x1 - x0)), max(1, round(y1 - y0))
        sh, sw = source.shape[:2]
        scale = (max if layer.get("fit") == "cover" else min)(bw / sw, bh / sh)
        fitted = cv2.resize(
            source,
            (max(1, round(sw * scale)), max(1, round(sh * scale))),
            interpolation=cv2.INTER_AREA,
        )
        ox, oy = (
            round(x0 + (bw - fitted.shape[1]) / 2),
            round(y0 + (bh - fitted.shape[0]) / 2),
        )
        canvas = np.zeros((height, width, 4), np.float32)
        # the part of the fitted picture inside both its box and the frame
        cx0, cy0 = max(ox, round(x0), 0), max(oy, round(y0), 0)
        cx1, cy1 = (
            min(ox + fitted.shape[1], round(x0) + bw, width),
            min(oy + fitted.shape[0], round(y0) + bh, height),
        )
        if cx1 <= cx0 or cy1 <= cy0:
            return None
        canvas[cy0:cy1, cx0:cx1] = (
            fitted[cy0 - oy : cy1 - oy, cx0 - ox : cx1 - ox, :4]
            if fitted.shape[2] == 4
            else np.dstack(
                [
                    fitted[cy0 - oy : cy1 - oy, cx0 - ox : cx1 - ox, :3],
                    np.ones((cy1 - cy0, cx1 - cx0), np.float32),
                ]
            )
        )
        return canvas[:, :, :3], canvas[:, :, 3] * opacity
    fill, line = _shape_masks(layer, box, width, height)
    rgb = np.zeros((height, width, 3), np.float32)
    alpha = np.zeros((height, width), np.float32)
    fill_colour = _colour(
        layer.get("fill") if layer.get("shape") != "line" else None,
        float(layer.get("fillOpacity", 1)),
    )
    stroke_colour = _colour(layer.get("stroke") or (layer.get("fill") if layer.get("shape") == "line" else None))
    for colour, mask in ((fill_colour, fill), (stroke_colour, line)):
        if colour is None:
            continue
        cover = mask * colour[3] / 255
        out = cover + alpha * (1 - cover)
        rgb = (np.array(colour[:3], np.float32) / 255 * cover[:, :, None] + rgb * (alpha * (1 - cover))[:, :, None]) / np.maximum(
            out, 1e-6
        )[:, :, None]
        alpha = out
    return rgb, alpha * opacity


def _shadow(alpha: np.ndarray, shadow: dict, height: int) -> np.ndarray:
    angle = math.radians(float(shadow.get("angle", 135)))
    distance = float(shadow.get("distance", 1)) / 100 * height
    moved = cv2.warpAffine(
        alpha,
        np.float32([[1, 0, math.sin(angle) * distance], [0, 1, -math.cos(angle) * distance]]),
        alpha.shape[::-1],
    )
    sigma = float(shadow.get("softness", 1)) / 100 * height
    if sigma > 0.3:
        moved = cv2.GaussianBlur(moved, (0, 0), sigma)
    return moved * float(shadow.get("opacity", 0.5))


def draw(graphic: dict, width: int, height: int, picture=None) -> np.ndarray:
    """The graphic as one frame-sized RGBA picture (uint8, straight alpha), layers in order, the first at the back.
    `picture(media_id)` gives an image layer's pixels."""
    boxes = layout(graphic, width, height)
    canvas = np.zeros((height, width, 4), np.float32)
    for layer in graphic["layers"]:
        if layer.get("hidden"):
            continue
        drawn = _layer_picture(layer, boxes[layer["id"]], width, height, picture)
        if drawn is None:
            continue
        rgb, alpha = drawn
        if layer.get("shadow"):
            shade = _colour(layer["shadow"].get("color", "#000000"))
            _over(
                canvas,
                np.broadcast_to(np.array(shade[:3], np.float32) / 255, rgb.shape),
                _shadow(alpha, layer["shadow"], height),
            )
        _over(canvas, rgb, alpha)
    return np.round(np.clip(canvas, 0, 1) * 255).astype(np.uint8)


def set_values(graphic: dict, values: dict) -> dict:
    """A graphic with the given controls set ({control id: value}), checked; the graphic given is not changed."""
    out = copy.deepcopy(graphic)
    controls = {control["id"]: control for control in out.get("controls") or []}
    layers = {layer["id"]: layer for layer in out["layers"]}
    for key, value in values.items():
        control = controls.get(key)
        if control is None:
            raise ValueError(f"The graphic has no control {key}; its controls: {', '.join(controls) or 'none'}")
        layers[control["layer"]][control["prop"]] = value
    check_graphic(out)
    return out


def _bar_layers(accent: str) -> list[dict]:
    return [
        {
            "id": "bar",
            "type": "shape",
            "shape": "rect",
            "fill": "#101418",
            "fillOpacity": 0.86,
            "radius": 0.6,
            "pin": {"to": ["name", "title"], "padX": 2.2, "padY": 1.6},
        },
        {
            "id": "accent",
            "type": "shape",
            "shape": "rect",
            "fill": accent,
            "x": 4.6,
            "w": 0.5,
            "pin": {"to": "bar", "axes": "y"},
        },
    ]


BUILT_IN = [
    {
        "id": "lower-third",
        "name": "Lower third",
        "graphic": {
            "layers": [
                *_bar_layers("#ffc83d"),
                {
                    "id": "name",
                    "type": "text",
                    "content": "Alex Morgan",
                    "x": 7,
                    "y": 73,
                    "size": 5.2,
                    "weight": 800,
                    "color": "#ffffff",
                },
                {
                    "id": "title",
                    "type": "text",
                    "content": "Director of Photography",
                    "x": 7,
                    "y": 80.5,
                    "size": 3.2,
                    "weight": 500,
                    "color": "#c9ced6",
                },
            ],
            "controls": [
                {"id": "name", "label": "Name", "layer": "name", "prop": "content"},
                {"id": "title", "label": "Title", "layer": "title", "prop": "content"},
                {"id": "bar", "label": "Bar colour", "layer": "bar", "prop": "fill"},
                {
                    "id": "accent",
                    "label": "Accent colour",
                    "layer": "accent",
                    "prop": "fill",
                },
                {
                    "id": "text",
                    "label": "Name colour",
                    "layer": "name",
                    "prop": "color",
                },
            ],
        },
    },
    {
        "id": "headline",
        "name": "Headline",
        "graphic": {
            "layers": [
                {
                    "id": "head",
                    "type": "text",
                    "content": "THE LONG ROAD HOME",
                    "x": 50,
                    "y": 40,
                    "size": 9,
                    "weight": 900,
                    "align": "center",
                    "color": "#ffffff",
                    "shadow": {"opacity": 0.5, "distance": 0.6, "softness": 1.2},
                },
                {
                    "id": "rule",
                    "type": "shape",
                    "shape": "rect",
                    "fill": "#ff5a5f",
                    "y": 53,
                    "h": 0.8,
                    "pin": {"to": "head", "axes": "x", "padX": -2},
                },
                {
                    "id": "sub",
                    "type": "text",
                    "content": "A film in three parts",
                    "x": 50,
                    "y": 56,
                    "size": 3.6,
                    "weight": 500,
                    "align": "center",
                    "color": "#e6e8ec",
                },
            ],
            "controls": [
                {"id": "head", "label": "Headline", "layer": "head", "prop": "content"},
                {"id": "sub", "label": "Subtitle", "layer": "sub", "prop": "content"},
                {"id": "rule", "label": "Rule colour", "layer": "rule", "prop": "fill"},
            ],
        },
    },
    {
        "id": "callout",
        "name": "Callout",
        "graphic": {
            "layers": [
                {
                    "id": "dot",
                    "type": "shape",
                    "shape": "ellipse",
                    "fill": "#ffc83d",
                    "x": 30,
                    "y": 46,
                    "w": 1.6,
                    "h": 2.85,
                },
                {
                    "id": "leader",
                    "type": "shape",
                    "shape": "path",
                    "points": [[0, 1], [1, 0]],
                    "closed": False,
                    "stroke": "#ffc83d",
                    "strokeWidth": 0.35,
                    "x": 30.8,
                    "y": 38.4,
                    "w": 9.5,
                    "h": 9,
                },
                {
                    "id": "box",
                    "type": "shape",
                    "shape": "rect",
                    "fill": "#0d0e12",
                    "fillOpacity": 0.8,
                    "stroke": "#ffc83d",
                    "strokeWidth": 0.3,
                    "radius": 1.2,
                    "pin": {"to": "note", "padX": 1.6, "padY": 1.2},
                },
                {
                    "id": "note",
                    "type": "text",
                    "content": "New feature",
                    "x": 41,
                    "y": 34,
                    "size": 4,
                    "weight": 700,
                    "color": "#ffffff",
                },
            ],
            "controls": [
                {"id": "note", "label": "Text", "layer": "note", "prop": "content"},
                {
                    "id": "colour",
                    "label": "Outline colour",
                    "layer": "box",
                    "prop": "stroke",
                },
                {"id": "dotX", "label": "Point across", "layer": "dot", "prop": "x"},
            ],
        },
    },
    {
        "id": "badge",
        "name": "Badge",
        "graphic": {
            "layers": [
                {
                    "id": "pill",
                    "type": "shape",
                    "shape": "rect",
                    "fill": "#e5282e",
                    "radius": 50,
                    "pin": {"to": "label", "padX": 1.8, "padY": 0.9},
                },
                {
                    "id": "label",
                    "type": "text",
                    "content": "LIVE",
                    "x": 6,
                    "y": 6,
                    "size": 3.6,
                    "weight": 800,
                    "color": "#ffffff",
                },
            ],
            "controls": [
                {"id": "label", "label": "Label", "layer": "label", "prop": "content"},
                {
                    "id": "colour",
                    "label": "Badge colour",
                    "layer": "pill",
                    "prop": "fill",
                },
            ],
        },
    },
]


def _saved() -> list[dict]:
    out = []
    if TEMPLATE_DIR.is_dir():
        for path in sorted(TEMPLATE_DIR.glob("*.json")):
            try:
                item = json.loads(path.read_text())
                check_graphic(item["graphic"])
            except (ValueError, KeyError, TypeError, OSError):
                continue
            out.append({"id": item["id"], "name": item["name"], "graphic": item["graphic"]})
    return out


def templates() -> list[dict]:
    return [{**item, "builtIn": True} for item in BUILT_IN] + [{**item, "builtIn": False} for item in _saved()]


def template(template_id: str) -> dict | None:
    return next((item for item in templates() if item["id"] == template_id), None)


def from_template(template_id: str) -> dict:
    """A fresh copy of a template's graphic, marked with the template it came from."""
    item = template(template_id)
    if item is None:
        raise ValueError(f"No graphics template {template_id}")
    graphic = copy.deepcopy(item["graphic"])
    graphic["template"] = template_id
    graphic["name"] = item["name"]
    return graphic


def save_template(name: str, graphic: dict) -> dict:
    name = str(name or "").strip()[:80]
    if not name:
        raise ValueError("A template needs a name")
    graphic = copy.deepcopy(graphic)
    graphic.pop("template", None)
    graphic["name"] = name
    check_graphic(graphic)
    record = {
        "format": FORMAT,
        "version": 1,
        "id": "own-" + uuid.uuid4().hex[:12],
        "name": name,
        "graphic": graphic,
    }
    with _lock:
        TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)
        path = TEMPLATE_DIR / f"{record['id']}.json"
        staged = path.with_suffix(".tmp")
        staged.write_text(json.dumps(record, indent=1))
        staged.replace(path)
    return {"id": record["id"], "name": name, "builtIn": False, "graphic": graphic}


def delete_template(template_id: str) -> None:
    if not re.fullmatch(r"own-[0-9a-f]{12}", template_id):
        raise ValueError("Only your own graphics templates can be deleted")
    path: Path = TEMPLATE_DIR / f"{template_id}.json"
    if not path.is_file():
        raise ValueError(f"No graphics template {template_id}")
    path.unlink()


@router.get("/templates")
def list_templates() -> dict:
    from .catalogue import PREVIEW_VERSION

    return {"templates": templates(), "previewVersion": PREVIEW_VERSION}


@router.post("/templates", status_code=201)
def post_template(body: dict) -> dict:
    try:
        return save_template(str(body.get("name", "")), body.get("graphic"))
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@router.delete("/templates/{template_id}")
def remove_template(template_id: str) -> dict:
    try:
        delete_template(template_id)
    except ValueError as error:
        raise HTTPException(404, str(error)) from error
    return {"ok": True}
