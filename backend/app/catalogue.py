import contextlib
import hashlib
import json
import sys
from pathlib import Path

from fastapi import APIRouter

router = APIRouter(prefix="/api/catalogue", tags=["catalogue"])

GRADES = {
    "neutral": {},
    "exposure": {"exposure": 0.5},
    "contrast": {"contrast": 1.4},
    "saturation": {"saturation": 1.5},
    "monochrome": {"saturation": 0},
    "warmth": {"temperature": 0.22},
    "cooling": {"temperature": -0.22},
    "sepia": {"sepia": 0.85},
    "faded": {"contrast": 0.8, "lift": 0.1, "saturation": 0.75},
    "silver": {"saturation": 0, "contrast": 1.3, "lift": 0.02},
    "copper": {"temperature": 0.3, "saturation": 0.8, "contrast": 1.15},
    "cyan-shadows": {"shadows_r": -0.1, "shadows_b": 0.13, "contrast": 1.1},
    "amber-highlights": {"highlights_r": 0.13, "highlights_b": -0.1},
    "teal-amber": {"shadows_r": -0.12, "shadows_b": 0.1, "highlights_r": 0.12, "highlights_b": -0.08},
    "rose": {"tint": 0.14, "lift": 0.04},
    "forest": {"tint": -0.13, "saturation": 0.8},
    "midnight": {"exposure": -0.7, "temperature": -0.18, "contrast": 1.2},
    "sunrise": {"temperature": 0.25, "tint": 0.06, "exposure": 0.25},
    "bleach": {"saturation": 0.3, "contrast": 1.65},
    "pastel": {"saturation": 0.65, "contrast": 0.8, "lift": 0.08},
    "punch": {"saturation": 1.3, "contrast": 1.4},
    "low-key": {"exposure": -0.4, "contrast": 1.4},
    "high-key": {"exposure": 0.6, "contrast": 0.85},
    "matte": {"lift": 0.12, "contrast": 0.9},
    "emerald": {"tint": -0.16, "temperature": -0.08, "contrast": 1.2},
    "lavender": {"tint": 0.13, "temperature": -0.12, "saturation": 0.75},
    "sand": {"temperature": 0.17, "saturation": 0.65, "lift": 0.03},
    "arctic": {"temperature": -0.3, "exposure": 0.2, "saturation": 0.6},
    "autumn": {"temperature": 0.24, "saturation": 1.2, "contrast": 1.1},
    "noir": {"saturation": 0, "contrast": 1.8, "exposure": -0.3},
    "paper": {"saturation": 0.15, "temperature": 0.1, "contrast": 0.75, "lift": 0.12},
    "split-purple": {"shadows_r": 0.13, "shadows_b": 0.16, "highlights_g": 0.07},
    "split-green": {"shadows_g": 0.12, "highlights_r": 0.12},
    "red-lift": {"shadows_r": 0.15},
    "blue-lift": {"shadows_b": 0.15},
    "green-lift": {"shadows_g": 0.12},
    "highlight-rolloff": {"gamma": 0.8, "contrast": 0.9},
    "shadow-detail": {"gamma": 0.7, "lift": 0.025},
    "vibrance": {"vibrance": 0.6},
    "soft-contrast": {"contrast": 0.82},
    "crisp-mids": {"contrast": 1.25, "gamma": 0.9},
    "lift-blacks": {"shadows_r": 0.2, "shadows_g": 0.2, "shadows_b": 0.2},
    "crush-blacks": {"lift": -0.05, "contrast": 1.1},
    "half-stop-down": {"exposure": -0.5},
    "desaturate": {"saturation": 0.55},
    "brighten-mids": {"gamma": 0.85},
    "cross-process": {"shadows_b": 0.12, "highlights_r": 0.08, "highlights_g": 0.1, "contrast": 1.2, "saturation": 1.15},
    "push-process": {"contrast": 1.35, "saturation": 1.1, "exposure": 0.15, "lift": -0.02},
    "pull-process": {"contrast": 0.8, "saturation": 0.85, "lift": 0.05, "exposure": -0.1},
    "expired-stock": {
        "temperature": 0.1,
        "tint": -0.06,
        "lift": 0.1,
        "saturation": 0.75,
        "shadows_g": 0.14,
        "highlights_r": 0.08,
        "contrast": 0.85,
    },
    "tintype": {"saturation": 0, "sepia": 0.45, "contrast": 1.35, "exposure": -0.15},
    "cyanotype": {"saturation": 0, "temperature": -0.35, "tint": -0.05, "contrast": 1.1, "lift": 0.03},
    "night-print": {"exposure": -0.35, "contrast": 1.25, "temperature": -0.1, "saturation": 0.8},
    "tungsten": {"temperature": 0.38, "tint": -0.03, "contrast": 1.05},
    "candlelit": {"temperature": 0.3, "exposure": -0.25, "contrast": 1.15, "saturation": 1.1},
    "honey-glow": {"temperature": 0.18, "highlights_r": 0.06, "highlights_g": 0.04, "lift": 0.04},
    "terracotta": {"temperature": 0.3, "tint": 0.14, "saturation": 1.2, "shadows_r": 0.08, "contrast": 1.08},
    "peach-lift": {"temperature": 0.12, "tint": 0.07, "lift": 0.06, "contrast": 0.92},
    "late-sun": {"temperature": 0.36, "exposure": 0.15, "highlights_r": 0.1, "highlights_g": 0.06, "saturation": 1.15, "contrast": 1.15},
    "rust-shadows": {"shadows_r": 0.22, "shadows_g": 0.09, "contrast": 1.12, "temperature": 0.04},
    "overcast": {"temperature": -0.12, "saturation": 0.75, "contrast": 0.88, "lift": 0.03},
    "steel-blue": {"temperature": -0.22, "saturation": 0.7, "contrast": 1.2},
    "moonlit": {"temperature": -0.25, "exposure": -0.45, "saturation": 0.55, "lift": 0.02},
    "mint-air": {"tint": -0.2, "temperature": -0.08, "lift": 0.03, "saturation": 0.9},
    "deep-water": {"temperature": -0.28, "tint": -0.06, "exposure": -0.2, "shadows_b": 0.1},
    "frost-highlights": {"highlights_b": 0.2, "highlights_g": 0.08, "temperature": -0.1, "exposure": 0.12},
    "slate-shade": {"shadows_b": 0.16, "shadows_g": 0.06, "saturation": 0.6, "contrast": 1.12, "lift": 0.04, "temperature": -0.05},
    "red-cyan": {"shadows_r": 0.22, "highlights_g": 0.12, "highlights_b": 0.18},
    "pine-sky": {"shadows_g": 0.2, "shadows_b": 0.04, "highlights_b": 0.2, "highlights_g": 0.04},
    "navy-blush": {"shadows_b": 0.24, "highlights_r": 0.18, "highlights_b": 0.08},
    "violet-gold": {"shadows_r": 0.14, "shadows_b": 0.22, "highlights_r": 0.16, "highlights_g": 0.14},
    "teal-magenta": {"shadows_g": 0.16, "shadows_b": 0.16, "highlights_r": 0.16, "highlights_b": 0.16},
    "cocoa-cream": {
        "shadows_r": 0.18,
        "shadows_g": 0.1,
        "highlights_r": 0.08,
        "highlights_g": 0.08,
        "highlights_b": 0.06,
        "saturation": 0.45,
        "contrast": 0.95,
    },
    "muted-split": {"saturation": 0.2, "shadows_b": 0.18, "highlights_r": 0.16, "highlights_g": 0.1},
}

