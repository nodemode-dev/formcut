// Hand edits of an applied corner pin on the preview: with Edit corners on (the inspector's Track section sets
// data-pin="on" on the stage), the selected clip's pin shows its four corners on the current frame as grips. Dragging
// one moves that corner on this frame only (clip.pinCorner, one undo step on release); a double-click puts a moved
// corner back where the track had it. A corner moved by hand on this frame carries .is-edited.
// Built once and patched in place: the grips are positioned in percent of the stage, which is the canvas's own box.
import type { ProjectEngine } from "../engine/project";
import { editPinCorner, pinCornerEdited, pinCornersAt, type EditablePin } from "../engine/pin-edit";
import { t } from "../i18n";

const CORNERS = ["pin.corner.tl", "pin.corner.tr", "pin.corner.br", "pin.corner.bl"] as const;

export function pinCorners(stage: HTMLElement, engine: ProjectEngine): void {
  const overlay = document.createElement("div");
  overlay.className = "preview-pin";
  overlay.hidden = true;
  overlay.innerHTML = `<svg class="pin-outline" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><polygon points=""/></svg>` +
    CORNERS.map((key, i) => `<button type="button" class="pin-grip" data-corner="${i}" aria-label="${t(key)}" title="${t(key)}. ${t("pin.gripHint")}"></button>`).join("");
  stage.append(overlay);
  const outline = overlay.querySelector("polygon")!;
  const grips = [...overlay.querySelectorAll<HTMLButtonElement>(".pin-grip")];
  let dragging = false;

  const target = () => {
    const state = engine.snapshot;
    const found = state.selectedClipId ? engine.findClip(state.selectedClipId) : null;
    const clip = found?.clip;
    const pin = clip?.cornerPin as EditablePin | undefined;
    if (stage.dataset.pin !== "on" || !clip || !pin || pin.mesh || state.playhead < clip.start || state.playhead > clip.start + clip.duration) return null;
    return { clip, pin, local: state.playhead - clip.start, locked: !!state.timelines[state.activeTimeline].tracks[found!.trackIndex]?.locked };
  };

  const place = (flat: number[]) => {
    grips.forEach((grip, i) => {
      const left = `${flat[2 * i] * 100}%`, top = `${flat[2 * i + 1] * 100}%`;
      if (grip.style.left !== left) grip.style.left = left;
      if (grip.style.top !== top) grip.style.top = top;
    });
    const points = [0, 1, 2, 3].map((i) => `${flat[2 * i] * 100},${flat[2 * i + 1] * 100}`).join(" ");
    if (outline.getAttribute("points") !== points) outline.setAttribute("points", points);
  };

  const draw = () => {
    const on = target();
    const flat = on ? pinCornersAt(on.pin, on.local) : null;
    overlay.hidden = !flat;
    if (!on || !flat) return;
    place(flat);
    grips.forEach((grip, i) => {
      grip.classList.toggle("is-edited", pinCornerEdited(on.pin, on.local, i, engine.snapshot.fps));
      grip.disabled = on.locked;
    });
  };

  overlay.addEventListener("pointerdown", (event) => {
    const grip = (event.target as HTMLElement).closest<HTMLButtonElement>(".pin-grip");
    const on = target();
    if (!grip || !on || on.locked) return;
    event.preventDefault();
    event.stopPropagation();
    engine.pause();
    const corner = Number(grip.dataset.corner);
    const frame = stage.getBoundingClientRect();
    const flat = pinCornersAt(on.pin, on.local);
    if (!flat || frame.width < 1 || frame.height < 1) return;
    dragging = true;
    grip.setPointerCapture(event.pointerId);
    const at = (e: PointerEvent): [number, number] => [(e.clientX - frame.left) / frame.width, (e.clientY - frame.top) / frame.height];
    const move = (e: PointerEvent) => {
      const [x, y] = at(e);
      flat[2 * corner] = x;
      flat[2 * corner + 1] = y;
      place(flat);
    };
    const release = (e: PointerEvent) => {
      grip.removeEventListener("pointermove", move);
      grip.removeEventListener("pointerup", release);
      grip.removeEventListener("pointercancel", release);
      dragging = false;
      const [x, y] = at(e);
      if (e.type === "pointerup" && Number.isFinite(x) && Number.isFinite(y)) {
        try {
          editPinCorner(on.pin, on.local, corner, x, y, engine.snapshot.fps);  // checked first, so a refusal is said
          engine.dispatch("clip.pinCorner", { clipId: on.clip.id, t: on.local, corner, x, y });
        } catch {
          document.dispatchEvent(new CustomEvent("formcut:toast", { detail: { message: t("pin.folded") } }));
        }
      }
      draw();
    };
    grip.addEventListener("pointermove", move);
    grip.addEventListener("pointerup", release);
    grip.addEventListener("pointercancel", release);
  });
  overlay.addEventListener("dblclick", (event) => {
    const grip = (event.target as HTMLElement).closest<HTMLButtonElement>(".pin-grip");
    const on = target();
    if (!grip || !on || on.locked) return;
    event.preventDefault();
    engine.dispatch("clip.pinCorner", { clipId: on.clip.id, t: on.local, corner: Number(grip.dataset.corner), reset: true });
  });

  engine.subscribe((_state, event) => { if (!dragging && ["clips", "timeline", "clip-selection", "playhead"].includes(event)) draw(); });
  stage.addEventListener("formcut:pin-mode", draw);
  draw();
}
