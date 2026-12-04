import {
  fetchCatalog,
  liveVesselPath,
  catalogFormFields,
  messages,
  PassengerCapacityError,
  AmenityFilterError,
  parseQuery,
  renderVesselType,
  renderVesselOperator,
  renderVesselName,
  translatedValue,
  type Area,
  type Catalog,
  type Language,
} from "../lib/catalog";
import {
  catalogContext,
  vesselPathWithCatalog,
} from "../lib/catalog-navigation";
import {
  builtCatalogVesselLink,
  fetchBuiltVesselPaths,
} from "../lib/port-vessel-links";

const root = document.querySelector<HTMLElement>("#catalog");
const form = document.querySelector<HTMLFormElement>("#filters");
const advancedFilters =
  document.querySelector<HTMLDetailsElement>("#advanced-filters");
const results = document.querySelector<HTMLTableSectionElement>("#results");
const feedback = document.querySelector<HTMLElement>("#feedback");
const legacySectionNotice = document.querySelector<HTMLElement>(
  "#legacy-section-notice",
);
const retry = document.querySelector<HTMLButtonElement>("#catalog-retry");
const empty = document.querySelector<HTMLElement>("#empty");
const previous = document.querySelector<HTMLButtonElement>("#previous");
const next = document.querySelector<HTMLButtonElement>("#next");
const pageLabel = document.querySelector<HTMLElement>("#page-label");

if (
  !root ||
  !form ||
  !advancedFilters ||
  !results ||
  !feedback ||
  !legacySectionNotice ||
  !retry ||
  !empty ||
  !previous ||
  !next ||
  !pageLabel
) {
  throw new Error("Catalogue page is missing required elements");
}

const lang = root.dataset.lang as Language;
const area = root.dataset.area as Area;
const t = messages[lang];
const apiBase = root.dataset.apiBase || window.location.origin;
let requestId = 0;

function render(catalog: Catalog, paths: Set<string> | null) {
  results!.replaceChildren();
  for (const vessel of catalog.data) {
    const row = document.createElement("tr");
    const values = [
      vessel.name,
      vessel.vessel_type_name,
      vessel.identifier ?? t.missing,
      vessel.operator_name ?? t.missing,
      translatedValue(lang, vessel.status),
      translatedValue(lang, vessel.verification_level) +
        (vessel.verification_source === "stored_stale" ? ` · ${t.stale}` : ""),
    ];
    for (const [index, value] of values.entries()) {
      const cell = document.createElement("td");
      if (index === 0) {
        cell.className = "vessel-name";
        const path = paths
          ? builtCatalogVesselLink(vessel, area, lang, paths)
          : null;
        renderVesselName(
          cell,
          vessel,
          lang,
          path
            ? vesselPathWithCatalog(path, area, window.location.search)
            : liveVesselPath(lang, vessel.id),
        );
      } else if (index === 1) {
        renderVesselType(cell, vessel, lang);
      } else if (index === 3) {
        renderVesselOperator(cell, vessel, lang);
      } else {
        cell.textContent = value;
      }
      row.append(cell);
    }
    results!.append(row);
  }
  empty!.hidden = catalog.data.length > 0;
  previous!.disabled = catalog.meta.page <= 1;
  next!.disabled = !catalog.meta.has_more;
  pageLabel!.textContent = `${t.page} ${catalog.meta.page}`;
}

function updateLanguageLinks() {
  const query = catalogContext(area, window.location.search).get(
    "catalog_query",
  );
  for (const link of document.querySelectorAll<HTMLAnchorElement>(
    ".languages a",
  )) {
    link.search = query ?? "";
  }
}