VIDEO_EFFECTS = [
    "deflicker",
    "denoise-picture",
    "colour-match",
    "gaussian",
    "box",
    "directional-blur",
    "radial-blur",
    "sharpen",
    "edge",
    "emboss",
    "invert",
    "posterize",
    "threshold",
    "solarize",
    "pixelate",
    "vignette",
    "grain",
    "glow",
    "chromatic",
    "fisheye",
    "wave",
    "mirror",
    "kaleidoscope",
    "scanlines",
    "interference",
    "cartoon",
    "pencil",
    "rain",
    "dust",
    "camera-shake",
    "tilt-shift",
    "spin-blur",
    "lens-blur",
    "median-soften",
    "soft-focus",
    "diagonal-blur",
    "ghost-trail",
    "halftone",
    "duotone",
    "paint-wash",
    "thermal",
    "night-vision",
    "ink-outline",
    "crosshatch",
    "swirl",
    "ripple",
    "pinch",
    "slice-glitch",
    "tile-repeat",
    "polar-wrap",
    "heat-haze",
    "film-scratches",
    "light-leak",
    "aperture-grille",
    "paper-texture",
    "snowfall",
    "bokeh-spots",
    "chroma-noise",
    "oil-paint",
    "hex-pixelate",
    "neon-edges",
    "pop-art-grid",
    "stained-glass",
    "infrared",
    "clarity",
    "dehaze",
    "skin-smooth",
    "block-glitch",
    "anaglyph",
    "led-wall",
    "bayer-dither",
    "fog",
    "sparkles",
    "vhs-tape",
    "crt-screen",
    "lens-flare",
    "drop-shadow",
    "crop-edges",
    "timecode",
    "clip-name",
    "text-burn",
]

# Effects that change a layer's alpha or draw on it: the shadow is cast in the frame by the renderer, the crop clears
# the edges, and the burn-ins write text the renderer hands them (the time, the clip's name, the entry's own text).
ALPHA_EFFECTS = {"crop-edges"}
BURN_INS = {"timecode", "clip-name", "text-burn"}
CANVAS_EFFECTS = {"drop-shadow"}
LAYER_EFFECTS = ALPHA_EFFECTS | BURN_INS | CANVAS_EFFECTS

