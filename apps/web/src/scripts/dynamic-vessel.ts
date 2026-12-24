import { createApiClient, type components } from "@vessel-tracker/api-client";
import { languages, messages, translatedValue } from "../lib/catalog";
import { renderAisObservations } from "../lib/ais-observations";
import {
  formatTimestamp,
  photoParts,
  renderPositionRows,
  renderPhotoThumbs,
  splitPhotos,
  vesselFlag,
  vesselHistory,
  vesselIdentifierItems,
  vesselMessages,
  vesselOperatorLink,
  vesselTechnicalDetails,
} from "../lib/vessel";
import { setupVesselCorrection } from "./vessel-correction";

const root = document.querySelector<HTMLElement>("#dynamic-vessel");
const status = root?.querySelector<HTMLElement>("[data-status]");
const retry = root?.querySelector<HTMLButtonElement>("[data-retry]");
const detail = root?.querySelector<HTMLElement>("[data-detail]");
const correction = root?.querySelector<HTMLElement>("[data-vessel-correction]");
const lang = languages.find((item) => item === root?.dataset.lang);
const rawId = new URLSearchParams(location.search).get("id");
const id = rawId && /^[1-9]\d*$/.test(rawId) ? Number(rawId) : NaN;
if (!root || !status || !retry || !detail || !correction || !lang)
  throw new Error("Vessel page is incomplete");

function textElement<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  value: string,
): HTMLElementTagNameMap[K] {
  const element = document.createElement(tag);
  element.textContent = value;
  return element;
}

function appendValue(
  container: HTMLElement,
  value: string,
  info?: components["schemas"]["TranslationFallback"],
  href?: string | null,
) {
  const text = textElement("span", value);
  if (info?.used) text.lang = info.used;
  if (href) {
    const link = document.createElement("a");
    link.href = href;
    link.append(text);
    container.append(link);
  } else {
    container.append(text);
  }
  const t = messages[lang!];
  const notice = info?.missing
    ? t.translationMissing
    : info?.fallback && info.used
      ? `${t.fallbackLanguage}: ${info.used.toUpperCase()}`
      : null;
  if (notice) {
    const label = textElement("span", notice);
    label.className = "translation-notice";
    container.append(label);
  }
}

function appendRow(list: HTMLElement, label: string, definition: HTMLElement) {
  const row = document.createElement("div");
  row.append(textElement("dt", label), definition);
  list.append(row);
}

