import {
  createApiClient,
  type components,
  type operations,
} from "@vessel-tracker/api-client";

export const languages = ["hu", "en", "de"] as const;
export const areas = ["duna", "balaton"] as const;
export const vesselStatuses = [
  "active",
  "inactive",
  "excluded",
  "scrapped",
] as const;
export const verificationLevels = [
  "ais_identified",
  "ais_partial",
  "operator_claimed",
  "name_only",
  "unverified",
] as const;
export const catalogFormFields = [
  "q",
  "sort",
  "order",
  "status",
  "verification",
  "type",
  "operator",
] as const;
export type Language = (typeof languages)[number];
export type Area = (typeof areas)[number];
export type Catalog = components["schemas"]["Page_VesselListItem_"];

export function vesselPath(lang: Language, slug: string): string {
  if (!slug || slug === "." || slug === "..")
    throw new Error(`Invalid vessel slug: ${slug}`);
  return `/${lang}/hajos/${encodeURIComponent(slug)}/`;
}

export function vesselPathForLanguages(
  lang: Language,
  slug: string,
  availableLanguages: readonly Language[],
): string {
  const pathLanguage = availableLanguages.includes(lang)
    ? lang
    : availableLanguages[0];
  if (!pathLanguage)
    throw new Error(`Vessel ${slug} has no available name language`);
  return vesselPath(pathLanguage, slug);
}

type CatalogQuery =
  operations["list_vessels_endpoint_api_v1_vessels_get"]["parameters"]["query"];

export const messages = {
  hu: {
    title: "Hajókatalógus",
    duna: "Duna",
    balaton: "Balaton",
    subtitle: "Fedezd fel a vízi utak hajóit.",
    search: "Keresés hajónévre",
    searchButton: "Keresés",
    sort: "Rendezés",
    name: "Hajónév",
    type: "Típus",
    identifier: "Azonosító",
    operator: "Üzemeltető",
    status: "Állapot",
    verification: "Bizonyosság",
    all: "Mind",
    unlisted: "Nem szerepel a buildkori választékban",
    fallbackLanguage: "Más nyelven",
    translationMissing: "Nincs fordítás",
    verificationFilter: "Tárolt bizonyosság",
    verificationHelp:
      "A szűrés a tárolt szintet használja, amely eltérhet a megjelenített számított szinttől.",
    length: "Hossz",
    updated: "Frissítés",
    order: "Sorrend",
    ascending: "Növekvő",
    descending: "Csökkenő",
    previous: "Előző",
    next: "Következő",
    page: "Oldal",
    empty: "Nincs találat. Próbálj más keresést vagy válts vízterületet.",
    error:
      "A katalógus most nem érhető el. Ellenőrizd a kapcsolatot és próbáld újra.",
    loading: "A katalógus betöltése…",
    missing: "Nincs adat",
    nojs: "A szűréshez és lapozáshoz JavaScript szükséges.",
    active: "Aktív",
    inactive: "Inaktív",
    excluded: "Kizárt",
    scrapped: "Selejtezett",
    ais_identified: "AIS azonosított",
    ais_partial: "AIS részleges",
    operator_claimed: "Üzemeltetői adat",
    name_only: "Csak név",
    unverified: "Nem ellenőrzött",
    stale: "Az eltárolt szint eltér",
  },
  en: {
    title: "Vessel catalogue",
    duna: "Danube",
    balaton: "Lake Balaton",
    subtitle: "Explore vessels on our waterways.",
    search: "Search vessel names",
    searchButton: "Search",
    sort: "Sort by",
    name: "Vessel name",
    type: "Type",
    identifier: "Identifier",
    operator: "Operator",
    status: "Status",
    verification: "Verification",
    all: "All",
    unlisted: "Not in the build-time options",
    fallbackLanguage: "Other language",
    translationMissing: "Translation unavailable",
    verificationFilter: "Stored verification",
    verificationHelp:
      "Filtering uses the stored level, which may differ from the displayed computed level.",
    length: "Length",
    updated: "Updated",
    order: "Order",
    ascending: "Ascending",
    descending: "Descending",
    previous: "Previous",
    next: "Next",
    page: "Page",
    empty: "No results. Try another search or switch waterways.",
    error: "The catalogue is unavailable. Check your connection and try again.",
    loading: "Loading catalogue…",
    missing: "No data",
    nojs: "JavaScript is required for filtering and pagination.",
    active: "Active",
    inactive: "Inactive",
    excluded: "Excluded",
    scrapped: "Scrapped",
    ais_identified: "AIS identified",
    ais_partial: "Partial AIS",
    operator_claimed: "Operator supplied",
    name_only: "Name only",
    unverified: "Unverified",
    stale: "Stored verification differs",
  },
  de: {
    title: "Schiffskatalog",
    duna: "Donau",
    balaton: "Balaton",
    subtitle: "Entdecken Sie Schiffe auf unseren Gewässern.",
    search: "Schiffsnamen suchen",
    searchButton: "Suchen",
    sort: "Sortieren nach",
    name: "Schiffsname",
    type: "Typ",
    identifier: "Kennung",
    operator: "Betreiber",
    status: "Status",
    verification: "Verifizierung",
    all: "Alle",
    unlisted: "Nicht in der Auswahl zum Buildzeitpunkt",
    fallbackLanguage: "Andere Sprache",
    translationMissing: "Übersetzung nicht verfügbar",
    verificationFilter: "Gespeicherte Bewertung",
    verificationHelp:
      "Der Filter verwendet die gespeicherte Bewertung, die von der angezeigten berechneten Bewertung abweichen kann.",
    length: "Länge",
    updated: "Aktualisierung",
    order: "Reihenfolge",
    ascending: "Aufsteigend",
    descending: "Absteigend",
    previous: "Zurück",
    next: "Weiter",
    page: "Seite",
    empty: "Keine Treffer. Ändern Sie die Suche oder das Gewässer.",
    error:
      "Der Katalog ist nicht erreichbar. Bitte prüfen Sie die Verbindung und versuchen Sie es erneut.",
    loading: "Katalog wird geladen…",
    missing: "Keine Daten",
    nojs: "Für Filter und Seitenwechsel ist JavaScript erforderlich.",
    active: "Aktiv",
    inactive: "Inaktiv",
    excluded: "Ausgeschlossen",
    scrapped: "Verschrottet",
    ais_identified: "AIS identifiziert",
    ais_partial: "AIS teilweise",
    operator_claimed: "Betreiberangabe",
    name_only: "Nur Name",
    unverified: "Nicht geprüft",
    stale: "Gespeicherte Bewertung abweichend",
  },
} as const;

