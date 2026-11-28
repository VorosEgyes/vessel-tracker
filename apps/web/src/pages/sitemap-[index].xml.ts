import type { APIRoute } from "astro";
import {
  getSitemapUrls,
  splitSitemapUrls,
  sitemapUrlSet,
  type SitemapUrl,
} from "../lib/sitemap";

export async function getStaticPaths() {
  const apiBaseUrl = import.meta.env.API_BASE_URL;
  if (!apiBaseUrl) throw new Error("API_BASE_URL is required to build sitemap");
  const site = new URL(import.meta.env.SITE_URL ?? "http://localhost:4321");
  const urls = await getSitemapUrls(site, apiBaseUrl);
  const chunks: SitemapUrl[][] = splitSitemapUrls(urls);
  return chunks.map((chunk, index) => ({
    params: { index: String(index + 1) },
    props: { urls: chunk },
  }));
}

export const GET: APIRoute = ({ props }) =>
  new Response(sitemapUrlSet(props.urls), {
    headers: { "Content-Type": "application/xml; charset=utf-8" },
  });
