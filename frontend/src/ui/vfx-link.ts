// A FormVFX live comp as a clip (backend/app/vfx_link.py): a .fvxlink imported into the media bin plays its frames
// from FormVFX while FormVFX runs; Render and replace writes it to a normal movie and points the project's clips at
// that (media.replace, one undo step), so the project no longer needs FormVFX running.
import type { ProjectEngine } from "../engine/project";
import type { MediaBin, MediaItem } from "../engine/media";
import { api, waitJob } from "../engine/api";
import { t } from "../i18n";

export const isLinkFile = (name: string): boolean => name.toLowerCase().endsWith(".fvxlink");

/** A .fvxlink chosen in the browser: its contents sent to the engine. */
export async function importLinkFile(file: File, bin: MediaBin): Promise<void> {
  let link: unknown;
  try {
    link = JSON.parse(await file.text());
  } catch {
    throw new Error(t("vfxlink.unreadable"));
  }
  await api("/api/vfx-link/import", { link, name: file.name });
  await bin.load();
}

/** .fvxlink files chosen in the system's own dialog: the engine reads each where it is. */
export async function importLinkPaths(paths: string[], bin: MediaBin): Promise<void> {
  for (const path of paths) await api("/api/vfx-link/import", { path });
  await bin.load();
}

/** Render the live comp to a movie, then every clip on it uses the movie instead. */
export async function renderAndReplace(item: MediaItem, engine: ProjectEngine, bin: MediaBin, say: (text: string) => void): Promise<void> {
  say(t("vfxlink.rendering"));
  const started = await api<{ job_id: string }>(`/api/vfx-link/${item.id}/render`, {});
  const result = await waitJob(started.job_id, (text) => say(`${t("vfxlink.rendering")} ${text.replace(/^[^:]*:\s*/, "")}`));
  const made = result?.media as MediaItem | undefined;
  if (!made?.id) throw new Error(t("vfxlink.failed"));
  await bin.load();
  engine.dispatch("media.replace", { [item.id]: made.id });
  say(t("vfxlink.replaced"));
}