export function referenceOptionLabel(
  item: Pick<
    components["schemas"]["VesselType"],
    "name" | "name_fallback" | "name_language"
  >,
  lang: Language,
): string {
  if (!item.name_fallback) return item.name;
  const notice = item.name_language
    ? `${messages[lang].fallbackLanguage}: ${item.name_language.toUpperCase()}`
    : messages[lang].translationMissing;
  return `${item.name} · ${notice}`;
}

export function parseQuery(
  params: URLSearchParams,
  area: Area,
  lang: Language,
): CatalogQuery {
  const sort = params.get("sort");
  const order = params.get("order");
  const rawPage = params.get("page") ?? "1";
  const page = /^[1-9]\d*$/.test(rawPage) ? Number(rawPage) : 1;
  const status = vesselStatuses.find((value) => value === params.get("status"));
  const verification = verificationLevels.find(
    (value) => value === params.get("verification"),
  );
  const type = params.get("type")?.trim();
  const rawOperator = params.get("operator") ?? "";
  const operator = /^[1-9]\d*$/.test(rawOperator) ? Number(rawOperator) : 0;
  return {
    area,
    lang,
    q: params.get("q")?.trim() || undefined,
    ...(status ? { status } : {}),
    ...(verification ? { verification } : {}),
    ...(type ? { type } : {}),
    ...(Number.isSafeInteger(operator) && operator > 0 ? { operator } : {}),
    sort:
      sort === "type" || sort === "length" || sort === "updated_at"
        ? sort
        : "name",
    order: order === "desc" ? "desc" : "asc",
    page: Number.isSafeInteger(page) ? page : 1,
    per_page: 50,
  };
}

export async function fetchCatalogOptions(
  baseUrl: string,
  lang: Language,
  fetcher?: typeof fetch,
): Promise<{
  types: components["schemas"]["VesselType"][];
  operators: components["schemas"]["Operator"][];
}> {
  const client = createApiClient({
    baseUrl,
    ...(fetcher ? { fetch: fetcher } : {}),
  });
  async function collect<T>(
    label: string,
    key: (item: T) => string | number,
    request: (page: number) => Promise<{
      response: Response;
      data?: { data: T[]; meta: { page: number; has_more: boolean } };
    }>,
  ): Promise<T[]> {
    const items: T[] = [];
    const seen = new Set<string | number>();
    for (let page = 1; ; page++) {
      const result = await request(page);
      if (!result.response.ok || !result.data)
        throw new Error(
          `${label} request failed: HTTP ${result.response.status}`,
        );
      if (
        result.data.meta.page !== page ||
        (result.data.meta.has_more && !result.data.data.length)
      )
        throw new Error(`Invalid ${label} pagination on page ${page}`);
      for (const item of result.data.data) {
        const id = key(item);
        if (seen.has(id)) throw new Error(`Repeated ${label} item: ${id}`);
        seen.add(id);
        items.push(item);
      }
      if (!result.data.meta.has_more) return items;
    }
  }
  const [types, operators] = await Promise.all([
    collect(
      "vessel types",
      (item: components["schemas"]["VesselType"]) => item.code,
      (page) =>
        client.GET("/api/v1/vessel-types", {
          params: { query: { lang, page, per_page: 200 } },
        }),
    ),
    collect(
      "operators",
      (item: components["schemas"]["Operator"]) => item.id,
      (page) =>
        client.GET("/api/v1/operators", {
          params: { query: { lang, page, per_page: 200 } },
        }),
    ),
  ]);
  return { types, operators };
}

export async function fetchCatalog(
  baseUrl: string,
  area: Area,
  lang: Language,
  params: URLSearchParams,
  fetcher?: typeof fetch,
): Promise<Catalog> {
  const client = createApiClient({
    baseUrl,
    ...(fetcher ? { fetch: fetcher } : {}),
  });
  const result = await client.GET("/api/v1/vessels", {
    params: { query: parseQuery(params, area, lang) },
  });
  if (!result.response.ok || !result.data) {
    throw new Error(`Catalogue request failed: HTTP ${result.response.status}`);
  }
  return result.data;
}

export function translatedValue(lang: Language, value: string): string {
  const labels: Record<string, string> = messages[lang];
  return labels[value] ?? value;
}
