import { languages, publicAreas, vesselPath } from "./catalog";
import { listAllVessels } from "./vessel";
import { listPortsForBuild, portPath } from "./ports";
import { listLocksForBuild, lockPath } from "./locks";
import { listSectionsForBuild, sectionPath } from "./sections";
import { listVesselTypesForBuild, vesselTypePath } from "./vessel-types";
import { listOperatorsForBuild, operatorFleetPath } from "./operators";

export const sitemapChunkSize = 45_000;

export interface SitemapUrl {
  location: string;
  alternates: Array<{ language: string; location: string }>;
}

const sitemapSnapshots = new Map<string, Promise<SitemapUrl[]>>();

export function splitSitemapUrls(urls: SitemapUrl[]) {
  const chunks: SitemapUrl[][] = [];
  for (let offset = 0; offset < urls.length; offset += sitemapChunkSize)
    chunks.push(urls.slice(offset, offset + sitemapChunkSize));
  return chunks;
}

export function getSitemapUrls(site: URL, apiBaseUrl: string) {
  const key = JSON.stringify([site.href, apiBaseUrl]);
  let snapshot = sitemapSnapshots.get(key);
  if (!snapshot) {
    snapshot = collectSitemapUrls(site, apiBaseUrl);
    sitemapSnapshots.set(key, snapshot);
  }
  return snapshot;
}

