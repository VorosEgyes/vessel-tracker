import { createApiClient, type components } from "@vessel-tracker/api-client";
import {
  publicAreas,
  fetchCatalog,
  languages,
  locales,
  messages,
  type PublicArea,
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
    moreDetails: "További hajóadatok",
    primary: "Elsődleges",
    origin: "Eredet",
    source: "Forrás",
    photoRights: "Felhasználási jog",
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
    positionLatitude: "Szélesség",
    positionLongitude: "Hosszúság",
    positionSpeed: "Sebesség a talajhoz képest (m/s)",
    positionSpeedNote:
      "A korábbi mérési betöltések sebességértékeinek mértékegysége ellenőrzendő.",
    positionCourse: "Haladási irány (°)",
    positionHeading: "Orrirány (°)",
    positionSource: "Pozíció forrástípusa",
    positionSources: { ais: "AIS", derived: "Származtatott", manual: "Kézi" },
    receptionTime: "Utolsó AIS-vétel ideje",
    receptionTitle: "AIS-vétel",
    positionTitle: "Utolsó ismert helyzet",
    introSources: "A bevezető adatok forrásai",
    introSourcesNote:
      "A hajó neve, típusa, állapota és területe; honnan és mikor származnak.",
    aisMeasurements: "Nyers AIS-mérések",
    aisMeasurementNote:
      "A vevő nyers üzeneteiből származó adatok. A műszaki blokk a tárolt értéket mutatja; az eltérést külön jelöljük.",
    aisMeasurement: "AIS szerint",
    unitMeter: "m",
    observations: "AIS által jelentett adatok",
    observationNote:
      "A belvízi méretek a kötelékre, a merülés az aktuális állapotra vonatkozhat. Az ETA egyes részei külön vételből származhatnak, az év nem ismert.",
    receptionSnapshot:
      "A buildkor ismert állapot; a frissítéshez JavaScript szükséges.",
    receptionError:
      "Az aktuális AIS-adatok nem érhetők el; az utolsó elérhető adatok láthatók.",
    receptionRetry: "Frissítés újrapróbálása",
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
    draughtReference: "Merülés referenciája",
    draughtReferences: {
      RNW: "RNW",
      lake_operator: "Üzemeltetői adat, balatoni referencia",
      unknown: "Ismeretlen",
    },
    aisDimensionWarning: "Az AIS-forrású méret konvojméretet is jelenthet.",
    grossTonnage: "Bruttó űrtartalom",
    deadweight: "Hordképesség",
    teu: "Konténerkapacitás",
    passengers: "Utaskapacitás",
    built: "Építési év",
    operator: "Üzemeltető és út",
    operatorRelationshipSources: "Az üzemeltetőkapcsolat forrásai",
    typeCodeSources: "A hajótípuskód forrásai",
    homePortRelationshipSources: "A honos kikötő kapcsolatának forrásai",
    destinationPortRelationshipSources: "A célkikötő kapcsolatának forrásai",
    areaSources: "A vízterület forrásai",
    statusSources: "Az állapot forrásai",
    certificationSources: "A személyhajó-engedély forrásai",
    draughtReferenceSources: "A merülési referencia forrásai",
    draughtReferenceTextSources: "A merülési referencia szövegének forrásai",
    operatorCountry: "Üzemeltető országa",
    homePort: "Honos kikötő",
    flag: "Lobogó",
    destination: "Célállomás",
    destinationPort: "Célkikötő",
    portLocks: "A kapcsolódó kikötők zsilipei",
    portLocksNotice:
      "A kikötői kapcsolat nem bizonyítja, hogy a hajó áthalad a zsilipen.",
    eta: "Várható érkezés",
    history: "Hajótörténet",
    formerNames: "Korábbi nevek",
    aliasTypes: {
      former: "Korábbi név",
      official: "Hivatalos név",
      shipyard: "Gyári név",
    },
    ownership: "Üzemeltetői időszakok",
    current: "jelenleg",
    sources: "Adatforrások",
    missingOrigin: "Az adat aktuális eredete nincs megadva.",
    missingSource: "A pontos forrás nincs megadva.",
    differingSources:
      "Az aktuális forrásértékek eltérnek; az írásmód is okozhat eltérést.",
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
    moreDetails: "More vessel details",
    primary: "Primary",
    origin: "Origin",
    source: "Source",
    photoRights: "Usage rights",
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
    positionLatitude: "Latitude",
    positionLongitude: "Longitude",
    positionSpeed: "Speed over ground (m/s)",
    positionSpeedNote:
      "Speed units from earlier measurement imports must be verified.",
    positionCourse: "Course over ground (°)",
    positionHeading: "Heading (°)",
    positionSource: "Position source type",
    positionSources: { ais: "AIS", derived: "Derived", manual: "Manual" },
    receptionTime: "Last AIS reception time",
    receptionTitle: "AIS reception",
    positionTitle: "Last known position",
    introSources: "Sources of the introduction data",
    introSourcesNote:
      "The vessel's name, type, status and area; where they come from and when.",
    aisMeasurements: "Raw AIS measurements",
    aisMeasurementNote:
      "Data derived from the receiver's raw messages. The technical block shows the stored value; differences are marked separately.",
    aisMeasurement: "According to AIS",
    unitMeter: "m",
    observations: "AIS-reported data",
    observationNote:
      "Inland dimensions can describe a convoy; draught is current, not maximum. ETA components may come from different receptions; the year is unknown.",
    receptionSnapshot: "Build-time data; JavaScript is needed to refresh it.",
    receptionError:
      "Current AIS data is unavailable; the last available data is shown.",
    receptionRetry: "Retry refresh",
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
    draughtReference: "Draught reference",
    draughtReferences: {
      RNW: "RNW",
      lake_operator: "Operator-provided lake reference",
      unknown: "Unknown",
    },
    aisDimensionWarning: "An AIS-derived dimension may describe a convoy.",
    grossTonnage: "Gross tonnage",
    deadweight: "Deadweight",
    teu: "Container capacity",
    passengers: "Passenger capacity",
    built: "Year built",
    operator: "Operator and voyage",
    operatorRelationshipSources: "Sources for the operator relationship",
    typeCodeSources: "Sources for the vessel type code",
    homePortRelationshipSources: "Sources for the home port relationship",
    destinationPortRelationshipSources:
      "Sources for the destination port relationship",
    areaSources: "Sources for the waterway area",
    statusSources: "Sources for the status",
    certificationSources: "Sources for passenger certification",
    draughtReferenceSources: "Sources for the draught reference",
    draughtReferenceTextSources: "Sources for the draught reference text",
    operatorCountry: "Operator country",
    homePort: "Home port",
    flag: "Flag",
    destination: "Destination",
    destinationPort: "Destination port",
    portLocks: "Locks at associated ports",
    portLocksNotice:
      "The port association does not establish that the vessel passes through a lock.",
    eta: "Estimated arrival",
    history: "Vessel history",
    formerNames: "Former names",
    aliasTypes: {
      former: "Former name",
      official: "Official name",
      shipyard: "Shipyard name",
    },
    ownership: "Operator periods",
    current: "present",
    sources: "Data sources",
    missingOrigin: "The current origin of this value is not recorded.",
    missingSource: "The specific source is not recorded.",
    differingSources:
      "Current source values differ; formatting may also account for the difference.",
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
    moreDetails: "Weitere Schiffsdaten",
    primary: "Primär",
    origin: "Herkunft",
    source: "Quelle",
    photoRights: "Nutzungsrechte",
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
    positionLatitude: "Breitengrad",
    positionLongitude: "Längengrad",
    positionSpeed: "Geschwindigkeit über Grund (m/s)",
    positionSpeedNote:
      "Die Geschwindigkeitseinheit früherer Messdatenimporte muss überprüft werden.",
    positionCourse: "Kurs über Grund (°)",
    positionHeading: "Vorausrichtung (°)",
    positionSource: "Positionsquellentyp",
    positionSources: { ais: "AIS", derived: "Abgeleitet", manual: "Manuell" },
    receptionTime: "Zeit des letzten AIS-Empfangs",
    receptionTitle: "AIS-Empfang",
    positionTitle: "Letzte bekannte Position",
    introSources: "Quellen der Einleitungsdaten",
    introSourcesNote:
      "Name, Typ, Status und Gebiet des Schiffes; woher sie stammen und wann.",
    aisMeasurements: "Roh-AIS-Messungen",
    aisMeasurementNote:
      "Daten aus den Rohmeldungen des Empfängers. Der technische Block zeigt den gespeicherten Wert; Abweichungen sind gekennzeichnet.",
    aisMeasurement: "Laut AIS",
    unitMeter: "m",
    observations: "AIS-Meldungen",
    observationNote:
      "Binnenmaße können einen Verband beschreiben; der Tiefgang ist aktuell, nicht maximal. ETA-Teile können aus verschiedenen Meldungen stammen; das Jahr ist unbekannt.",
    receptionSnapshot:
      "Daten vom Build; JavaScript ist zur Aktualisierung erforderlich.",
    receptionError:
      "Aktuelle AIS-Daten sind nicht verfügbar; die zuletzt verfügbaren Daten werden angezeigt.",
    receptionRetry: "Aktualisierung wiederholen",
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
    draughtReference: "Tiefgangsbezug",
    draughtReferences: {
      RNW: "RNW",
      lake_operator: "Betreiberangabe, Seebezug",
      unknown: "Unbekannt",
    },
    aisDimensionWarning:
      "Eine AIS-Abmessung kann sich auf einen Schiffsverband beziehen.",
    grossTonnage: "Bruttoraumzahl",
    deadweight: "Tragfähigkeit",
    teu: "Containerkapazität",
    passengers: "Fahrgastkapazität",
    built: "Baujahr",
    operator: "Betreiber und Fahrt",
    operatorRelationshipSources: "Quellen der Betreiberzuordnung",
    typeCodeSources: "Quellen des Schiffstypcodes",
    homePortRelationshipSources: "Quellen der Heimathafenzuordnung",
    destinationPortRelationshipSources: "Quellen der Zielhafenzuordnung",
    areaSources: "Quellen des Fahrtgebiets",
    statusSources: "Quellen des Status",
    certificationSources: "Quellen der Fahrgastzulassung",
    draughtReferenceSources: "Quellen des Tiefgangsbezugs",
    draughtReferenceTextSources: "Quellen des Tiefgangsbezugstextes",
    operatorCountry: "Land des Betreibers",
    homePort: "Heimathafen",
    flag: "Flagge",
    destination: "Fahrtziel",
    destinationPort: "Zielhafen",
    portLocks: "Schleusen an zugeordneten Häfen",
    portLocksNotice:
      "Die Hafenzuordnung belegt keine Durchfahrt des Schiffes durch eine Schleuse.",
    eta: "Voraussichtliche Ankunft",
    history: "Schiffsgeschichte",
    formerNames: "Frühere Namen",
    aliasTypes: {
      former: "Früherer Name",
      official: "Offizieller Name",
      shipyard: "Werftname",
    },
    ownership: "Betreiberzeiträume",
    current: "heute",
    sources: "Datenquellen",
    missingOrigin: "Die aktuelle Herkunft dieses Wertes ist nicht erfasst.",
    missingSource: "Die genaue Quelle ist nicht erfasst.",
    differingSources:
      "Aktuelle Quellenwerte unterscheiden sich; auch die Schreibweise kann die Abweichung verursachen.",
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

export function positionRows(
  vessel: Vessel,
  lang: Language,
): [string, string][] {
  const labels = vesselMessages[lang];
  const missing = messages[lang].missing;
  const coordinate = (value: number | null | undefined) =>
    value == null ? missing : (value / 10_000_000).toFixed(7);
  return [
    [labels.positionLatitude, coordinate(vessel.last_position_lat_e7)],
    [labels.positionLongitude, coordinate(vessel.last_position_lon_e7)],
    [labels.positionSpeed, vessel.last_position_sog_mps ?? missing],
    [labels.positionCourse, vessel.last_position_cog_deg ?? missing],
    [labels.positionHeading, vessel.last_position_heading_deg ?? missing],
    [
      labels.positionSource,
      vessel.last_position_source_kind
        ? labels.positionSources[vessel.last_position_source_kind]
        : missing,
    ],
  ];
}

export function renderPositionRows(
  list: HTMLElement,
  vessel: Vessel,
  lang: Language,
): void {
  list.replaceChildren();
  for (const [label, value] of positionRows(vessel, lang)) {
    const term = document.createElement("dt");
    const definition = document.createElement("dd");
    term.textContent = label;
    definition.textContent = value;
    list.append(term, definition);
  }
}

export async function listAllVessels(
  baseUrl: string,
  area: PublicArea,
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

const vesselPathSnapshots = new Map<
  string,
  ReturnType<typeof collectVesselStaticPaths>
>();

export function vesselStaticPaths(baseUrl: string, fetcher?: typeof fetch) {
  if (fetcher) return collectVesselStaticPaths(baseUrl, fetcher);
  let snapshot = vesselPathSnapshots.get(baseUrl);
  if (!snapshot) {
    snapshot = collectVesselStaticPaths(baseUrl);
    vesselPathSnapshots.set(baseUrl, snapshot);
  }
  return snapshot;
}

async function collectVesselStaticPaths(
  baseUrl: string,
  fetcher?: typeof fetch,
) {
  const lists = await Promise.all(
    publicAreas.map((area) => listAllVessels(baseUrl, area, fetcher)),
  );
  const seen = new Set<string>();
  const seenIds = new Set<number>();
  const vessels = lists.flatMap((list, index) =>
    list.map((vessel) => {
      // **A TERÜLET-ELLENŐRZÉS AKTÍV VÉDELEM** (a `funkcio-leiras`
      // §1: a balatoni adatok nem publikálódnak) -> **a duna
      // katalógusban nincs balatoni hajó** -> **ha mégis lenne, a
      // build elbukik**, nem pedig balatoni nyilvános oldalt generál.
      if (vessel.operating_area !== publicAreas[index])
        throw new Error(`Inconsistent vessel area for ${vessel.id}`);
      return vessel;
    }),
  );
  for (const vessel of vessels) {
    if (!Number.isSafeInteger(vessel.id) || vessel.id < 1)
      throw new Error(`Invalid vessel ID: ${vessel.id}`);
    if (seenIds.has(vessel.id))
      throw new Error(`Duplicate vessel ID: ${vessel.id}`);
    seenIds.add(vessel.id);
    if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(vessel.slug))
      throw new Error(`Invalid vessel slug: ${vessel.slug}`);
    if (seen.has(vessel.slug))
      throw new Error(`Duplicate vessel slug: ${vessel.slug}`);
    seen.add(vessel.slug);
  }
  return vessels.flatMap((vessel) => {
    const availableLanguages = vessel.available_languages.length
      ? languages.filter((lang) => vessel.available_languages.includes(lang))
      : vessel.name_language === null
        ? [...languages]
        : [];
    return availableLanguages.map((lang) => ({
      params: { lang, slug: vessel.slug },
      props: {
        vesselId: vessel.id,
        area: vessel.operating_area,
        availableLanguages,
      },
    }));
  });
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

export function aliasTypeLabel(type: string, lang: Language): string {
  const labels: Record<string, string> = vesselMessages[lang].aliasTypes;
  return Object.hasOwn(labels, type) ? labels[type] : type;
}

export function formatCountry(
  code: string | null | undefined,
  lang: Language,
): string {
  if (!code) return messagesForMissing(lang);
  if (!/^[A-Z]{2}$/.test(code))
    throw new Error(`Invalid country code: ${code}`);
  const name = new Intl.DisplayNames(locales[lang], {
    type: "region",
    fallback: "none",
  }).of(code);
  return name ? `${name} (${code})` : code;
}

export function formatVesselNumber(
  value: string | number,
  lang: Language,
): string {
  if (typeof value === "number" && !Number.isSafeInteger(value))
    throw new Error(`Invalid vessel number: ${value}`);
  const text = String(value);
  const match = /^(-?)(\d+)(?:\.(\d+))?$/.exec(text);
  if (!match) throw new Error(`Invalid vessel number: ${text}`);
  const formatter = new Intl.NumberFormat(locales[lang], { useGrouping: true });
  const sign = match[1]
    ? (formatter.formatToParts(-1).find((part) => part.type === "minusSign")
        ?.value ?? "-")
    : "";
  const whole = formatter.format(BigInt(match[2]!));
  const fraction = match[3];
  if (fraction === undefined) return sign + whole;
  const decimal = formatter
    .formatToParts(1.1)
    .find((part) => part.type === "decimal")?.value;
  if (!decimal) throw new Error(`Missing decimal separator for ${lang}`);
  return `${sign}${whole}${decimal}${fraction}`;
}

export function formatRiverKilometer(text: string, lang: Language): string {
  const match = /^(-?\d+) km$/.exec(text);
  if (!match) throw new Error(`Invalid river kilometer: ${text}`);
  return `${formatVesselNumber(match[1]!, lang)} km`;
}

export function formatVesselDate(
  value: string | null | undefined,
  lang: Language,
): string {
  if (!value) return messagesForMissing(lang);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value))
    throw new Error(`Invalid date: ${value}`);
  const date = new Date(`${value}T00:00:00Z`);
  if (Number.isNaN(date.valueOf()) || date.toISOString().slice(0, 10) !== value)
    throw new Error(`Invalid date: ${value}`);
  return new Intl.DateTimeFormat(locales[lang], {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  }).format(date);
}

export function formatTimestamp(
  value: string | null | undefined,
  lang: Language,
): string {
  if (!value) return messagesForMissing(lang);
  const date = new Date(value);
  if (Number.isNaN(date.valueOf()))
    throw new Error(`Invalid timestamp: ${value}`);
  return `${new Intl.DateTimeFormat(locales[lang], {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "UTC",
  }).format(date)} UTC`;
}

function messagesForMissing(lang: Language): string {
  return { hu: "Nincs adat", en: "No data", de: "Keine Daten" }[lang];
}
