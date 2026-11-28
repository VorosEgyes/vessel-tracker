import type { APIRoute } from "astro";
import { getSitemapUrls, sitemapChunkSize, sitemapIndex } from "../lib/sitemap";

export async function GET({ site }: Parameters<APIRoute>[0]) {
  const apiBaseUrl = import.meta.env.API_BASE_URL;
  if (!apiBaseUrl) throw new Error("API_BASE_URL is required to build sitemap");
  if (!site) throw new Error("SITE_URL is required to build sitemap");
  const urls = await getSitemapUrls(site, apiBaseUrl);
  const chunks = Math.ceil(urls.length / sitemapChunkSize);
  const locations = Array.from(
    { length: chunks },
    (_, index) => new URL(`/sitemap-${index + 1}.xml`, site).href,
  );
  return new Response(sitemapIndex(locations), {
    headers: { "Content-Type": "application/xml; charset=utf-8" },
  });
}
