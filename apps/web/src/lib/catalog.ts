import {
  createApiClient,
  type components,
  type operations,
} from "@vessel-tracker/api-client";

export const languages = ["hu", "en", "de"] as const;
export const areas = ["duna", "balaton"] as const;
export const publicAreas: readonly Area[] = ["duna"];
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
  "moving",
  "basin",
  "type",
  "operator",
  "min_passengers",
  "max_passengers",
  "has_enclosed_deck",
  "has_toilet",
  "has_restaurant",
  "has_reported_accessibility",
] as const;
export type Language = (typeof languages)[number];
export type Area = (typeof areas)[number];
export type Catalog = components["schemas"]["Page_VesselListItem_"];
export const locales: Record<Language, string> = {
  hu: "hu-HU",
  de: "de-DE",
  en: "en-GB",
};

export function vesselPath(lang: Language, slug: string): string {
  if (!slug || slug === "." || slug === "..")
    throw new Error(`Invalid vessel slug: ${slug}`);
  return `/${lang}/hajos/${encodeURIComponent(slug)}/`;
}

export function liveVesselPath(lang: Language, id: number): string {
  if (!Number.isSafeInteger(id) || id < 1)
    throw new Error(`Invalid vessel ID: ${id}`);
  return `/${lang}/hajoadatlap/?id=${id}`;
}

export function vesselPathForLanguages(
  lang: Language,
  slug: string,
  availableLanguages: readonly Language[],
  nameLanguage: string | null = null,
): string {
  const pathLanguage = vesselLanguageForLanguages(
    lang,
    availableLanguages,
    nameLanguage,
  );
  if (!pathLanguage)
    throw new Error(`Vessel ${slug} has no available name language`);
  return vesselPath(pathLanguage, slug);
}

export function vesselLanguageForLanguages(
  lang: Language,
  availableLanguages: readonly Language[],
  nameLanguage: string | null = null,
): Language | undefined {
  if (!availableLanguages.length)
    return nameLanguage === null ? lang : undefined;
  const preference: Language[] = [lang, "en", "hu", "de"];
  return preference.find((language) => availableLanguages.includes(language));
}

type CatalogQuery =
  operations["list_vessels_endpoint_api_v1_vessels_get"]["parameters"]["query"];

