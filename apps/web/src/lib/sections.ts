import { createApiClient, type components } from "@vessel-tracker/api-client";
import { collectReferencePages, languages, type Language } from "./catalog";

type RiverSection = components["schemas"]["RiverSection"];
type SectionSnapshot = {
  section: RiverSection;
  names: Partial<Record<Language, string>>;
};

export const sectionMessages = {
  hu: {
    title: "Dunai folyószakaszok",
    country: "Országkód",
    range: "Folyókilométer-tartomány",
    draught: "Tárolt legnagyobb merülés",
    catalog: "Hazai szakaszhoz rendelt hajók",
    notice: "Buildkori törzsadatok; nem aktuális hajózási tájékoztatás.",
  },
  en: {
    title: "Danube river sections",
    country: "Country code",
    range: "River kilometre range",
    draught: "Recorded maximum draught",
    catalog: "Vessels assigned to this home section",
    notice:
      "Reference data from the build; not current navigation information.",
  },
  de: {
    title: "Donauabschnitte",
    country: "Ländercode",
    range: "Stromkilometerbereich",
    draught: "Erfasster maximaler Tiefgang",
    catalog: "Schiffe mit diesem Heimatabschnitt",
    notice: "Stammdaten vom Build; keine aktuelle Schifffahrtsinformation.",
  },
} as const;

export function sectionPath(lang: Language, id: number): string {
  if (!Number.isSafeInteger(id) || id < 1)
    throw new Error(`Invalid river section ID: ${id}`);
  return `/${lang}/szakaszok/s-${id}/`;
}

const snapshots = new Map<string, Promise<SectionSnapshot[]>>();

export function listSectionsForBuild(
  baseUrl: string,
): Promise<SectionSnapshot[]> {
  let snapshot = snapshots.get(baseUrl);
  if (!snapshot) {
    snapshot = collectSections(baseUrl);
    snapshots.set(baseUrl, snapshot);
  }
  return snapshot;
}

async function collectSections(baseUrl: string): Promise<SectionSnapshot[]> {
  const client = createApiClient({ baseUrl });
  const [waterways, lists] = await Promise.all([
    collectReferencePages(
      "waterways",
      (item: components["schemas"]["Waterway"]) => item.id,
      (page) =>
        client.GET("/api/v1/waterways", {
          params: { query: { lang: "hu", page, per_page: 200 } },
        }),
    ),
    Promise.all(
      languages.map((lang) =>
        collectReferencePages(
          "river sections",
          (item: RiverSection) => item.id,
          (page) =>
            client.GET("/api/v1/river-sections", {
              params: { query: { lang, page, per_page: 200 } },
            }),
        ),
      ),
    ),
  ]);
  const danube = waterways.filter((waterway) => waterway.code === "DUNA");
  if (danube.length !== 1)
    throw new Error("Missing or duplicate DUNA waterway");
  const first = lists[0]!;
  const byLanguage = lists.map(
    (list) => new Map(list.map((item) => [item.id, item])),
  );
  if (lists.some((list) => list.length !== first.length))
    throw new Error("Inconsistent river section lists");
  return first
    .map((section) => {
      sectionPath("hu", section.id);
      const names: Partial<Record<Language, string>> = {};
      languages.forEach((lang, index) => {
        const localized = byLanguage[index]!.get(section.id);
        if (
          !localized ||
          localized.code !== section.code ||
          localized.waterway_id !== section.waterway_id ||
          localized.country_code !== section.country_code ||
          localized.km_from !== section.km_from ||
          localized.km_to !== section.km_to ||
          localized.max_draft_m !== section.max_draft_m
        )
          throw new Error(`Inconsistent river section data for ${section.id}`);
        if (
          localized.name_language === lang &&
          !localized.name_fallback &&
          localized.name.trim()
        )
          names[lang] = localized.name;
      });
      return { section, names };
    })
    .filter(({ section }) => section.waterway_id === danube[0]!.id);
}