AUDIO_CHAINS = {
    "pitch_up": "aresample=48000,asetrate=60000,aresample=48000,atempo=0.8",
    "pitch_down": "aresample=48000,asetrate=38400,aresample=48000,atempo=1.25",
    "echo": "aecho=0.8:0.7:100|220:0.4|0.2",
    "radio": "highpass=f=400,lowpass=f=2600,acompressor=threshold=0.12:ratio=4",
    "denoise": "afftdn=nf=-25",
    "voice-clean": "highpass=f=90,afftdn=nf=-25,acompressor=threshold=0.12:ratio=3,alimiter",
    "bass": "bass=g=8:f=120",
    "treble": "treble=g=6:f=3500",
    "telephone": "highpass=f=700,lowpass=f=2000",
    "room": "aecho=0.8:0.7:25|47|71:0.25|0.16|0.1",
    "hall": "aecho=0.8:0.7:90|170|290|410:0.4|0.28|0.18|0.1",
    "cathedral": "aecho=0.8:0.7:190|370|590|830:0.5|0.38|0.27|0.17",
    "plate": "aecho=0.8:0.7:41|73|113|167:0.4|0.3|0.2|0.1",
    "robot": "afftfilt=real='hypot(re,im)':imag='0':win_size=512:overlap=0.75",
    "tremolo": "tremolo=f=6:d=0.7",
    "vibrato": "vibrato=f=5:d=0.6",
    "distortion": "asoftclip=type=tanh:threshold=0.35:output=0.8",
    "compress": "acompressor=threshold=0.12:ratio=4:attack=10:release=150",
    "normalize": "loudnorm=I=-16:TP=-1.5:LRA=11",
    "de-ess": "deesser=i=0.5:m=0.5:f=0.5",
    "octave-up": "aresample=48000,asetrate=96000,aresample=48000,atempo=0.5",
    "octave-down": "aresample=48000,asetrate=24000,aresample=48000,atempo=2.0",
    "double-voice": "chorus=0.6:0.9:50|60:0.4|0.32:0.25|0.4:2|2.3",
    "jet-flange": "flanger=delay=2:depth=4:regen=40:speed=0.4",
    "swirl-phase": "aphaser=in_gain=0.6:out_gain=0.8:delay=3:decay=0.5:speed=0.6",
    "bullhorn": "highpass=f=600,lowpass=f=3200,acompressor=threshold=0.08:ratio=6,asoftclip=type=atan:threshold=0.5",
    "two-way-radio": "highpass=f=500,lowpass=f=2800,acrusher=bits=8:mode=log:aa=1,acompressor=threshold=0.1:ratio=5",
    "warm-lows": "lowshelf=g=5:f=180,highshelf=g=-2:f=6000",
    "presence-lift": "equalizer=f=3000:t=q:w=1.2:g=5",
    "mid-scoop": "equalizer=f=800:t=q:w=0.8:g=-7",
    "bit-crush": "volume=0.125,aformat=sample_fmts=u8,aformat=sample_fmts=flt,volume=8",
    "tape-warmth": "asoftclip=type=sin:threshold=0.7,lowpass=f=12000",
    "crisp-detail": "crystalizer=i=2",
    "lofi-band": "highpass=f=150,lowpass=f=3500,acrusher=bits=10:mode=log:aa=1",
    "slapback": "aecho=0.8:0.6:120:0.45",
    "wide-stage": "haas=left_delay=2.05:right_delay=10",
    "stereo-bloom": "stereowiden=delay=20:feedback=0.3:crossfeed=0.3:drymix=0.8",
    "long-tail": "aecho=0.8:0.8:400|800|1200:0.5|0.35|0.2",
    "tunnel": "aecho=0.8:0.85:60|120|180|240:0.6|0.45|0.3|0.2,lowpass=f=5000",
    "small-booth": "aecho=0.8:0.6:8|14|21:0.3|0.2|0.1,lowpass=f=6000",
    "far-away": "highpass=f=200,lowpass=f=2500,aecho=0.8:0.6:180|340:0.35|0.25,volume=0.6",
    "noise-gate": "agate=threshold=0.1:ratio=6:attack=5:release=120:range=0.05",
    "hiss-cut": "lowpass=f=9000,afftdn=nf=-30:nt=w",
    "hum-remover": "bandreject=f=50:width_type=q:w=4,bandreject=f=60:width_type=q:w=4,bandreject=f=100:width_type=q:w=4,bandreject=f=120:width_type=q:w=4",
    "rumble-cut": "highpass=f=80:poles=2",
    "level-rider": "dynaudnorm=f=100:g=5:p=0.9:m=8",
    "peak-limiter": "alimiter=limit=0.8:attack=5:release=50",
    "deep-denoise": "afftdn=nf=-35:nr=20:tn=1",
    # Built from their parameters by audio_chain; each entry here is the chain at the defaults.
    "parametric-eq": "anull",
    "compressor": "acompressor",
    "limiter": "alimiter",
    "gate": "agate",
    "multiband-compressor": "anull",
    "delay": "aecho",
}

TRANSITIONS = [
    "crossfade",
    "dip",
    "wipe-left",
    "wipe-right",
    "wipe-up",
    "wipe-down",
    "slide-left",
    "slide-right",
    "zoom",
    "iris",
    "dissolve",
    "push-up",
    "push-down",
    "cover-left",
    "cover-up",
    "clock-wipe",
    "blinds",
    "diagonal-wipe",
    "pixel-dissolve",
    "blur-fade",
    "spin",
    "diamond",
    "barn-door",
]

EFFECT_GROUPS = {
    "Blur": [
        "gaussian",
        "box",
        "directional-blur",
        "radial-blur",
        "glow",
        "tilt-shift",
        "spin-blur",
        "lens-blur",
        "median-soften",
        "soft-focus",
        "diagonal-blur",
        "ghost-trail",
    ],
    "Stylize": [
        "sharpen",
        "edge",
        "emboss",
        "posterize",
        "threshold",
        "solarize",
        "invert",
        "cartoon",
        "pencil",
        "halftone",
        "duotone",
        "paint-wash",
        "thermal",
        "night-vision",
        "ink-outline",
        "crosshatch",
        "oil-paint",
        "hex-pixelate",
        "neon-edges",
        "pop-art-grid",
        "stained-glass",
        "infrared",
        "clarity",
        "dehaze",
        "skin-smooth",
    ],
    "Distort": [
        "pixelate",
        "chromatic",
        "fisheye",
        "wave",
        "mirror",
        "kaleidoscope",
        "camera-shake",
        "swirl",
        "ripple",
        "pinch",
        "slice-glitch",
        "tile-repeat",
        "polar-wrap",
        "heat-haze",
        "block-glitch",
        "anaglyph",
    ],
    "Texture": [
        "vignette",
        "grain",
        "scanlines",
        "interference",
        "rain",
        "dust",
        "film-scratches",
        "light-leak",
        "aperture-grille",
        "paper-texture",
        "snowfall",
        "bokeh-spots",
        "chroma-noise",
        "led-wall",
        "bayer-dither",
        "fog",
        "sparkles",
        "vhs-tape",
        "crt-screen",
        "lens-flare",
    ],
    "Layer": ["drop-shadow", "crop-edges"],
    "Burn-in": ["timecode", "clip-name", "text-burn"],
}
VIDEO_GROUPS_EXTRA = {"Repair": ["deflicker", "denoise-picture", "colour-match", "stabilise"]}

