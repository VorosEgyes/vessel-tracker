import { createApiClient, type components } from "@vessel-tracker/api-client";
import {
  publicAreas,
  collectReferencePages,
  languages,
  type Area,
  type Language,
} from "./catalog";

type Port = components["schemas"]["Port"];

export type PortFilters = {
  q?: string;
  port_type?: string;
  country_code?: string;
};

export function parsePortFilters(params: URLSearchParams): PortFilters | null {
  const q = params.get("q")?.trim();
  const port_type = params.get("port_type") || undefined;
  const country = params.get("country_code")?.trim().toUpperCase();
  if (country && !/^[A-Z]{2}$/.test(country)) return null;
  return {
    ...(q ? { q } : {}),
    ...(port_type ? { port_type } : {}),
    ...(country ? { country_code: country } : {}),
  };
}

export function portListContext(search: string): URLSearchParams | null {
  const input = new URLSearchParams(search);
  const area = publicAreas.find((item) => item === input.get("area"));
  const rawPage = input.get("page") ?? "1";
  if (
    !area ||
    !/^[1-9]\d*$/.test(rawPage) ||
    !Number.isSafeInteger(Number(rawPage)) ||
    !parsePortFilters(input)
  )
    return null;
  const result = new URLSearchParams({ area });
  for (const name of ["q", "port_type", "country_code"] as const) {
    const value = input.get(name);
    if (value) result.set(name, value);
  }
  if (rawPage !== "1") result.set("page", rawPage);
  return result;
}

