import { createApiClient, type components } from "@vessel-tracker/api-client";
import {
  areas,
  fetchCatalog,
  languages,
  type Area,
  type Language,
} from "./catalog";

type Vessel = components["schemas"]["VesselDetail"];
type Alias = components["schemas"]["VesselAlias"];
type ListItem = components["schemas"]["VesselListItem"];
type Identifier = components["schemas"]["VesselIdentifierDetail"];
type Certificate = components["schemas"]["VesselCertDetail"];
type TranslationFallback = components["schemas"]["TranslationFallback"];

export const vesselMessages = {
  hu: {
    back: "Vissza a katalógushoz",
    identifiers: "Azonosítók",
    identifierRecords: "Nyilvántartott azonosítók",
    certificates: "Engedélyek",
    primary: "Elsődleges",
    origin: "Eredet",
    source: "Forrás",
    validFrom: "Érvényesség kezdete",
    validTo: "Érvényesség vége",
    notClosed: "Nincs lezárva",
    authority: "Kiállító hatóság",
    issuedAt: "Kiállítás dátuma",
    expiresAt: "Lejárat dátuma",
    documentRef: "Dokumentumhivatkozás",
    national_reg_no: "Nemzeti lajstromszám",
    internal_code: "Belső azonosító",
    callsign: "Hívójel",
    location: "Utolsó ismert hely",
    positionTime: "Utolsó pozíció ideje",
    technical: "Műszaki adatok",
    power: "Teljesítmény",
    recordUpdated: "Hajó törzsadatának módosítása",
    print: "Adatlap nyomtatása / mentése PDF-ként",
    correction: "Javító észrevétel",
    correctionHelp:
      "Írd le röviden, melyik adat hiányzik vagy pontatlan. Ne adj meg személyes vagy bizalmas adatot.",
    correctionLabel: "Észrevétel",
    correctionSubmit: "Észrevétel beküldése",
    correctionSuccess: "Köszönjük, az észrevételt rögzítettük.",
    correctionError:
      "Az észrevételt nem sikerült elküldeni. Próbáld újra később.",
    correctionRateLimit: "Túl sok észrevétel érkezett. Próbáld újra később.",
    correctionNoScript: "Az észrevétel beküldéséhez JavaScript szükséges.",
    role: "Szerep",
    selfPropelled: "Önjáró",
    notSelfPropelled: "Nem önjáró",
    passengerCertified: "Személyhajó-engedéllyel rendelkezik",
    notPassengerCertified: "Nincs személyhajó-engedély",
    beam: "Szélesség",
    draught: "Merülés",
    grossTonnage: "Bruttó űrtartalom",
    deadweight: "Hordképesség",
    teu: "Konténerkapacitás",
    passengers: "Utaskapacitás",
    built: "Építési év",
    operator: "Üzemeltető és út",
    homePort: "Honos kikötő",
    flag: "Lobogó",
    destination: "Célállomás",
    eta: "Várható érkezés",
    history: "Hajótörténet",
    formerNames: "Korábbi nevek",
    ownership: "Üzemeltetői időszakok",
    current: "jelenleg",
    sources: "Adatforrások",
    otherSources: "További mezők forrásai",
    observed: "Megfigyelés ideje",
    snapshot: "Forrás szerinti érték",
    confidence: "Forrás megbízhatósága",
    currentSource: "Aktuális",
    historicalSource: "Korábbi",
    ais: "AIS",
    official: "Hatósági adat",
    editorial: "Szerkesztői adat",
    operator_claimed: "Üzemeltetői adat",
  },
  en: {
    back: "Back to catalogue",
    identifiers: "Identifiers",
    identifierRecords: "Recorded identifiers",
    certificates: "Certificates",
    primary: "Primary",
    origin: "Origin",
    source: "Source",
    validFrom: "Valid from",
    validTo: "Valid to",
    notClosed: "Not closed",
    authority: "Issuing authority",
    issuedAt: "Issued",
    expiresAt: "Expires",
    documentRef: "Document reference",
    national_reg_no: "National registration number",
    internal_code: "Internal identifier",
    callsign: "Call sign",
    location: "Last known location",
    positionTime: "Last position time",
    technical: "Technical details",
    power: "Power",
    recordUpdated: "Vessel record updated",
    print: "Print / save as PDF",
    correction: "Suggest a correction",
    correctionHelp:
      "Briefly describe which information is missing or inaccurate. Do not include personal or confidential information.",
    correctionLabel: "Suggestion",
    correctionSubmit: "Send suggestion",
    correctionSuccess: "Thank you. Your suggestion has been recorded.",
    correctionError:
      "The suggestion could not be sent. Please try again later.",
    correctionRateLimit: "Too many suggestions. Please try again later.",
    correctionNoScript: "JavaScript is required to send a suggestion.",
    role: "Role",
    selfPropelled: "Self-propelled",
    notSelfPropelled: "Not self-propelled",
    passengerCertified: "Passenger certified",
    notPassengerCertified: "Not passenger certified",
    beam: "Beam",
    draught: "Draught",
    grossTonnage: "Gross tonnage",
    deadweight: "Deadweight",
    teu: "Container capacity",
    passengers: "Passenger capacity",
    built: "Year built",
    operator: "Operator and voyage",
    homePort: "Home port",
    flag: "Flag",
    destination: "Destination",
    eta: "Estimated arrival",
    history: "Vessel history",
    formerNames: "Former names",
    ownership: "Operator periods",
    current: "present",
    sources: "Data sources",
    otherSources: "Sources for other fields",
    observed: "Observed",
    snapshot: "Source value",
    confidence: "Source confidence",
    currentSource: "Current",
    historicalSource: "Historical",
    ais: "AIS",
    official: "Official",
    editorial: "Editorial",
    operator_claimed: "Operator supplied",
  },
  de: {
    back: "Zurück zum Katalog",
    identifiers: "Kennungen",
    identifierRecords: "Erfasste Kennungen",
    certificates: "Bescheinigungen",
    primary: "Primär",
    origin: "Herkunft",
    source: "Quelle",
    validFrom: "Gültig ab",
    validTo: "Gültig bis",
    notClosed: "Nicht abgeschlossen",
    authority: "Ausstellende Behörde",
    issuedAt: "Ausstellungsdatum",
    expiresAt: "Ablaufdatum",
    documentRef: "Dokumentreferenz",
    national_reg_no: "Nationale Registernummer",
    internal_code: "Interne Kennung",
    callsign: "Rufzeichen",
    location: "Letzter bekannter Standort",
    positionTime: "Zeit der letzten Position",
    technical: "Technische Daten",
    power: "Leistung",
    recordUpdated: "Schiffsstammdaten aktualisiert",
    print: "Datenblatt drucken / als PDF speichern",
    correction: "Korrektur vorschlagen",
    correctionHelp:
      "Beschreiben Sie kurz, welche Angabe fehlt oder falsch ist. Geben Sie keine persönlichen oder vertraulichen Daten an.",
    correctionLabel: "Hinweis",
    correctionSubmit: "Hinweis senden",
    correctionSuccess: "Danke. Ihr Hinweis wurde gespeichert.",
    correctionError:
      "Der Hinweis konnte nicht gesendet werden. Bitte versuchen Sie es später erneut.",
    correctionRateLimit:
      "Zu viele Hinweise. Bitte versuchen Sie es später erneut.",
    correctionNoScript:
      "Zum Senden eines Hinweises ist JavaScript erforderlich.",
    role: "Rolle",
    selfPropelled: "Selbstfahrend",
    notSelfPropelled: "Nicht selbstfahrend",
    passengerCertified: "Für Fahrgastbetrieb zertifiziert",
    notPassengerCertified: "Nicht für Fahrgastbetrieb zertifiziert",
    beam: "Breite",
    draught: "Tiefgang",
    grossTonnage: "Bruttoraumzahl",
    deadweight: "Tragfähigkeit",
    teu: "Containerkapazität",
    passengers: "Fahrgastkapazität",
    built: "Baujahr",
    operator: "Betreiber und Fahrt",
    homePort: "Heimathafen",
    flag: "Flagge",
    destination: "Fahrtziel",
    eta: "Voraussichtliche Ankunft",
    history: "Schiffsgeschichte",
    formerNames: "Frühere Namen",
    ownership: "Betreiberzeiträume",
    current: "heute",
    sources: "Datenquellen",
    otherSources: "Quellen weiterer Felder",
    observed: "Beobachtet",
    snapshot: "Quellenwert",
    confidence: "Vertrauen in die Quelle",
    currentSource: "Aktuell",
    historicalSource: "Historisch",
    ais: "AIS",
    official: "Behördliche Angabe",
    editorial: "Redaktionelle Angabe",
    operator_claimed: "Betreiberangabe",
  },
} as const;

