import { t } from "../i18n";
import { text } from "../i18n/text";

/** A transition's name as the Transitions panel and the timeline's band show it. */
export const transitionName = (type: string): string =>
  type === "crossfade" ? t("trans.crossfade") : type === "dip" ? t("trans.dip") : text(type.replace(/-/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()));
