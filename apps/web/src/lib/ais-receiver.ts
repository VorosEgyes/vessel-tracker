import { createApiClient, type components } from "@vessel-tracker/api-client";
import { collectReferencePages } from "./catalog";

type AisReceiver = components["schemas"]["AisReceiver"];

/**
 * Az AIS vevő tájékoztató oldal szövegei.
 *
 * A tények forrása: `docs/ais-vevo-terv.md` és `docs/funkcio-leiras.md`
 * (egyetlen vevő: `bud01`, Budapest; kötelező forrásmegjelölés).
 */
export const aisReceiverMessages = {
  hu: {
    title: "AIS vevő",
    intro:
      "A dunai hajók észlelését saját AIS-vevő végzi. A katalógus azt mutatja, amit a vevő lát.",
    currentTitle: "Jelenlegi állapot",
    current:
      "Egyetlen vevő üzemel: bud01 (Budapest). A vevő a budapesti Duna-szakaszt észleli, néhány tíz kilométeres hatótávolsággal; a katalógus ezért nem a teljes Duna forgalmát mutatja.",
    lastSeenLabel: "Utolsó betöltés",
    positionLabel: "GPS-koordináta (közelítő)",
    positionNote:
      "A megjelenített koordináta kb. 500 méteres véletlenszerű eltolással szerepel, ezért nem a vevő pontos helyét mutatja.",
    positionMissing: "Nincs megadva",
    stateEmpty: "Nincs megjeleníthető AIS vevő.",
    statuses: {
      planned: "tervezett",
      active: "aktív",
      maintenance: "karbantartás",
      retired: "kivont",
    },
    sourceTitle: "Forrás megjelölése",
    sourceIntro:
      "A fogadott adat továbbadásakor a gyűjtési mód és a forrás megjelölése kötelező:",
    sourceQuote: "Forrás: saját AIS vevőhálózat, Budapest - bud01, {időpont}",
    sourceNote:
      "A hajóadatlapokon a mezők eredete (AIS, szerkesztői, operátori, hatósági) mezőnként látszik; az AIS-ből érkező érték nem írja felül az ellenőrzött szerkesztői adatot.",
    flowTitle: "Adatút",
    flow: "A vevő a vett üzeneteket helyben tárolja; innen napi CSV és heti nyers másolat készül, amelyet a betöltő juttat a termékadatbázisba. A weboldal statikus, ezért a katalógus a legutóbbi build állapotát mutatja.",
    networkTitle: "Közösségi vevőhálózat (tervezett)",
    network:
      "Hosszú távon önkéntes AIS-node-ok is csatlakozhatnának. A jelentkezés és a letölthető firmware még nem működik, ezért jelenleg csak a központi vevő adatai szerepelnek a katalógusban.",
    sourcesLink: "Adatforrások megtekintése",
    catalogueLink: "Hajókatalógus megnyitása",
  },
  en: {
    title: "AIS receiver",
    intro:
      "Vessel detection on the Danube is carried out by our own AIS receiver. The catalogue shows what the receiver observes.",
    currentTitle: "Current state",
    current:
      "A single receiver is in operation: bud01 (Budapest). It observes the Budapest section of the Danube with a range of a few tens of kilometres; therefore the catalogue does not show traffic on the entire Danube.",
    lastSeenLabel: "Last upload",
    positionLabel: "GPS coordinate (approximate)",
    positionNote:
      "The displayed coordinate is offset by a random shift of about 500 metres, so it does not show the exact location of the receiver.",
    positionMissing: "Not provided",
    stateEmpty: "No AIS receiver to show.",
    statuses: {
      planned: "planned",
      active: "active",
      maintenance: "maintenance",
      retired: "retired",
    },
    sourceTitle: "Source attribution",
    sourceIntro:
      "When the received data is passed on, the collection method and source attribution are mandatory (Hungarian wording):",
    sourceQuote: "Forrás: saját AIS vevőhálózat, Budapest - bud01, {időpont}",
    sourceNote:
      "On vessel data sheets the origin of each field (AIS, editorial, operator, official) is shown per field; a value received via AIS does not overwrite verified editorial data.",
    flowTitle: "Data path",
    flow: "The receiver stores messages locally; daily CSV and weekly raw copies are transferred to the loader, which updates the product database. The website is static, so the catalogue reflects the latest build.",
    networkTitle: "Community receiver network (planned)",
    network:
      "In the long term, volunteer AIS nodes may join. Registration and downloadable firmware are not yet available, so currently only the central receiver's data appears in the catalogue.",
    sourcesLink: "View data sources",
    catalogueLink: "Open the vessel catalogue",
  },
  de: {
    title: "AIS-Empfänger",
    intro:
      "Die Schifferfassung auf der Donau erfolgt durch einen eigenen AIS-Empfänger. Der Katalog zeigt, was der Empfänger wahrnimmt.",
    currentTitle: "Aktueller Stand",
    current:
      "Es ist ein einziger Empfänger in Betrieb: bud01 (Budapest). Er erfasst den Budapester Abschnitt der Donau mit einer Reichweite von einigen zehn Kilometern; der Katalog zeigt daher nicht den gesamten Donauverkehr.",
    lastSeenLabel: "Letzte Aktualisierung",
    positionLabel: "GPS-Koordinate (Näherung)",
    positionNote:
      "Die angezeigte Koordinate ist um eine zufällige Verschiebung von etwa 500 Metern verschoben und zeigt daher nicht den genauen Standort des Empfängers.",
    positionMissing: "Nicht angegeben",
    stateEmpty: "Kein AIS-Empfänger vorhanden.",
    statuses: {
      planned: "geplant",
      active: "aktiv",
      maintenance: "Wartung",
      retired: "außer Betrieb",
    },
    sourceTitle: "Quellenangabe",
    sourceIntro:
      "Bei der Weitergabe der empfangenen Daten sind die Erfassungsmethode und die Quellenangabe verpflichtend (ungarische Formulierung):",
    sourceQuote: "Forrás: saját AIS vevőhálózat, Budapest - bud01, {időpont}",
    sourceNote:
      "Auf den Schiffsdatenblättern ist die Herkunft jedes Feldes (AIS, redaktionell, Betreiber, amtlich) feldweise sichtbar; ein per AIS empfangener Wert überschreibt keine geprüften redaktionellen Daten.",
    flowTitle: "Datenweg",
    flow: "Der Empfänger speichert die Nachrichten lokal; daraus entstehen tägliche CSV- und wöchentliche Rohkopien, die der Loader in die Produktdatenbank übernimmt. Die Website ist statisch, daher zeigt der Katalog den Stand des letzten Builds.",
    networkTitle: "Gemeinschaftliches Empfängernetz (geplant)",
    network:
      "Langfristig könnten sich auch ehrenamtliche AIS-Knoten anschließen. Anmeldung und herunterladbare Firmware sind noch nicht verfügbar; derzeit erscheinen daher nur die Daten des zentralen Empfängers im Katalog.",
    sourcesLink: "Datenquellen ansehen",
    catalogueLink: "Schiffskatalog öffnen",
  },
} as const;

const receiverSnapshots = new Map<string, Promise<AisReceiver[]>>();

/** A build idején az AIS vevők betöltése (az API-ból, eltolt koordinátával). */
export function listAisReceiversForBuild(
  baseUrl: string,
): Promise<AisReceiver[]> {
  let snapshot = receiverSnapshots.get(baseUrl);
  if (!snapshot) {
    snapshot = collectAisReceivers(baseUrl);
    receiverSnapshots.set(baseUrl, snapshot);
  }
  return snapshot;
}

async function collectAisReceivers(baseUrl: string): Promise<AisReceiver[]> {
  const client = createApiClient({ baseUrl });
  return collectReferencePages(
    "AIS receivers",
    (item: AisReceiver) => item.code,
    (page) =>
      client.GET("/api/v1/ais-receivers", {
        params: { query: { page, per_page: 100 } },
      }),
  );
}
