import { createApiClient, type components } from "@vessel-tracker/api-client";
import { collectReferencePages, type Language } from "./catalog";

type Operator = components["schemas"]["Operator"];

export const operatorMessages = {
  hu: {
    title: "Üzemeltetők",
    notice:
      "Buildkori üzemeltetőlista. A katalógus szűréséhez JavaScript szükséges; egy területen lehet nulla találat.",
    catalog: "Hajók a katalógusban",
  },
  en: {
    title: "Operators",
    notice:
      "Operator list from the build. Catalogue filtering requires JavaScript; an area may have no matches.",
    catalog: "Vessels in the catalogue",
  },
  de: {
    title: "Betreiber",
    notice:
      "Betreiberliste vom Build. Die Katalogfilter benötigen JavaScript; für ein Gebiet kann es keine Treffer geben.",
    catalog: "Schiffe im Katalog",
  },
} as const;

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
