import type { components } from "@vessel-tracker/api-client";
import type { Language } from "./catalog";
import { formatTimestamp } from "./vessel";

type Origin = components["schemas"]["FieldOrigin"];

const labels: Record<string, [string, string, string]> = {
  "ais.class_a.nav_status": [
    "A osztályú navigációs állapotkód (15: nincs adat)",
    "Class A navigation status code (15: unavailable)",
    "Klasse-A-Navigationsstatuscode (15: nicht verfügbar)",
  ],
  "ais.class_a.turn_code": [
    "A osztályú fordulási kód (nem fok/perc; -128: nincs adat)",
    "Class A turn code (not degrees/min; -128: unavailable)",
    "Klasse-A-Drehgeschwindigkeitscode (nicht Grad/Minute; -128: nicht verfügbar)",
  ],
  "ais.class_a.position_accuracy": [
    "A osztályú pozíciópontossági jelzés (0/1)",
    "Class A position accuracy flag (0/1)",
    "Klasse-A-Positionsgenauigkeits-Flag (0/1)",
  ],
  "ais.class_a.utc_second": [
    "A osztályú UTC másodperc kódja (60–63: különleges)",
    "Class A UTC second code (60–63: special)",
    "Klasse-A-UTC-Sekundencode (60–63: Sonderwerte)",
  ],
  "ais.class_a.maneuver": [
    "A osztályú manőverkód",
    "Class A manoeuvre code",
    "Klasse-A-Manövercode",
  ],
  "ais.class_a.raim": [
    "A osztályú RAIM-jelzés (0/1)",
    "Class A RAIM flag (0/1)",
    "Klasse-A-RAIM-Flag (0/1)",
  ],
  "ais.class_a.radio": [
    "A osztályú rádióállapot kódja",
    "Class A radio status code",
    "Klasse-A-Funkstatuscode",
  ],
  "ais.18.position_accuracy": [
    "18-as pozíciópontossági jelzés (0/1)",
    "Type 18 position accuracy flag (0/1)",
    "Typ-18-Positionsgenauigkeits-Flag (0/1)",
  ],
  "ais.18.utc_second": [
    "18-as UTC másodperc kódja (60–63: különleges)",
    "Type 18 UTC second code (60–63: special)",
    "Typ-18-UTC-Sekundencode (60–63: Sonderwerte)",
  ],
  "ais.18.cs": [
    "18-as CS jelzés (0/1)",
    "Type 18 CS flag (0/1)",
    "Typ-18-CS-Flag (0/1)",
  ],
  "ais.18.display": [
    "18-as kijelzőjelzés (0/1)",
    "Type 18 display flag (0/1)",
    "Typ-18-Anzeige-Flag (0/1)",
  ],
  "ais.18.dsc": [
    "18-as DSC jelzés (0/1)",
    "Type 18 DSC flag (0/1)",
    "Typ-18-DSC-Flag (0/1)",
  ],
  "ais.18.band": [
    "18-as sávjelzés (0/1)",
    "Type 18 band flag (0/1)",
    "Typ-18-Band-Flag (0/1)",
  ],
  "ais.18.msg22": [
    "18-as 22-es üzenet jelzése (0/1)",
    "Type 18 message 22 flag (0/1)",
    "Typ-18-Flag für Nachricht 22 (0/1)",
  ],
  "ais.18.assigned": [
    "18-as kijelölt üzemmód (0/1)",
    "Type 18 assigned mode (0/1)",
    "Typ-18-Flag für zugewiesenen Modus (0/1)",
  ],
  "ais.18.raim": [
    "18-as RAIM-jelzés (0/1)",
    "Type 18 RAIM flag (0/1)",
    "Typ-18-RAIM-Flag (0/1)",
  ],
  "ais.18.radio": [
    "18-as rádióállapot kódja",
    "Type 18 radio status code",
    "Typ-18-Funkstatuscode",
  ],
  "ais.27.position_accuracy": [
    "27-es pozíciópontossági jelzés (0/1)",
    "Type 27 position accuracy flag (0/1)",
    "Typ-27-Positionsgenauigkeits-Flag (0/1)",
  ],
  "ais.27.raim": [
    "27-es RAIM-jelzés (0/1)",
    "Type 27 RAIM flag (0/1)",
    "Typ-27-RAIM-Flag (0/1)",
  ],
  "ais.27.nav_status": [
    "27-es navigációs állapotkód (15: nincs adat)",
    "Type 27 navigation status code (15: unavailable)",
    "Typ-27-Navigationsstatuscode (15: nicht verfügbar)",
  ],
  "ais.27.gnss": [
    "27-es GNSS-jelzés (0/1)",
    "Type 27 GNSS flag (0/1)",
    "Typ-27-GNSS-Flag (0/1)",
  ],
  "ais.5.ais_version": [
    "5-ös AIS-verzió kódja",
    "Type 5 AIS version code",
    "Typ-5-AIS-Versionscode",
  ],
  "ais.5.imo": ["Jelentett IMO", "Reported IMO", "Gemeldete IMO"],
  "ais.5.name": ["Jelentett név", "Reported name", "Gemeldeter Name"],
  "ais.5.callsign": [
    "Jelentett hívójel",
    "Reported call sign",
    "Gemeldetes Rufzeichen",
  ],
  "ais.5.ship_type": [
    "Jelentett AIS-típuskód",
    "Reported AIS type code",
    "Gemeldeter AIS-Typcode",
  ],
  "ais.5.length_m": [
    "Jelentett hossz (m)",
    "Reported length (m)",
    "Gemeldete Länge (m)",
  ],
  "ais.5.beam_m": [
    "Jelentett szélesség (m)",
    "Reported beam (m)",
    "Gemeldete Breite (m)",
  ],
  "ais.5.draught_m": [
    "Jelentett aktuális merülés (m)",
    "Reported current draught (m)",
    "Gemeldeter aktueller Tiefgang (m)",
  ],
  "ais.5.position_device": [
    "Jelentett helymeghatározó kód",
    "Reported positioning device code",
    "Gemeldeter Positionsbestimmungs-Code",
  ],
  "ais.5.to_bow_m": [
    "5-ös antenna–orr mező (m)",
    "Type 5 antenna-to-bow field (m)",
    "Abstand der Antenne zum Bug (Typ 5, m)",
  ],
  "ais.5.to_stern_m": [
    "5-ös antenna–far mező (m)",
    "Type 5 antenna-to-stern field (m)",
    "Abstand der Antenne zum Heck (Typ 5, m)",
  ],
  "ais.5.to_port_m": [
    "5-ös antenna–bal oldal mező (m)",
    "Type 5 antenna-to-port field (m)",
    "Abstand der Antenne nach Backbord (Typ 5, m)",
  ],
  "ais.5.to_starboard_m": [
    "5-ös antenna–jobb oldal mező (m)",
    "Type 5 antenna-to-starboard field (m)",
    "Abstand der Antenne nach Steuerbord (Typ 5, m)",
  ],
  "ais.5.dte": [
    "5-ös terminálkészültségi kód (0/1)",
    "Type 5 terminal readiness code (0/1)",
    "Typ-5-Terminalbereitschaftscode (0/1)",
  ],
  "ais.19.name": [
    "19-es jelentett név",
    "Type 19 reported name",
    "Vom Typ 19 gemeldeter Name",
  ],
  "ais.19.ship_type": [
    "19-es AIS-típuskód",
    "Type 19 AIS type code",
    "Vom Typ 19 gemeldeter AIS-Typcode",
  ],
  "ais.19.length_m": [
    "19-es jelentett hossz (m)",
    "Type 19 reported length (m)",
    "Vom Typ 19 gemeldete Länge (m)",
  ],
  "ais.19.beam_m": [
    "19-es jelentett szélesség (m)",
    "Type 19 reported beam (m)",
    "Vom Typ 19 gemeldete Breite (m)",
  ],
  "ais.19.position_device": [
    "19-es helymeghatározó kód",
    "Type 19 positioning device code",
    "Vom Typ 19 gemeldeter Positionsbestimmungs-Code",
  ],
  "ais.19.position_accuracy": [
    "19-es pozíciópontossági jelzés (0/1)",
    "Type 19 position accuracy flag (0/1)",
    "Typ-19-Positionsgenauigkeits-Flag (0/1)",
  ],
  "ais.19.utc_second": [
    "19-es UTC másodperc kódja (60–63: különleges)",
    "Type 19 UTC second code (60–63: special)",
    "Typ-19-UTC-Sekundencode (60–63: Sonderwerte)",
  ],
  "ais.19.to_bow_m": [
    "19-es antenna–orr mező (m)",
    "Type 19 antenna-to-bow field (m)",
    "Abstand der Antenne zum Bug (Typ 19, m)",
  ],
  "ais.19.to_stern_m": [
    "19-es antenna–far mező (m)",
    "Type 19 antenna-to-stern field (m)",
    "Abstand der Antenne zum Heck (Typ 19, m)",
  ],
  "ais.19.to_port_m": [
    "19-es antenna–bal oldal mező (m)",
    "Type 19 antenna-to-port field (m)",
    "Abstand der Antenne nach Backbord (Typ 19, m)",
  ],
  "ais.19.to_starboard_m": [
    "19-es antenna–jobb oldal mező (m)",
    "Type 19 antenna-to-starboard field (m)",
    "Abstand der Antenne nach Steuerbord (Typ 19, m)",
  ],
  "ais.19.raim": [
    "19-es RAIM-jelzés (0/1)",
    "Type 19 RAIM flag (0/1)",
    "Typ-19-RAIM-Flag (0/1)",
  ],
  "ais.19.dte": [
    "19-es terminálkészültségi kód (0/1)",
    "Type 19 terminal readiness code (0/1)",
    "Typ-19-Terminalbereitschaftscode (0/1)",
  ],
  "ais.19.assigned": [
    "19-es kijelölt üzemmód jelzése (0/1)",
    "Type 19 assigned mode flag (0/1)",
    "Typ-19-Flag für zugewiesenen Modus (0/1)",
  ],
  "ais.24.name": [
    "24/A jelentett név",
    "24/A reported name",
    "Vom Typ 24/A gemeldeter Name",
  ],
  "ais.24.callsign": [
    "24/B jelentett hívójel",
    "24/B reported call sign",
    "Vom Typ 24/B gemeldetes Rufzeichen",
  ],
  "ais.24.ship_type": [
    "24/B AIS-típuskód",
    "24/B AIS type code",
    "Vom Typ 24/B gemeldeter AIS-Typcode",
  ],
  "ais.24.vendor_id": [
    "24/B gyártóazonosító mező",
    "24/B manufacturer ID field",
    "Herstellerkennungsfeld (Typ 24/B)",
  ],
  "ais.24.model_code": [
    "24/B készülékmodell kódja",
    "24/B device model code",
    "Gerätemodellcode (Typ 24/B)",
  ],
  "ais.24.serial_code": [
    "24/B készülék sorozatszámkódja",
    "24/B device serial number code",
    "Geräteseriennummerncode (Typ 24/B)",
  ],
  "ais.24.length_m": [
    "24/B jelentett hossz (m)",
    "24/B reported length (m)",
    "Vom Typ 24/B gemeldete Länge (m)",
  ],
  "ais.24.beam_m": [
    "24/B jelentett szélesség (m)",
    "24/B reported beam (m)",
    "Vom Typ 24/B gemeldete Breite (m)",
  ],
  "ais.24.to_bow_m": [
    "24/B antenna–orr mező (m)",
    "24/B antenna-to-bow field (m)",
    "Abstand der Antenne zum Bug (Typ 24/B, m)",
  ],
  "ais.24.to_stern_m": [
    "24/B antenna–far mező (m)",
    "24/B antenna-to-stern field (m)",
    "Abstand der Antenne zum Heck (Typ 24/B, m)",
  ],
  "ais.24.to_port_m": [
    "24/B antenna–bal oldal mező (m)",
    "24/B antenna-to-port field (m)",
    "Abstand der Antenne nach Backbord (Typ 24/B, m)",
  ],
  "ais.24.to_starboard_m": [
    "24/B antenna–jobb oldal mező (m)",
    "24/B antenna-to-starboard field (m)",
    "Abstand der Antenne nach Steuerbord (Typ 24/B, m)",
  ],
  "ais.24.mothership_mmsi": [
    "24/B anyahajó MMSI (payload)",
    "24/B mothership MMSI (payload)",
    "Mutterschiff-MMSI laut Typ 24/B (Payload)",
  ],
  "ais.inland.eni": [
    "Belvízi jelentett ENI",
    "Inland reported ENI",
    "Vom Binnen-AIS gemeldete ENI",
  ],
  "ais.inland.convoy_length_m": [
    "Belvízi kötelék hossza (m)",
    "Inland convoy length (m)",
    "Binnen-AIS-Verbandslänge (m)",
  ],
  "ais.inland.convoy_beam_m": [
    "Belvízi kötelék szélessége (m)",
    "Inland convoy beam (m)",
    "Binnen-AIS-Verbandsbreite (m)",
  ],
  "ais.inland.vessel_type": [
    "Belvízi típuskód",
    "Inland type code",
    "Binnen-AIS-Typcode",
  ],
  "ais.inland.hazardous_cargo": [
    "Veszélyes rakomány kódja",
    "Hazardous cargo code",
    "Gefahrgutcode",
  ],
  "ais.inland.draught_m": [
    "Belvízi aktuális merülés (m)",
    "Inland current draught (m)",
    "Aktueller Tiefgang laut Binnen-AIS (m)",
  ],
  "ais.inland.loaded": [
    "Rakodottság kódja",
    "Loaded status code",
    "Beladungsstatuscode",
  ],
  "ais.inland.speed_quality": [
    "Sebességminőség-jelzés",
    "Speed quality flag",
    "Geschwindigkeitsqualitäts-Flag",
  ],
  "ais.inland.course_quality": [
    "Irányminőség-jelzés",
    "Course quality flag",
    "Kursqualitäts-Flag",
  ],
  "ais.inland.heading_quality": [
    "Orrirányminőség-jelzés",
    "Heading quality flag",
    "Vorausrichtungsqualitäts-Flag",
  ],
};