export async function listAllVessels(
  baseUrl: string,
  area: Area,
  fetcher?: typeof fetch,
): Promise<ListItem[]> {
  const vessels: ListItem[] = [];
  const seenIds = new Set<number>();
  let page = 1;
  for (;;) {
    const result = await fetchCatalog(
      baseUrl,
      area,
      "hu",
      new URLSearchParams({ page: String(page) }),
      fetcher,
    );
    if (
      result.meta.page !== page ||
      (result.meta.has_more && !result.data.length)
    )
      throw new Error(`Invalid catalogue pagination for ${area}, page ${page}`);
    for (const vessel of result.data) {
      if (seenIds.has(vessel.id))
        throw new Error(`Repeated vessel ${vessel.id} in catalogue ${area}`);
      seenIds.add(vessel.id);
    }
    vessels.push(...result.data);
    if (!result.meta.has_more) return vessels;
    page++;
  }
}

export async function vesselStaticPaths(
  baseUrl: string,
  fetcher?: typeof fetch,
) {
  const lists = await Promise.all(
    areas.map((area) => listAllVessels(baseUrl, area, fetcher)),
  );
  const seen = new Set<string>();
  const vessels = lists.flat();
  for (const vessel of vessels) {
    if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(vessel.slug))
      throw new Error(`Invalid vessel slug: ${vessel.slug}`);
    if (seen.has(vessel.slug))
      throw new Error(`Duplicate vessel slug: ${vessel.slug}`);
    seen.add(vessel.slug);
  }
  return vessels.flatMap((vessel) =>
    languages
      .filter((lang) => vessel.available_languages.includes(lang))
      .map((lang) => ({
        params: { lang, slug: vessel.slug },
        props: {
          vesselId: vessel.id,
          availableLanguages: vessel.available_languages,
        },
      })),
  );
}