FILTER_GROUPS = {
    "Adjust": [
        "exposure",
        "contrast",
        "saturation",
        "vibrance",
        "highlight-rolloff",
        "shadow-detail",
        "low-key",
        "high-key",
        "soft-contrast",
        "crisp-mids",
        "lift-blacks",
        "crush-blacks",
        "half-stop-down",
        "desaturate",
        "brighten-mids",
    ],
    "Film": [
        "faded",
        "matte",
        "pastel",
        "paper",
        "bleach",
        "punch",
        "silver",
        "noir",
        "monochrome",
        "sepia",
        "cross-process",
        "push-process",
        "pull-process",
        "expired-stock",
        "tintype",
        "cyanotype",
        "night-print",
    ],
    "Warm": [
        "warmth",
        "copper",
        "amber-highlights",
        "sunrise",
        "autumn",
        "sand",
        "rose",
        "red-lift",
        "tungsten",
        "candlelit",
        "honey-glow",
        "terracotta",
        "peach-lift",
        "late-sun",
        "rust-shadows",
    ],
    "Cool": [
        "cooling",
        "cyan-shadows",
        "midnight",
        "arctic",
        "emerald",
        "forest",
        "lavender",
        "blue-lift",
        "green-lift",
        "overcast",
        "steel-blue",
        "moonlit",
        "mint-air",
        "deep-water",
        "frost-highlights",
        "slate-shade",
    ],
    "Split": [
        "teal-amber",
        "split-purple",
        "split-green",
        "red-cyan",
        "pine-sky",
        "navy-blush",
        "violet-gold",
        "teal-magenta",
        "cocoa-cream",
        "muted-split",
    ],
}
AUDIO_GROUPS = {
    "Voice": [
        "pitch_up",
        "pitch_down",
        "robot",
        "telephone",
        "radio",
        "vibrato",
        "tremolo",
        "octave-up",
        "octave-down",
        "double-voice",
        "jet-flange",
        "swirl-phase",
        "bullhorn",
        "two-way-radio",
    ],
    "Tone": [
        "bass",
        "treble",
        "distortion",
        "warm-lows",
        "presence-lift",
        "mid-scoop",
        "bit-crush",
        "tape-warmth",
        "crisp-detail",
        "lofi-band",
    ],
    "Space": [
        "echo",
        "room",
        "hall",
        "cathedral",
        "plate",
        "slapback",
        "wide-stage",
        "stereo-bloom",
        "long-tail",
        "tunnel",
        "small-booth",
        "far-away",
    ],
    "Clean": [
        "denoise",
        "voice-clean",
        "de-ess",
        "compress",
        "normalize",
        "noise-gate",
        "hiss-cut",
        "hum-remover",
        "rumble-cut",
        "level-rider",
        "peak-limiter",
        "deep-denoise",
    ],
    "Mix": ["parametric-eq", "compressor", "limiter", "gate", "multiband-compressor", "delay"],
}


def group_of(key: str, groups: dict) -> str:
    return next((name for name, keys in groups.items() if key in keys), "Other")


# One spec per parameter key the pixel pipeline reads. A catalogue entry's
# declarations derive from its defaults: the key names the spec, the entry's
# own value is the default. The renderer clamps incoming values to these.
PARAM_SPECS = {
    "exposure": {"min": -2.0, "max": 2.0, "step": 0.01, "unit": "stops", "group": "tone"},
    "contrast": {"min": 0.2, "max": 3.0, "step": 0.01, "unit": "x", "group": "tone"},
    "gamma": {"min": 0.2, "max": 3.0, "step": 0.01, "unit": "", "group": "tone"},
    "lift": {"min": -0.25, "max": 0.25, "step": 0.005, "unit": "", "group": "tone"},
    "saturation": {"min": 0.0, "max": 3.0, "step": 0.01, "unit": "x", "group": "color"},
    "vibrance": {"min": -1.0, "max": 1.0, "step": 0.01, "unit": "", "group": "color"},
    "temperature": {"min": -0.5, "max": 0.5, "step": 0.005, "unit": "", "group": "color"},
    "tint": {"min": -0.5, "max": 0.5, "step": 0.005, "unit": "", "group": "color"},
    "sepia": {"min": 0.0, "max": 1.0, "step": 0.01, "unit": "", "group": "color"},
    "shadows_r": {"min": -0.3, "max": 0.3, "step": 0.005, "unit": "", "group": "wheels"},
    "shadows_g": {"min": -0.3, "max": 0.3, "step": 0.005, "unit": "", "group": "wheels"},
    "shadows_b": {"min": -0.3, "max": 0.3, "step": 0.005, "unit": "", "group": "wheels"},
    "highlights_r": {"min": -0.3, "max": 0.3, "step": 0.005, "unit": "", "group": "wheels"},
    "highlights_g": {"min": -0.3, "max": 0.3, "step": 0.005, "unit": "", "group": "wheels"},
    "highlights_b": {"min": -0.3, "max": 0.3, "step": 0.005, "unit": "", "group": "wheels"},
    "radius": {"min": 1.0, "max": 24.0, "step": 1.0, "unit": "px", "group": "shape"},
    "size": {"min": 2.0, "max": 64.0, "step": 1.0, "unit": "px", "group": "shape"},
    "levels": {"min": 2.0, "max": 16.0, "step": 1.0, "unit": "", "group": "shape"},
    "threshold": {"min": 0.0, "max": 1.0, "step": 0.01, "unit": "", "group": "shape"},
    "strength": {"min": 0.0, "max": 1.0, "step": 0.01, "unit": "", "group": "shape"},
    "intensity": {"min": 0.0, "max": 3.0, "step": 0.01, "unit": "x", "group": "shape"},
    "segments": {"min": 2.0, "max": 16.0, "step": 1.0, "unit": "", "group": "shape"},
    "spacing": {"min": 2.0, "max": 24.0, "step": 1.0, "unit": "px", "group": "shape"},
    "twist": {"min": -6.0, "max": 6.0, "step": 0.05, "unit": "", "group": "shape"},
    "tiles": {"min": 1.0, "max": 8.0, "step": 1.0, "unit": "", "group": "shape"},
    "density": {"min": 0.0, "max": 3.0, "step": 0.05, "unit": "x", "group": "shape"},
    "scale": {"min": 0.25, "max": 4.0, "step": 0.05, "unit": "x", "group": "shape"},
    "curvature": {"min": 0.0, "max": 0.4, "step": 0.01, "unit": "", "group": "shape"},
    "x": {"min": 0.0, "max": 1.0, "step": 0.01, "unit": "", "group": "shape"},
    "y": {"min": 0.0, "max": 1.0, "step": 0.01, "unit": "", "group": "shape"},
    # Measured against the frame's height, not in pixels, so they need no scaling between a preview and its export.
    "distance": {"min": 0.0, "max": 20.0, "step": 0.1, "unit": "%", "group": "shape"},
    "angle": {"min": -180.0, "max": 180.0, "step": 1.0, "unit": "deg", "group": "shape"},
    "softness": {"min": 0.0, "max": 10.0, "step": 0.1, "unit": "%", "group": "shape"},
    "opacity": {"min": 0.0, "max": 1.0, "step": 0.01, "unit": "", "group": "shape"},
    "left": {"min": 0.0, "max": 45.0, "step": 0.5, "unit": "%", "group": "shape"},
    "top": {"min": 0.0, "max": 45.0, "step": 0.5, "unit": "%", "group": "shape"},
    "right": {"min": 0.0, "max": 45.0, "step": 0.5, "unit": "%", "group": "shape"},
    "bottom": {"min": 0.0, "max": 45.0, "step": 0.5, "unit": "%", "group": "shape"},
    "feather": {"min": 0.0, "max": 20.0, "step": 0.1, "unit": "%", "group": "shape"},
    "textSize": {"min": 2.0, "max": 20.0, "step": 0.5, "unit": "%", "group": "shape"},
    "backdrop": {"min": 0.0, "max": 1.0, "step": 0.01, "unit": "", "group": "shape"},
}

