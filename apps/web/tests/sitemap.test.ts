import { expect, it } from "vitest";
import {
  sitemapChunkSize,
  splitSitemapUrls,
  type SitemapUrl,
} from "../src/lib/sitemap";

it("keeps sitemap files within the configured URL limit", () => {
  const urls = Array.from({ length: sitemapChunkSize + 1 }, (_, index) => ({
    location: `https://vessel.example/${index}`,
    alternates: [],
  })) satisfies SitemapUrl[];

  expect(splitSitemapUrls(urls).map((chunk) => chunk.length)).toEqual([
    sitemapChunkSize,
    1,
  ]);
});
