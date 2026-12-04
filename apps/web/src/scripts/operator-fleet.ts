import {
  publicAreas,
  liveVesselPath,
  messages,
  renderVesselName,
  renderVesselType,
  translatedValue,
  type Area,
  type Catalog,
  type Language,
} from "../lib/catalog";
import { vesselPathWithCatalog } from "../lib/catalog-navigation";
import {
  builtCatalogVesselLink,
  fetchBuiltVesselPaths,
} from "../lib/port-vessel-links";
import {
  fetchOperatorFleet,
  operatorCatalogParams,
  operatorFleetPage,
  operatorMessages,
} from "../lib/operators";

const root = document.querySelector<HTMLElement>("#operator-fleet");
if (!root) throw new Error("Operator fleet page is missing its root");
const lang = root.dataset.lang as Language;
const id = Number(root.dataset.operator);
const apiBase = root.dataset.apiBase || window.location.origin;
const t = messages[lang];
const labels = operatorMessages[lang];

function updateLanguageLinks() {
  const params = new URLSearchParams(location.search);
  for (const link of document.querySelectorAll<HTMLAnchorElement>(
    "[data-fleet-language]",
  )) {
    const url = new URL(link.href);
    for (const area of publicAreas) {
      const key = `${area}_page`;
      url.searchParams.delete(key);
      for (const value of params.getAll(key))
        url.searchParams.append(key, value);
    }
    link.href = url.href;
  }
}

updateLanguageLinks();

for (const section of root.querySelectorAll<HTMLElement>("[data-fleet-area]")) {
  const area = publicAreas.find((item) => item === section.dataset.fleetArea);
  const results =
    section.querySelector<HTMLTableSectionElement>("[data-results]");
  const feedback = section.querySelector<HTMLElement>("[data-feedback]");
  const retry = section.querySelector<HTMLButtonElement>("[data-retry]");
  const empty = section.querySelector<HTMLElement>("[data-empty]");
  const pagination = section.querySelector<HTMLElement>("[data-pagination]");
  const previous = section.querySelector<HTMLButtonElement>("[data-previous]");
  const next = section.querySelector<HTMLButtonElement>("[data-next]");
  const pageLabel = section.querySelector<HTMLElement>("[data-page]");
  if (
    !area ||
    !results ||
    !feedback ||
    !retry ||
    !empty ||
    !pagination ||
    !previous ||
    !next ||
    !pageLabel
  )
    throw new Error("Operator fleet section is incomplete");

  let page = 1;
  let requestId = 0;
  let invalidPage = false;
  pagination.hidden = false;

  function setPage(target: number) {
    const url = new URL(location.href);
    const key = `${area}_page`;
    if (target === 1) url.searchParams.delete(key);
    else url.searchParams.set(key, String(target));
    history.pushState(null, "", url);
    updateLanguageLinks();
  }

  function render(
    fleet: Catalog,
    currentArea: Area,
    paths: Set<string> | null,
  ) {
    results!.replaceChildren();
    for (const vessel of fleet.data) {
      const row = document.createElement("tr");
      const name = document.createElement("td");
      name.className = "vessel-name";
      const path = paths
        ? builtCatalogVesselLink(vessel, currentArea, lang, paths)
        : null;
      const href = path
        ? vesselPathWithCatalog(
            path,
            currentArea,
            operatorCatalogParams(id, fleet.meta.page).toString(),
          )
        : liveVesselPath(lang, vessel.id);
      renderVesselName(name, vessel, lang, href);
      const type = document.createElement("td");
      renderVesselType(type, vessel, lang);
      row.append(name, type);
      for (const value of [
        vessel.identifier ?? t.missing,
        translatedValue(lang, vessel.status),
        translatedValue(lang, vessel.verification_level) +
          (vessel.verification_source === "stored_stale"
            ? ` · ${t.stale}`
            : ""),
      ]) {
        const cell = document.createElement("td");
        cell.textContent = value;
        row.append(cell);
      }
      results!.append(row);
    }
    empty!.hidden = fleet.data.length > 0;
    pageLabel!.textContent = `${t.page} ${fleet.meta.page}`;
    previous!.disabled = fleet.meta.page <= 1;
    next!.disabled = !fleet.meta.has_more;
  }

  async function load() {
    const current = ++requestId;
    invalidPage = false;
    retry!.textContent = labels.retry;
    pagination!.hidden = false;
    results!.replaceChildren();
    empty!.hidden = true;
    feedback!.hidden = false;
    feedback!.textContent = t.loading;
    pageLabel!.textContent = `${t.page} ${page}`;
    retry!.hidden = true;
    previous!.disabled = true;
    next!.disabled = true;
    try {
      const [fleet, paths] = await Promise.all([
        fetchOperatorFleet(apiBase, area!, lang, id, page),
        fetchBuiltVesselPaths().catch((error: unknown) => {
          console.error("Vessel path manifest unavailable", error);
          return null;
        }),
      ]);
      if (current !== requestId) return;
      render(fleet, area!, paths);
      if (paths === null) {
        feedback!.textContent = t.vesselLinksError;
        retry!.hidden = false;
      } else {
        feedback!.hidden = true;
      }
    } catch (error) {
      if (current !== requestId) return;
      console.error("Operator fleet request failed", error);
      feedback!.textContent = labels.error;
      retry!.hidden = false;
      previous!.disabled = page <= 1;
    }
  }

  previous.addEventListener("click", () => {
    page = Math.max(1, page - 1);
    setPage(page);
    void load();
  });
  next.addEventListener("click", () => {
    page++;
    setPage(page);
    void load();
  });
  retry.addEventListener("click", () => {
    if (invalidPage) {
      page = 1;
      setPage(page);
    }
    void load();
  });
  function loadLocation() {
    updateLanguageLinks();
    try {
      page = operatorFleetPage(new URLSearchParams(location.search), area!);
    } catch (error) {
      console.error("Invalid operator fleet page", error);
      ++requestId;
      invalidPage = true;
      results!.replaceChildren();
      empty!.hidden = true;
      feedback!.hidden = false;
      feedback!.textContent = labels.invalidPage;
      pagination!.hidden = true;
      retry!.hidden = false;
      retry!.textContent = labels.resetPage;
      return;
    }
    void load();
  }
  window.addEventListener("popstate", loadLocation);
  loadLocation();
}
