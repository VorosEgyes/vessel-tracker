import { createHash } from "node:crypto";
import { createApiClient, type components } from "@vessel-tracker/api-client";
import { collectReferencePages, languages, type Language } from "./catalog";

type VesselType = components["schemas"]["VesselType"];
type TypeSnapshot = {
  type: VesselType;
  names: Partial<Record<Language, string>>;
};

export const vesselTypeMessages = {
  hu: {
    title: "Hajótípusok",
    code: "Típuskód",
    propulsion: "Meghajtás",
    catalog: "Hajók a katalógusban",
    emptyCode: "Üres típuskódra a katalógusban nem lehet szűrni.",
    notice:
      "Buildkori típusadatok; a katalógus szűréséhez JavaScript szükséges.",
  },
  en: {
    title: "Vessel types",
    code: "Type code",
    propulsion: "Propulsion",
    catalog: "Vessels in the catalogue",
    emptyCode: "The catalogue cannot filter by an empty type code.",
    notice:
      "Type data from the build; catalogue filtering requires JavaScript.",
  },
  de: {
    title: "Schiffstypen",
    code: "Typcode",
    propulsion: "Antrieb",
    catalog: "Schiffe im Katalog",
    emptyCode: "Der Katalog kann nicht nach einem leeren Typcode filtern.",
    notice: "Typdaten vom Build; die Katalogfilter benötigen JavaScript.",
  },
} as const;

export function vesselTypeSlug(code: string): string {
  return `t-${createHash("sha256").update(code, "utf8").digest("hex")}`;
}

export function vesselTypePath(lang: Language, code: string): string {
  return `/${lang}/hajotipusok/${vesselTypeSlug(code)}/`;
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
  const lists = await Promise.all(
    languages.map((lang) =>
      collectReferencePages(
        "vessel types",
        (item: VesselType) => item.code,
        (page) =>
          client.GET("/api/v1/vessel-types", {
            params: { query: { lang, page, per_page: 200 } },
          }),
      ),
    ),
  );
  const first = lists[0]!;
  const slugs = new Set<string>();
  const byLanguage = lists.map(
    (list) => new Map(list.map((item) => [item.code, item])),
  );
  if (lists.some((list) => list.length !== first.length))
    throw new Error("Inconsistent vessel type lists");
  return first.map((type) => {
    if (typeof type.code !== "string")
      throw new Error("Invalid vessel type code");
    const slug = vesselTypeSlug(type.code);
    if (slugs.has(slug))
      throw new Error(`Colliding vessel type route: ${slug}`);
    slugs.add(slug);
    const names: Partial<Record<Language, string>> = {};
    languages.forEach((lang, index) => {
      const localized = byLanguage[index]!.get(type.code);
      if (
        !localized ||
        localized.un_code_28 !== type.un_code_28 ||
        localized.ais_type_code !== type.ais_type_code ||
        localized.cargo_category !== type.cargo_category ||
        localized.is_self_propelled !== type.is_self_propelled ||
        localized.operating_area !== type.operating_area
      )
        throw new Error(`Inconsistent vessel type data for ${type.code}`);
      if (
        localized.name_language === lang &&
        !localized.name_fallback &&
        localized.name.trim()
      )
        names[lang] = localized.name;
    });
    return { type, names };
  });
}
