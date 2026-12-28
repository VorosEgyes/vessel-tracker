import { createApiClient, type components } from "@vessel-tracker/api-client";
import { collectReferencePages, type Language } from "./catalog";

type DataSource = components["schemas"]["DataSource"];

export const dataSourceMessages = {
  hu: {
    title: "Adatforrások",
    notice:
      "A katalógus adatai több forrásból származnak. Minden mező eredete az adatlapon látszik; az alábbi lista a felhasznált forrásokat és felhasználási feltételeiket mutatja.",
    provider: "Szolgáltató",
    coverage: "Lefedettség",
    license: "Felhasználási feltétel",
    primary: "Elsődleges forrás",
    empty: "Nincs megjeleníthető adatforrás.",
    note: "A források leírásai és a felhasználási feltételek az adatbázisban rögzített szövegek.",
    aisLink: "AIS vevő és forrásmegjelölés",
    licenseTypes: {
      own: "Saját adat",
      public: "Nyilvános forrás",
      contractual: "Szerződéses adat",
      unknown: "Egyéb / engedéllyel",
    },
  },
  en: {
    title: "Data sources",
    notice:
      "Catalogue data comes from several sources. The origin of each field is shown on the vessel sheet; the list below presents the sources used and their terms of use.",
    provider: "Provider",
    coverage: "Coverage",
    license: "Terms of use",
    primary: "Primary source",
    empty: "No data sources to show.",
    note: "Source descriptions and terms of use are texts stored in the database (in Hungarian).",
    aisLink: "AIS receiver and source attribution",
    licenseTypes: {
      own: "Own data",
      public: "Public source",
      contractual: "Contractual data",
      unknown: "Other / with permission",
    },
  },
  de: {
    title: "Datenquellen",
    notice:
      "Die Katalogdaten stammen aus mehreren Quellen. Die Herkunft jedes Feldes ist auf dem Schiffsdatenblatt sichtbar; die folgende Liste zeigt die verwendeten Quellen und ihre Nutzungsbedingungen.",
    provider: "Anbieter",
    coverage: "Abdeckung",
    license: "Nutzungsbedingung",
    primary: "Primärquelle",
    empty: "Keine Datenquellen verfügbar.",
    note: "Quellenbeschreibungen und Nutzungsbedingungen sind in der Datenbank gespeicherte Texte (auf Ungarisch).",
    aisLink: "AIS-Empfänger und Quellenangabe",
    licenseTypes: {
      own: "Eigene Daten",
      public: "Öffentliche Quelle",
      contractual: "Vertragsdaten",
      unknown: "Sonstige / mit Erlaubnis",
    },
  },
} as const;

const snapshots = new Map<string, Promise<DataSource[]>>();

/** A build idején az aktív adatforrások betöltése (az API-ból). */
export function listDataSourcesForBuild(
  baseUrl: string,
): Promise<DataSource[]> {
  let snapshot = snapshots.get(baseUrl);
  if (!snapshot) {
    snapshot = collectDataSources(baseUrl);
    snapshots.set(baseUrl, snapshot);
  }
  return snapshot;
}

async function collectDataSources(baseUrl: string): Promise<DataSource[]> {
  const client = createApiClient({ baseUrl });
  return collectReferencePages(
    "data sources",
    (item: DataSource) => item.code,
    (page) =>
      client.GET("/api/v1/data-sources", {
        params: { query: { page, per_page: 100 } },
      }),
  );
}