async function collectSitemapUrls(site: URL, apiBaseUrl: string) {
  const [vesselLists, ports, locks, sections, types, operatorSnapshots] =
    await Promise.all([
      Promise.all(publicAreas.map((area) => listAllVessels(apiBaseUrl, area))),
      listPortsForBuild(apiBaseUrl),
      listLocksForBuild(apiBaseUrl),
      listSectionsForBuild(apiBaseUrl),
      listVesselTypesForBuild(apiBaseUrl),
      Promise.all(
        languages.map((language) =>
          listOperatorsForBuild(apiBaseUrl, language),
        ),
      ),
    ]);
  const vessels = vesselLists.flat();
  const seenSlugs = new Set<string>();

  const catalogUrls = publicAreas.flatMap((area) =>
    languages.map((language) => {
      const location = new URL(`/${language}/${area}/hajok/`, site).href;
      return {
        location,
        alternates: [
          ...languages.map((alternateLanguage) => ({
            language: alternateLanguage,
            location: new URL(`/${alternateLanguage}/${area}/hajok/`, site)
              .href,
          })),
          {
            language: "x-default",
            location: new URL(`/hu/${area}/hajok/`, site).href,
          },
        ],
      };
    }),
  );
  const vesselUrls = vessels.flatMap((vessel) => {
    if (seenSlugs.has(vessel.slug))
      throw new Error(`Duplicate vessel slug in sitemap: ${vessel.slug}`);
    seenSlugs.add(vessel.slug);
    if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(vessel.slug))
      throw new Error(`Invalid vessel slug in sitemap: ${vessel.slug}`);
    const availableLanguages = vessel.available_languages.length
      ? languages.filter((language) =>
          vessel.available_languages.includes(language),
        )
      : vessel.name_language === null
        ? [...languages]
        : [];
    if (!availableLanguages.length) return [];
    const alternates = [
      ...availableLanguages.map((language) => ({
        language,
        location: new URL(vesselPath(language, vessel.slug), site).href,
      })),
      {
        language: "x-default",
        location: new URL(vesselPath(availableLanguages[0]!, vessel.slug), site)
          .href,
      },
    ];
    return availableLanguages.map((language) => ({
      location: new URL(vesselPath(language, vessel.slug), site).href,
      alternates,
    }));
  });

  const portUrls = ports.flatMap(({ port }) => {
    const available = languages.filter((lang) =>
      port.available_languages.includes(lang),
    );
    if (!available.length) return [];
    const alternates = [
      ...available.map((language) => ({
        language,
        location: new URL(portPath(language, port.id), site).href,
      })),
      {
        language: "x-default",
        location: new URL(portPath(available[0]!, port.id), site).href,
      },
    ];
    return available.map((language) => ({
      location: new URL(portPath(language, port.id), site).href,
      alternates,
    }));
  });
  const lockUrls = locks.flatMap((lock) => {
    const available = languages.filter((lang) =>
      lock.available_languages.includes(lang),
    );
    if (!available.length) return [];
    const alternates = [
      ...available.map((language) => ({
        language,
        location: new URL(lockPath(language, lock.id), site).href,
      })),
      {
        language: "x-default",
        location: new URL(lockPath(available[0]!, lock.id), site).href,
      },
    ];
    return available.map((language) => ({
      location: new URL(lockPath(language, lock.id), site).href,
      alternates,
    }));
  });
  const sectionUrls = sections.flatMap(({ section, names }) => {
    const available = languages.filter((lang) => names[lang]);
    if (!available.length) return [];
    const alternates = [
      ...available.map((language) => ({
        language,
        location: new URL(sectionPath(language, section.id), site).href,
      })),
      {
        language: "x-default",
        location: new URL(sectionPath(available[0]!, section.id), site).href,
      },
    ];
    return available.map((language) => ({
      location: new URL(sectionPath(language, section.id), site).href,
      alternates,
    }));
  });
  const typeUrls = types.flatMap(({ names, slugs }) => {
    const available = languages.filter((lang) => names[lang] && slugs[lang]);
    if (!available.length) return [];
    const alternates = [
      ...available.map((language) => ({
        language,
        location: new URL(vesselTypePath(language, slugs[language]!), site)
          .href,
      })),
      {
        language: "x-default",
        location: new URL(
          vesselTypePath(available[0]!, slugs[available[0]!]!),
          site,
        ).href,
      },
    ];
    return available.map((language) => ({
      location: new URL(vesselTypePath(language, slugs[language]!), site).href,
      alternates,
    }));
  });
  const staticListUrls = (segment: string): SitemapUrl[] =>
    languages.map((language) => {
      const location = new URL(`/${language}/${segment}/`, site).href;
      return {
        location,
        alternates: [
          ...languages.map((alternateLanguage) => ({
            language: alternateLanguage,
            location: new URL(`/${alternateLanguage}/${segment}/`, site).href,
          })),
          {
            language: "x-default",
            location: new URL(`/hu/${segment}/`, site).href,
          },
        ],
      };
    });
  const staticPageUrls = [
    ...staticListUrls("cikkek"),
    ...staticListUrls("uzemeltetok"),
    ...staticListUrls("hajotipusok"),
    ...staticListUrls("kikotok"),
    ...staticListUrls("szakaszok"),
    ...staticListUrls("zsilipek"),
    ...staticListUrls("about"),
    ...staticListUrls("ais-vevo"),
    ...staticListUrls("forrasok"),
    ...staticListUrls("visszajelzes"),
  ];
  const operatorUrls = operatorSnapshots.flatMap((operators, index) => {
    const language = languages[index]!;
    return operators.map((operator) => {
      const available = languages.filter((_, languageIndex) =>
        operatorSnapshots[languageIndex]!.some(
          (item) => item.id === operator.id,
        ),
      );
      const alternates = [
        ...available.map((alternateLanguage) => ({
          language: alternateLanguage,
          location: new URL(
            operatorFleetPath(alternateLanguage, operator.id),
            site,
          ).href,
        })),
        {
          language: "x-default",
          location: new URL(operatorFleetPath(available[0]!, operator.id), site)
            .href,
        },
      ];
      return {
        location: new URL(operatorFleetPath(language, operator.id), site).href,
        alternates,
      };
    });
  });
  const homeUrls = languages.map((language) => {
    const location = new URL(`/${language}/`, site).href;
    return {
      location,
      alternates: [
        ...languages.map((alternateLanguage) => ({
          language: alternateLanguage,
          location: new URL(`/${alternateLanguage}/`, site).href,
        })),
        {
          language: "x-default",
          location: new URL(`/${languages[0]}/`, site).href,
        },
      ],
    };
  });
  return [
    // **A NYELVENKÉNTI FŐOLDALAK** -> **a gyökér URL a magyar főoldalra
    // irányít (301), ezért a sitemapban a valódi canonical oldalak
    // szerepelnek** -> **minden nyelvi főoldal a három nyelvvel és a
    // `x-default`-tal**.
    ...homeUrls,
    ...catalogUrls,
    ...vesselUrls,
    ...portUrls,
    ...lockUrls,
    ...sectionUrls,
    ...typeUrls,
    ...staticPageUrls,
    ...operatorUrls,
  ];
}

export function sitemapUrlSet(urls: SitemapUrl[]) {
  const entries = urls
    .map(
      ({ location, alternates }) => `<url>
  <loc>${escapeXml(location)}</loc>
${alternates
  .map(
    ({ language, location: alternateLocation }) =>
      `  <xhtml:link rel="alternate" hreflang="${escapeXml(language)}" href="${escapeXml(alternateLocation)}" />`,
  )
  .join("\n")}
</url>`,
    )
    .join("\n");
  return `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">
${entries}
</urlset>
`;
}

export function sitemapIndex(locations: string[]) {
  const entries = locations
    .map((location) => `  <sitemap><loc>${escapeXml(location)}</loc></sitemap>`)
    .join("\n");
  return `<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${entries}
</sitemapindex>
`;
}

function escapeXml(value: string) {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&apos;");
}