// **A CÉLADAT A NYERS AIS-BLOKKBAN SEM JELENIK MEG** (a 2026-12-11-i
// döntés: a hajóadatlapon nincs céladat) -> **a jelentett célállomás és
// az ETA mezői kimaradnak** -> **az adat a DB-ben megmarad** (a betöltő
// változatlanul írja), csak a felületen nem látszik.
const hiddenAisFields = new Set([
  "ais.5.destination",
  "ais.5.eta_month",
  "ais.5.eta_day",
  "ais.5.eta_hour",
  "ais.5.eta_minute",
]);

export function isVisibleAisObservation(fieldName: string): boolean {
  return fieldName.startsWith("ais.") && !hiddenAisFields.has(fieldName);
}

export function aisObservationLabel(field: string, lang: Language): string {
  return labels[field]?.[lang === "hu" ? 0 : lang === "en" ? 1 : 2] ?? field;
}

export function aisObservationValue(origin: Origin, lang: Language): string {
  return `${origin.value_snapshot ?? "—"} · ${origin.source_name ?? "AIS"} · ${formatTimestamp(origin.observed_at, lang)}`;
}

export function renderAisObservations(
  list: HTMLElement,
  origins: Origin[],
  lang: Language,
): void {
  list.replaceChildren();
  for (const origin of origins.filter((item) =>
    isVisibleAisObservation(item.field_name),
  )) {
    const term = document.createElement("dt");
    const value = document.createElement("dd");
    term.textContent = aisObservationLabel(origin.field_name, lang);
    value.textContent = aisObservationValue(origin, lang);
    list.append(term, value);
  }
}