async function load() {
  const params = new URLSearchParams(window.location.search);
  if (area === "duna" && params.has("section")) {
    params.delete("section");
    params.delete("page");
    const query = params.toString();
    history.replaceState(
      history.state,
      "",
      `${window.location.pathname}${query ? `?${query}` : ""}${window.location.hash}`,
    );
    legacySectionNotice!.hidden = false;
  }
  updateLanguageLinks();
  const current = ++requestId;
  feedback!.hidden = false;
  retry!.hidden = true;
  feedback!.textContent = t.loading;
  results!.replaceChildren();
  empty!.hidden = true;
  previous!.disabled = true;
  next!.disabled = true;
  try {
    const displayParams = new URLSearchParams(params);
    displayParams.delete("min_passengers");
    displayParams.delete("max_passengers");
    displayParams.delete("has_enclosed_deck");
    displayParams.delete("has_toilet");
    displayParams.delete("has_restaurant");
    displayParams.delete("has_reported_accessibility");
    const query = parseQuery(displayParams, area, lang);
    if (query.status || query.verification || query.moving !== undefined) {
      advancedFilters!.open = true;
    }
    for (const name of catalogFormFields) {
      const field = form!.elements.namedItem(name);
      if (
        field instanceof HTMLInputElement ||
        field instanceof HTMLSelectElement
      ) {
        const selected =
          name === "min_passengers" ||
          name === "max_passengers" ||
          name === "has_enclosed_deck" ||
          name === "has_toilet" ||
          name === "has_restaurant" ||
          name === "has_reported_accessibility"
            ? (params.get(name) ?? "")
            : String(query[name] ?? "");
        if (
          field instanceof HTMLSelectElement &&
          (name === "type" || name === "operator" || name === "basin")
        ) {
          field.querySelector("option[data-unlisted]")?.remove();
          if (
            selected &&
            !Array.from(field.options).some(
              (option) => option.value === selected,
            )
          ) {
            const option = document.createElement("option");
            option.value = selected;
            option.textContent = `${selected} · ${t.unlisted}`;
            option.dataset.unlisted = "true";
            field.append(option);
          }
        }
        field.value = selected;
      }
    }
    parseQuery(params, area, lang);
    const [data, paths] = await Promise.all([
      fetchCatalog(
        apiBase,
        area,
        lang,
        new URLSearchParams(window.location.search),
      ),
      fetchBuiltVesselPaths().catch((error: unknown) => {
        console.error("Vessel path manifest unavailable", error);
        return null;
      }),
    ]);
    if (current !== requestId) return;
    render(data, paths);
    if (paths === null) {
      feedback!.textContent = t.vesselLinksError;
      retry!.hidden = false;
    } else {
      feedback!.hidden = true;
    }
  } catch (error) {
    if (current !== requestId) return;
    console.error("Catalogue request failed", error);
    feedback!.textContent =
      error instanceof PassengerCapacityError
        ? t.capacityError
        : error instanceof AmenityFilterError
          ? t.amenityError
          : t.error;
    retry!.hidden =
      error instanceof PassengerCapacityError ||
      error instanceof AmenityFilterError;
    results!.replaceChildren();
    empty!.hidden = true;
  }
}

retry.addEventListener("click", () => void load());

function navigate(params: URLSearchParams) {
  const query = params.toString();
  history.pushState(
    null,
    "",
    `${window.location.pathname}${query ? `?${query}` : ""}`,
  );
  void load();
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const data = new FormData(form);
  const params = new URLSearchParams();
  for (const name of catalogFormFields) {
    const value = data.get(name);
    if (typeof value !== "string") continue;
    const normalized = name === "type" ? value : value.trim();
    if (normalized) params.set(name, normalized);
  }
  navigate(params);
});

for (const [button, direction] of [
  [previous, -1],
  [next, 1],
] as const) {
  button.addEventListener("click", () => {
    const params = new URLSearchParams(window.location.search);
    const page = parseQuery(params, area, lang).page ?? 1;
    params.set("page", String(Math.max(1, page + direction)));
    navigate(params);
  });
}
window.addEventListener("popstate", () => void load());
for (const link of results.querySelectorAll<HTMLAnchorElement>(
  ".vessel-name a",
)) {
  link.href = vesselPathWithCatalog(
    link.getAttribute("href")!,
    area,
    window.location.search,
  );
}
if (window.location.search) void load();
else updateLanguageLinks();