export async function collectReferencePages<T>(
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

export const messages = {
  hu: {
    title: "Hajókatalógus",
    languages: "Nyelvek",
    duna: "Duna",
    balaton: "Balaton",
    subtitle: "Fedezd fel a vízi utak hajóit.",
    search:
      "Keresés hajónévre, pontos azonosítóra vagy célkikötő UN/LOCODE-jára",
    searchButton: "Keresés",
    clearFilters: "Szűrők törlése",
    advancedFilters: "További szűrők",
    sort: "Rendezés",
    name: "Hajónév",
    type: "Típus",
    identifier: "Azonosító",
    operator: "Üzemeltető",
    minPassengers: "Minimum utaskapacitás (fő)",
    maxPassengers: "Maximum utaskapacitás (fő)",
    enclosedDeck: "Zárt fedélzet",
    toilet: "WC",
    restaurant: "Fedélzeti étterem",
    reportedAccessibility: "Jelzett akadálymentesség",
    accessibilityNote:
      "A forrás által közölt általános állítás; nem igazolja konkrét fogyatékossági típusnak való megfelelést vagy az aktuális elérhetőséget.",
    yes: "Igen",
    no: "Nem",
    amenityError: "Érvénytelen szolgáltatásszűrő.",
    capacityError:
      "Érvénytelen utaskapacitás-tartomány. Adj meg nemnegatív egész határokat, ahol a minimum nem nagyobb a maximumnál.",
    status: "Állapot",
    movement: "Mozgás (AIS alapján)",
    section: "Hazai Duna-szakasz",
    sectionFilterRemoved:
      "A szakasz szerinti szűrés megszűnt; a többi szűrő megmaradt.",
    basin: "Hazai balatoni medence",
    moving: "Mozgásban",
    notMoving: "Mozgás nem igazolt",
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
    retry: "Újrapróbálás",
    next: "Következő",
    page: "Oldal",
    empty: "Nincs találat. Próbálj más keresést.",
    error:
      "A katalógus most nem érhető el. Ellenőrizd a kapcsolatot és próbáld újra.",
    vesselLinksError: "A hajóadatlap-linkek nem ellenőrizhetők. Próbáld újra.",
    vesselNotBuilt: "Az adatlap a jelenlegi buildben nem érhető el.",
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
    languages: "Languages",
    duna: "Danube",
    balaton: "Lake Balaton",
    subtitle: "Explore vessels on our waterways.",
    search:
      "Search vessel names, exact identifiers or destination port UN/LOCODE",
    searchButton: "Search",
    clearFilters: "Clear filters",
    advancedFilters: "More filters",
    sort: "Sort by",
    name: "Vessel name",
    type: "Type",
    identifier: "Identifier",
    operator: "Operator",
    minPassengers: "Minimum passenger capacity",
    maxPassengers: "Maximum passenger capacity",
    enclosedDeck: "Enclosed deck",
    toilet: "Toilet",
    restaurant: "Onboard restaurant",
    reportedAccessibility: "Reported accessibility",
    accessibilityNote:
      "A general claim reported by the source; it does not establish suitability for a specific disability or current availability.",
    yes: "Yes",
    no: "No",
    amenityError: "Invalid amenity filter.",
    capacityError:
      "Invalid passenger capacity range. Enter nonnegative whole-number bounds with the minimum no greater than the maximum.",
    status: "Status",
    movement: "Movement (from AIS)",
    section: "Home Danube section",
    sectionFilterRemoved:
      "The section filter is no longer available; other filters remain active.",
    basin: "Home Balaton basin",
    moving: "Moving",
    notMoving: "Movement not confirmed",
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
    retry: "Try again",
    next: "Next",
    page: "Page",
    empty: "No results. Try another search.",
    error: "The catalogue is unavailable. Check your connection and try again.",
    vesselLinksError: "Vessel detail links cannot be verified. Try again.",
    vesselNotBuilt: "The detail page is unavailable in the current build.",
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
    languages: "Sprachen",
    duna: "Donau",
    balaton: "Balaton",
    subtitle: "Entdecken Sie Schiffe auf unseren Gewässern.",
    search:
      "Schiffsnamen, genaue Kennungen oder UN/LOCODE des Zielhafens suchen",
    searchButton: "Suchen",
    clearFilters: "Filter zurücksetzen",
    advancedFilters: "Weitere Filter",
    sort: "Sortieren nach",
    name: "Schiffsname",
    type: "Typ",
    identifier: "Kennung",
    operator: "Betreiber",
    minPassengers: "Minimale Fahrgastkapazität",
    maxPassengers: "Maximale Fahrgastkapazität",
    enclosedDeck: "Geschlossenes Deck",
    toilet: "WC",
    restaurant: "Bordrestaurant",
    reportedAccessibility: "Gemeldete Barrierefreiheit",
    accessibilityNote:
      "Eine allgemeine Angabe der Quelle; sie belegt weder die Eignung für eine bestimmte Behinderung noch die aktuelle Verfügbarkeit.",
    yes: "Ja",
    no: "Nein",
    amenityError: "Ungültiger Ausstattungsfilter.",
    capacityError:
      "Ungültiger Fahrgastkapazitätsbereich. Geben Sie nichtnegative ganze Zahlen ein; das Minimum darf das Maximum nicht überschreiten.",
    status: "Status",
    movement: "Bewegung (nach AIS)",
    section: "Heimatabschnitt der Donau",
    sectionFilterRemoved:
      "Der Abschnittsfilter ist nicht mehr verfügbar; andere Filter bleiben aktiv.",
    basin: "Heimatbecken des Balaton",
    moving: "In Bewegung",
    notMoving: "Bewegung nicht bestätigt",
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
    retry: "Erneut versuchen",
    next: "Weiter",
    page: "Seite",
    empty: "Keine Treffer. Ändern Sie die Suche.",
    error:
      "Der Katalog ist nicht erreichbar. Bitte prüfen Sie die Verbindung und versuchen Sie es erneut.",
    vesselLinksError:
      "Die Schiffsdetail-Links können nicht überprüft werden. Bitte versuchen Sie es erneut.",
    vesselNotBuilt: "Die Detailseite ist im aktuellen Build nicht verfügbar.",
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

export function vesselTypeLabel(
  vessel: components["schemas"]["VesselListItem"],
  lang: Language,
): string {
  return referenceOptionLabel(
    {
      name: vessel.vessel_type_name,
      name_language: vessel.vessel_type_name_language,
      name_fallback: vessel.vessel_type_name_fallback,
    },
    lang,
  );
}

export function vesselNameLabel(
  vessel: components["schemas"]["VesselListItem"],
  lang: Language,
): string {
  return referenceOptionLabel(
    {
      name: vessel.name,
      name_language: vessel.name_language,
      name_fallback: vessel.name_fallback,
    },
    lang,
  );
}

export function renderVesselName(
  cell: HTMLElement,
  vessel: components["schemas"]["VesselListItem"],
  lang: Language,
  href: string | null,
): void {
  const name = document.createElement(href ? "a" : "span");
  if (name instanceof HTMLAnchorElement && href) name.href = href;
  name.textContent = vessel.name;
  if (vessel.name_language) name.lang = vessel.name_language;
  cell.append(name, vesselNameLabel(vessel, lang).slice(vessel.name.length));
}

export function renderVesselType(
  cell: HTMLElement,
  vessel: components["schemas"]["VesselListItem"],
  lang: Language,
): void {
  const name = document.createElement("span");
  name.textContent = vessel.vessel_type_name;
  if (vessel.vessel_type_name_language)
    name.lang = vessel.vessel_type_name_language;
  cell.append(
    name,
    vesselTypeLabel(vessel, lang).slice(vessel.vessel_type_name.length),
  );
}

export function vesselOperatorLabel(
  vessel: components["schemas"]["VesselListItem"],
  lang: Language,
): string {
  const name = vessel.operator_name ?? messages[lang].missing;
  const translation = vessel.operator_name_translation;
  return translation
    ? referenceOptionLabel(
        {
          name,
          name_language: translation.used ?? null,
          name_fallback: translation.fallback || translation.missing,
        },
        lang,
      )
    : name;
}

export function renderVesselOperator(
  cell: HTMLElement,
  vessel: components["schemas"]["VesselListItem"],
  lang: Language,
): void {
  const value = vessel.operator_name ?? messages[lang].missing;
  const name = document.createElement("span");
  name.textContent = value;
  if (vessel.operator_name_translation?.used)
    name.lang = vessel.operator_name_translation.used;
  cell.append(name, vesselOperatorLabel(vessel, lang).slice(value.length));
}

export class PassengerCapacityError extends Error {}
export class AmenityFilterError extends Error {}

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
  const type = params.get("type");
  const rawOperator = params.get("operator") ?? "";
  const operator = /^[1-9]\d*$/.test(rawOperator) ? Number(rawOperator) : 0;
  const rawLocation = area === "balaton" ? (params.get("basin") ?? "") : "";
  const location = /^[1-9]\d*$/.test(rawLocation) ? Number(rawLocation) : 0;
  const moving = params.get("moving");
  function passengerBound(name: "min_passengers" | "max_passengers") {
    const raw = params.get(name);
    if (raw === null || raw === "") return undefined;
    if (area !== "balaton" || !/^\d+$/.test(raw) || Number(raw) > 2147483647)
      throw new PassengerCapacityError(`Invalid ${name} filter`);
    return Number(raw);
  }
  const minPassengers = passengerBound("min_passengers");
  const maxPassengers = passengerBound("max_passengers");
  if (
    minPassengers !== undefined &&
    maxPassengers !== undefined &&
    minPassengers > maxPassengers
  )
    throw new PassengerCapacityError("Invalid passenger capacity range");
  function amenity(
    name:
      | "has_enclosed_deck"
      | "has_toilet"
      | "has_restaurant"
      | "has_reported_accessibility",
  ) {
    const raw = params.get(name);
    if (raw === null || raw === "") return undefined;
    if (area !== "balaton" || (raw !== "true" && raw !== "false"))
      throw new AmenityFilterError(`Invalid ${name} filter`);
    return raw === "true";
  }
  const enclosedDeck = amenity("has_enclosed_deck");
  const toilet = amenity("has_toilet");
  const restaurant = amenity("has_restaurant");
  const accessibility = amenity("has_reported_accessibility");
  return {
    area,
    lang,
    q: params.get("q")?.trim() || undefined,
    ...(status ? { status } : {}),
    ...(verification ? { verification } : {}),
    ...(moving === "true" || moving === "false"
      ? { moving: moving === "true" }
      : {}),
    ...(type ? { type } : {}),
    ...(minPassengers !== undefined ? { min_passengers: minPassengers } : {}),
    ...(maxPassengers !== undefined ? { max_passengers: maxPassengers } : {}),
    ...(enclosedDeck !== undefined ? { has_enclosed_deck: enclosedDeck } : {}),
    ...(toilet !== undefined ? { has_toilet: toilet } : {}),
    ...(restaurant !== undefined ? { has_restaurant: restaurant } : {}),
    ...(accessibility !== undefined
      ? { has_reported_accessibility: accessibility }
      : {}),
    ...(Number.isSafeInteger(operator) && operator > 0 ? { operator } : {}),
    ...(Number.isSafeInteger(location) && location > 0
      ? { basin: location }
      : {}),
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
  area: Area,
  fetcher?: typeof fetch,
): Promise<{
  types: components["schemas"]["VesselType"][];
  operators: components["schemas"]["Operator"][];
  locations: (
    | components["schemas"]["RiverSection"]
    | components["schemas"]["Basin"]
  )[];
}> {
  const client = createApiClient({
    baseUrl,
    ...(fetcher ? { fetch: fetcher } : {}),
  });
  const [types, operators, waterways, locations] = await Promise.all([
    collectReferencePages(
      "vessel types",
      (item: components["schemas"]["VesselType"]) => item.code,
      (page) =>
        client.GET("/api/v1/vessel-types", {
          params: { query: { lang, page, per_page: 200 } },
        }),
    ),
    collectReferencePages(
      "operators",
      (item: components["schemas"]["Operator"]) => item.id,
      (page) =>
        client.GET("/api/v1/operators", {
          params: { query: { lang, page, per_page: 200 } },
        }),
    ),
    collectReferencePages(
      "waterways",
      (item: components["schemas"]["Waterway"]) => item.id,
      (page) =>
        client.GET("/api/v1/waterways", {
          params: { query: { lang, page, per_page: 200 } },
        }),
    ),
    area === "duna"
      ? collectReferencePages(
          "river sections",
          (item: components["schemas"]["RiverSection"]) => item.id,
          (page) =>
            client.GET("/api/v1/river-sections", {
              params: { query: { lang, page, per_page: 200 } },
            }),
        )
      : collectReferencePages(
          "basins",
          (item: components["schemas"]["Basin"]) => item.id,
          (page) =>
            client.GET("/api/v1/basins", {
              params: { query: { lang, page, per_page: 200 } },
            }),
        ),
  ]);
  const waterway = waterways.find((item) => item.code === area.toUpperCase());
  if (!waterway) throw new Error(`Missing waterway: ${area}`);
  return {
    types,
    operators,
    locations: locations.filter((item) => item.waterway_id === waterway.id),
  };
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
