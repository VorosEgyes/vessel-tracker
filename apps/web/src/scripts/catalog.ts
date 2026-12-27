import {
  CatalogRequestError,
  catalogPaginationPages,
  fetchCatalogQuery,
  formatAisDate,
  liveVesselPath,
  catalogFormFields,
  messages,
  parseQuery,
  renderVesselCountry,
  renderVesselOperator,
  renderVesselName,
  renderVesselType,
  type Area,
  type Catalog,
  type Language,
  type PublicArea,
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
const clearFilters =
  document.querySelector<HTMLButtonElement>("#clear-filters");
const head = document.querySelector<HTMLTableSectionElement>("thead");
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
const previousPages = document.querySelector<HTMLElement>("#previous-pages");
const nextPages = document.querySelector<HTMLElement>("#next-pages");
const pagination = document.querySelector<HTMLElement>(".pagination");
const table = document.querySelector<HTMLTableElement>(".table-wrap table");
const caption = document.querySelector<HTMLElement>("#results-caption");

if (
  !root ||
  !form ||
  !clearFilters ||
  !head ||
  !results ||
  !feedback ||
  !legacySectionNotice ||
  !retry ||
  !empty ||
  !previous ||
  !next ||
  !pageLabel ||
  !previousPages ||
  !nextPages ||
  !pagination ||
  !table ||
  !caption
) {
  throw new Error("Catalogue page is missing required elements");
}

const lang = root.dataset.lang as Language;
// **A PUBLIKÁLT TERÜLET** (az R1-ben csak a `duna`) -> **a
// `data-area` a szerkezeti generálás miatt a `duna`**.
const area = root.dataset.area as PublicArea;
const t = messages[lang];
const apiBase = root.dataset.apiBase || window.location.origin;
let requestId = 0;
let moveFocus = false;

const SORT_KEYS = ["name", "type", "operator", "updated_at"] as const;
type SortKey = (typeof SORT_KEYS)[number];

function isSortKey(value: string | undefined): value is SortKey {
  return (
    value !== undefined && (SORT_KEYS as readonly string[]).includes(value)
  );
}

function updateSortHeaders(sort: string, order: string) {
  for (const th of head!.querySelectorAll<HTMLTableCellElement>("th")) {
    const button = th.querySelector<HTMLButtonElement>("button[data-sort-key]");
    if (!button) continue;
    const active = button.dataset.sortKey === sort;
    th.setAttribute(
      "aria-sort",
      active ? (order === "desc" ? "descending" : "ascending") : "none",
    );
    const indicator = button.querySelector<HTMLElement>(".sort-indicator");
    if (indicator)
      indicator.textContent = active ? (order === "desc" ? "↓" : "↑") : "↕";
  }
}

function render(catalog: Catalog, paths: Set<string> | null) {
  results!.replaceChildren();
  for (const vessel of catalog.data) {
    const row = document.createElement("tr");
    const values = [
      vessel.name,
      vessel.vessel_category_name,
      vessel.identifier ?? t.missing,
      vessel.operator_name ?? t.missing,
      vessel.mmsi_country_code ?? t.missing,
      formatAisDate(vessel.last_ais_received_at, lang),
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
      } else if (index === 4) {
        renderVesselCountry(cell, vessel, lang);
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
  caption!.textContent = `${t.title} · ${t.page} ${catalog.meta.page}`;
  const pages = catalogPaginationPages(
    catalog.meta.page,
    catalog.meta.per_page,
    catalog.meta.total,
    catalog.meta.has_more,
  );
  renderPageLinks(
    previousPages!,
    pages.filter((page) => page < catalog.meta.page),
  );
  renderPageLinks(
    nextPages!,
    pages.filter((page) => page > catalog.meta.page),
  );
}

function renderPageLinks(container: HTMLElement, pages: number[]) {
  container.replaceChildren();
  for (const page of pages) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = String(page);
    button.dataset.page = String(page);
    button.setAttribute("aria-label", `${t.page} ${page}`);
    container.append(button);
  }
}

// **A LAPOZÓ GOMBJAI A SZERVEROLDALI HTML-BEN IS BENNE VANNAK** ->
// **a kattintást egy delegált kezelő fogja** -> **a kliens által
// újrarajzolt gombok is ugyanezen keresztül működnek**.
pagination.addEventListener("click", (event) => {
  if (!(event.target instanceof Element)) return;
  const button = event.target.closest<HTMLButtonElement>("button[data-page]");
  if (!button) return;
  const page = Number(button.dataset.page);
  if (Number.isSafeInteger(page) && page > 0) void goToPage(page);
});

function goToPage(page: number) {
  const params = new URLSearchParams(window.location.search);
  params.set("page", String(Math.max(1, page)));
  navigate(params);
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
  previousPages!.replaceChildren();
  nextPages!.replaceChildren();
  try {
    const query = parseQuery(params, area, lang);
    updateSortHeaders(query.sort ?? "name", query.order ?? "asc");
    for (const name of catalogFormFields) {
      const field = form!.elements.namedItem(name);
      if (
        field instanceof HTMLInputElement ||
        field instanceof HTMLSelectElement
      ) {
        const selected = String(query[name] ?? "");
        if (
          field instanceof HTMLSelectElement &&
          (name === "type" || name === "category" || name === "operator")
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
    const [data, paths] = await Promise.all([
      fetchCatalogQuery(apiBase, query),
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
    // **A LAPOZAS/FORGATAS UTAN A FOKUSZ A FRISS TABLAZATRA KERUL** ->
    // **a kepernyoolvaso a captiont (oldalszam) es a sorokat olvassa**
    // -> **a kattintott lapgomb elveszhet, a fokusz nem veszik el**.
    if (moveFocus) {
      moveFocus = false;
      table!.focus();
    }
  } catch (error) {
    if (current !== requestId) return;
    console.error("Catalogue request failed", error);
    feedback!.textContent = t.error;
    // **A 4xx NEM UJITHATO** (a hibas keres -> egy uj proba ugyanazt
    // adja) -> **a retry gomb rejtve** -> **az 5xx és a halozati
    // hiba ujithato** -> **a retry gomb lathato**.
    retry!.hidden = !(
      !(error instanceof CatalogRequestError) || error.status >= 500
    );
    results!.replaceChildren();
    empty!.hidden = true;
    if (moveFocus) {
      moveFocus = false;
      (retry!.hidden ? feedback! : retry!).focus();
    }
  }
}

retry.addEventListener("click", () => {
  moveFocus = true;
  void load();
});

head.addEventListener("click", (event) => {
  if (!(event.target instanceof Element)) return;
  const button = event.target.closest<HTMLButtonElement>(
    "button[data-sort-key]",
  );
  if (!button || !isSortKey(button.dataset.sortKey)) return;
  const key = button.dataset.sortKey;
  const params = new URLSearchParams(window.location.search);
  const current = parseQuery(params, area, lang);
  params.set("sort", key);
  params.set(
    "order",
    current.sort === key && current.order === "asc" ? "desc" : "asc",
  );
  params.delete("page");
  navigate(params);
});

function navigate(params: URLSearchParams) {
  const query = params.toString();
  history.pushState(
    null,
    "",
    `${window.location.pathname}${query ? `?${query}` : ""}`,
  );
  moveFocus = true;
  void load();
}

clearFilters.addEventListener("click", () => {
  form.reset();
  navigate(new URLSearchParams());
});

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
  const current = parseQuery(
    new URLSearchParams(window.location.search),
    area,
    lang,
  );
  const sort = current.sort ?? "name";
  const order = current.order ?? "asc";
  if (sort !== "name" || order !== "asc") {
    params.set("sort", sort);
    params.set("order", order);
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
    goToPage(page + direction);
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