# What a parameter means for one effect, where its general name would say less:
# Pixelate's size is its pixel size, Halftone's its dot size.
PARAM_LABELS = {
    "pixelate": {"size": "pixelSize"},
    "bayer-dither": {"size": "pixelSize"},
    "hex-pixelate": {"size": "cellSize"},
    "stained-glass": {"size": "cellSize"},
    "led-wall": {"size": "ledSize"},
    "halftone": {"size": "dotSize"},
    "oil-paint": {"size": "brushSize"},
    "chromatic": {"size": "offset"},
    "anaglyph": {"size": "offset"},
    "crosshatch": {"size": "spacing"},
    "ink-outline": {"size": "lineDetail"},
    "night-vision": {"strength": "noise"},
}


def declare(defaults: dict, effect: str = "") -> list[dict]:
    """The parameter declarations for one catalogue entry, from its defaults."""
    out = []
    for key, value in defaults.items():
        spec = PARAM_SPECS[key]
        out.append(
            {
                "key": key,
                "labelKey": "param." + PARAM_LABELS.get(effect, {}).get(key, key),
                "min": spec["min"],
                "max": spec["max"],
                "default": value,
                "step": spec["step"],
                "unit": spec["unit"],
                "group": spec["group"],
            }
        )
    return out


def clamp_params(params: dict) -> dict:
    """Incoming parameter values held to their declared ranges; unknown keys dropped."""
    out = {}
    for key, value in (params or {}).items():
        if key in ("refMean", "refStd") and isinstance(value, (list, tuple)) and len(value) == 3:
            # colour-match's reference, three numbers a channel measured from the frame the user picked; dropped
            # as "not a number" it left the effect doing nothing on either path
            with contextlib.suppress(TypeError, ValueError):
                out[key] = [min(1.0, max(0.0, float(v))) for v in value]
            continue
        spec = PARAM_SPECS.get(key)
        if spec is None or not isinstance(value, (int, float)):
            continue
        out[key] = min(spec["max"], max(spec["min"], float(value)))
    return out


NAMES = {
    "led-wall": "LED Wall",
    "vhs-tape": "VHS Tape",
    "bayer-dither": "Retro Dither",
    "crt-screen": "CRT Screen",
    "anaglyph": "Anaglyph 3D",
    "skin-smooth": "Skin Smoothing",
    "parametric-eq": "Parametric EQ",
    "multiband-compressor": "Multiband Compressor",
    "crop-edges": "Crop",
    "timecode": "Timecode",
    "clip-name": "Clip Name",
    "text-burn": "Text Burn-in",
    "gaussian": "Gaussian Blur",
    "box": "Box Blur",
    "edge": "Edge Detect",
    "chromatic": "Chromatic Aberration",
    "grain": "Film Grain",
    "interference": "Signal Interference",
    "pencil": "Pencil Sketch",
    "de-ess": "De-ess",
    "silver": "Halide Mono",
    "copper": "Burnished",
    "rose": "Blush Lift",
    "forest": "Moss Tint",
    "midnight": "Nightfall",
    "sunrise": "First Light",
    "bleach": "Skip Bleach",
    "pastel": "Chalk Soft",
    "punch": "Hard Snap",
    "emerald": "Jade Contrast",
    "lavender": "Lilac Haze",
    "sand": "Dune Wash",
    "arctic": "Glacier Bright",
    "autumn": "Harvest",
    "noir": "Ink Shadow",
    "paper": "Newsprint",
}


def label(key: str) -> str:
    return NAMES.get(key) or key.replace("-", " ").replace("_", " ").title()


def _preview_version() -> str:
    try:
        source = b"".join(
            Path(__file__).with_name(name).read_bytes()
            for name in ("catalogue.py", "effect_previews.py", "pixel_effects.py", "renderer.py", "audio_render.py", "graphics.py")
        )
    except OSError:
        source = str(Path(sys.executable).stat().st_mtime_ns).encode()
    return hashlib.sha1(source, usedforsecurity=False).hexdigest()[:12]


PREVIEW_VERSION = _preview_version()


