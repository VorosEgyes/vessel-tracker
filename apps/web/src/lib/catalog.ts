import {
  createApiClient,
  type components,
  type operations,
} from "@vessel-tracker/api-client";

export const languages = ["hu", "en", "de"] as const;
export const areas = ["duna", "balaton"] as const;
/** **AZ R1-BEN CSAK A DUNA PUBLIKÁLÓDIK** (a `funkcio-leiras` §1:
 *  „nincs balatoni katalógus, balatoni szűrő vagy balatoni adatlap") ->
 *  **a `publicAreas` a publikált terület**, a `areas` a séma szerint
 *  lehetséges területek halmaza (a `vessel.operating_area`). */
export const publicAreas = ["duna"] as const satisfies readonly Area[];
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
  "category",
  "type",
  "operator",
] as const;
export type Language = (typeof languages)[number];
export type Area = (typeof areas)[number];
/** A publikált terület (az R1-ben csak a `duna`). */
export type PublicArea = (typeof publicAreas)[number];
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

export function missingVesselLanguages(
  availableLanguages: readonly string[],
): Language[] {
  return languages.filter((language) => !availableLanguages.includes(language));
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
    search:
      "Keresés hajónévre vagy pontos azonosítóra (MMSI, ENI, IMO, hívójel)",
    searchButton: "Keresés",
    clearFilters: "Szűrők törlése",
    advancedFilters: "További szűrők",
    sort: "Rendezés",
    name: "Hajónév",
    type: "Típus",
    category: "Kategória",
    detailedType: "Részletes típus",
    identifier: "ENI azonosító",
    operator: "Üzemeltető",
    country: "Ország",
    lastAisDate: "AIS frissítés",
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
  },
  en: {
    title: "Vessel catalogue",
    languages: "Languages",
    duna: "Danube",
    balaton: "Lake Balaton",
    search:
      "Search by vessel name or exact identifier (MMSI, ENI, IMO, call sign)",
    searchButton: "Search",
    clearFilters: "Clear filters",
    advancedFilters: "More filters",
    sort: "Sort by",
    name: "Vessel name",
    type: "Type",
    category: "Category",
    detailedType: "Detailed type",
    identifier: "ENI identifier",
    operator: "Operator",
    country: "Country",
    lastAisDate: "AIS update",
    minPassengers: "Minimum passenger capacity",
    maxPassengers: "Maximum passenger capacity",
    enclosedDeck: "Enclosed deck",
    toilet: "Toilet",
    restaurant: "Onboard restaurant",
    reportedAccessibility: "Reported accessibility",
    accessibilityNote:
      "A general claim reported by the source; it does not establish suitability for people with a specific disability or current availability.",
    yes: "Yes",
    no: "No",
    amenityError: "Invalid amenity filter.",
    capacityError:
      "Invalid passenger capacity range. Enter non-negative whole numbers; the minimum must not exceed the maximum.",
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
  },
  de: {
    title: "Schiffskatalog",
    languages: "Sprachen",
    duna: "Donau",
    balaton: "Balaton",
    search:
      "Suche nach Schiffsnamen oder genauer Kennung (MMSI, ENI, IMO, Rufzeichen)",
    searchButton: "Suchen",
    clearFilters: "Filter zurücksetzen",
    advancedFilters: "Weitere Filter",
    sort: "Sortieren nach",
    name: "Schiffsname",
    type: "Typ",
    category: "Kategorie",
    detailedType: "Detaillierter Typ",
    identifier: "ENI-Kennung",
    operator: "Betreiber",
    country: "Land",
    lastAisDate: "AIS-Aktualisierung",
    minPassengers: "Minimale Fahrgastkapazität",
    maxPassengers: "Maximale Fahrgastkapazität",
    enclosedDeck: "Geschlossenes Deck",
    toilet: "WC",
    restaurant: "Bordrestaurant",
    reportedAccessibility: "Gemeldete Barrierefreiheit",
    accessibilityNote:
      "Eine allgemeine Angabe der Quelle; sie belegt weder die Eignung für Menschen mit einer bestimmten Behinderung noch die aktuelle Verfügbarkeit.",
    yes: "Ja",
    no: "Nein",
    amenityError: "Ungültiger Ausstattungsfilter.",
    capacityError:
      "Ungültiger Fahrgastkapazitätsbereich. Geben Sie nichtnegative ganze Zahlen ein; das Minimum darf das Maximum nicht überschreiten.",
    status: "Status",
    movement: "Bewegung (laut AIS)",
    section: "Heimatabschnitt der Donau",
    sectionFilterRemoved:
      "Der Abschnittsfilter ist nicht mehr verfügbar; andere Filter bleiben aktiv.",
    basin: "Heimatbecken am Balaton",
    moving: "In Bewegung",
    notMoving: "Bewegung nicht bestätigt",
    verification: "Verifizierung",
    all: "Alle",
    unlisted: "Nicht in der Auswahl zum Buildzeitpunkt",
    fallbackLanguage: "Andere Sprache",
    translationMissing: "Übersetzung nicht verfügbar",
    verificationFilter: "Gespeicherte Verifizierungsstufe",
    verificationHelp:
      "Der Filter verwendet die gespeicherte Verifizierungsstufe, die von der angezeigten berechneten Stufe abweichen kann.",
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

/** **A LEGORDULO SZUROK ABC-SORRENDJE** -> **a megjelenitett cimke
 * szerint rendez** (a magyar a megfelelo `lang` collatiot hasznalja)
 * -> **a fo kategoria alatti alkategoriak is ezt kapjak**. */
export function sortReferenceOptions<
  T extends Pick<
    components["schemas"]["VesselType"],
    "name" | "name_fallback" | "name_language"
  >,
>(items: readonly T[], lang: Language): T[] {
  return [...items].sort((left, right) =>
    referenceOptionLabel(left, lang).localeCompare(
      referenceOptionLabel(right, lang),
      lang,
    ),
  );
}

/** **A MEGJELENÍTÉSI KATEGÓRIA** -> **a szerkesztői hajófajta, ha
 * van, különben a típusból számított gyűjtőkategória** -> **a
 * pontos AIS-típus a műszaki adatokban marad**. */
export function vesselTypeLabel(
  vessel: components["schemas"]["VesselListItem"],
  lang: Language,
): string {
  return referenceOptionLabel(
    {
      name: vessel.vessel_category_name,
      name_language: vessel.vessel_category_name_language,
      name_fallback: vessel.vessel_category_name_fallback,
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
  name.textContent = vessel.vessel_category_name;
  if (vessel.vessel_category_name_language)
    name.lang = vessel.vessel_category_name_language;
  cell.append(
    name,
    vesselTypeLabel(vessel, lang).slice(vessel.vessel_category_name.length),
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

/** **AZ ORSZAG ZASZLOJA** -> **az ISO 3166-1 ketbetus kodbol
 * regionalis indikator betuk** (pl. HU -> 🇭🇺) -> **a jel a
 * szovegkörnyezetben is ertelmes** (`role="img"` + `aria-label` a
 * hivon). Ervenytelen kodra ures string. */
export function countryFlag(code: string): string {
  if (!/^[A-Z]{2}$/.test(code)) return "";
  return String.fromCodePoint(
    ...[...code].map((letter) => 0x1f1e6 + letter.charCodeAt(0) - 65),
  );
}

/** **AZ ORSZAG NEVE** -> **az `Intl.DisplayNames` a megjelenitesi
 * nyelven** -> **az ismeretlen kod maga marad** (nem dob hibát). */
export function countryName(code: string, lang: Language): string {
  if (!/^[A-Z]{2}$/.test(code)) return code;
  return (
    new Intl.DisplayNames(locales[lang], {
      type: "region",
      fallback: "none",
    }).of(code) ?? code
  );
}

/** **AZ ORSZAG OSZLOP A KATALOGUSLISTABAN** -> **az MMSI-bol
 * szarmazo orszagkod zaszloja** (az uzemelteto oszlop utan) ->
 * **hianyzo/ismertetlen MID eseten a "Nincs adat"**. */
export function renderVesselCountry(
  cell: HTMLElement,
  vessel: components["schemas"]["VesselListItem"],
  lang: Language,
): void {
  const code = vessel.mmsi_country_code;
  if (!code) {
    cell.textContent = messages[lang].missing;
    return;
  }
  const name = countryName(code, lang);
  const flag = document.createElement("span");
  flag.className = "vessel-flag";
  flag.setAttribute("role", "img");
  flag.setAttribute("aria-label", name);
  flag.title = name;
  flag.textContent = countryFlag(code);
  cell.append(flag);
}

/** **AZ AIS-FRISSITÉS** -> **a kataloguslista utolso oszlopa** ->
 * **napkori pontossaggal, UTC-ben** (a datum a felhasznaloi elvaras
 * szerint datum, nem idobelyeg) -> **hianyzo erteknel a "Nincs adat"**
 * (a `messages[lang].missing`). */
export function formatAisDate(
  value: string | null | undefined,
  lang: Language,
): string {
  if (!value) return messages[lang].missing;
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return messages[lang].missing;
  return new Intl.DateTimeFormat(locales[lang], {
    dateStyle: "medium",
    timeZone: "UTC",
  }).format(date);
}

/** **A LAPOZÓ OLDALSZÁMAI** -> legfeljebb 7 oldalnál mindegyik látszik
 * (így az első oldalon is elérhető az utolsó) -> **több oldalnál** az
 * aktuális oldal mellett legfeljebb az előző 3 és a következő 3 oldal
 * (ha van) -> **az API `meta.total`-ja adja az utolsó oldalt** -> **a
 * `q`-keresésnél a `total` `null`** -> olyankor csak a `has_more`-t
 * tudjuk, ezért legfeljebb a következő oldal jelenik meg. Az aktuális
 * oldal nem szerepel a listában (azt a `#page-label` mutatja). */
export function catalogPaginationPages(
  page: number,
  perPage: number,
  total: number | null | undefined,
  hasMore: boolean,
): number[] {
  const lastPage =
    total !== null && total !== undefined
      ? Math.max(1, Math.ceil(total / perPage))
      : hasMore
        ? page + 1
        : page;
  const first = lastPage <= 7 ? 1 : Math.max(1, page - 3);
  const last = lastPage <= 7 ? lastPage : Math.min(lastPage, page + 3);
  const pages: number[] = [];
  for (let current = first; current <= last; current++) {
    pages.push(current);
  }
  return pages;
}

export function parseQuery(
  params: URLSearchParams,
  area: PublicArea,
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
  const category = params.get("category")?.trim();
  const rawOperator = params.get("operator") ?? "";
  const operator = /^[1-9]\d*$/.test(rawOperator) ? Number(rawOperator) : 0;
  const moving = params.get("moving");
  // **A BALATONI SZŰRŐK ÉS A FOLYÓSZAKASZ-SZŰRÉS NINCSENEK AZ
  // R1-BEN** (a `funkcio-leiras` §3.1: „a folyószakasz- és
  // terület szerinti szűrési lehetőség" és „a Balaton bármilyen
  // felülete" nem mutatható) -> **a nyilvános katalógus csak a
  // felsorolt szűrőket fogadja** -> **egy ilyen paramétert a
  // frontend nem épít be, az API pedig 422-t ad rá**.
  return {
    area,
    lang,
    q: params.get("q")?.trim() || undefined,
    ...(status ? { status } : {}),
    ...(verification ? { verification } : {}),
    ...(moving === "true" || moving === "false"
      ? { moving: moving === "true" }
      : {}),
    ...(category ? { category } : {}),
    ...(type ? { type } : {}),
    ...(Number.isSafeInteger(operator) && operator > 0 ? { operator } : {}),
    sort:
      sort === "type" ||
      sort === "operator" ||
      sort === "length" ||
      sort === "updated_at"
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
  categories: components["schemas"]["VesselCategory"][];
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
  const [types, categories, operators, waterways, locations] =
    await Promise.all([
      collectReferencePages(
        "vessel types",
        (item: components["schemas"]["VesselType"]) => item.code,
        (page) =>
          client.GET("/api/v1/vessel-types", {
            params: {
              query: { lang, page, per_page: 200, has_vessels: true },
            },
          }),
      ),
      collectReferencePages(
        "vessel categories",
        (item: components["schemas"]["VesselCategory"]) => item.code,
        (page) =>
          client.GET("/api/v1/vessel-categories", {
            params: {
              query: { lang, page, per_page: 200, has_vessels: true },
            },
          }),
      ),
      collectReferencePages(
        "operators",
        (item: components["schemas"]["Operator"]) => item.id,
        (page) =>
          client.GET("/api/v1/operators", {
            params: { query: { lang, page, per_page: 200, has_vessels: true } },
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
    categories,
    operators,
    locations: locations.filter((item) => item.waterway_id === waterway.id),
  };
}

export class CatalogRequestError extends Error {
  /** A HTTP státusz (a `0` hálózati hiba). */
  readonly status: number;

  constructor(status: number) {
    super(`Catalogue request failed: HTTP ${status}`);
    this.name = "CatalogRequestError";
    this.status = status;
  }
}

export async function fetchCatalog(
  baseUrl: string,
  area: PublicArea,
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
    throw new CatalogRequestError(result.response.status);
  }
  return result.data;
}

export function translatedValue(lang: Language, value: string): string {
  const labels: Record<string, string> = messages[lang];
  return labels[value] ?? value;
}
