import {
  messages,
  liveVesselPath,
  renderVesselType,
  renderVesselOperator,
  renderVesselName,
  type Language,
  type PublicArea,
} from "../lib/catalog";
import { searchMessages, searchVessels } from "../lib/search";
import { vesselPathWithSearch } from "../lib/search-navigation";
import { correctionMessages, submitCorrection } from "../lib/feedback";
import {
  builtCatalogVesselLink,
  fetchBuiltVesselPaths,
} from "../lib/port-vessel-links";

const root = document.querySelector<HTMLElement>("#search");
const results =
  document.querySelector<HTMLTableSectionElement>("#search-results");
const feedback = document.querySelector<HTMLElement>("#search-feedback");
const retry = document.querySelector<HTMLButtonElement>("#search-retry");
const emptyActions = document.querySelector<HTMLElement>(
  "#search-empty-actions",
);
const table = document.querySelector<HTMLElement>("#search-table");
const correctionForm = document.querySelector<HTMLFormElement>(
  "#search-correction-form",
);
const correctionBody = document.querySelector<HTMLTextAreaElement>(
  "#search-correction-body",
);
const correctionButton = document.querySelector<HTMLButtonElement>(
  "#search-correction-submit",
);
const correctionStatus = document.querySelector<HTMLElement>(
  "#search-correction-status",
);
if (
  !root ||
  !results ||
  !feedback ||
  !retry ||
  !emptyActions ||
  !table ||
  !correctionForm ||
  !correctionBody ||
  !correctionButton ||
  !correctionStatus
)
  throw new Error("Search page is incomplete");

const lang = root.dataset.lang as Language;
// **A PUBLIKÁLT TERÜLET** (az R1-ben csak a `duna`) -> **a kereső
// egyetlen területen keres** -> **nincs terület-választó**.
const area = root.dataset.area as PublicArea;
const t = searchMessages[lang];
const q = new URLSearchParams(location.search).get("q")?.trim() ?? "";
const input = document.querySelector<HTMLInputElement>(
  '.global-search input[name="q"]',
);
if (input) input.value = q;
for (const link of document.querySelectorAll<HTMLAnchorElement>(
  "[data-search-link]",
)) {
  if (q) link.search = new URLSearchParams({ q }).toString();
}

correctionForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!correctionForm.reportValidity()) return;
  correctionButton.disabled = true;
  correctionStatus.hidden = false;
  correctionStatus.textContent = "";
  const submittedBody = correctionBody.value;
  try {
    const result = await submitCorrection(
      root.dataset.apiBase || location.origin,
      null,
      submittedBody,
    );
    correctionStatus.textContent = correctionMessages[lang][result];
    if (result === "success" && correctionBody.value === submittedBody)
      correctionBody.value = "";
  } catch (error) {
    console.error("Feedback submission failed", error);
    correctionStatus.textContent = correctionMessages[lang].error;
  } finally {
    correctionButton.disabled = false;
  }
});

async function load() {
  retry!.hidden = true;
  results!.replaceChildren();
  table!.hidden = true;
  emptyActions!.hidden = true;
  if ([...q].length < 2) {
    feedback!.textContent = t.prompt;
    return;
  }
  feedback!.textContent = t.loading;
  try {
    const data = await searchVessels(
      root!.dataset.apiBase || location.origin,
      area,
      lang,
      q,
    );
    let paths: Set<string> | null = null;
    const needsPaths = data.data.some(
      (vessel) =>
        vessel.available_languages.length > 0 || vessel.name_language === null,
    );
    if (needsPaths) {
      try {
        paths = await fetchBuiltVesselPaths();
      } catch (error) {
        console.error("Vessel path manifest unavailable", error);
      }
    }
    const rows = document.createDocumentFragment();
    for (const vessel of data.data) {
      // **A TERÜLET-ELLENŐRZÉS** (a `funkcio-leiras` §1) -> **a
      // kereső csak a duna területen keres** -> **a másik terület
      // találata nem jöhet vissza**.
      if (vessel.operating_area !== area)
        throw new Error("Search returned a different waterway");
      const row = document.createElement("tr");
      const values = [
        vessel.name,
        vessel.vessel_category_name,
        vessel.identifier ?? messages[lang].missing,
        vessel.operator_name ?? messages[lang].missing,
        messages[lang][area],
      ];
      for (const [index, value] of values.entries()) {
        const cell = document.createElement("td");
        if (index === 0) {
          const path = paths
            ? builtCatalogVesselLink(vessel, area, lang, paths)
            : null;
          renderVesselName(
            cell,
            vessel,
            lang,
            path
              ? vesselPathWithSearch(path, area, q)
              : liveVesselPath(lang, vessel.id),
          );
        } else if (index === 1) renderVesselType(cell, vessel, lang);
        else if (index === 3) renderVesselOperator(cell, vessel, lang);
        else cell.textContent = value;
        row.append(cell);
      }
      rows.append(row);
    }
    results!.replaceChildren(rows);
    feedback!.textContent = data.data.length
      ? `${t.found(data.data.length)}${data.meta.has_more ? ` ${t.more}` : ""}`
      : t.empty(q);
    if (needsPaths && !paths) {
      feedback!.textContent += ` ${messages[lang].vesselLinksError}`;
      retry!.hidden = false;
    }
    emptyActions!.hidden = data.data.length !== 0;
    table!.hidden = data.data.length === 0;
  } catch (error) {
    console.error("Search request failed", error);
    feedback!.textContent = t.error;
    retry!.hidden = false;
  }
}

retry.addEventListener("click", () => void load());
void load();
