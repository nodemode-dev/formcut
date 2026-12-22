// Settings popout. Anatomy follows the platform pattern this project matches:
// a scrim, a centred pair of a tab rail and a window, sectioned groups inside
// the window with heads and separators, and native controls tinted by the
// accent. The rail collapses to icons. Content is built once and switched by
// hidden, never rebuilt, so a tab change keeps scroll and focus.
import { LOCALE_NAMES, locale, setLocale, t } from "../i18n";
import { localizeElement, text } from "../i18n/text";
import { icon } from "./icons";
import { frameSettings } from "./settings-wire";
import { repeatDockTour } from "../dock-adapter";
import { escapeHtml } from "./safe-text";
import type { ProjectEngine } from "../engine/project";
import type { MediaBin } from "../engine/media";
import { ACCENTS, DEFAULT_THEME, FAMILY_LOOKS, MORE_LOOKS, apply, read, setAccent, setTheme, type Profile } from "./appearance";
import { api } from "../engine/api";
import { pluginsScanned, type PluginListing } from "../engine/plugins";
import { reconcile } from "./keyed-list";
type AccessState = { choice: string; stored: string; seal: string; sealBroken: boolean; notice: string };
import { rateLabel } from "../engine/rates";
import { buildModePanel } from "./mode-popout";
import { buildWebhooks } from "./webhooks-settings";
import { buildTikTokSettings } from "./tiktok-settings";
import { buildInstagramSettings } from "./instagram";
import { buildCloudSettings } from "./cloud";
import { buildRemoteSettings } from "./remote-settings";
import { entryStatus, setEntry, type EntryStatus } from "./desktop-entry";
import { desktopTitlebar, setDesktopTitlebar } from "./window-chrome";
import { UI_SCALE_EVENT, UI_SCALE_PRESETS, readScale, setScale } from "./ui-scale";
import { autosaveEnabled, setAutosaveEnabled } from "../engine/persistence";

const PAGES = [
  ["project", "set.project", "sliders"],
  ["playback", "set.playback", "play"],
  ["appearance", "set.appearance", "palette"],
  ["interface", "mode.title", "layout"],
  ["providers", "set.providers", "key"],
  ["connections", "set.connections", "link"],
  ["plugins", "set.plugins", "activity"],
  ["advanced", "set.advanced", "box"],
  ["about", "set.about", "help"],
] as const;

