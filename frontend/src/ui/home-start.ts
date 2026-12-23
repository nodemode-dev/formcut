// The home screen's first page: a greeting, the start card, the newest projects, the demos and the templates.
// It only draws. start-screen.ts gives the buttons their work and fills the lists.
import { REPO_DEMOS } from "../demos";
import { t } from "../i18n";
import { icon } from "./icons";
import { reconcile } from "./keyed-list";
import { escapeHtml } from "./safe-text";

export interface TemplateEntry {
  id: string;
  name: string;
  nameKey?: string;
  slots: Array<{ kind: string }>;
}

const FORMATS = ["MP4", "MOV", "MKV", "WEBM", "WAV", "MP3", "FLAC", "PNG", "JPG", "WEBP", "FC"];

const slotArt = (slots: TemplateEntry["slots"]): string => {
  const shown = slots.slice(0, 5);
  const gap = 6, width = (116 - gap * (shown.length - 1)) / Math.max(1, shown.length);
  const cells = shown.map((slot, index) => {
    const x = 22 + index * (width + gap);
    const mark = slot.kind === "video" ? "M-4-5.5v11l9-5.5z" : slot.kind === "audio" ? "M-6-3v6M0-6v12M6-3v6" : "M-8 5l5.5-8 4 5 2.5-3 4 6z";
    return `<rect x="${x}" y="24" width="${width}" height="40" rx="3"/>` +
      `<path transform="translate(${x + width / 2} 44) scale(${Math.min(1, width / 30)})" d="${mark}"/>`;
  });
  const lines = cells.length ? `<path d="M22 73h58"/>` : `<path d="M44 38h72M56 50h48"/>`;
  return `<svg viewBox="0 0 160 90" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${cells.join("")}${lines}</svg>`;
};

const blankCard = (glyph: string, name: string, facts: string, waiting: boolean): string =>
  `<div class="home-card is-project is-blank${waiting ? " is-waiting" : ""}"${waiting ? ' aria-hidden="true"' : ""}><div class="home-card-open">` +
  `<span class="home-card-art">${icon(glyph)}</span><span class="home-card-name">${name}</span>` +
  `<span class="home-card-facts"><span>${facts}</span></span><span class="home-card-format">&nbsp;</span></div></div>`;

export function buildStartPage() {
  const page = document.createElement("div");
  page.className = "home-start";
  page.innerHTML = `
    <div class="home-top">
      <button class="tool-chip home-back" type="button" data-act="back" aria-disabled="true" title="${t("home.backNone")}">${icon("arrowL")}<span>${t("home.back")}</span></button>
      <div class="home-recover" data-ref="recover"></div>
    </div>
    <header class="home-greet">
      <div><h1 data-ref="greeting"></h1><p>${t("home.lead")}</p></div>
      <div class="home-greet-actions">
        <button class="tool-chip" type="button" data-act="demo">${icon("play")}<span>${t("start.demo")}</span></button>
        <button class="tool-chip" type="button" data-act="import">${icon("plus")}<span>${t("home.import")}</span></button>
      </div>
    </header>
    <section class="home-hero">
      <span class="home-hero-icon">${icon("clapperboard")}</span>
      <div class="home-hero-text">
        <h2>${t("home.heroTitle")}</h2>
        <p>${t("home.heroText")}</p>
        <div class="home-formats" translate="no" data-no-i18n>${FORMATS.map((name) => `<span>${name}</span>`).join("")}</div>
      </div>
      <div class="home-hero-actions">
        <button class="tool-chip is-main" type="button" data-act="new">${icon("plus")}<span>${t("start.new")}</span></button>
        <button class="tool-chip" type="button" data-act="open-file">${icon("folder")}<span>${t("file.openFile")}</span></button>
        <button class="tool-chip is-quiet" type="button" data-act="agent">${icon("terminal")}<span>${t("home.useAgent")}</span></button>
      </div>
    </section>
    <section class="home-section">
      <div class="home-section-head"><h2>${t("start.recent")}</h2><button class="tool-chip" type="button" data-act="all-projects">${t("home.seeAll")}</button></div>
      <div class="home-grid home-recent" data-ref="recent">${blankCard("film", "&nbsp;", "&nbsp;", true)}</div>
    </section>
    <section class="home-section">
      <div class="home-section-head"><h2>${t("demos.title")}</h2><span>${t("home.demosHint")}</span></div>
      <div class="home-grid" data-ref="demos">${REPO_DEMOS.map((demo) =>
        `<div class="home-card is-project" data-demo-card="${demo.id}">` +
        `<div class="home-card-open" role="button" tabindex="0" data-open-demo="${demo.id}">` +
        `<span class="home-card-art"><img src="demos/${demo.id}/poster.jpg" alt="" width="160" height="90" /></span>` +
        `<span class="home-card-name">${escapeHtml(demo.title)}</span>` +
        `<span class="home-card-facts" data-demo-line>${t(demo.line)}</span>` +
        `</div></div>`).join("")}</div>
    </section>
    <section class="home-section">
      <div class="home-section-head"><h2>${t("home.templates")}</h2><span>${t("home.templatesHint")}</span></div>
      <div class="home-grid home-templates" data-ref="templates">${blankCard("film", "&nbsp;", "&nbsp;", true)}</div>
    </section>`;
  const q = (name: string) => page.querySelector<HTMLElement>(`[data-ref="${name}"]`)!;
  const greeting = q("greeting"), back = page.querySelector<HTMLElement>(".home-back")!;
  const write = (node: HTMLElement, value: string) => { if (node.textContent !== value) node.textContent = value; };

  const greet = () => {
    const hour = new Date().getHours();
    write(greeting, t(hour < 12 ? "home.morning" : hour < 18 ? "home.afternoon" : "home.evening"));
  };
  greet();

  const none = document.createElement("div");
  none.className = "home-none";
  none.innerHTML = blankCard("film", t("home.noprojects"), t("home.emptyHint"), false);

  const cards = new Map<string, HTMLElement>();
  const showTemplates = (entries: TemplateEntry[]) => {
    for (const id of cards.keys()) if (!entries.some((entry) => entry.id === id)) cards.delete(id);
    reconcile(q("templates"), entries.map((entry) => {
      let card = cards.get(entry.id);
      if (!card) {
        card = document.createElement("div");
        card.className = "home-card is-project";
        card.innerHTML =
          `<div class="home-card-open" role="button" tabindex="0" data-template="${escapeHtml(entry.id)}">` +
          `<span class="home-card-art">${slotArt(entry.slots)}</span><span class="home-card-name"></span><span class="home-card-facts"><span></span></span></div>`;
        cards.set(entry.id, card);
      }
      write(card.querySelector<HTMLElement>(".home-card-name")!, entry.nameKey ? t(entry.nameKey) : entry.name);
      const slots = entry.slots.length;
      write(card.querySelector<HTMLElement>(".home-card-facts > span")!, slots > 1 ? `${slots} ${t("home.slots")}` : t(slots ? "home.oneSlot" : "home.textOnly"));
      return card;
    }));
  };

  return {
    page, greet, showTemplates, none,
    recover: q("recover"), recent: q("recent"), demos: q("demos"),
    allowBack: () => {
      if (back.getAttribute("aria-disabled") === "false") return;
      back.setAttribute("aria-disabled", "false");
      back.removeAttribute("title");
    },
  };
}