EFFECT_DEFAULTS = {
    "gaussian": {"radius": 3},
    "box": {"size": 12},
    "directional-blur": {"size": 12},
    "sharpen": {"radius": 3},
    "posterize": {"levels": 5},
    "threshold": {"threshold": 0.5},
    "solarize": {"threshold": 0.5},
    "pixelate": {"size": 12},
    "grain": {"strength": 0.07},
    "glow": {"radius": 3},
    "chromatic": {"size": 12},
    "wave": {"size": 12},
    "interference": {"size": 12},
    "pencil": {"radius": 3},
    "camera-shake": {"size": 12},
    "tilt-shift": {"radius": 3},
    "lens-blur": {"radius": 3},
    "median-soften": {"radius": 3},
    "soft-focus": {"radius": 3},
    "diagonal-blur": {"size": 12},
    "ghost-trail": {"size": 12},
    "halftone": {"size": 12},
    "crosshatch": {"size": 12},
    "ripple": {"size": 12},
    "slice-glitch": {"size": 12},
    "heat-haze": {"size": 12},
    "chroma-noise": {"strength": 0.15},
    "oil-paint": {"size": 9},
    "hex-pixelate": {"size": 14},
    "led-wall": {"size": 10},
    "stained-glass": {"size": 12},
    "bayer-dither": {"size": 8},
    "anaglyph": {"size": 12},
    # Each default is the value the effect used before it was a control, so a
    # clip saved earlier renders exactly as it did.
    "radial-blur": {"intensity": 1},
    "vignette": {"intensity": 1},
    "fisheye": {"intensity": 1},
    "kaleidoscope": {"segments": 6},
    "scanlines": {"spacing": 2, "intensity": 1},
    "cartoon": {"levels": 5},
    "spin-blur": {"intensity": 1},
    "night-vision": {"strength": 0.05},
    "ink-outline": {"size": 9},
    "swirl": {"twist": 2.2},
    "pinch": {"intensity": 1},
    "tile-repeat": {"tiles": 2},
    "film-scratches": {"density": 1},
    "light-leak": {"intensity": 1},
    "aperture-grille": {"intensity": 1},
    "paper-texture": {"intensity": 1},
    "snowfall": {"density": 1, "scale": 1},
    "bokeh-spots": {"density": 1, "scale": 1},
    "vhs-tape": {"intensity": 1},
    "neon-edges": {"intensity": 1},
    "crt-screen": {"curvature": 0.12},
    "block-glitch": {"density": 1},
    "fog": {"density": 1},
    "lens-flare": {"intensity": 1, "x": 0.72, "y": 0.22},
    "sparkles": {"density": 1, "scale": 1},
    "clarity": {"intensity": 1},
    "dehaze": {"intensity": 1},
    "skin-smooth": {"intensity": 1},
    "drop-shadow": {"distance": 2, "angle": 135, "softness": 1.5, "opacity": 0.6},
    "crop-edges": {"left": 0, "top": 0, "right": 0, "bottom": 0, "feather": 0},
    "timecode": {"textSize": 5, "x": 0.5, "y": 0.9, "backdrop": 0.5},
    "clip-name": {"textSize": 5, "x": 0.5, "y": 0.1, "backdrop": 0.5},
    "text-burn": {"textSize": 6, "x": 0.5, "y": 0.5, "backdrop": 0},
}


# Cutout presets for the effects browser: the two cutout models at a range of
# edge settings, and the colour key for green and blue backdrops. The engine's
# cutout shapes its matte as (a - threshold + feather / 2) / feather, so a higher
# threshold keeps less (tight), a lower one more (loose), and feather is the
# width of the soft edge. Names are joined with " · " and translated by part.
_EDGES = [
    ("standard", "", 0.5, 0.1),
    ("soft", "Soft edge", 0.5, 0.35),
    ("hard", "Hard edge", 0.5, 0.02),
    ("tight", "Tight", 0.7, 0.1),
    ("loose", "Loose", 0.3, 0.15),
]
CUTOUT_PRESETS = [
    {
        "id": f"{subject}-{edge}",
        "name": name + (f" · {label}" if label else ""),
        "model": f"{subject}-cutout",
        "threshold": threshold,
        "feather": feather,
    }
    for subject, name in (("person", "Person"), ("object", "Object"))
    for edge, label, threshold, feather in _EDGES
] + [
    {"id": "person-hair", "name": "Person · Hair detail", "model": "person-cutout", "threshold": 0.35, "feather": 0.3},
    {"id": "object-detail", "name": "Object · Fine detail", "model": "object-cutout", "threshold": 0.35, "feather": 0.05},
    {"id": "key-green", "name": "Green screen", "key": {"color": "#00b140", "similarity": 0.3, "blend": 0.08}},
    {"id": "key-blue", "name": "Blue screen", "key": {"color": "#0047bb", "similarity": 0.3, "blend": 0.08}},
]


def package_entries(kind: str) -> list[dict]:
    from .effect_packages import entries

    return [
        {
            "id": e["id"],
            "name": e["name"],
            "category": e.get("category", "Packages"),
            "group": "Looks" if e.get("library") else "Packages",
            "names": e.get("names") or {},
            "parameters": e["parameters"],
            "declarations": e["declarations"],
        }
        for e in entries(kind)
    ]


def plugin_effects() -> list[dict]:
    """2.32.0: the OFX image effects the last plugin scan found, in a Plugins group; each entry carries the plugin an
    effect entry needs. The list is read from the scan's cache: the catalogue never loads a plugin."""
    from .plugin_host import CACHE, listing

    if not CACHE.exists():
        return []
    return [
        {
            "id": p["id"],
            "name": p["name"],
            "category": "Effects",
            "group": "Plugins",
            "parameters": {},
            "declarations": [],
            "plugin": {k: p[k] for k in ("format", "path", "uid", "name")},
        }
        for p in listing()["plugins"]
        if p["kind"] == "video" and p["effect"]
    ]


@router.get("")
def catalogue() -> dict:
    return {
        "video": [
            {
                "id": k,
                "name": label(k),
                "category": "Color",
                "group": group_of(k, FILTER_GROUPS),
                "parameters": GRADES[k],
                "declarations": declare(GRADES[k]),
            }
            for k in GRADES
        ]
        + [
            {
                "id": k,
                "name": label(k),
                "category": "Effects",
                "group": group_of(k, EFFECT_GROUPS),
                "parameters": EFFECT_DEFAULTS.get(k, {}),
                "declarations": declare(EFFECT_DEFAULTS.get(k, {}), k),
            }
            for k in VIDEO_EFFECTS
        ]
        + package_entries("video")
        + plugin_effects(),
        "audio": [
            {
                "id": k,
                "name": label(k),
                "group": group_of(k, AUDIO_GROUPS),
                "parameters": audio_params(k, None),
                "declarations": audio_declarations(k),
            }
            for k in AUDIO_CHAINS
        ]
        + package_entries("audio"),
        "transitions": TRANSITIONS,
        "cutouts": CUTOUT_PRESETS,
        "blendModes": ["Normal", "Multiply", "Screen", "Overlay", "Darken", "Lighten", "Difference", "Add", "Subtract", "Soft Light"],
        "previewVersion": PREVIEW_VERSION,
    }