export function installSettingsPopout(engine: ProjectEngine, bin: MediaBin, opener: HTMLElement): void {
  const scrim = document.createElement("div");
  scrim.className = "set-scrim";
  scrim.hidden = true;
  scrim.innerHTML = `
    <div class="set-pair set-wired">
      <nav class="set-rail" aria-label="${t("set.title")}">
        <div class="set-rail-head"><strong>${t("set.title")}</strong></div>
        <div class="set-tabs" data-tabs role="tablist" aria-orientation="vertical" aria-label="${t("set.title")}"></div>
        <button class="set-collapse" data-collapse title="${t("set.collapse")}">${icon("chevL")}</button>
      </nav>
      <svg class="set-wire" aria-hidden="true"><path></path><path></path></svg>
      <section class="set-window" role="dialog" aria-modal="true" aria-label="${t("set.title")}">
        <header class="set-head"><span class="set-head-name">${icon("settings")}<strong data-page-title>${t("set.appearance")}</strong></span><button class="iconbtn" data-close title="${t("btn.close")}" aria-label="${t("btn.close")}">${icon("close")}</button></header>
        <div class="set-body" data-body></div>
      </section>
      <span class="set-port" aria-hidden="true"></span>
    </div>`;
  document.body.append(scrim);

  const q = <T extends HTMLElement = HTMLElement>(name: string) => scrim.querySelector<T>(`[data-${name}]`)!;
  const body = q("body");
  const tabs = q("tabs");
  let page: string = "appearance";

  const views = new Map<string, HTMLElement>();
  const view = (id: string) => {
    const section = document.createElement("div");
    section.className = "set-view";
    section.dataset.view = id;
    section.hidden = true;
    views.set(id, section);
    body.append(section);
    return section;
  };

  const group = (parent: HTMLElement, titleKey: string, hintKey?: string) => {
    const section = document.createElement("section");
    section.className = "panel-section";
    const head = document.createElement("div");
    head.className = "panel-section-head";
    head.innerHTML = `<span>${t(titleKey)}</span>${hintKey ? `<small>${t(hintKey)}</small>` : ""}`;
    const rows = document.createElement("div");
    rows.className = "panel-rows";
    section.append(head, rows);
    parent.append(section);
    return rows;
  };

  const row = (parent: HTMLElement, labelKey: string, control: HTMLElement) => {
    const line = document.createElement("label");
    line.className = "panel-row";
    const text = document.createElement("span");
    text.textContent = t(labelKey);
    line.append(text, control);
    parent.append(line);
    return line;
  };

  const numberField = (value: number, min: number, max: number, step = 1) => {
    const input = document.createElement("input");
    input.type = "number";
    input.value = String(value);
    input.min = String(min);
    input.max = String(max);
    input.step = String(step);
    return input;
  };

  // --- project ---------------------------------------------------------------
  const project = view("project");
  const size = group(project, "set.frame", "set.frame.hint");
  const width = numberField(engine.snapshot.width, 16, 7680);
  const height = numberField(engine.snapshot.height, 16, 4320);
  const fps = numberField(engine.snapshot.fps, 1, 120);
  fps.step = "any";
  fps.value = rateLabel(engine.snapshot.fps);
  row(size, "set.width", width);
  row(size, "set.height", height);
  row(size, "set.fps", fps);
  const commit = () => engine.dispatch("project.settings", { width: Number(width.value), height: Number(height.value), fps: Number(fps.value) });
  for (const field of [width, height, fps]) field.addEventListener("change", commit);
  const saving = group(project, "save.autosave", "save.autosave.hint");
  const autosaveBox = document.createElement("input");
  autosaveBox.type = "checkbox";
  autosaveBox.checked = autosaveEnabled();
  autosaveBox.addEventListener("change", () => setAutosaveEnabled(autosaveBox.checked));
  row(saving, "save.autosave", autosaveBox);
  // Opt-in sync: a folder this project's .fc package is written to on every
  // save, one the person's own Drive, Dropbox or iCloud client already carries;
  // the other machine lists it on the home screen and imports it. Nothing is
  // uploaded by formcut.
  const sync = group(project, "save.sync", "save.sync.hint");
  const syncField = document.createElement("input");
  syncField.type = "text";
  syncField.placeholder = text("A folder your sync client carries, or empty");
  syncField.value = engine.snapshot.syncFolder ?? "";
  syncField.addEventListener("change", () => engine.dispatch("project.sync-folder", syncField.value));
  row(sync, "save.syncfolder", syncField);
  engine.subscribe(() => {
    const value = engine.snapshot.syncFolder ?? "";
    if (syncField.value !== value && document.activeElement !== syncField) syncField.value = value;
  });

  // --- playback --------------------------------------------------------------
  const playback = view("playback");
  // The preview's size is chosen beside the monitor (quarter, half, full);
  // the select that lived here emitted an event nothing listened to.
  const preview = group(playback, "set.preview", "set.preview.hint");
  const previewNote = document.createElement("span");
  previewNote.className = "set-note";
  previewNote.textContent = text("Quarter, half or full size: the control sits beside the picture");
  row(preview, "set.previewsize", previewNote);
  const proxyRows = group(playback, "proxy.title", "proxy.hint");
  const proxyBox = document.createElement("input");
  proxyBox.type = "checkbox";
  proxyBox.dataset.proxyEnabled = "";
  const proxySize = document.createElement("select");
  proxySize.dataset.proxySize = "";
  row(proxyRows, "proxy.use", proxyBox);
  row(proxyRows, "proxy.size", proxySize);
  const proxyNote = document.createElement("span");
  proxyNote.className = "set-note";
  proxyNote.hidden = true;
  proxyRows.append(proxyNote);
  type ProxySettings = { enabled: boolean; size: number; sizes: number[] };
  const showProxySettings = (settings: ProxySettings) => {
    proxyBox.checked = settings.enabled;
    const wanted = settings.sizes.map(String).join(",");
    if ([...proxySize.options].map((option) => option.value).join(",") !== wanted) {
      proxySize.replaceChildren(...settings.sizes.map((value) => new Option(`${value} px`, String(value))));
    }
    proxySize.value = String(settings.size);
    proxyNote.hidden = true;
  };
  const proxyFailed = (error: unknown) => {
    proxyNote.textContent = error instanceof Error ? error.message : String(error);
    proxyNote.hidden = false;
  };
  const sendProxySettings = (patch: Partial<ProxySettings>) =>
    api<ProxySettings>("/api/proxies/settings", patch).then(showProxySettings, (error) => {
      proxyFailed(error);
      return api<ProxySettings>("/api/proxies/settings").then(showProxySettings, () => {});
    });
  proxyBox.addEventListener("change", () => void sendProxySettings({ enabled: proxyBox.checked }));
  proxySize.addEventListener("change", () => void sendProxySettings({ size: Number(proxySize.value) }));
  const loadProxySettings = () => void api<ProxySettings>("/api/proxies/settings").then(showProxySettings, proxyFailed);

  // --- appearance ------------------------------------------------------------
  const appearance = view("appearance");
  const languages = document.createElement("select");
  languages.className = "mini-select";
  languages.dataset.language = "";
  // The locales that ship as files (and any a person drops in) arrive after this list is built, so it is filled again then.
  const listLanguages = () => {
    languages.replaceChildren(...LOCALE_NAMES.map((entry) => {
      const option = document.createElement("option");
      option.value = entry.code;
      option.textContent = entry.name;
      option.dataset.noI18n = "";
      option.selected = entry.code === locale;
      return option;
    }));
  };
  listLanguages();
  document.addEventListener("formcut:locales", listLanguages);
  languages.addEventListener("change", () => setLocale(languages.value));
  row(group(appearance, "start.language"), "home.language", languages);
  const themes = group(appearance, "set.profiles");
  const cards = new Map<string, HTMLElement>();
  const looks = (host: HTMLElement, profiles: Profile[]) => {
    const grid = document.createElement("div");
    grid.className = "theme-grid";
    host.append(grid);
    for (const profile of profiles) grid.append(lookCard(profile));
  };
  const lookCard = (profile: Profile) => {
    const card = document.createElement("button");
    card.type = "button";
    card.className = "theme-card";
    card.dataset.theme = profile.id;
    card.innerHTML = `<span class="theme-swatch" data-theme-preview="${profile.id}"><i></i><i></i><i></i></span><span class="theme-name">${profile.label}</span>`;
    card.addEventListener("click", () => {
      setTheme(profile.id);
      markTheme();
    });
    cards.set(profile.id, card);
    return card;
  };
  looks(themes, FAMILY_LOOKS);
  looks(group(appearance, "set.more"), MORE_LOOKS);

  const accentRows = group(appearance, "set.accent", "set.accent.hint");
  const swatches = document.createElement("div");
  swatches.className = "accent-row";
  const accentButtons = new Map<string, HTMLElement>();
  for (const hex of ACCENTS) {
    const swatch = document.createElement("button");
    swatch.className = "accent-swatch";
    swatch.style.background = hex;
    swatch.dataset.accent = hex;
    swatch.title = hex;
    swatch.addEventListener("click", () => {
      setAccent(hex);
      markAccent();
    });
    accentButtons.set(hex, swatch);
    swatches.append(swatch);
  }
  const custom = document.createElement("input");
  custom.type = "color";
  custom.className = "accent-custom";
  custom.addEventListener("input", () => {
    setAccent(custom.value);
    markAccent();
  });
  const reset = document.createElement("button");
  reset.className = "tool-chip";
  reset.textContent = t("set.accent.default");
  reset.addEventListener("click", () => {
    setAccent(null);
    markAccent();
  });
  swatches.append(custom, reset);
  accentRows.append(swatches);

  const sizeRows = group(appearance, "scale.title", "scale.hint");
  const sizes = document.createElement("div");
  sizes.className = "seg scale-presets";
  const sizeButtons = new Map<number, HTMLButtonElement>();
  for (const value of UI_SCALE_PRESETS) {
    const preset = document.createElement("button");
    preset.type = "button";
    preset.textContent = `${Math.round(value * 100)}%`;
    preset.addEventListener("click", () => void setScale(value));
    sizeButtons.set(value, preset);
    sizes.append(preset);
  }
  sizeRows.append(sizes);
  const customSize = numberField(100, 50, 200);
  row(sizeRows, "scale.custom", customSize);
  customSize.addEventListener("change", () => void setScale(Number(customSize.value) / 100));
  const markScale = (scale = readScale()) => {
    for (const [value, preset] of sizeButtons) {
      const on = Math.abs(value - scale) < 0.001;
      if (preset.classList.contains("is-active") !== on) preset.classList.toggle("is-active", on);
    }
    const percent = String(Math.round(scale * 100));
    if (customSize.value !== percent && document.activeElement !== customSize) customSize.value = percent;
  };
  markScale();
  document.addEventListener(UI_SCALE_EVENT, () => markScale());

  const menuRows = group(appearance, "desk.group");
  const menuSection = menuRows.parentElement!;
  menuSection.hidden = true;
  const menuBox = document.createElement("input");
  menuBox.type = "checkbox";
  row(menuRows, "desk.menu", menuBox);
  const showEntry = (status: EntryStatus | null) => {
    if (!status) return;
    if (menuSection.hidden === status.appimage) menuSection.hidden = !status.appimage;
    if (menuBox.checked !== status.enabled) menuBox.checked = status.enabled;
  };
  void entryStatus().then(showEntry);
  menuBox.addEventListener("change", () => void setEntry(menuBox.checked).then(showEntry));
  const barRows = group(appearance, "titlebar.group", "titlebar.hint");
  const barSection = barRows.parentElement!;
  barSection.hidden = true;
  const barBox = document.createElement("input");
  barBox.type = "checkbox";
  row(barRows, "titlebar.desktop", barBox);
  void desktopTitlebar().then((on) => {
    if (on === null) return;
    barSection.hidden = false;
    if (barBox.checked !== on) barBox.checked = on;
  });
  barBox.addEventListener("change", () => void setDesktopTitlebar(barBox.checked));

  // --- AI providers ----------------------------------------------------------
  // One panel per provider, all state from the engine: the key lives there, so
  // the interface is told whether one is configured and its last four
  // characters, never the key itself.
  const providersView = view("providers");
  const providerPanels = new Map<string, { status: HTMLElement; hint: HTMLElement; input: HTMLInputElement }>();

  const drawProviderState = (state: { id: string; label: string; configured: boolean; source: string; hint: string; envName: string; ok?: boolean; detail?: string }) => {
    const panel = providerPanels.get(state.id);
    if (!panel) return;
    const key = !state.configured ? "prov.nokey" : state.ok === false ? "prov.failed" : state.ok ? "prov.connected" : "prov.configured";
    panel.status.textContent = t(key);
    panel.status.dataset.state = !state.configured ? "none" : state.ok === false ? "bad" : state.ok ? "good" : "set";
    panel.hint.textContent = state.detail
      ? state.detail
      : state.configured
        ? `${t("prov.source." + state.source)}${state.hint ? ` (…${state.hint})` : ""}`
        : `${t("prov.setenv")} ${state.envName}`;
  };

  const refreshProviders = async () => {
    try {
      const list = await api("/api/providers", undefined, "GET") as Array<Parameters<typeof drawProviderState>[0]>;
      for (const state of list) drawProviderState(state);
    } catch {
      // The engine is unreachable; the panels keep their last known state.
    }
  };

  // Language models (C2): every preset and providers of your own, one active; the key goes to the engine's key
  // store and only its last four characters come back. The Assistant switch sits with them, off by default.
  type LanguageEntry = { id: string; kind: string; name: string; base_url: string; model: string; configured: boolean; hint: string; needsKey: boolean; addressEditable: boolean };
  type LanguageState = { providers: { active: string; list: LanguageEntry[] }; assistant: { enabled: boolean }; keys: string };
  const llmRows = group(providersView, "llm.title", "llm.hint");
  const llmPick = document.createElement("select");
  row(llmRows, "llm.provider", llmPick);
  const llmName = document.createElement("input");
  llmName.type = "text";
  const llmNameRow = row(llmRows, "llm.name", llmName);
  const llmAddress = document.createElement("input");
  llmAddress.type = "url";
  llmAddress.spellcheck = false;
  row(llmRows, "llm.address", llmAddress);
  const llmModel = document.createElement("input");
  llmModel.type = "text";
  llmModel.spellcheck = false;
  const llmModels = document.createElement("datalist");
  llmModels.id = "llm-models";
  llmModel.setAttribute("list", llmModels.id);
  row(llmRows, "llm.model", llmModel).append(llmModels);
  const llmKeyLine = document.createElement("div");
  llmKeyLine.className = "prov-entry";
  const llmKey = document.createElement("input");
  llmKey.type = "password";
  llmKey.autocomplete = "off";
  llmKey.placeholder = t("prov.placeholder");
  const llmSave = document.createElement("button");
  llmSave.className = "tool-chip";
  llmSave.textContent = t("prov.save");
  const llmClear = document.createElement("button");
  llmClear.className = "tool-chip";
  llmClear.textContent = t("prov.clear");
  llmKeyLine.append(llmKey, llmSave, llmClear);
  const llmTools = document.createElement("div");
  llmTools.className = "prov-entry";
  const llmList = document.createElement("button");
  llmList.className = "tool-chip";
  llmList.textContent = t("llm.models");
  const llmAdd = document.createElement("button");
  llmAdd.className = "tool-chip";
  llmAdd.textContent = t("llm.add");
  const llmRemove = document.createElement("button");
  llmRemove.className = "tool-chip";
  llmRemove.textContent = t("llm.remove");
  llmTools.append(llmList, llmAdd, llmRemove);
  const llmState = document.createElement("div");
  llmState.className = "prov-state";
  const llmBadge = document.createElement("span");
  llmBadge.className = "prov-badge";
  const llmNote = document.createElement("small");
  llmNote.className = "panel-note";
  llmState.append(llmBadge, llmNote);
  const llmWhere = document.createElement("small");
  llmWhere.className = "panel-note";
  llmRows.append(llmKeyLine, llmTools, llmState, llmWhere);
  const assistantBox = document.createElement("input");
  assistantBox.type = "checkbox";
  row(llmRows, "llm.assistant", assistantBox);
  const assistantNote = document.createElement("small");
  assistantNote.className = "panel-note";
  assistantNote.textContent = t("llm.assistant.hint");
  llmRows.append(assistantNote);
  let llm: LanguageState | null = null;
  const llmActive = () => llm?.providers.list.find((entry) => entry.id === llm!.providers.active) ?? null;
  const setValue = (input: HTMLInputElement, value: string) => { if (input.value !== value && document.activeElement !== input) input.value = value; };
  const paintLanguage = (state: LanguageState) => {
    llm = state;
    const ids = state.providers.list.map((entry) => entry.id);
    for (const option of [...llmPick.options]) if (!ids.includes(option.value)) option.remove();
    for (const entry of state.providers.list) {
      let option = [...llmPick.options].find((o) => o.value === entry.id);
      if (!option) { option = new Option(entry.name, entry.id); llmPick.add(option); }
      if (option.text !== entry.name) option.text = entry.name;
    }
    if (llmPick.value !== state.providers.active) llmPick.value = state.providers.active;
    const entry = llmActive();
    if (!entry) return;
    if (llmNameRow.hidden === (entry.kind === "custom")) llmNameRow.hidden = entry.kind !== "custom";
    setValue(llmName, entry.name);
    setValue(llmAddress, entry.base_url);
    if (llmAddress.readOnly === entry.addressEditable) llmAddress.readOnly = !entry.addressEditable;
    setValue(llmModel, entry.model);
    if (llmRemove.hidden === (entry.kind === "custom")) llmRemove.hidden = entry.kind !== "custom";
    const badge = entry.configured ? t("prov.configured") : entry.needsKey ? t("prov.nokey") : t("llm.nokeyneeded");
    if (llmBadge.textContent !== badge) llmBadge.textContent = badge;
    llmBadge.dataset.state = entry.configured || !entry.needsKey ? "set" : "none";
    const hint = entry.configured && entry.hint ? `(…${entry.hint})` : "";
    if (llmNote.textContent !== hint) llmNote.textContent = hint;
    if (llmWhere.textContent !== state.keys) llmWhere.textContent = state.keys;
    if (assistantBox.checked !== state.assistant.enabled) assistantBox.checked = state.assistant.enabled;
  };
  const llmSay = (error: unknown) => { llmNote.textContent = error instanceof Error ? error.message : t("prov.failed"); };
  const llmPut = (body: Record<string, unknown>) => api("/api/providers/models", body, "PUT").then((state) => {
    paintLanguage(state as LanguageState);
    document.dispatchEvent(new CustomEvent("formcut:assistant", { detail: (state as LanguageState).assistant }));
  }).catch(llmSay);
  void api("/api/providers/models", undefined, "GET").then((state) => paintLanguage(state as LanguageState)).catch(() => undefined);
  llmPick.addEventListener("change", () => { llmModels.replaceChildren(); void llmPut({ active: llmPick.value }); });
  const saveEntry = () => { const entry = llmActive(); if (entry) void llmPut({ entry: { id: entry.id, name: llmName.value, base_url: entry.addressEditable ? llmAddress.value : "", model: llmModel.value } }); };
  for (const input of [llmName, llmAddress, llmModel]) input.addEventListener("change", saveEntry);
  llmSave.addEventListener("click", () => {
    const entry = llmActive();
    if (!entry || !llmKey.value.trim()) return;
    void api(`/api/providers/models/${encodeURIComponent(entry.id)}/key`, { key: llmKey.value.trim() }).then((state) => { llmKey.value = ""; paintLanguage(state as LanguageState); }).catch(llmSay);
  });
  llmClear.addEventListener("click", () => {
    const entry = llmActive();
    if (entry) void api(`/api/providers/models/${encodeURIComponent(entry.id)}/key`, undefined, "DELETE").then((state) => paintLanguage(state as LanguageState)).catch(llmSay);
  });
  llmList.addEventListener("click", () => {
    const entry = llmActive();
    if (!entry) return;
    llmNote.textContent = t("prov.testing");
    void api(`/api/providers/models/${encodeURIComponent(entry.id)}/list`, {}).then((reply) => {
      const models = (reply as { models: Array<{ id: string }> }).models;
      llmModels.replaceChildren(...models.map((model) => new Option(model.id, model.id)));
      llmNote.textContent = t("llm.found").replace("{count}", String(models.length));
    }).catch(llmSay);
  });
  llmAdd.addEventListener("click", () => void llmPut({ add: { name: t("llm.mine"), base_url: "http://127.0.0.1:8080/v1", model: "" } }));
  llmRemove.addEventListener("click", () => { const entry = llmActive(); if (entry?.kind === "custom") void llmPut({ remove: entry.id }); });
  assistantBox.addEventListener("change", () => void llmPut({ assistant: assistantBox.checked }));

  for (const [id, label] of [["pexels", "Pexels"], ["elevenlabs", "ElevenLabs"], ["topaz", "Topaz Labs"]] as const) {
    const rows = group(providersView, label, `prov.${id}.use`);
    const stateLine = document.createElement("div");
    stateLine.className = "prov-state";
    stateLine.innerHTML = `<span class="prov-badge" data-state="none">${t("prov.nokey")}</span><small class="panel-note"></small>`;
    const status = stateLine.querySelector<HTMLElement>(".prov-badge")!;
    const hint = stateLine.querySelector<HTMLElement>("small")!;
    const entry = document.createElement("div");
    entry.className = "prov-entry";
    const input = document.createElement("input");
    input.type = "password";
    input.autocomplete = "off";
    input.placeholder = t("prov.placeholder");
    const save = document.createElement("button");
    save.className = "tool-chip";
    save.textContent = t("prov.save");
    const test = document.createElement("button");
    test.className = "tool-chip";
    test.textContent = t("prov.test");
    const clear = document.createElement("button");
    clear.className = "tool-chip";
    clear.textContent = t("prov.clear");
    entry.append(input, save, test, clear);
    rows.append(stateLine, entry);
    providerPanels.set(id, { status, hint, input });

    save.addEventListener("click", () => void (async () => {
      if (!input.value.trim()) return;
      try {
        drawProviderState(await api(`/api/providers/${id}/key`, { key: input.value.trim() }) as Parameters<typeof drawProviderState>[0]);
        input.value = "";
      } catch (error) {
        hint.textContent = error instanceof Error ? error.message : t("prov.failed");
      }
    })());
    test.addEventListener("click", () => void (async () => {
      hint.textContent = t("prov.testing");
      try {
        drawProviderState(await api(`/api/providers/${id}/test`, {}) as Parameters<typeof drawProviderState>[0]);
      } catch (error) {
        hint.textContent = error instanceof Error ? error.message : t("prov.failed");
      }
    })());
    clear.addEventListener("click", () => void (async () => {
      try {
        drawProviderState(await api(`/api/providers/${id}/key`, undefined, "DELETE") as Parameters<typeof drawProviderState>[0]);
      } catch (error) {
        hint.textContent = error instanceof Error ? error.message : t("prov.failed");
      }
    })());
  }

  // Hosted speech has a generate action here, because a provider panel that can
  // only be tested is not much use: the same path the Studio speech page takes
  // for the local runtime, through the hosted endpoint.
  buildWebhooks(group(providersView, "hooks.title", "hooks.use"));
  buildTikTokSettings(group(providersView, "TikTok", "prov.tiktok.use"));
  buildInstagramSettings(group(providersView, "Instagram", "prov.instagram.use"));
  buildCloudSettings(group(providersView, "Google Drive", "prov.google.use"), "google");
  buildCloudSettings(group(providersView, "Dropbox", "prov.dropbox.use"), "dropbox");
  buildRemoteSettings(group(providersView, "remote.title", "prov.remote.use"));
  const speechRows = group(providersView, "prov.generate", "prov.generate.hint");
  const speechText = document.createElement("input");
  speechText.type = "text";
  speechText.placeholder = t("prov.generate.placeholder");
  const speechGo = document.createElement("button");
  speechGo.className = "tool-chip";
  speechGo.textContent = t("prov.generate.go");
  const speechNote = document.createElement("small");
  speechNote.className = "panel-note";
  const speechLine = document.createElement("div");
  speechLine.className = "prov-entry";
  speechLine.append(speechText, speechGo);
  speechRows.append(speechLine, speechNote);
  speechGo.addEventListener("click", () => void (async () => {
    const phrase = speechText.value.trim();
    if (!phrase) return;
    speechNote.textContent = t("prov.generate.working");
    const start = engine.snapshot.playhead;
    const timelineId = engine.snapshot.timelines[engine.snapshot.activeTimeline].id;
    try {
      const media = await api("/api/tts/speak", { text: phrase }) as { id: string; name: string; duration: number };
      await bin.load();
      if (engine.snapshot.timelines[engine.snapshot.activeTimeline].id !== timelineId) {
        speechNote.textContent = t("prov.generate.moved");
        return;
      }
      const tracks = engine.snapshot.timelines[engine.snapshot.activeTimeline].tracks;
      const trackIndex = Math.max(0, tracks.findIndex((track) => /audio/i.test(track.name)));
      engine.dispatch("clip.add", { trackIndex, clip: { id: crypto.randomUUID(), kind: "audio", label: media.name, mediaId: media.id, start, duration: media.duration } });
      speechNote.textContent = t("prov.generate.added");
    } catch (error) {
      speechNote.textContent = error instanceof Error ? error.message : t("prov.failed");
    }
  })());

  // --- connections -----------------------------------------------------------
  // What the orchestration surface looks like from inside the app: who is
  // driving, what they last asked for, and live job activity from the event
  // stream. Cancellation is available here too, so either side can stop a job.
  const connectionsView = view("connections");
  // Connecting an agent comes first: Claude Code, Codex, Cursor or any MCP client
  // runs formcut's own server, which finds the running app by itself.
  const agentRows = group(connectionsView, "conn.agents", "conn.agents.hint");
  const agentList = document.createElement("div");
  agentList.className = "agent-list";
  agentRows.append(agentList);
  const drawAgents = async () => {
    if (agentList.childElementCount) return;
    const res = await fetch("/api/agents/connect");
    if (!res.ok) return;
    const data = (await res.json()) as { portal?: { portal: boolean; folder: string }; clients: Array<{ id: string; name: string; kind: string; file: string | null; text: string }> };
    if (data.portal?.portal) {
      const portal = document.createElement("small");
      portal.className = "panel-note";
      portal.textContent = t("conn.portal").replace("{folder}", data.portal.folder);
      agentList.append(portal);
    }
    for (const client of data.clients) {
      const card = document.createElement("div");
      card.className = "agent-card";
      const head = document.createElement("div");
      head.className = "agent-head";
      const name = document.createElement("strong");
      name.textContent = client.id === "any" ? t("conn.agents.any") : client.name;
      const copy = document.createElement("button");
      copy.type = "button";
      copy.className = "tool-chip";
      copy.textContent = t("conn.agents.copy");
      head.append(name, copy);
      const where = document.createElement("small");
      where.textContent = client.file ? t("conn.agents.addTo").replace("{file}", client.file) : t("conn.agents.runThis");
      const snippet = document.createElement("pre");
      snippet.className = "agent-snippet";
      snippet.textContent = client.text;
      copy.addEventListener("click", () => {
        void navigator.clipboard.writeText(client.text).then(() => {
          copy.textContent = t("conn.agents.copied");
          window.setTimeout(() => (copy.textContent = t("conn.agents.copy")), 1600);
        });
      });
      card.append(head, where, snippet);
      agentList.append(card);
    }
  };
  const accessRows = group(connectionsView, "access.title", "access.hint");
  const accessSelect = document.createElement("select");
  for (const choice of ["ask", "allowed", "blocked"]) accessSelect.add(new Option(t(`access.${choice}`), choice));
  row(accessRows, "access.choice", accessSelect);
  const accessStatus = document.createElement("small");
  accessStatus.className = "access-status";
  accessRows.append(accessStatus);
  const paintAccess = (state: AccessState, note = "") => {
    if (accessSelect.value !== state.choice) accessSelect.value = state.choice;
    const line = note || state.notice || (state.seal === "unavailable" ? t("access.nokeychain") : "");
    if (accessStatus.textContent !== line) accessStatus.textContent = line;
  };
  const readAccess = () => api<AccessState>("/api/agent-access").then((state) => paintAccess(state)).catch(() => undefined);
  accessSelect.addEventListener("change", () => {
    void api<AccessState>("/api/agent-access", { choice: accessSelect.value }, "PUT")
      .then((state) => paintAccess(state))
      .catch((error: Error) => { void readAccess().then(() => { if (accessStatus.textContent !== error.message) accessStatus.textContent = error.message; }); });
  });
  void readAccess();
  const tourRows = group(connectionsView, "conn.dock");
  const tourAgain = document.createElement("button");
  tourAgain.type = "button";
  tourAgain.className = "tool-chip";
  tourAgain.textContent = t("conn.dock.tour");
  row(tourRows, "conn.dock.name", tourAgain);
  const tourNote = document.createElement("small");
  tourNote.className = "tour-note";
  tourRows.append(tourNote);
  tourAgain.addEventListener("click", () => {
    const words = repeatDockTour(close) ? "" : t("conn.dock.next");
    if (tourNote.textContent !== words) tourNote.textContent = words;
  });
  const sessionRows = group(connectionsView, "conn.sessions", "conn.sessions.hint");
  const sessionList = document.createElement("div");
  sessionList.className = "conn-list";
  sessionRows.append(sessionList);
  const activityRows = group(connectionsView, "conn.activity", "conn.activity.hint");
  const activityList = document.createElement("div");
  activityList.className = "conn-list conn-activity";
  activityRows.append(activityList);

  const live = new Map<string, { status: string; progress: number; kind: string }>();

  const drawSessions = async () => {
    try {
      const sessions = await api("/api/orchestration/sessions", undefined, "GET") as Array<{
        id: string; name: string; agent: string; operations: Array<{ method: string }>;
      }>;
      sessionList.replaceChildren();
      if (!sessions.length) {
        const note = document.createElement("p");
        note.className = "panel-note";
        note.textContent = t("conn.none");
        sessionList.append(note);
        return;
      }
      for (const session of sessions) {
        const row = document.createElement("div");
        row.className = "panel-row";
        const last = session.operations.at(-1)?.method ?? "";
        row.innerHTML = `<span>${escapeHtml(String(session.name))}${session.agent ? ` · ${escapeHtml(String(session.agent))}` : ""}</span><span>${session.operations.length} ${t("conn.calls")}${last ? ` · ${escapeHtml(String(last))}` : ""}</span>`;
        sessionList.append(row);
      }
    } catch {
      // The engine is unreachable; the list keeps what it had.
    }
  };

  const drawActivity = () => {
    activityList.replaceChildren();
    if (!live.size) {
      const note = document.createElement("p");
      note.className = "panel-note";
      note.textContent = t("conn.idle");
      activityList.append(note);
      return;
    }
    for (const [id, job] of [...live].reverse().slice(0, 6)) {
      const row = document.createElement("div");
      row.className = "panel-row";
      const percent = Math.round(job.progress * 100);
      row.innerHTML = `<span>${escapeHtml(String(job.kind))} · ${escapeHtml(String(t("conn.status." + job.status) || job.status))}${job.status === "running" ? ` ${percent}%` : ""}</span>`;
      if (job.status === "running") {
        const stop = document.createElement("button");
        stop.className = "tool-chip";
        stop.textContent = t("conn.cancel");
        stop.addEventListener("click", () => void api(`/api/jobs/${id}`, undefined, "DELETE").catch(() => {}));
        row.append(stop);
      }
      activityList.append(row);
    }
  };

  // One stream for the whole app, opened when the tab is first shown and left
  // open: the engine keeps it warm and a reconnect would lose backlog position.
  let stream: EventSource | undefined;
  const openStream = () => {
    if (stream) return;
    stream = new EventSource("/api/orchestration/events");
    stream.addEventListener("message", (event) => {
      try {
        const payload = JSON.parse((event as MessageEvent<string>).data) as Record<string, unknown>;
        if (payload.kind === "job" && typeof payload.job === "string") {
          live.set(payload.job, {
            status: String(payload.status ?? "running"),
            progress: Number(payload.progress ?? 0),
            kind: String(payload.job_kind ?? "job"),
          });
          drawActivity();
        }
        if (String(payload.kind).startsWith("session") || payload.kind === "operation") void drawSessions();
      } catch {
        // A malformed frame is skipped rather than breaking the listener.
      }
    });
  };

  const providerNote = document.createElement("p");
  providerNote.className = "panel-note";
  providerNote.textContent = t("prov.note");
  providersView.append(providerNote);

  // --- plugins: the folders each format is looked for in (2.34.0) ------------
  type FolderRow = { path: string; exists: boolean };
  type FolderListing = { added: Record<string, FolderRow[]>; standard: Record<string, FolderRow[]>; plugins?: { plugins: unknown[] } };
  const pluginsView = view("plugins");
  const pluginNote = document.createElement("p");
  pluginNote.className = "panel-note";
  pluginNote.textContent = t("plug.folders.hint");
  const pluginCount = document.createElement("p");
  pluginCount.className = "panel-note";
  pluginCount.dataset.pluginCount = "";
  pluginsView.append(pluginNote);
  const folderLists = new Map<string, HTMLElement>();
  const folderRows = new Map<string, HTMLElement>();
  const formats = [["vst3", "VST3"], ["clap", "CLAP"], ["lv2", "LV2"], ["ofx", "OFX"]] as const;
  const dialogsReady = fetch("/api/system/dialogs").then((r) => r.json()).then((d) => !!d.available).catch(() => false);
  const folderRow = (format: string, entry: FolderRow, added: boolean) => {
    const key = `${format}\n${added ? "+" : "="}\n${entry.path}`;
    let line = folderRows.get(key);
    if (!line) {
      line = document.createElement("div");
      line.className = "plug-folder";
      line.dataset.folder = entry.path;
      line.innerHTML = `<code></code><small data-state></small>${added ? `<button type="button" class="tool-chip" data-remove-folder>${t("plug.folder.remove")}</button>` : ""}`;
      line.querySelector("code")!.textContent = entry.path;
      line.querySelector("[data-remove-folder]")?.addEventListener("click", () => void changeFolders("/api/plugins/folders/remove", format, entry.path));
      folderRows.set(key, line);
    }
    const state = line.querySelector<HTMLElement>("[data-state]")!;
    const said = added ? (entry.exists ? "" : t("plug.folder.missing")) : (entry.exists ? t("plug.folder.standard") : `${t("plug.folder.standard")} · ${t("plug.folder.missing")}`);
    if (state.textContent !== said) state.textContent = said;
    line.classList.toggle("is-missing", !entry.exists);
    return line;
  };
  const showFolders = (listing: FolderListing) => {
    for (const [format] of formats) {
      const list = folderLists.get(format);
      if (!list) continue;
      reconcile(list, [
        ...(listing.added[format] ?? []).map((entry) => folderRow(format, entry, true)),
        ...(listing.standard[format] ?? []).map((entry) => folderRow(format, entry, false)),
      ]);
    }
    if (listing.plugins) {
      const said = t("plug.found").replace("{n}", String(listing.plugins.plugins.length));
      if (pluginCount.textContent !== said) pluginCount.textContent = said;
      pluginsScanned(listing.plugins as PluginListing);
    }
  };
  const changeFolders = async (route: string, format: string, path: string) => {
    try {
      showFolders(await api<FolderListing>(route, { format, path }));
    } catch (error) {
      window.alert(error instanceof Error ? error.message : String(error));
    }
  };
  for (const [format, label] of formats) {
    const section = document.createElement("section");
    section.className = "panel-section";
    section.dataset.pluginFormat = format;
    section.innerHTML = `<div class="panel-section-head"><span translate="no"></span></div><div class="panel-rows"><div class="plug-folders" data-folders></div><div class="plug-folder-add"><input type="text" data-folder-path spellcheck="false" placeholder="${escapeHtml(t("plug.folder.placeholder"))}" /><button type="button" class="tool-chip" data-choose-folder hidden>${t("plug.folder.choose")}</button><button type="button" class="tool-chip is-primary" data-add-folder>${icon("plus")}${t("plug.folder.add")}</button></div></div>`;
    section.querySelector(".panel-section-head span")!.textContent = label;
    folderLists.set(format, section.querySelector<HTMLElement>("[data-folders]")!);
    const field = section.querySelector<HTMLInputElement>("[data-folder-path]")!;
    const add = async () => {
      if (!field.value.trim()) return;
      await changeFolders("/api/plugins/folders", format, field.value.trim());
      field.value = "";
    };
    section.querySelector("[data-add-folder]")!.addEventListener("click", () => void add());
    field.addEventListener("keydown", (event) => { if (event.key === "Enter") void add(); });
    const choose = section.querySelector<HTMLButtonElement>("[data-choose-folder]")!;
    void dialogsReady.then((ready) => { choose.hidden = !ready; });
    choose.addEventListener("click", () => void (async () => {
      const chosen = await api<{ paths: string[] }>("/api/system/choose", { kind: "folder", title: label }).catch(() => ({ paths: [] as string[] }));
      if (chosen.paths[0]) await changeFolders("/api/plugins/folders", format, chosen.paths[0]);
    })());
    pluginsView.append(section);
  }
  const rescanRow = document.createElement("div");
  rescanRow.className = "plug-folder-add";
  rescanRow.innerHTML = `<button type="button" class="tool-chip" data-rescan>${icon("reset")}${t("plug.rescan")}</button>`;
  rescanRow.append(pluginCount);
  rescanRow.querySelector("[data-rescan]")!.addEventListener("click", () => void (async () => {
    const found = await api<{ plugins: unknown[] }>("/api/plugins/scan", { force: true }).catch(() => null);
    if (found) showFolders({ ...(await api<FolderListing>("/api/plugins/folders").catch(() => ({ added: {}, standard: {} }))), plugins: found });
  })());
  pluginsView.append(rescanRow);
  void api<FolderListing>("/api/plugins/folders").then(showFolders).catch(() => undefined);

  // --- advanced --------------------------------------------------------------
  const advanced = view("advanced");
  view("interface").append(buildModePanel());
  const keys = group(advanced, "set.keys", "set.keys.hint");
  const keysNote = document.createElement("p");
  keysNote.className = "panel-note";
  keysNote.textContent = t("set.keys.note");
  keys.append(keysNote);
  // H.264 through Cisco's OpenH264 where the computer has no H.264 encoder. Cisco's
  // licence asks for a switch, its notice beside the switch, and the licence itself.
  const h264 = group(advanced, "set.h264", "set.h264.hint");
  const h264Body = document.createElement("div");
  h264Body.className = "h264-panel";
  h264.append(h264Body);
  const drawH264 = async () => {
    const res = await fetch("/api/codecs/openh264");
    if (!res.ok) return;
    const s = (await res.json()) as { supported: boolean; enabled: boolean; installed: boolean; needed: boolean; version: string; notice: string };
    h264Body.replaceChildren();
    const row = document.createElement("label");
    row.className = "h264-toggle";
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = s.enabled;
    box.disabled = !s.supported;
    box.addEventListener("change", async () => {
      await fetch("/api/codecs/openh264", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ enabled: box.checked }) });
      void drawH264();
    });
    const label = document.createElement("span");
    label.textContent = t("set.h264.use");
    row.append(box, label);
    const notice = document.createElement("p");
    notice.className = "h264-notice";
    notice.textContent = s.notice;
    const state = document.createElement("small");
    state.textContent = !s.supported ? t("set.h264.unsupported") : !s.needed ? t("set.h264.notNeeded") : !s.enabled ? t("set.h264.off") : s.installed ? t("set.h264.installed").replace("{version}", s.version) : t("set.h264.pending");
    const patent = document.createElement("small");
    patent.textContent = t("set.h264.patent");
    const actions = document.createElement("div");
    actions.className = "h264-actions";
    const text = document.createElement("pre");
    text.className = "agent-snippet h264-licence";
    text.hidden = true;
    const show = document.createElement("button");
    show.type = "button";
    show.className = "tool-chip";
    show.textContent = t("set.h264.licence");
    show.addEventListener("click", async () => {
      if (!text.textContent) text.textContent = await (await fetch("/api/codecs/openh264/licence")).text();
      text.hidden = !text.hidden;
    });
    actions.append(show);
    if (s.installed) {
      const drop = document.createElement("button");
      drop.type = "button";
      drop.className = "tool-chip";
      drop.textContent = t("set.h264.remove");
      drop.addEventListener("click", async () => {
        await fetch("/api/codecs/openh264", { method: "DELETE" });
        void drawH264();
      });
      actions.append(drop);
    }
    h264Body.append(row, notice, state, patent, actions, text);
  };
  void drawH264();
  const reseter = group(advanced, "set.reset", "set.reset.hint");
  const clearAppearance = document.createElement("button");
  clearAppearance.className = "tool-chip";
  clearAppearance.textContent = t("set.reset.appearance");
  clearAppearance.addEventListener("click", () => {
    setTheme(DEFAULT_THEME);
    setAccent(null);
    markTheme();
    markAccent();
  });
  reseter.append(clearAppearance);

  const about = group(view("about"), "set.about");
  for (const [line, translated] of [[`formcut v${__APP_VERSION__}`, false], ["Copyright 2026 NodeAgentc, Inc.", false], [t("set.about.licence"), true]] as const) {
    const note = document.createElement("p");
    note.className = "panel-note";
    note.textContent = line;
    if (!translated) note.translate = false;
    about.append(note);
  }
  const licence = document.createElement("p");
  licence.className = "panel-note";
  licence.translate = false;
  const licenceLink = document.createElement("a");
  licenceLink.href = "https://github.com/nodemode-dev/formcut/blob/main/LICENSE";
  licenceLink.target = "_blank";
  licenceLink.rel = "noopener";
  licenceLink.textContent = "LICENSE";
  licence.append(licenceLink);
  about.append(licence);
  // THIRD-PARTY-NOTICES.txt: the licence text of every third-party component that ships (setup/notices.py).
  const noticesText = document.createElement("pre");
  noticesText.className = "agent-snippet notices-text";
  noticesText.translate = false;
  noticesText.hidden = true;
  const showNotices = document.createElement("button");
  showNotices.type = "button";
  showNotices.className = "tool-chip";
  showNotices.textContent = t("set.about.notices");
  showNotices.addEventListener("click", async () => {
    if (!noticesText.textContent) {
      const res = await fetch("/api/notices");
      noticesText.textContent = res.ok ? await res.text() : t("set.about.noticesMissing");
    }
    noticesText.hidden = !noticesText.hidden;
  });
  about.append(showNotices, noticesText);

  // --- chrome ----------------------------------------------------------------
  for (const [id, labelKey, glyph] of PAGES) {
    const tab = document.createElement("button");
    tab.className = "set-tab";
    tab.dataset.page = id;
    tab.dataset.feature = `set.${id}`;
    tab.setAttribute("role", "tab");
    tab.title = t(labelKey);
    tab.innerHTML = `${icon(glyph)}<span>${t(labelKey)}</span>`;
    tab.addEventListener("click", () => {
      page = id;
      showPage();
      body.scrollTop = 0;
    });
    tabs.append(tab);
  }

  function markTheme(): void {
    const active = read().theme;
    for (const [id, card] of cards) { card.classList.toggle("is-active", id === active); card.setAttribute("aria-pressed", String(id === active)); }
  }
  function markAccent(): void {
    const accent = read().accent;
    for (const [hex, swatch] of accentButtons) swatch.classList.toggle("is-active", hex === accent);
    if (accent) custom.value = accent;
  }
  function showPage(): void {
    for (const [id, section] of views) section.hidden = id !== page;
    for (const tab of tabs.querySelectorAll<HTMLElement>("[data-page]")) {
      const on = tab.dataset.page === page;
      tab.classList.toggle("is-active", on);
      tab.setAttribute("aria-selected", String(on));
      tab.tabIndex = on ? 0 : -1;
    }
    frame?.redraw();
    const entry = PAGES.find(([id]) => id === page);
    if (entry) q("page-title").textContent = t(entry[1]);
    if (page === "project") {
      const state = engine.snapshot;
      for (const [field, value] of [[width, state.width], [height, state.height], [fps, state.fps]] as const) {
        if (document.activeElement !== field) field.value = field === fps ? rateLabel(value) : String(value);
      }
    }
    if (page === "providers") void refreshProviders();
    if (page === "connections") {
      void drawAgents();
      openStream();
      void drawSessions();
      drawActivity();
    }
    if (page === "appearance") {
      markTheme();
      markAccent();
      markScale();
    }
  }

  let from: HTMLElement | null = null;
  const said = (open: boolean) => { for (const button of document.querySelectorAll("[data-prefs-open]")) button.setAttribute("aria-expanded", String(open)); };
  const close = () => {
    if (scrim.hidden) return;
    scrim.hidden = true;
    said(false);
    (from?.isConnected && from.offsetParent !== null ? from : opener).focus();
  };
  const show = () => {
    if (scrim.hidden) from = document.activeElement instanceof HTMLElement && document.activeElement !== document.body ? document.activeElement : null;
    scrim.hidden = false;
    said(true);
    showPage();
    frame.opened();
    loadProxySettings();
    q("close").focus();
  };
  const frame = frameSettings(scrim, [t("set.collapse"), t("set.expand")], close);
  q("close").addEventListener("click", close);
  scrim.addEventListener("pointerdown", (event) => {
    if (event.target === scrim) close();
  });
  opener.addEventListener("click", show);
  document.addEventListener("keydown", (event) => {
    if (event.key !== "," || !(event.metaKey || event.ctrlKey) || event.shiftKey || event.altKey) return;
    event.preventDefault();
    event.stopPropagation();
    if (scrim.hidden) show(); else close();
  }, true);
  // Other dialogs send people here with the page and the section to show, so
  // "set this up in Settings first" is a button that arrives, not a dead end.
  window.addEventListener("formcut:open-settings", (event) => {
    const wanted = (event as CustomEvent<{ page?: string; section?: string }>).detail ?? {};
    if (wanted.page && PAGES.some(([id]) => id === wanted.page)) page = wanted.page;
    show();
    if (wanted.section) {
      const heading = [...scrim.querySelectorAll<HTMLElement>(".panel-section-head > span")].find((span) => span.textContent === wanted.section);
      heading?.closest(".panel-section")?.scrollIntoView({ block: "start" });
    }
  });
  localizeElement(scrim);
  apply(read(), false);
  showPage();
}