async function load() {
  status!.textContent = messages[lang!].loading;
  status!.hidden = false;
  retry!.hidden = true;
  detail!.hidden = true;
  try {
    if (!Number.isSafeInteger(id) || id < 1)
      throw new Error("Invalid vessel ID");
    const client = createApiClient({
      baseUrl: root!.dataset.apiBase || location.origin,
    });
    const result = await client.GET("/api/v1/vessels/{id}", {
      params: { path: { id }, query: { lang: lang! } },
    });
    if (!result.response.ok || !result.data)
      throw new Error(
        `Vessel ${id} request failed: HTTP ${result.response.status}`,
      );
    const vessel = result.data.data;
    if (vessel.id !== id) throw new Error("Invalid vessel response");
    const t = messages[lang!];
    const labels = vesselMessages[lang!];
    const translations = result.data.meta.translation_fallback ?? {};
    const { groups, facts } = vesselTechnicalDetails(vessel, lang!);
    const hero = document.createElement("section");
    hero.className = "vessel-hero";
    hero.setAttribute("aria-labelledby", "vessel-title");
    const identity = document.createElement("div");
    identity.className = "vessel-hero__identity";
    const eyebrow = textElement(
      "p",
      `dunaihajok.hu / ${vessel.operating_area.toUpperCase()}`,
    );
    eyebrow.className = "eyebrow";
    const title = document.createElement("div");
    title.className = "vessel-hero__title";
    const heading = textElement("h1", vessel.name);
    heading.id = "vessel-title";
    heading.className = "vessel-hero__name";
    title.append(heading);
    const flag = vesselFlag(vessel, lang!);
    if (flag) {
      const icon = textElement("span", flag.glyph);
      icon.className = "vessel-flag";
      icon.setAttribute("role", "img");
      icon.setAttribute("aria-label", flag.label);
      icon.title = flag.label;
      title.append(icon);
    }
    const traits = document.createElement("ul");
    traits.className = "vessel-traits";
    if (vessel.vessel_category_name) {
      const category = document.createElement("li");
      category.className = "trait trait--type";
      appendValue(
        category,
        vessel.vessel_category_name,
        translations.vessel_category_name,
        vessel.vessel_category_code
          ? `/${lang}/${vessel.operating_area}/hajok/?category=${encodeURIComponent(vessel.vessel_category_code)}`
          : null,
      );
      traits.append(category);
    }
    const state = textElement("li", translatedValue(lang!, vessel.status));
    state.className = "trait";
    traits.append(state);
    identity.append(eyebrow, title, traits);
    const operatorName = vessel.operator_name?.trim();
    if (operatorName) {
      const operator = textElement("p", `${t.operator}: `);
      operator.className = "vessel-hero__operator";
      appendValue(
        operator,
        operatorName,
        translations.operator_name,
        vesselOperatorLink(vessel, lang!),
      );
      identity.append(operator);
    }
    const identifiers = vesselIdentifierItems(vessel, lang!);
    if (identifiers.length) {
      const idList = document.createElement("dl");
      idList.className = "vessel-identifiers";
      idList.setAttribute("aria-label", labels.identifiers);
      for (const { label, value } of identifiers)
        appendRow(idList, label, textElement("dd", value));
      identity.append(idList);
    }

    const media = document.createElement("div");
    media.className = "vessel-hero__media";
    const apiBase = root!.dataset.apiBase || "";
    const { main, gallery } = splitPhotos(vessel.photos);
    const photoList = [...(main ? [main] : []), ...gallery].map((photo) =>
      photoParts(apiBase, id, photo),
    );
    media.dataset.photoGallery = "";
    media.dataset.photoName = vessel.name;
    media.dataset.photos = JSON.stringify(photoList);
    media.hidden = !photoList.length;
    if (main) {
      const figure = document.createElement("figure");
      figure.className = "vessel-photo";
      const open = document.createElement("button");
      open.type = "button";
      open.className = "vessel-photo__open";
      open.dataset.photoOpen = "0";
      open.setAttribute("aria-haspopup", "dialog");
      const image = document.createElement("img");
      image.src = photoList[0]!.src;
      image.alt = vessel.name;
      image.loading = "eager";
      image.setAttribute("fetchpriority", "high");
      open.append(image);
      const parts = photoList[0]!;
      const source = document.createElement("span");
      const sourceLink = textElement("a", parts.sourceLabel);
      if (parts.sourceUrl) {
        sourceLink.href = parts.sourceUrl;
        sourceLink.target = "_blank";
        sourceLink.rel = "noopener noreferrer";
      }
      source.append(`${labels.source}: `, sourceLink);
      const rights = document.createElement("span");
      rights.textContent = `${labels.photoRights}: ${main.rights}`;
      const caption = document.createElement("figcaption");
      caption.append(source, rights);
      figure.append(open, caption);
      media.append(figure);
    }
    if (gallery.length) {
      const thumbs = document.createElement("ul");
      thumbs.className = "vessel-gallery";
      thumbs.dataset.photoThumbs = "";
      renderPhotoThumbs(thumbs, photoList, main ? 1 : 0, labels.photoOpen);
      media.append(thumbs);
    }
    hero.append(identity, media);
    if (facts.length) {
      const factList = document.createElement("dl");
      factList.className = "vessel-facts";
      for (const { label, value } of facts)
        appendRow(factList, label, textElement("dd", value));
      hero.append(factList);
    }
    detail!.replaceChildren(hero);

    const history = vesselHistory(vessel.description);
    if (history.length) {
      const section = document.createElement("section");
      section.className = "vessel-history";
      const copy = document.createElement("div");
      const info = translations.description;
      const paragraphs = document.createElement("div");
      if (info?.used) paragraphs.lang = info.used;
      paragraphs.append(
        ...history.map((paragraph) => textElement("p", paragraph)),
      );
      copy.append(paragraphs);
      if (info?.fallback && info.used) {
        const notice = textElement(
          "span",
          `${t.fallbackLanguage}: ${info.used.toUpperCase()}`,
        );
        notice.className = "translation-notice";
        copy.append(notice);
      }
      section.append(textElement("h2", labels.history), copy);
      detail!.append(section);
    }

    const technical = document.createElement("section");
    technical.className = "vessel-technical";
    const grid = document.createElement("div");
    grid.className = "detail-grid";
    for (const { title, rows } of groups) {
      const panel = document.createElement("section");
      panel.className = "detail-panel";
      const list = document.createElement("dl");
      for (const { label, value, href, translationKey } of rows) {
        const definition = document.createElement("dd");
        appendValue(
          definition,
          value,
          translationKey ? translations[translationKey] : undefined,
          href,
        );
        appendRow(list, label, definition);
      }
      panel.append(textElement("h3", title), list);
      grid.append(panel);
    }
    technical.append(textElement("h2", labels.technical), grid);
    detail!.append(technical);

    const positionPanel = document.createElement("section");
    positionPanel.className = "detail-panel vessel-ais";
    const positionSummary = document.createElement("dl");
    const times = [
      [labels.receptionTime, vessel.last_ais_received_at],
      [labels.positionTime, vessel.last_position_ts],
    ] as const;
    for (const [label, time] of times)
      if (time) {
        appendRow(
          positionSummary,
          label,
          textElement("dd", formatTimestamp(time, lang!)),
        );
      }
    if (vessel.location_text?.trim())
      appendRow(
        positionSummary,
        labels.location,
        textElement("dd", vessel.location_text),
      );
    const positionData = document.createElement("dl");
    positionData.dataset.aisPositionData = "";
    renderPositionRows(positionData, vessel, lang!);
    positionPanel.append(
      textElement("h2", labels.positionTitle),
      positionSummary,
      positionData,
    );
    const raw = document.createElement("details");
    raw.className = "vessel-ais__raw";
    const observations = document.createElement("dl");
    renderAisObservations(observations, vessel.origins ?? [], lang!);
    raw.append(textElement("summary", labels.aisMeasurements), observations);
    positionPanel.append(raw);
    detail!.append(positionPanel);
    const values = {
      length_m: vessel.length_m,
      beam_m: vessel.beam_m,
      draught_max_m: vessel.draught_max_m,
      passenger_capacity: vessel.passenger_capacity,
    };
    for (const input of correction!.querySelectorAll<HTMLInputElement>(
      "[data-original]",
    )) {
      if (!(input.name in values))
        throw new Error(`Unknown correction field: ${input.name}`);
      const value = values[input.name as keyof typeof values];
      input.value = value == null ? "" : String(value);
      input.dataset.original = input.value;
    }
    setupVesselCorrection(correction!, lang!, root!.dataset.apiBase ?? "", id);
    status!.hidden = true;
    detail!.hidden = false;
    correction!.hidden = false;
  } catch (error) {
    console.error("Vessel detail request failed", error);
    status!.textContent = messages[lang!].error;
    retry!.hidden = false;
  }
}

retry.addEventListener("click", () => void load());
void load();
