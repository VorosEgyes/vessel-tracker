import { createApiClient, type components } from "@vessel-tracker/api-client";
import {
  collectReferencePages,
  fetchCatalog,
  messages,
  type Area,
  type PublicArea,
  type Language,
} from "./catalog";

type Operator = components["schemas"]["Operator"];

export const operatorMessages = {
  hu: {
    title: "Üzemeltetők",
    notice:
      "Buildkori üzemeltetőlista. A katalógus szűréséhez JavaScript szükséges; egy területen lehet nulla találat.",
    catalog: "Hajók a katalógusban",
    fleet: "Flotta területenként",
    fleetNotice:
      "A katalógusban jelenleg ehhez az üzemeltetőhöz rendelt hajók, valamennyi nyilvántartott állapotban. A nyilvántartás nem feltétlenül teljes.",
    snapshot:
      "Buildkori első oldal; az aktuális adatokhoz és a lapozáshoz JavaScript szükséges.",
    snapshotMore: "További hajók is szerepelnek a katalógusban.",
    back: "Vissza az üzemeltetőkhöz",
    empty: "Ezen az oldalon nincs nyilvántartott hajó.",
    error: "A flotta nem érhető el. Próbáld újra később.",
    retry: "Újrapróbálás",
    invalidPage: "Érvénytelen oldalszám.",
    resetPage: "Vissza az első oldalra",
    unavailable: "Az adatlap nem érhető el.",
  },
  en: {
    title: "Operators",
    notice:
      "Operator list from the build. Catalogue filtering requires JavaScript; an area may have no matches.",
    catalog: "Vessels in the catalogue",
    fleet: "Fleet by area",
    fleetNotice:
      "Vessels currently assigned to this operator in the catalogue, in all recorded statuses. The catalogue may be incomplete.",
    snapshot:
      "First page at build time; JavaScript is required for current data and pagination.",
    snapshotMore: "More vessels are available in the catalogue.",
    back: "Back to operators",
    empty: "No vessels are recorded on this page.",
    error: "The fleet is unavailable. Please try again later.",
    retry: "Try again",
    invalidPage: "Invalid page number.",
    resetPage: "Return to the first page",
    unavailable: "The detail page is unavailable.",
  },
  de: {
    title: "Betreiber",
    notice:
      "Betreiberliste vom Build. Die Katalogfilter benötigen JavaScript; für ein Gebiet kann es keine Treffer geben.",
    catalog: "Schiffe im Katalog",
    fleet: "Flotte nach Gebiet",
    fleetNotice:
      "Im Katalog derzeit diesem Betreiber zugeordnete Schiffe aller erfassten Status. Der Katalog kann unvollständig sein.",
    snapshot:
      "Erste Seite zum Buildzeitpunkt; für aktuelle Daten und weitere Seiten ist JavaScript erforderlich.",
    snapshotMore: "Weitere Schiffe sind im Katalog verfügbar.",
    back: "Zurück zu den Betreibern",
    empty: "Auf dieser Seite sind keine Schiffe erfasst.",
    error:
      "Die Flotte ist nicht verfügbar. Bitte versuchen Sie es später erneut.",
    retry: "Erneut versuchen",
    invalidPage: "Ungültige Seitenzahl.",
    resetPage: "Zurück zur ersten Seite",
    unavailable: "Die Detailseite ist nicht verfügbar.",
  },
} as const;

export function operatorName(operator: Operator, lang: Language) {
  if (operator.name.trim()) return operator;
  return {
    ...operator,
    name:
      operator.legal_name.trim() ||
      `${messages[lang].missing} (${operator.id})`,
    name_language: null,
    name_fallback: true,
  };
}

export function operatorFleetPath(lang: Language, id: number): string {
  if (!Number.isSafeInteger(id) || id < 1)
    throw new Error(`Invalid operator ID: ${id}`);
  return `/${lang}/uzemeltetok/${id}/`;
}

export function operatorCatalogParams(id: number, page = 1): URLSearchParams {
  if (!Number.isSafeInteger(id) || id < 1)
    throw new Error(`Invalid operator ID: ${id}`);
  if (!Number.isSafeInteger(page) || page < 1)
    throw new Error(`Invalid fleet page: ${page}`);
  return new URLSearchParams({ operator: String(id), page: String(page) });
}

export function operatorFleetPage(params: URLSearchParams, area: Area): number {
  const values = params.getAll(`${area}_page`);
  if (!values.length) return 1;
  if (values.length !== 1 || !/^[1-9]\d*$/.test(values[0]))
    throw new Error(`Invalid ${area} fleet page`);
  const page = Number(values[0]);
  if (!Number.isSafeInteger(page))
    throw new Error(`Invalid ${area} fleet page`);
  return page;
}

export async function fetchOperatorFleet(
  baseUrl: string,
  area: PublicArea,
  lang: Language,
  id: number,
  page = 1,
  fetcher?: typeof fetch,
) {
  const result = await fetchCatalog(
    baseUrl,
    area,
    lang,
    operatorCatalogParams(id, page),
    fetcher,
  );
  if (
    result.meta.page !== page ||
    (result.meta.has_more && result.data.length === 0)
  )
    throw new Error(
      `Invalid operator fleet pagination for ${area}, page ${page}`,
    );
  return result;
}

const snapshots = new Map<string, Promise<Operator[]>>();

export function listOperatorsForBuild(
  baseUrl: string,
  lang: Language,
): Promise<Operator[]> {
  const key = JSON.stringify([baseUrl, lang]);
  let snapshot = snapshots.get(key);
  if (!snapshot) {
    const client = createApiClient({ baseUrl });
    snapshot = collectReferencePages(
      "operators",
      (item: Operator) => item.id,
      (page) =>
        client.GET("/api/v1/operators", {
          params: { query: { lang, page, per_page: 200 } },
        }),
    ).then((items) => {
      for (const item of items)
        if (!Number.isSafeInteger(item.id) || item.id < 1)
          throw new Error(`Invalid operator ID: ${item.id}`);
      return items;
    });
    snapshots.set(key, snapshot);
  }
  return snapshot;
}
