import { createApiClient, type components } from "@vessel-tracker/api-client";
import {
  countryFlag,
  countryName,
  publicAreas,
  fetchCatalog,
  languages,
  locales,
  messages,
  type PublicArea,
  type Language,
} from "./catalog";
import { operatorFleetPath } from "./operators";

type Vessel = components["schemas"]["VesselDetail"];
type ListItem = components["schemas"]["VesselListItem"];
type Identifier = components["schemas"]["VesselIdentifierDetail"];
type TranslationFallback = components["schemas"]["TranslationFallback"];

export const vesselMessages = {
  hu: {
    back: "Vissza a katalógushoz",
    identifiers: "Azonosítók",
    certificates: "Engedélyek",
    moreDetails: "További hajóadatok",
    source: "Forrás",
    photoRights: "Felhasználási jog",
    photoGallery: "Galéria",
    photoOpen: "Fotó {n} megtekintése",
    photoPrevious: "Előző kép",
    photoNext: "Következő kép",
    photoClose: "Bezárás",
    validity: "érvényes {from} – {to}",
    validityOpen: "…",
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
    positionCourse: "Haladási irány (°)",
    positionHeading: "Orrirány (°)",
    positionSource: "Pozíció forrástípusa",
    positionSources: { ais: "AIS", derived: "Származtatott", manual: "Kézi" },
    receptionTime: "Utolsó AIS-vétel ideje",
    receptionTitle: "AIS-vétel",
    positionTitle: "Utolsó ismert helyzet",
    fieldSources: "A mezők forrásai",
    fieldSourcesNote: "Minden mezőnél: honnan és mikor származik az adat.",
    aisMeasurements: "Nyers AIS-mérések",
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
    dimensions: "Méretek",
    propulsionAndCapacity: "Hajtás és kapacitás",
    constructionAndType: "Építés és besorolás",
    engine: "Motor",
    propulsion: "Meghajtás",
    aisType: "AIS hajótípus",
    power: "Teljesítmény",
    recordUpdated: "Utolsó módosítás",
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
    certification: "Személyhajó-engedély",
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
    passengers: "Befogadó képesség",
    passengerUnit: "fő",
    built: "Épült",
    operator: "Üzemeltető és út",
    operatorRelationshipSources: "Az üzemeltetőkapcsolat forrásai",
    typeCodeSources: "A hajótípuskód forrásai",
    homePortRelationshipSources: "A honos kikötő kapcsolatának forrásai",
    areaSources: "A vízterület forrásai",
    statusSources: "Az állapot forrásai",
    certificationSources: "A személyhajó-engedély forrásai",
    draughtReferenceSources: "A merülési referencia forrásai",
    draughtReferenceTextSources: "A merülési referencia szövegének forrásai",
    operatorCountry: "Üzemeltető országa",
    homePort: "Honos kikötő",
    flag: "Lobogó",
    portLocks: "A kapcsolódó kikötők zsilipei",
    portLocksNotice:
      "A kikötői kapcsolat nem bizonyítja, hogy a hajó áthalad a zsilipen.",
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
    area: "Vízterület",
    noSource: "Forrás nélkül",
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
    certificates: "Certificates",
    moreDetails: "More vessel details",
    source: "Source",
    photoRights: "Usage rights",
    photoGallery: "Gallery",
    photoOpen: "View photo {n}",
    photoPrevious: "Previous photo",
    photoNext: "Next photo",
    photoClose: "Close",
    validity: "valid {from} – {to}",
    validityOpen: "…",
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
    positionCourse: "Course over ground (°)",
    positionHeading: "Heading (°)",
    positionSource: "Position source type",
    positionSources: { ais: "AIS", derived: "Derived", manual: "Manual" },
    receptionTime: "Last AIS reception time",
    receptionTitle: "AIS reception",
    positionTitle: "Last known position",
    fieldSources: "Field sources",
    fieldSourcesNote:
      "For every field: where the data comes from and when it was observed.",
    aisMeasurements: "Raw AIS measurements",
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
    dimensions: "Dimensions",
    propulsionAndCapacity: "Propulsion and capacity",
    constructionAndType: "Construction and classification",
    engine: "Engine",
    propulsion: "Propulsion",
    aisType: "AIS vessel type",
    power: "Power",
    recordUpdated: "Last updated",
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
    certification: "Passenger certificate",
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
    passengerUnit: "persons",
    built: "Built",
    area: "Waterway area",
    noSource: "No source",
    operator: "Operator and voyage",
    operatorRelationshipSources: "Sources for the operator relationship",
    typeCodeSources: "Sources for the vessel type code",
    homePortRelationshipSources: "Sources for the home port relationship",
    areaSources: "Sources for the waterway area",
    statusSources: "Sources for the status",
    certificationSources: "Sources for passenger certification",
    draughtReferenceSources: "Sources for the draught reference",
    draughtReferenceTextSources: "Sources for the draught reference text",
    operatorCountry: "Operator country",
    homePort: "Home port",
    flag: "Flag",
    portLocks: "Locks at associated ports",
    portLocksNotice:
      "The port association does not establish that the vessel passes through a lock.",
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
    certificates: "Bescheinigungen",
    moreDetails: "Weitere Schiffsdaten",
    source: "Quelle",
    photoRights: "Nutzungsrechte",
    photoGallery: "Galerie",
    photoOpen: "Foto {n} ansehen",
    photoPrevious: "Vorheriges Foto",
    photoNext: "Nächstes Foto",
    photoClose: "Schließen",
    validity: "gültig {from} – {to}",
    validityOpen: "…",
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
    positionCourse: "Kurs über Grund (°)",
    positionHeading: "Vorausrichtung (°)",
    positionSource: "Positionsquellentyp",
    positionSources: { ais: "AIS", derived: "Abgeleitet", manual: "Manuell" },
    receptionTime: "Zeit des letzten AIS-Empfangs",
    receptionTitle: "AIS-Empfang",
    positionTitle: "Letzte bekannte Position",
    fieldSources: "Feldquellen",
    fieldSourcesNote:
      "Für jedes Feld: woher die Daten stammen und wann sie beobachtet wurden.",
    aisMeasurements: "Roh-AIS-Messungen",
    aisMeasurement: "Laut AIS",
    unitMeter: "m",
    observations: "AIS-Meldungen",
    observationNote:
      "Binnenmaße können einen Verband beschreiben; der Tiefgang ist aktuell, nicht maximal. ETA-Angaben können aus verschiedenen Meldungen stammen; das Jahr ist unbekannt.",
    receptionSnapshot:
      "Daten vom Build; JavaScript ist zur Aktualisierung erforderlich.",
    receptionError:
      "Aktuelle AIS-Daten sind nicht verfügbar; die zuletzt verfügbaren Daten werden angezeigt.",
    receptionRetry: "Aktualisierung wiederholen",
    technical: "Technische Daten",
    dimensions: "Abmessungen",
    propulsionAndCapacity: "Antrieb und Kapazität",
    constructionAndType: "Bau und Klassifizierung",
    engine: "Motor",
    propulsion: "Antrieb",
    aisType: "AIS-Schiffstyp",
    power: "Leistung",
    recordUpdated: "Letzte Änderung",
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
    certification: "Fahrgastzulassung",
    beam: "Breite",
    draught: "Tiefgang",
    draughtReference: "Tiefgangsbezug",
    draughtReferences: {
      RNW: "RNW",
      lake_operator: "Betreiberangabe, Balaton-Bezug",
      unknown: "Unbekannt",
    },
    aisDimensionWarning:
      "Eine aus AIS stammende Abmessung kann sich auf einen Schiffsverband beziehen.",
    grossTonnage: "Bruttoraumzahl",
    deadweight: "Tragfähigkeit",
    teu: "Containerkapazität",
    passengers: "Fahrgastkapazität",
    passengerUnit: "Pers.",
    built: "Gebaut",
    area: "Fahrtgebiet",
    noSource: "Keine Quelle",
    operator: "Betreiber und Fahrt",
    operatorRelationshipSources: "Quellen der Betreiberzuordnung",
    typeCodeSources: "Quellen des Schiffstypcodes",
    homePortRelationshipSources: "Quellen der Heimathafenzuordnung",
    areaSources: "Quellen des Fahrtgebiets",
    statusSources: "Quellen des Status",
    certificationSources: "Quellen der Fahrgastzulassung",
    draughtReferenceSources: "Quellen des Tiefgangsbezugs",
    draughtReferenceTextSources: "Quellen des Tiefgangsbezugstextes",
    operatorCountry: "Land des Betreibers",
    homePort: "Heimathafen",
    flag: "Flagge",
    portLocks: "Schleusen an zugeordneten Häfen",
    portLocksNotice:
      "Die Hafenzuordnung belegt keine Durchfahrt des Schiffes durch eine Schleuse.",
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

type DetailRow = {
  label: string;
  value: string;
  translationKey?: "operator_name" | "home_port_name" | "vessel_type_name";
  href?: string | null;
};

export function vesselTechnicalDetails(
  vessel: Vessel,
  lang: Language,
  typeLink?: string | null,
) {
  const t = messages[lang];
  const labels = vesselMessages[lang];
  const numberRow = (
    label: string,
    value: string | number | null | undefined,
    unit = "",
  ): DetailRow | null =>
    value == null || value === ""
      ? null
      : { label, value: `${formatVesselNumber(value, lang)}${unit}` };
  const present = (row: DetailRow | null): row is DetailRow => row !== null;
  const built =
    vessel.build_year == null
      ? null
      : { label: labels.built, value: String(vessel.build_year) };
  const length = numberRow(t.length, vessel.length_m, " m");
  const beam = numberRow(labels.beam, vessel.beam_m, " m");
  const draught = numberRow(labels.draught, vessel.draught_max_m, " m");
  const passengers = numberRow(
    labels.passengers,
    vessel.passenger_capacity,
    ` ${labels.passengerUnit}`,
  );
  const reference = vessel.draught_reference;
  const operatorName = vessel.operator_name?.trim();
  const homePortName = vessel.home_port_name?.trim();
  const engine = vessel.engine_description?.trim();
  const groups: { title: string; rows: (DetailRow | null)[] }[] = [
    {
      title: labels.dimensions,
      rows: [
        length,
        beam,
        draught,
        draught && reference && reference !== "unknown"
          ? {
              label: labels.draughtReference,
              value: labels.draughtReferences[reference],
            }
          : null,
      ],
    },
    {
      title: labels.propulsionAndCapacity,
      rows: [
        engine ? { label: labels.engine, value: engine } : null,
        numberRow(labels.power, vessel.power_kw, " kW"),
        {
          label: labels.propulsion,
          value: vessel.is_self_propelled
            ? labels.selfPropelled
            : labels.notSelfPropelled,
        },
        passengers,
      ],
    },
    {
      title: labels.constructionAndType,
      rows: [
        built,
        {
          label: labels.aisType,
          value:
            vessel.vessel_type_name &&
            vessel.vessel_type_name !== vessel.vessel_type_code
              ? `${vessel.vessel_type_name} (${vessel.vessel_type_code})`
              : vessel.vessel_type_code,
          translationKey: "vessel_type_name",
          href: typeLink,
        },
        operatorName
          ? {
              label: t.operator,
              value: operatorName,
              translationKey: "operator_name",
              href: vesselOperatorLink(vessel, lang),
            }
          : null,
        homePortName
          ? {
              label: labels.homePort,
              value: homePortName,
              translationKey: "home_port_name",
            }
          : null,
      ],
    },
  ];
  return {
    facts: [built, length, passengers ?? beam, draught].filter(present),
    groups: groups
      .map(({ title, rows }) => ({ title, rows: rows.filter(present) }))
      .filter(({ rows }) => rows.length),
  };
}

export function vesselOperatorLink(
  vessel: Vessel,
  lang: Language,
): string | null {
  const id = vessel.operator_id;
  return id != null && Number.isSafeInteger(id) && id > 0
    ? operatorFleetPath(lang, id)
    : null;
}

/**
 * **A LIVE FRISSITES ALLAPOTKULCSA** -> **a statikus oldal a
 * `data-live-state` attributumban ugyanezt a kulcsot adja at** -> **a
 * `vessel-live` a valaszbit legalabb egyezes eseten nem ir a DOM-ba** ->
 * **csak a valtozott reszek frissulnek**.
 */
export interface VesselLiveState {
  position: string | null;
  reception: string | null;
  location: string;
  positionData: string;
  observations: string;
  photos: string;
}

export function vesselLiveState(
  vessel: Vessel,
  lang: Language,
): VesselLiveState {
  return {
    position: vessel.last_position_ts ?? null,
    reception: vessel.last_ais_received_at ?? null,
    location: JSON.stringify([
      vessel.location_text ?? null,
      vessel.location_parts ?? [],
    ]),
    positionData: JSON.stringify(positionRows(vessel, lang)),
    observations: JSON.stringify(vessel.origins ?? []),
    photos: JSON.stringify(vessel.photos ?? []),
  };
}

export function vesselFlag(vessel: Vessel, lang: Language) {
  const code = vessel.flag_country_code ?? vessel.mmsi_country_code;
  if (!code) return null;
  const glyph = countryFlag(code);
  if (!glyph) return null;
  const name = countryName(code, lang);
  return {
    glyph,
    label: vessel.flag_country_code ? name : `MMSI: ${name}`,
  };
}

export function vesselIdentifierItems(vessel: Vessel, lang: Language) {
  return sortIdentifiers(vessel.identifiers ?? []).map((identifier) => ({
    label: identifierTypeLabel(identifier.identifier_type, lang),
    value: identifier.value,
  }));
}

export function vesselHistory(description?: string | null): string[] {
  const text = description?.trim();
  return text ? text.split(/\r?\n(?:[ \t]*\r?\n)+/) : [];
}

export function positionRows(
  vessel: Vessel,
  lang: Language,
): [string, string][] {
  const labels = vesselMessages[lang];
  const coordinate = (value: number | null | undefined) =>
    value == null ? null : (value / 10_000_000).toFixed(7);
  // **A HIÁNYZÓ SOROK KIESNEK** (a 2026-12-13-i adatlap-egyszerusites) ->
  // **a pozicios panel csak a kitoltott adatokat mutatja** -> **nincs
  // "Nincs adat" a koordinatak es a sebesség alatt**.
  // **A "Pozicio forras-tipusa" SOR A AIS ESETEN KIESIK** -> **az AIS a
  // default**, **a szarmaztatott es a kezi pozicio viszont latszik** ->
  // **a szabaly ugyanaz, mint a hero-meta-listaban**.
  const rows: [string, string | null][] = [
    [labels.positionLatitude, coordinate(vessel.last_position_lat_e7)],
    [labels.positionLongitude, coordinate(vessel.last_position_lon_e7)],
    [labels.positionSpeed, vessel.last_position_sog_mps ?? null],
    [labels.positionCourse, vessel.last_position_cog_deg ?? null],
    [labels.positionHeading, vessel.last_position_heading_deg ?? null],
    [
      labels.positionSource,
      vessel.last_position_source_kind &&
      vessel.last_position_source_kind !== "ais"
        ? labels.positionSources[vessel.last_position_source_kind]
        : null,
    ],
  ];
  return rows.filter((row): row is [string, string] => row[1] != null);
}

export function renderPositionRows(
  list: HTMLElement,
  vessel: Vessel,
  lang: Language,
): void {
  list.replaceChildren();
  for (const [label, value] of positionRows(vessel, lang)) {
    // **A SOROK A TÖBBI PANELHEZ IGEN** -> **a `<div>` burkolat** ->
    // **a flex sor (a cimke balra, az ertek jobbra)** -> **a pozicios
    // panel es a muszaki/uzemelteto panel egyformaja**.
    const row = document.createElement("div");
    const term = document.createElement("dt");
    const definition = document.createElement("dd");
    term.textContent = label;
    definition.textContent = value;
    row.append(term, definition);
    list.append(row);
  }
}

/** **AZ AZONOSITÓ ERVENYESSGE** (a 2026-12-13-i keres) -> **a
 * **FORRAS NEM LATSZIK** (a felhasznalo ezt nem kerte) -> **a tipus, az
 * ertek es az ervenyesség a hero mellett van** -> **a reszletes
 * forraslista a "Tovabbi hajoadatok" alatt marad**. */
export function identifierValidity(
  identifier: Identifier,
  lang: Language,
): string | null {
  const labels = vesselMessages[lang];
  const from = identifier.valid_from
    ? formatVesselDate(identifier.valid_from, lang)
    : null;
  const to = identifier.valid_to
    ? formatVesselDate(identifier.valid_to, lang)
    : null;
  if (!from && !to) return null;
  return labels.validity
    .replace("{from}", from ?? labels.validityOpen)
    .replace("{to}", to ?? labels.validityOpen);
}

/** **AZ AZONOSITOK SORRENDJE A HERO-BAN** -> **az ENI, az MMSI es a
 * hivojel elol** (a felhasznalo kerese, a 2026-12-13) -> **az ismeretlen
 * tipus a lista vege** -> **a sorrend stabil, nem a DB visszaadott
 * sorrendje**. */
const IDENTIFIER_ORDER = [
  "eni",
  "mmsi",
  "callsign",
  "imo",
  "national_reg_no",
  "internal_code",
];

/** **A HERO AZONOSITO-LISTAJA** -> **a tipus szerint rendezve** ->
 * **a hivas a kulcs, nem a pozicio**. */
export function sortIdentifiers(
  identifiers: readonly Identifier[],
): Identifier[] {
  const rank = (type: string) => {
    const index = IDENTIFIER_ORDER.indexOf(type);
    return index === -1 ? IDENTIFIER_ORDER.length : index;
  };
  return [...identifiers].sort(
    (left, right) =>
      rank(left.identifier_type) - rank(right.identifier_type) ||
      left.id - right.id,
  );
}

/** **A FOTO FORRASA** -> **a szoveg es a link kulonvalaszthato** ->
 * **a nyers URL nem jelenik meg szovegkent** (a 2026-12-13-i
 * adatlap-egyszerusites) -> **a cimke a leiró szoveg**, **a link a
 * cel URL**. */
export function photoSourceParts(source: string | null | undefined): {
  label: string;
  url: string | null;
} {
  const text = (source ?? "").trim();
  const match = /^(.*?)\s*\((https?:\/\/\S+)\)$/.exec(text);
  if (!match) return { label: text, url: null };
  const label = match[1]!.trim();
  const url = match[2]!;
  return { label: label || url, url };
}

/** **A HAJO KÉPEI** (a `0039` bovites) -> **legfeljebb harom** ->
 * **a pozicio 1 a FO KEP** (a hero) -> **a 2-3 a galeria** -> **a
 * lista a pozicio szerint rendezett**. */
export type VesselPhoto = components["schemas"]["VesselPhotoInfo"];
export const PRIMARY_PHOTO_POSITION = 1;

export interface PhotoParts {
  id: number;
  position: number;
  src: string;
  sourceLabel: string;
  sourceUrl: string | null;
  rights: string;
}

/** **A FŐ KÉP ES A GALÉRIA** -> **a fő kép a pozíció 1** -> **a
 * galéria a többi kép** (legfeljebb kettő) -> **a hero a fő képet
 * mutatja, a galéria bélyegképeket**. */
export function splitPhotos(photos: readonly VesselPhoto[] | undefined): {
  main: VesselPhoto | null;
  gallery: VesselPhoto[];
} {
  const sorted = [...(photos ?? [])].sort((a, b) => a.position - b.position);
  return {
    main:
      sorted.find((photo) => photo.position === PRIMARY_PHOTO_POSITION) ?? null,
    gallery: sorted.filter(
      (photo) => photo.position !== PRIMARY_PHOTO_POSITION,
    ),
  };
}

/** **A KÉP TARTALMÁNAK CÍME** -> **a kép az azonosítójával kérdeződik
 * le** (a `0039` bovites) -> **a frissítés ideje a gyorsítótárazás
 * kulcsa** (a kép lecserélésekor új URL kell). */
export function photoUrl(
  baseUrl: string,
  vesselId: number,
  photo: VesselPhoto,
): string {
  return `${baseUrl}/api/v1/vessels/${vesselId}/photos/${photo.id}?v=${encodeURIComponent(photo.updated_at)}`;
}

/** **A LIGHTBOXHOZ A KÉPADATOK** -> **a forrás a link, a jog a
 * felirat** -> **a galéria és a fő kép ugyanazt a listát használja**. */
export function photoParts(
  baseUrl: string,
  vesselId: number,
  photo: VesselPhoto,
): PhotoParts {
  const source = photoSourceParts(photo.source);
  return {
    id: photo.id,
    position: photo.position,
    src: photoUrl(baseUrl, vesselId, photo),
    sourceLabel: source.label,
    sourceUrl: source.url,
    rights: photo.rights,
  };
}

/** **A GOMB KÉP-SZÁMLAJA** -> **a bélyegkép gombjának neve** ->
 * **a `{n}` helyőrző a kép sorszáma** (a fő kép az 1., a galéria a
 * 2. és a 3.) -> **a képernyőolvasó nem csak számot olvas**. */
export function photoOpenLabel(template: string, index: number): string {
  return template.replace("{n}", String(index));
}

/** **A GALÉRIA BÉLYEGKÉPEI** -> **a képek listájából** (a `startIndex`
 * a fő kép után kezdődik) -> **a `data-photo-open` indexe a listában
 * van** -> **a lightbox a listára hivatkozik** -> **a két nézet
 * összehangolva**. */
export function renderPhotoThumbs(
  list: HTMLElement,
  photos: readonly PhotoParts[],
  startIndex: number,
  labelTemplate: string,
): void {
  list.replaceChildren();
  photos.slice(startIndex).forEach((photo, index) => {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "vessel-gallery__item";
    button.dataset.photoOpen = String(startIndex + index);
    button.setAttribute("aria-haspopup", "dialog");
    // **A GOMB NÉV** -> **a bélyegkép dekoratív** (üres `alt`) ->
    // **a gombnak saját neve kell** (a WCAG 2.1 A).
    button.setAttribute(
      "aria-label",
      photoOpenLabel(labelTemplate, startIndex + index + 1),
    );
    const image = document.createElement("img");
    image.src = photo.src;
    image.alt = "";
    image.loading = "lazy";
    button.append(image);
    item.append(button);
    list.append(item);
  });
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
  translations: Record<string, TranslationFallback>;
}> {
  const client = createApiClient({
    baseUrl,
    ...(fetcher ? { fetch: fetcher } : {}),
  });
  const detail = await client.GET("/api/v1/vessels/{id}", {
    params: { path: { id }, query: { lang } },
  });
  if (!detail.response.ok || !detail.data)
    throw new Error(
      `Vessel ${id} request failed: HTTP ${detail.response.status}`,
    );
  return {
    vessel: detail.data.data,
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
