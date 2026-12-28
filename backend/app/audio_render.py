import math
import subprocess
import wave

import numpy as np

from .catalogue import AUDIO_CHAINS, audio_chain
from .media import MEDIA_DIR, _ffprobe, picture_start, reversed_path
from .processes import communicate
from .render_document import flatten, nested_project
from .timing import curve_points, fade_at, source_delta, source_time, volume_at

RATE = 48000
CLOCK_SPEED = 0.001 + 1e-9


def _shifted(samples: np.ndarray, clip: dict, count: int, cancelled) -> np.ndarray:
    """The sound at a speed as near 1 as one recorder's clock is to another's: short windows laid at their exact, part
    sample places in the source. The waveform stays in step with the picture; the pitch moves by 1.7 cents at most."""
    size, hop, batch = 1024, 256, 1024
    window = np.hanning(size + 1)[:size]
    turn = 2j * math.pi * np.arange(size // 2 + 1) / size
    padded = np.pad(samples, ((size, size * 2), (0, 0)))
    result = np.zeros((count + size * 2, samples.shape[1]), np.float32)
    weights = np.zeros(len(result), np.float32)
    frames = math.ceil(count / hop) + 1
    for first in range(0, frames, batch):
        if cancelled():
            raise InterruptedError("Cancelled")
        targets = np.arange(first, min(frames, first + batch)) * hop
        places = np.array([source_delta(clip, target / RATE) * RATE for target in targets])
        whole = np.floor(places).astype(np.int64)
        starts = np.clip(whole + size // 2, 0, len(padded) - size)
        spectrum = np.fft.rfft(padded[starts[:, None] + np.arange(size)], axis=1)
        moved = np.fft.irfft(spectrum * np.exp(turn * (places - whole)[:, None])[:, :, None], size, axis=1) * window[None, :, None]
        for target, piece in zip(targets, moved, strict=True):
            result[target : target + size] += piece
            weights[target : target + size] += window
    result /= np.maximum(weights[:, None], 1e-6)
    return result[size // 2 : size // 2 + count]


def time_stretch(samples: np.ndarray, clip: dict, count: int, cancelled=lambda: False) -> np.ndarray:
    if not clip.get("speedCurve") and abs(float(clip.get("speed", 1)) - 1) < 1e-8:
        return np.pad(samples[:count], ((0, max(0, count - len(samples))), (0, 0)))
    if clip.get("pitchFollowsSpeed"):
        # K8: tape behaviour. Reading the source across the clip's own time map
        # and resampling moves pitch with speed, which is the whole point; the
        # phase vocoder below is what preserves pitch, so it is skipped here.
        duration = clip["duration"] + clip.get("extendOut", 0)
        local = np.linspace(0, duration, max(1, count), endpoint=False)
        base = float(clip.get("sourceIn") or 0)
        positions = np.array([(source_time(clip, t) - base) * RATE for t in local])
        index = np.clip(positions, 0, max(0, len(samples) - 1))
        low = np.floor(index).astype(np.int64)
        high = np.minimum(low + 1, max(0, len(samples) - 1))
        frac = (index - low)[:, None]
        if not len(samples):
            return np.zeros((count, 2), samples.dtype)
        return samples[low] * (1 - frac) + samples[high] * frac
    if all(abs(speed - 1) <= CLOCK_SPEED for _t, speed in curve_points(clip)):
        return _shifted(samples, clip, count, cancelled)
    window_size, hop = 2048, 512
    window = np.hanning(window_size)
    padded = np.pad(samples, ((window_size // 2, window_size), (0, 0)))
    result = np.zeros((count + window_size * 2, 2), np.float64)
    weights = np.zeros(len(result), np.float64)
    phase_step = 2 * math.pi * np.arange(window_size // 2 + 1) * hop / window_size
    phase = None
    for frame in range(math.ceil(count / hop) + 1):
        if cancelled():
            raise InterruptedError("Cancelled")
        target = frame * hop
        source = source_delta(clip, target / RATE) * RATE / hop
        index = int(source)
        fraction = source - index
        first = padded[index * hop : index * hop + window_size]
        second = padded[(index + 1) * hop : (index + 1) * hop + window_size]
        if len(first) < window_size:
            break
        if len(second) < window_size:
            second = np.pad(second, ((0, window_size - len(second)), (0, 0)))
        a = np.fft.rfft(first * window[:, None], axis=0)
        b = np.fft.rfft(second * window[:, None], axis=0)
        if phase is None:
            phase = np.angle(a)
        magnitude = abs(a) * (1 - fraction) + abs(b) * fraction
        transformed = np.fft.irfft(magnitude * np.exp(1j * phase), axis=0)
        result[target : target + window_size] += transformed * window[:, None]
        weights[target : target + window_size] += window**2
        delta = np.angle(b) - np.angle(a) - phase_step[:, None]
        delta -= 2 * math.pi * np.round(delta / (2 * math.pi))
        phase += phase_step[:, None] + delta
    result /= np.maximum(weights[:, None], 1e-8)
    return result[window_size // 2 : window_size // 2 + count].astype(np.float32)


def filter_audio(samples: np.ndarray, chain: str, cancelled=lambda: False) -> np.ndarray:
    process = subprocess.Popen(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "f32le",
            "-ar",
            str(RATE),
            "-ac",
            "2",
            "-i",
            "pipe:0",
            "-af",
            chain,
            "-f",
            "f32le",
            "-ar",
            str(RATE),
            "-ac",
            "2",
            "pipe:1",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    output, error = communicate(process, samples.astype("<f4").tobytes(), cancelled=cancelled)
    if process.returncode:
        raise ValueError(error.decode(errors="replace")[-1000:])
    return np.frombuffer(output, "<f4").reshape(-1, 2).copy()


def _live_sound(clip: dict, duration: float, cancelled) -> np.ndarray | None:
    """A FormVFX live comp's sound for a clip, from its source in for the clip's length (at its own speed: a retimed
    live clip is rendered and replaced first); silence while FormVFX is closed, as its picture then says. None for
    any other media."""
    from fastapi import HTTPException

    from .media import _find
    from .vfx_link import LinkUnavailable, audio_span, link_of

    try:
        link = link_of(_find(str(clip["mediaId"])))
    except HTTPException:
        return None
    if link is None:
        return None
    try:
        return audio_span(link, float(clip.get("sourceIn") or 0), duration, cancelled)
    except LinkUnavailable:
        return np.zeros((max(0, round(duration * RATE)), 2), np.float32)


MIXER_KEYS = ("gain", "pan", "inserts", "sends", "output")


def uses_mixer(timeline: dict) -> bool:
    """Whether the sequence's mixer changes anything; without it the mix is the plain sum it always was."""
    return bool(timeline.get("buses") or timeline.get("master")) or any(
        track.get(key) for track in timeline.get("tracks", []) for key in MIXER_KEYS
    )


def _level(db) -> float:
    return 10 ** (max(-96.0, min(24.0, float(db or 0))) / 20) if float(db or 0) > -96 else 0.0


def _strip(samples: np.ndarray, strip: dict, cancelled) -> np.ndarray:
    """One mixer strip: its inserts in order, then its gain (dB), then its balance."""
    inserts = [entry for entry in (strip.get("inserts") or []) if entry.get("enabled", True) is not False]
    if inserts:
        wet = apply_effects(samples, inserts, cancelled)
        samples = np.pad(wet, ((0, max(0, len(samples) - len(wet))), (0, 0)))[: len(samples)].astype(np.float32)
    gain = _level(strip.get("gain"))
    if gain != 1.0:
        samples = samples * np.float32(gain)
    pan = max(-1.0, min(1.0, float(strip.get("pan") or 0)))
    if pan:
        samples = samples.copy()
        samples[:, 0] *= min(1, 1 - pan)
        samples[:, 1] *= min(1, 1 + pan)
    return samples


def _peak(samples: np.ndarray) -> float | None:
    top = float(np.abs(samples).max()) if len(samples) else 0.0
    return round(20 * math.log10(top), 2) if top > 0 else None


def mix_graph(timeline: dict, stems: dict, total: int, cancelled=lambda: False, meters: dict | None = None) -> np.ndarray:
    """2.28.0: each track's sound through its strip to its output (the master or a bus) and its sends (after the
    fader, to buses), each bus through its strip to the master, and the master through its own strip."""
    tracks = timeline.get("tracks", [])
    buses = {bus["id"]: bus for bus in (timeline.get("buses") or []) if isinstance(bus, dict) and bus.get("id")}
    inputs = {key: np.zeros((total, 2), np.float32) for key in buses}
    master = np.zeros((total, 2), np.float32)
    if meters is not None:
        meters.update(tracks={}, buses={})
    for index in sorted(stems):
        track = tracks[index] if index < len(tracks) else {}
        out = _strip(stems[index], track, cancelled)
        if meters is not None:
            meters["tracks"][index] = _peak(out)
        destination = track.get("output")
        inputs.get(destination, master)[:] += out
        for send in track.get("sends") or []:
            if isinstance(send, dict) and send.get("bus") in inputs:
                inputs[send["bus"]] += out * np.float32(_level(send.get("level")))
    for key, bus in buses.items():
        out = np.zeros((total, 2), np.float32) if bus.get("muted") else _strip(inputs[key], bus, cancelled)
        if meters is not None:
            meters["buses"][key] = _peak(out)
        master += out
    master = _strip(master, timeline.get("master") or {}, cancelled)
    if meters is not None:
        meters["master"] = _peak(master)
    return master


def mix_audio(project: dict, cancelled=lambda: False, meters: dict | None = None) -> np.ndarray:
    """The project's stereo mix at RATE; a timeline clip contributes its own timeline's mix."""
    total = math.ceil(project["duration"] * RATE)
    mix = np.zeros((total, 2), np.float32)
    timeline = project["timelines"][project.get("activeTimeline", 0)]
    routed = meters is not None or uses_mixer(timeline)
    stems: dict[int, np.ndarray] = {}
    for clip in flatten(project):
        if cancelled():
            raise InterruptedError("Cancelled")
        if clip.get("muted"):
            continue
        duration = clip["duration"] + clip.get("extendOut", 0)
        if clip["kind"] == "timeline":
            # Multicam: the sound follows the audio angle when one is set, the
            # picture's angle otherwise; a plain compound mixes every track.
            angle = clip.get("audioAngle", clip.get("angle"))
            angle = int(angle) if isinstance(angle, (int, float)) and not isinstance(angle, bool) else None
            nested = nested_project(project, str(clip.get("timelineId") or ""), project.get("_chain", ()), angle)
            if nested is None:
                continue
            samples = mix_audio(nested, cancelled)[round(float(clip.get("sourceIn", 0)) * RATE) :]
            samples = time_stretch(samples, clip, int(duration * RATE), cancelled)
        else:
            if clip["kind"] not in ("video", "audio") or not clip.get("mediaId"):
                continue
            samples = _live_sound(clip, duration, cancelled)  # a FormVFX live comp's sound, from FormVFX
            if samples is None:
                if clip.get("reversed"):
                    candidate = reversed_path(clip["mediaId"])
                    if not candidate.is_file():
                        raise ValueError("Reversed copy is not prepared yet")
                    paths = [candidate]
                else:
                    paths = list(MEDIA_DIR.glob(f"{clip['mediaId']}.*"))
                if not paths:
                    raise ValueError("Audio media is missing")
                if not any(s.get("codec_type") == "audio" for s in _ffprobe(paths[0]).get("streams", [])):
                    continue
                samples = processed_clip_audio(clip, paths[0], cancelled)
        count = min(len(samples), int(duration * RATE))
        samples = samples[:count] * clip_envelope(clip, count)[:, None]
        pan = max(-1, min(1, float(clip.get("pan", 0))))
        samples[:, 0] *= min(1, 1 - pan)
        samples[:, 1] *= min(1, 1 + pan)
        offset = round(clip["start"] * RATE)
        count = min(count, total - offset)
        if count > 0:
            target = stems.setdefault(clip["trackIndex"], np.zeros((total, 2), np.float32)) if routed else mix
            target[offset : offset + count] += samples[:count]
    if routed:
        return mix_graph(timeline, stems, total, cancelled, meters)
    return mix


def render_audio(project: dict, destination, cancelled=lambda: False):
    mix = mix_audio(project, cancelled)
    with wave.open(str(destination), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(np.round(np.clip(mix, -1, 1) * 32767).astype("<i2").tobytes())


def processed_clip_audio(clip: dict, path, cancelled=lambda: False) -> np.ndarray:
    """One clip's sound after speed and effects, before gain, fades and pan.

    R2 factors this out so the per-clip cache the interface mixes live and the
    exported mix come from the same code, which is what keeps the two within
    the parity gate; gain, fades and pan stay outside because the interface
    applies them as live Web Audio automation.
    """
    duration = clip["duration"] + clip.get("extendOut", 0)
    span = source_delta(clip, duration)
    process = subprocess.Popen(
        [
            "ffmpeg",
            "-v",
            "error",
            "-ss",
            # fixed-point: str() writes a source In under 0.0001 s (a few samples) as 2.08e-05, which ffmpeg refuses,
            # so the clip played silent
            f"{picture_start(path) + float(clip.get('sourceIn') or 0):.9f}",
            "-i",
            str(path),
            # X8: a screen recording keeps the microphone and the desktop
            # sound as separate streams; the clip names which one it plays.
            # This one site feeds both the live-mix cache and the export, so
            # the choice cannot drift between them.
            "-map",
            f"0:a:{int(clip.get('audioStream') or 0)}",
            "-t",
            f"{span:.9f}",
            "-vn",
            "-af",
            "aresample=first_pts=0",
            "-f",
            "f32le",
            "-ar",
            str(RATE),
            "-ac",
            "2",
            "pipe:1",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    output, error = communicate(process, cancelled=cancelled)
    if process.returncode:
        raise ValueError(error.decode(errors="replace")[-1000:])
    raw = np.frombuffer(output, "<f4").reshape(-1, 2)
    samples = time_stretch(raw, clip, int(duration * RATE), cancelled)
    effects = [entry for entry in (clip.get("audioEffects") or []) if entry.get("enabled", True) is not False]
    if clip.get("audioFx"):
        effects.insert(0, {"id": clip["audioFx"], "amount": 1})
    return apply_effects(samples, effects, cancelled)


def apply_effects(samples: np.ndarray, effects: list[dict], cancelled=lambda: False) -> np.ndarray:
    """A chain of audio processors, each mixed in by its amount; a clip's effects and a mixer strip's inserts alike."""
    for effect in effects:
        from .effect_packages import find as find_package

        if effect["id"].startswith("plugin:"):
            from .plugin_host import PluginOffline, process

            try:
                wet = process(samples, effect, RATE, cancelled)
            except PluginOffline:
                continue
        elif effect["id"] not in AUDIO_CHAINS and not find_package(effect["id"]):
            raise ValueError("Unknown audio processor")
        else:
            wet = filter_audio(samples, audio_chain(effect["id"], effect.get("params")), cancelled)
        count = max(len(samples), len(wet))
        amount = max(0, min(1, float(effect.get("amount", 1))))
        samples = (
            np.pad(samples, ((0, count - len(samples)), (0, 0))) * (1 - amount) + np.pad(wet, ((0, count - len(wet)), (0, 0))) * amount
        )
    return samples


def clip_envelope(clip: dict, count: int) -> np.ndarray:
    """The fade and volume curve the export applies; the interface mirrors it."""
    duration = clip["duration"] + clip.get("extendOut", 0)
    times = np.linspace(0, duration, max(2, math.ceil(duration * 200)))
    envelope = np.array([fade_at(clip, t) for t in times])
    gain = np.interp(np.arange(count) / RATE, times, envelope)
    # K4: volume may be keyed; the live mix writes the same curve as automation.
    volumes = np.array([volume_at(clip, t) for t in times])
    level = np.clip(np.interp(np.arange(count) / RATE, times, volumes), 0, 4)
    return gain * level