export const portMessages = {
  hu: {
    title: "Kikötők és vízi létesítmények",
    notice:
      "A lista a kiválasztott vízúthoz közvetlenül rendelt nyilvántartott helyeket mutatja; az adatok nem teljesek, a mellékágak nem szerepelnek.",
    loading: "A lista betöltése…",
    retry: "Újrapróbálás",
    invalidPage: "Érvénytelen oldalszám.",
    resetPage: "Vissza az első oldalra",
    found: (count: number) => `Ezen az oldalon ${count} hely szerepel.`,
    empty:
      "Ehhez a vízúthoz és a megadott szűrőkhöz ezen az oldalon nincs nyilvántartott hely.",
    error: "A lista nem érhető el. Ellenőrizd a címet és próbáld újra később.",
    nojs: "A lista megjelenítéséhez JavaScript szükséges.",
    country: "Országkód",
    search: "Név, kód vagy UN/LOCODE",
    type: "Típus",
    allTypes: "Összes típus",
    countryHelp: "Kétbetűs országkód, például HU.",
    invalidCountry: "Adj meg kétbetűs országkódot, vagy hagyd üresen.",
    filter: "Szűrés",
    clear: "Szűrők törlése",
    active: "Aktív",
    inactive: "Inaktív",
    page: "Oldal",
    back: "Vissza a listához",
    code: "Kód",
    riverKm: "Folyókilométer",
    berths: "Kikötőhelyek",
    terminals: "Terminálok",
    locks: "Zsilipek",
    unavailable: "Adatlap nem érhető el.",
    operators: "Kapcsolódó üzemeltetők",
    operatorNotice:
      "A hajók nyilvántartott hazai és célkikötői alapján; ez nem tényleges kikötői forgalom.",
    operatorEmpty:
      "Ezen az oldalon nincs nyilvántartott kapcsolódó üzemeltető vagy hajó.",
    operatorError: "A kapcsolódó üzemeltetők listája nem érhető el.",
    operatorFound: (count: number) =>
      `Ezen az oldalon ${count} kapcsolat szerepel.`,
    vessels: "Kapcsolódó hajók",
    vesselEmpty: "Ezen az oldalon nincs nyilvántartott kapcsolódó hajó.",
    vesselError: "A kapcsolódó hajók listája nem érhető el.",
    vesselLinksError: "A hajóadatlap-linkek nem ellenőrizhetők.",
    vesselFound: (count: number) => `Ezen az oldalon ${count} hajó szerepel.`,
    homeRelation: "Hazai kikötő",
    destinationRelation: "Célkikötő",
    unknownOperators: "Ismeretlen üzemeltető(k)",
    types: {
      public_port: "Közforgalmú kikötő",
      terminal: "Terminál",
      lock: "Zsilip",
      anchorage: "Horgonyzóhely",
      shipyard: "Hajógyár",
      fuel: "Üzemanyag",
      bunkering: "Üzemanyag-feltöltő",
      marina: "Marina",
    },
  },
  en: {
    title: "Ports and waterway facilities",
    notice:
      "This list shows registered places directly assigned to the selected waterway; data is incomplete and tributaries are excluded.",
    loading: "Loading the list…",
    retry: "Try again",
    invalidPage: "Invalid page number.",
    resetPage: "Return to the first page",
    found: (count: number) => `${count} places on this page.`,
    empty: "No places match these filters on this page for this waterway.",
    error: "The list is unavailable. Check the address and try again later.",
    nojs: "JavaScript is required to display the list.",
    country: "Country code",
    search: "Name, code or UN/LOCODE",
    type: "Type",
    allTypes: "All types",
    countryHelp: "Two-letter country code, for example HU.",
    invalidCountry: "Enter a two-letter country code, or leave it empty.",
    filter: "Filter",
    clear: "Clear filters",
    active: "Active",
    inactive: "Inactive",
    page: "Page",
    back: "Back to the list",
    code: "Code",
    riverKm: "River kilometre",
    berths: "Berths",
    terminals: "Terminals",
    locks: "Locks",
    unavailable: "Detail page unavailable.",
    operators: "Associated operators",
    operatorNotice:
      "Based on vessels' registered home and destination ports; this is not observed port traffic.",
    operatorEmpty:
      "No associated operators or vessels are registered on this page.",
    operatorError: "The associated operators list is unavailable.",
    operatorFound: (count: number) => `${count} associations on this page.`,
    vessels: "Associated vessels",
    vesselEmpty: "No associated vessels are registered on this page.",
    vesselError: "The associated vessels list is unavailable.",
    vesselLinksError: "Vessel detail links cannot be verified.",
    vesselFound: (count: number) => `${count} vessels on this page.`,
    homeRelation: "Home port",
    destinationRelation: "Destination port",
    unknownOperators: "Unknown operator(s)",
    types: {
      public_port: "Public port",
      terminal: "Terminal",
      lock: "Lock",
      anchorage: "Anchorage",
      shipyard: "Shipyard",
      fuel: "Fuel",
      bunkering: "Bunkering",
      marina: "Marina",
    },
  },
  de: {
    title: "Häfen und Wasseranlagen",
    notice:
      "Die Liste zeigt registrierte Orte, die dem gewählten Gewässer direkt zugeordnet sind; die Daten sind unvollständig, Nebenarme fehlen.",
    loading: "Liste wird geladen…",
    retry: "Erneut versuchen",
    invalidPage: "Ungültige Seitenzahl.",
    resetPage: "Zurück zur ersten Seite",
    found: (count: number) => `${count} Orte auf dieser Seite.`,
    empty:
      "Auf dieser Seite entsprechen keine Orte für dieses Gewässer den Filtern.",
    error:
      "Die Liste ist nicht verfügbar. Bitte prüfen Sie die Adresse und versuchen Sie es später erneut.",
    nojs: "Für die Anzeige der Liste ist JavaScript erforderlich.",
    country: "Ländercode",
    search: "Name, Code oder UN/LOCODE",
    type: "Typ",
    allTypes: "Alle Typen",
    countryHelp: "Zweistelliger Ländercode, zum Beispiel HU.",
    invalidCountry:
      "Geben Sie einen Ländercode aus zwei Buchstaben ein oder lassen Sie das Feld leer.",
    filter: "Filtern",
    clear: "Filter zurücksetzen",
    active: "Aktiv",
    inactive: "Inaktiv",
    page: "Seite",
    back: "Zurück zur Liste",
    code: "Code",
    riverKm: "Flusskilometer",
    berths: "Liegeplätze",
    terminals: "Terminals",
    locks: "Schleusen",
    unavailable: "Detailseite nicht verfügbar.",
    operators: "Zugeordnete Betreiber",
    operatorNotice:
      "Nach den registrierten Heimat- und Zielhäfen der Schiffe; dies ist kein tatsächlicher Hafenverkehr.",
    operatorEmpty:
      "Auf dieser Seite sind keine zugeordneten Betreiber oder Schiffe registriert.",
    operatorError: "Die Liste der zugeordneten Betreiber ist nicht verfügbar.",
    operatorFound: (count: number) => `${count} Zuordnungen auf dieser Seite.`,
    vessels: "Zugeordnete Schiffe",
    vesselEmpty:
      "Auf dieser Seite sind keine zugeordneten Schiffe registriert.",
    vesselError: "Die Liste der zugeordneten Schiffe ist nicht verfügbar.",
    vesselLinksError: "Links zu Schiffsdetails können nicht überprüft werden.",
    vesselFound: (count: number) => `${count} Schiffe auf dieser Seite.`,
    homeRelation: "Heimathafen",
    destinationRelation: "Zielhafen",
    unknownOperators: "Unbekannte Betreiber",
    types: {
      public_port: "Öffentlicher Hafen",
      terminal: "Terminal",
      lock: "Schleuse",
      anchorage: "Ankerplatz",
      shipyard: "Werft",
      fuel: "Treibstoff",
      bunkering: "Bunkerstation",
      marina: "Marina",
    },
  },
} as const;

