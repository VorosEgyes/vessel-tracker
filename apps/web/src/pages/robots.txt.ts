import type { APIRoute } from "astro";

export const GET: APIRoute = ({ site }) => {
  if (!site) throw new Error("SITE_URL is required to build robots.txt");
  return new Response(
    `User-agent: *\nAllow: /\nDisallow: /szerkeszto/\nSitemap: ${new URL("/sitemap.xml", site).href}\n`,
    { headers: { "Content-Type": "text/plain; charset=utf-8" } },
  );
};
