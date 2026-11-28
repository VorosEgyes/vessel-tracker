import { areas, languages, vesselPath } from "./catalog";
import { listAllVessels } from "./vessel";

export const sitemapChunkSize = 45_000;

export interface SitemapUrl {
  location: string;
  alternates: Array<{ language: string; location: string }>;
}

export function splitSitemapUrls(urls: SitemapUrl[]) {
  const chunks: SitemapUrl[][] = [];
  for (let offset = 0; offset < urls.length; offset += sitemapChunkSize)
    chunks.push(urls.slice(offset, offset + sitemapChunkSize));
  return chunks;
}

export async function getSitemapUrls(site: URL, apiBaseUrl: string) {
  const vessels = (
    await Promise.all(areas.map((area) => listAllVessels(apiBaseUrl, area)))
  ).flat();
  const seenSlugs = new Set<string>();

  const catalogUrls = areas.flatMap((area) =>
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
    const availableLanguages = languages.filter((language) =>
      vessel.available_languages.includes(language),
    );
    if (!availableLanguages.length)
      throw new Error(`Vessel ${vessel.id} has no available name language`);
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
    return alternates.map(({ location }) => ({
      location,
      alternates,
    }));
  });

  return [...catalogUrls, ...vesselUrls];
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