export function portTypeLabel(lang: Language, type: string): string {
  const labels: Readonly<Record<string, string>> = portMessages[lang].types;
  return labels[type] ?? type;
}

export function portPath(lang: Language, id: number): string {
  if (!Number.isSafeInteger(id) || id < 1)
    throw new Error(`Invalid port ID: ${id}`);
  return `/${lang}/kikotok/p-${id}/`;
}

const buildSnapshots = new Map<string, Promise<{ port: Port; area: Area }[]>>();
const buildDetails = new Map<
  string,
  Promise<components["schemas"]["PortDetail"]>
>();

export function listPortsForBuild(baseUrl: string, fetcher?: typeof fetch) {
  if (fetcher) return collectPortsForBuild(baseUrl, fetcher);
  let snapshot = buildSnapshots.get(baseUrl);
  if (!snapshot) {
    snapshot = collectPortsForBuild(baseUrl);
    buildSnapshots.set(baseUrl, snapshot);
  }
  return snapshot;
}

async function collectPortsForBuild(baseUrl: string, fetcher?: typeof fetch) {
  const entries: { port: Port; area: Area }[] = [];
  const ids = new Set<number>();
  for (const area of publicAreas) {
    for (let page = 1; ; page++) {
      const result = await fetchPortPage(baseUrl, area, "hu", page, fetcher);
      for (const port of result.data) {
        portPath("hu", port.id);
        if (ids.has(port.id))
          throw new Error(`Duplicate port identity: ${port.code}`);
        ids.add(port.id);
        entries.push({ port, area });
      }
      if (!result.meta.has_more) break;
    }
  }
  return entries;
}

export async function portStaticPaths(baseUrl: string) {
  return (await listPortsForBuild(baseUrl)).flatMap(({ port, area }) =>
    languages
      .filter((lang) => port.available_languages.includes(lang))
      .map((lang) => ({
        params: { lang, code: `p-${port.id}` },
        props: {
          portId: port.id,
          portCode: port.code,
          waterwayId: port.waterway_id,
          area,
          availableLanguages: port.available_languages,
        },
      })),
  );
}

export function fetchPortDetail(baseUrl: string, id: number, lang: Language) {
  const key = JSON.stringify([baseUrl, id, lang]);
  let detail = buildDetails.get(key);
  if (!detail) {
    detail = requestPortDetail(baseUrl, id, lang);
    buildDetails.set(key, detail);
  }
  return detail;
}

async function requestPortDetail(baseUrl: string, id: number, lang: Language) {
  const result = await createApiClient({ baseUrl }).GET("/api/v1/ports/{id}", {
    params: { path: { id }, query: { lang } },
  });
  if (!result.response.ok || !result.data)
    throw new Error(
      `Port ${id} request failed: HTTP ${result.response.status}`,
    );
  return result.data.data;
}

export async function fetchPortPage(
  baseUrl: string,
  area: Area,
  lang: Language,
  page: number,
  fetcher?: typeof fetch,
  filters: PortFilters = {},
) {
  const client = createApiClient({
    baseUrl,
    ...(fetcher ? { fetch: fetcher } : {}),
  });
  const waterways = await collectReferencePages(
    "waterways",
    (item: components["schemas"]["Waterway"]) => item.id,
    (number) =>
      client.GET("/api/v1/waterways", {
        params: { query: { lang, page: number, per_page: 200 } },
      }),
  );
  const matching = waterways.filter((item) => item.code === area.toUpperCase());
  if (matching.length !== 1)
    throw new Error(`Missing or ambiguous waterway: ${area}`);
  const waterwayId = matching[0]!.id;
  const result = await client.GET("/api/v1/ports", {
    params: {
      query: { lang, page, per_page: 50, waterway_id: waterwayId, ...filters },
    },
  });
  if (!result.response.ok || !result.data)
    throw new Error(`Ports request failed: HTTP ${result.response.status}`);
  if (
    result.data.meta.page !== page ||
    (result.data.meta.has_more && !result.data.data.length) ||
    result.data.data.some((port) => port.waterway_id !== waterwayId)
  )
    throw new Error("Invalid port page");
  return result.data;
}