# K7: declared strength parameters, templated into the chain inside the engine.
# Clients send an id and numbers; filter text never crosses the boundary.
AUDIO_PARAMS: dict[str, dict] = {
    "denoise": {"strength": {"min": 0, "max": 100, "default": 50, "unit": "%"}},
    "deep-denoise": {"strength": {"min": 0, "max": 100, "default": 60, "unit": "%"}},
    "hiss-cut": {"strength": {"min": 0, "max": 100, "default": 50, "unit": "%"}},
    "voice-clean": {"strength": {"min": 0, "max": 100, "default": 50, "unit": "%"}},
    "compress": {"strength": {"min": 0, "max": 100, "default": 50, "unit": "%"}},
    "bass": {"strength": {"min": -100, "max": 100, "default": 50, "unit": "%"}},
    "treble": {"strength": {"min": -100, "max": 100, "default": 50, "unit": "%"}},
}

# Chains that take their strength by template rather than by wet/dry alone.
AUDIO_TEMPLATES: dict[str, str] = {
    "denoise": "afftdn=nf={nf:.1f}",
    "deep-denoise": "afftdn=nf={nf:.1f}:nr={nr:.0f}:tn=1",
    "hiss-cut": "lowpass=f={cut:.0f},afftdn=nf={nf:.1f}:nt=w",
    "voice-clean": "highpass=f=90,afftdn=nf={nf:.1f},acompressor=threshold=0.12:ratio={ratio:.1f},alimiter",
    "compress": "acompressor=threshold={threshold:.3f}:ratio={ratio:.1f}",
    "bass": "bass=g={gain:.1f}",
    "treble": "treble=g={gain:.1f}",
}


def _spec(low: float, high: float, default: float, step: float, unit: str, label: str) -> dict:
    return {"min": low, "max": high, "default": default, "step": step, "unit": unit, "label": label}


# The processors with real controls: every value an engine number, ranges held here, the chain built in the engine.
AUDIO_PARAM_SPECS: dict[str, dict[str, dict]] = {
    "parametric-eq": {
        "lowFreq": _spec(20, 1000, 100, 1, "Hz", "lowFreq"),
        "lowGain": _spec(-24, 24, 0, 0.5, "dB", "lowGain"),
        "mid1Freq": _spec(40, 10000, 500, 1, "Hz", "mid1Freq"),
        "mid1Gain": _spec(-24, 24, 0, 0.5, "dB", "mid1Gain"),
        "mid1Q": _spec(0.1, 10, 1, 0.1, "", "mid1Q"),
        "mid2Freq": _spec(200, 18000, 3000, 1, "Hz", "mid2Freq"),
        "mid2Gain": _spec(-24, 24, 0, 0.5, "dB", "mid2Gain"),
        "mid2Q": _spec(0.1, 10, 1, 0.1, "", "mid2Q"),
        "highFreq": _spec(1000, 20000, 8000, 1, "Hz", "highFreq"),
        "highGain": _spec(-24, 24, 0, 0.5, "dB", "highGain"),
    },
    "compressor": {
        "threshold": _spec(-60, 0, -18, 0.5, "dB", "thresholdDb"),
        "ratio": _spec(1, 20, 4, 0.1, ":1", "ratio"),
        "attack": _spec(0.1, 200, 10, 0.1, "ms", "attack"),
        "release": _spec(10, 2000, 150, 1, "ms", "release"),
        "knee": _spec(1, 8, 2.8, 0.1, "dB", "knee"),
        "makeup": _spec(0, 24, 0, 0.5, "dB", "makeup"),
    },
    "limiter": {
        "input": _spec(0, 24, 0, 0.5, "dB", "inputGain"),
        "ceiling": _spec(-24, 0, -1, 0.1, "dB", "ceiling"),
        "release": _spec(1, 1000, 50, 1, "ms", "release"),
    },
    "gate": {
        "threshold": _spec(-80, 0, -40, 0.5, "dB", "thresholdDb"),
        "range": _spec(-90, 0, -40, 0.5, "dB", "range"),
        "attack": _spec(0.1, 100, 5, 0.1, "ms", "attack"),
        "release": _spec(10, 2000, 150, 1, "ms", "release"),
    },
    "multiband-compressor": {
        "lowCross": _spec(60, 1000, 250, 1, "Hz", "lowCross"),
        "highCross": _spec(1000, 10000, 4000, 1, "Hz", "highCross"),
        "lowThreshold": _spec(-60, 0, -24, 0.5, "dB", "lowThreshold"),
        "midThreshold": _spec(-60, 0, -24, 0.5, "dB", "midThreshold"),
        "highThreshold": _spec(-60, 0, -24, 0.5, "dB", "highThreshold"),
        "ratio": _spec(1, 20, 3, 0.1, ":1", "ratio"),
    },
    "delay": {
        "time": _spec(1, 2000, 250, 1, "ms", "delayTime"),
        "feedback": _spec(0, 0.9, 0.35, 0.01, "", "feedback"),
        "mix": _spec(0, 1, 0.4, 0.01, "", "wet"),
    },
    **{key: {"strength": {**spec["strength"], "step": 1, "label": "strength"}} for key, spec in AUDIO_PARAMS.items()},
}


def audio_params(effect_id: str, params: dict | None) -> dict[str, float]:
    """An audio effect's parameters at their declared defaults, with what was given held to each range."""
    out = {}
    for key, spec in AUDIO_PARAM_SPECS.get(effect_id, {}).items():
        try:
            value = float((params or {}).get(key, spec["default"]))
        except (TypeError, ValueError):
            value = float(spec["default"])
        out[key] = max(float(spec["min"]), min(float(spec["max"]), value))
    return out