export async function fetchVessel(
  baseUrl: string,
  id: number,
  lang: Language,
  fetcher?: typeof fetch,
): Promise<{
  vessel: Vessel;
  aliases: Alias[];
  identifiers: Identifier[];
  certificates: Certificate[];
  translations: Record<string, TranslationFallback>;
}> {
  const client = createApiClient({
    baseUrl,
    ...(fetcher ? { fetch: fetcher } : {}),
  });
  const [detail, aliases, identifiers, certificates] = await Promise.all([
    client.GET("/api/v1/vessels/{id}", {
      params: { path: { id }, query: { lang } },
    }),
    client.GET("/api/v1/vessels/{id}/aliases", {
      params: { path: { id } },
    }),
    client.GET("/api/v1/vessels/{id}/identifiers", {
      params: { path: { id } },
    }),
    client.GET("/api/v1/vessels/{id}/certificates", {
      params: { path: { id } },
    }),
  ]);
  if (!detail.response.ok || !detail.data)
    throw new Error(
      `Vessel ${id} request failed: HTTP ${detail.response.status}`,
    );
  function completePage<T>(
    label: string,
    result: {
      response: Response;
      data?: { data: T[]; meta: { has_more: boolean } };
    },
  ): T[] {
    if (!result.response.ok || !result.data)
      throw new Error(
        `Vessel ${id} ${label} request failed: HTTP ${result.response.status}`,
      );
    if (result.data.meta.has_more)
      throw new Error(`Incomplete ${label} for vessel ${id}`);
    return result.data.data;
  }
  return {
    vessel: detail.data.data,
    aliases: completePage("aliases", aliases),
    identifiers: completePage("identifiers", identifiers),
    certificates: completePage("certificates", certificates),
    translations: detail.data.meta.translation_fallback ?? {},
  };
}

export function identifierTypeLabel(type: string, lang: Language): string {
  const labels: Record<string, string> = {
    mmsi: "MMSI",
    eni: "ENI",
    imo: "IMO",
    callsign: vesselMessages[lang].callsign,
    national_reg_no: vesselMessages[lang].national_reg_no,
    internal_code: vesselMessages[lang].internal_code,
  };
  return Object.hasOwn(labels, type) ? labels[type] : type;
}

export function originLabel(origin: string, lang: Language): string {
  const labels: Record<string, string> = {
    ais: vesselMessages[lang].ais,
    official: vesselMessages[lang].official,
    editorial: vesselMessages[lang].editorial,
    operator_claimed: vesselMessages[lang].operator_claimed,
  };
  return Object.hasOwn(labels, origin) ? labels[origin] : origin;
}

export function formatTimestamp(
  value: string | null | undefined,
  lang: Language,
): string {
  if (!value) return messagesForMissing(lang);
  const date = new Date(value);
  if (Number.isNaN(date.valueOf()))
    throw new Error(`Invalid timestamp: ${value}`);
  return `${new Intl.DateTimeFormat(lang, {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "UTC",
  }).format(date)} UTC`;
}

function messagesForMissing(lang: Language): string {
  return { hu: "Nincs adat", en: "No data", de: "Keine Daten" }[lang];
}
