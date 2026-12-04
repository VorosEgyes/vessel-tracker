import {
  languages,
  vesselLanguageForLanguages,
  vesselPath,
  type Area,
  type Language,
} from "./catalog";

type PortVessel = {
  id: number;
  slug: string;
  operating_area: string;
  name: string | null;
  name_language: string | null;
};

function key(id: number, slug: string, area: string, lang: string): string {
  return JSON.stringify([id, slug, area, lang]);
}

export async function fetchBuiltVesselPaths(): Promise<Set<string>> {
  const response = await fetch("/vessel-paths.json");
  if (!response.ok)
    throw new Error(`Vessel path manifest: HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!Array.isArray(body)) throw new Error("Invalid vessel path manifest");
  const paths = new Set<string>();
  for (const entry of body) {
    if (
      typeof entry !== "object" ||
      entry === null ||
      typeof entry.id !== "number" ||
      !Number.isSafeInteger(entry.id) ||
      entry.id < 1 ||
      typeof entry.slug !== "string" ||
      !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(entry.slug) ||
      (entry.area !== "duna" && entry.area !== "balaton") ||
      !languages.some((lang) => lang === entry.lang)
    )
      throw new Error("Invalid vessel path manifest entry");
    const path = key(entry.id, entry.slug, entry.area, entry.lang);
    if (paths.has(path))
      throw new Error("Duplicate vessel path manifest entry");
    paths.add(path);
  }
  return paths;
}

export function builtPortVesselLink(vessel: PortVessel, paths: Set<string>) {
  const language = languages.find((lang) => lang === vessel.name_language);
  if (
    !language ||
    !vessel.name?.trim() ||
    !paths.has(key(vessel.id, vessel.slug, vessel.operating_area, language))
  )
    return null;
  return { href: vesselPath(language, vessel.slug), language };
}

export function builtCatalogVesselLink(
  vessel: {
    id: number;
    slug: string;
    operating_area: string;
    available_languages: readonly Language[];
    name_language: string | null;
  },
  area: Area,
  lang: Language,
  paths: Set<string>,
): string | null {
  const language = vesselLanguageForLanguages(
    lang,
    vessel.available_languages,
    vessel.name_language,
  );
  if (
    !language ||
    (vessel.operating_area !== area && area !== "duna") ||
    !paths.has(key(vessel.id, vessel.slug, vessel.operating_area, language))
  )
    return null;
  return vesselPath(language, vessel.slug);
}
