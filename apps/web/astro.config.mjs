import { defineConfig } from "astro/config";

const configuredSite = process.env.SITE_URL;
if (!configuredSite && process.argv.includes("build"))
  throw new Error("SITE_URL is required for production builds");

const site = new URL(configuredSite ?? "http://localhost:4321");
if (
  !["http:", "https:"].includes(site.protocol) ||
  site.username ||
  site.password ||
  site.pathname !== "/" ||
  site.search ||
  site.hash
)
  throw new Error("SITE_URL must be an absolute HTTP(S) origin without a path");

export default defineConfig({ output: "static", site: site.origin });