def audio_declarations(effect_id: str) -> list[dict]:
    return [
        {
            "key": key,
            "labelKey": "param." + spec["label"],
            "min": spec["min"],
            "max": spec["max"],
            "default": spec["default"],
            "step": spec["step"],
            "unit": spec["unit"],
            "group": "audio",
        }
        for key, spec in AUDIO_PARAM_SPECS.get(effect_id, {}).items()
    ]


def _db(value: float) -> float:
    return 10 ** (value / 20)


def _transfer(threshold: float, ratio: float) -> str:
    """A compander's points: unity below the threshold, then the ratio up to 0 dB in."""
    return f"-90/-90,{threshold:.1f}/{threshold:.1f},0/{threshold - threshold / ratio:.2f}"


def _built_chain(effect_id: str, params: dict | None) -> str | None:
    p = audio_params(effect_id, params)
    if effect_id == "parametric-eq":
        return (
            f"lowshelf=f={p['lowFreq']:.0f}:g={p['lowGain']:.1f},"
            f"equalizer=f={p['mid1Freq']:.0f}:t=q:w={p['mid1Q']:.2f}:g={p['mid1Gain']:.1f},"
            f"equalizer=f={p['mid2Freq']:.0f}:t=q:w={p['mid2Q']:.2f}:g={p['mid2Gain']:.1f},"
            f"highshelf=f={p['highFreq']:.0f}:g={p['highGain']:.1f}"
        )
    if effect_id == "compressor":
        return (
            f"acompressor=threshold={max(0.000976563, _db(p['threshold'])):.6f}:ratio={p['ratio']:.2f}:attack={p['attack']:.2f}"
            f":release={p['release']:.1f}:knee={p['knee']:.2f}:makeup={_db(p['makeup']):.4f}"
        )
    if effect_id == "limiter":
        return (
            f"alimiter=level_in={_db(p['input']):.4f}:limit={max(0.0625, _db(p['ceiling'])):.5f}:attack=5"
            f":release={p['release']:.1f}:level=0"
        )
    if effect_id == "gate":
        return (
            f"agate=threshold={max(0.000001, _db(p['threshold'])):.7f}:range={_db(p['range']):.7f}:ratio=20"
            f":attack={p['attack']:.2f}:release={p['release']:.1f}"
        )
    if effect_id == "multiband-compressor":
        low = p["lowCross"]
        high = max(low * 1.5, p["highCross"])
        bands = [
            f"0.005,0.15 6 {_transfer(p['lowThreshold'], p['ratio'])} {low:.0f}",
            f"0.003,0.1 6 {_transfer(p['midThreshold'], p['ratio'])} {high:.0f}",
            f"0.001,0.05 6 {_transfer(p['highThreshold'], p['ratio'])} 22000",
        ]
        return "mcompand='" + " | ".join(bands) + "'"
    if effect_id == "delay":
        # A feedback delay as its repeats: each one later by the time and quieter by the feedback, while it is heard.
        delays, decays = [], []
        level = p["mix"]
        for repeat in range(1, 9):
            if level < 0.01 or p["time"] * repeat > 90000:
                break
            delays.append(f"{p['time'] * repeat:.1f}")
            decays.append(f"{level:.4f}")
            level *= p["feedback"]
            if p["feedback"] <= 0:
                break
        if not delays:
            return "anull"
        return f"aecho=1:1:{'|'.join(delays)}:{'|'.join(decays)}"
    return None


def audio_chain(effect_id: str, params: dict | None) -> str:
    from .effect_packages import chain_for

    packaged = chain_for(effect_id, params)
    if packaged:
        return packaged
    built = _built_chain(effect_id, params)
    if built:
        return built
    """The filter text for an effect, with any declared strength applied."""
    template = AUDIO_TEMPLATES.get(effect_id)
    if not template:
        return AUDIO_CHAINS[effect_id]
    declared = AUDIO_PARAMS.get(effect_id, {})
    raw = (params or {}).get("strength", declared.get("strength", {}).get("default", 50))
    try:
        strength = float(raw)
    except (TypeError, ValueError):
        strength = float(declared.get("strength", {}).get("default", 50))
    span = declared.get("strength", {})
    strength = max(float(span.get("min", 0)), min(float(span.get("max", 100)), strength))
    unit = strength / 100.0
    return template.format(
        # afftdn's nf is the assumed noise floor in dB, bounded to -80..-20:
        # a HIGHER (less negative) value treats more of the signal as noise, so
        # strength must climb towards -20, not away from it.
        nf=-75.0 + 52.0 * abs(unit),
        nr=6.0 + 24.0 * abs(unit),
        cut=14000.0 - 8000.0 * abs(unit),
        ratio=1.5 + 6.5 * abs(unit),
        threshold=max(0.02, 0.35 - 0.33 * abs(unit)),
        gain=12.0 * unit,
    )


def imported_looks() -> list[dict]:
    """K2: every imported .cube, offered as a library look under Filters."""
    from .assets import ROOT

    out = []
    if ROOT.is_dir():
        for record in sorted(ROOT.glob("*.json")):
            try:
                item = json.loads(record.read_text())
            except ValueError:
                continue
            if item.get("kind") == "lut":
                out.append({"id": item["id"], "name": item.get("name", "Look"), "group": "Imported"})
    return out


# Parameters measured in pixels must follow the resolution actually decoded, or
# a preview (which decodes small) blurs harder than the export of the same clip.
PIXEL_PARAMS = {name for name, spec in PARAM_SPECS.items() if spec.get("unit") == "px"}


def scale_pixel_params(params: dict, scale: float) -> dict:
    """Scale pixel-measured parameters by a decode ratio, keeping declared floors."""
    if not params or abs(scale - 1.0) < 1e-6:
        return params
    out = dict(params)
    for name in PIXEL_PARAMS & set(out):
        spec = PARAM_SPECS[name]
        out[name] = max(float(spec["min"]), float(out[name]) * scale)
    return out
