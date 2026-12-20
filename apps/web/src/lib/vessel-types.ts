import { createApiClient, type components } from "@vessel-tracker/api-client";
import { collectReferencePages, languages, type Language } from "./catalog";

type VesselType = components["schemas"]["VesselType"];
export type TypeSnapshot = {
  type: VesselType;
  names: Partial<Record<Language, string>>;
  slugs: Partial<Record<Language, string>>;
};

export const vesselTypeMessages = {
  hu: {
    title: "Hajótípusok",
    code: "Típuskód",
    category: "Kategória",
    propulsion: "Meghajtás",
    catalog: "Hajók a katalógusban",
    emptyCode: "Üres típuskódra a katalógusban nem lehet szűrni.",
    notice:
      "Buildkori típusadatok; a katalógus szűréséhez JavaScript szükséges.",
  },
  en: {
    title: "Vessel types",
    code: "Type code",
    category: "Category",
    propulsion: "Propulsion",
    catalog: "Vessels in the catalogue",
    emptyCode: "The catalogue cannot filter by an empty type code.",
    notice:
      "Type data from the build; catalogue filtering requires JavaScript.",
  },
  de: {
    title: "Schiffstypen",
    code: "Typcode",
    category: "Kategorie",
    propulsion: "Antrieb",
    catalog: "Schiffe im Katalog",
    emptyCode: "Der Katalog kann nicht nach einem leeren Typcode filtern.",
    notice: "Typdaten vom Build; die Katalogfilter benötigen JavaScript.",
  },
} as const;

/** **AZ OLVASHATÓ TÍPUS-URL** -> **a típusnév normalizált alakja**
 * (ékezet nélkül, kisbetű, kötőjel) -> **kályha: a kód** -> **a
 * magyar „szállodahajó" az `/hu/hajotipusok/szallodahajo/` oldalra
 * visz** -> **a `t-<sha256>` hash-URL megszűnt**. */
export function vesselTypeSlug(name: string | undefined, code: string): string {
  const bounded = (value: string) =>
    value.slice(0, 80).replace(/-+$/g, "").replace(/^-+/, "");
  const ascii = (name ?? "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
  const base = bounded(
    ascii.replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, ""),
  );
  if (base) return base;
  const fallback = bounded(
    code
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, ""),
  );
  return fallback || "tipus";
}

export function vesselTypePath(lang: Language, slug: string): string {
  return `/${lang}/hajotipusok/${slug}/`;
}

const snapshots = new Map<string, Promise<TypeSnapshot[]>>();

export function listVesselTypesForBuild(
  baseUrl: string,
): Promise<TypeSnapshot[]> {
  let snapshot = snapshots.get(baseUrl);
  if (!snapshot) {
    snapshot = collectTypes(baseUrl);
    snapshots.set(baseUrl, snapshot);
  }
  return snapshot;
}

async function collectTypes(baseUrl: string): Promise<TypeSnapshot[]> {
  const client = createApiClient({ baseUrl });
  // **CSAK A HASZNÁLT TÍPUSOK** -> **a has_vessels a katalógusban
  // látható (névvel bíró) hajóra szűr** -> **a típusoldalak és a
  // sitemap nem sorol fel 65 üres típust**.
  const lists = await Promise.all(
    languages.map((lang) =>
      collectReferencePages(
        "vessel types",
        (item: VesselType) => item.code,
        (page) =>
          client.GET("/api/v1/vessel-types", {
            params: {
              query: { lang, page, per_page: 200, has_vessels: true },
            },
          }),
      ),
    ),
  );
  const first = lists[0]!;
  const byLanguage = lists.map(
    (list) => new Map(list.map((item) => [item.code, item])),
  );
  if (lists.some((list) => list.length !== first.length))
    throw new Error("Inconsistent vessel type lists");
  const snapshots: TypeSnapshot[] = first.map((type) => {
    if (typeof type.code !== "string")
      throw new Error("Invalid vessel type code");
    const names: Partial<Record<Language, string>> = {};
    languages.forEach((lang, index) => {
      const localized = byLanguage[index]!.get(type.code);
      if (
        !localized ||
        localized.un_code_28 !== type.un_code_28 ||
        localized.ais_type_code !== type.ais_type_code ||
        localized.cargo_category !== type.cargo_category ||
        localized.is_self_propelled !== type.is_self_propelled ||
        localized.operating_area !== type.operating_area ||
        localized.category_code !== type.category_code
      )
        throw new Error(`Inconsistent vessel type data for ${type.code}`);
      if (
        localized.name_language === lang &&
        !localized.name_fallback &&
        localized.name.trim()
      )
        names[lang] = localized.name;
    });
    return { type, names, slugs: {} };
  });
  // **A SLUG EGYEDISÉGE NYELVENKÉNT** -> **ütközésnél sorszám**
  // (`-2`, `-3`) -> **a sorrend a típuskód szerinti, így stabil**.
  for (const lang of languages) {
    const seen = new Map<string, number>();
    for (const snapshot of snapshots) {
      const name = snapshot.names[lang];
      if (!name) continue;
      const base = vesselTypeSlug(name, snapshot.type.code);
      const count = (seen.get(base) ?? 0) + 1;
      seen.set(base, count);
      snapshot.slugs[lang] = count === 1 ? base : `${base}-${count}`;
    }
  }
  return snapshots;
}
