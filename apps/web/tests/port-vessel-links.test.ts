import { afterEach, expect, it, vi } from "vitest";
import {
  builtPortVesselLink,
  fetchBuiltVesselPaths,
} from "../src/lib/port-vessel-links";

afterEach(() => vi.unstubAllGlobals());

it("links only the matching built vessel, area, slug and name language", async () => {
  vi.stubGlobal(
    "fetch",
    async () =>
      new Response(
        JSON.stringify([{ id: 7, slug: "ship", area: "duna", lang: "en" }]),
      ),
  );
  const paths = await fetchBuiltVesselPaths();
  const vessel = {
    id: 7,
    slug: "ship",
    operating_area: "duna",
    name: "Ship",
    name_language: "en",
  };
  expect(builtPortVesselLink(vessel, paths)).toEqual({
    href: "/en/hajos/ship/",
    language: "en",
  });
  for (const change of [
    { id: 8 },
    { slug: "other" },
    { operating_area: "balaton" },
    { name_language: "hu" },
    { name: " " },
  ]) {
    expect(builtPortVesselLink({ ...vessel, ...change }, paths)).toBeNull();
  }
});

it("rejects malformed or duplicate manifests instead of trusting links", async () => {
  const item = { id: 1, slug: "ship", area: "duna", lang: "hu" };
  for (const body of [[item, item], [{ ...item, slug: "../bad" }], {}]) {
    vi.stubGlobal("fetch", async () => new Response(JSON.stringify(body)));
    await expect(fetchBuiltVesselPaths()).rejects.toThrow();
  }
  vi.stubGlobal("fetch", async () => new Response("", { status: 503 }));
  await expect(fetchBuiltVesselPaths()).rejects.toThrow("HTTP 503");
});
