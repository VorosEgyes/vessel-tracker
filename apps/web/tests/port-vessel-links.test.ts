import { afterEach, expect, it, vi } from "vitest";

afterEach(() => vi.unstubAllGlobals());

it("links only the matching built vessel, area, slug and name language", async () => {
  vi.resetModules();
  const { builtPortVesselLink, fetchBuiltVesselPaths } =
    await import("../src/lib/port-vessel-links");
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

it("links catalogue records only when the selected name language was built", async () => {
  vi.resetModules();
  const { builtCatalogVesselLink, fetchBuiltVesselPaths } =
    await import("../src/lib/port-vessel-links");
  vi.stubGlobal(
    "fetch",
    async () =>
      new Response(
        JSON.stringify([
          { id: 7, slug: "ship", area: "duna", lang: "en" },
          { id: 7, slug: "ship", area: "duna", lang: "hu" },
          { id: 8, slug: "observed", area: "balaton", lang: "hu" },
        ]),
      ),
  );
  const paths = await fetchBuiltVesselPaths();
  const vessel = {
    id: 7,
    slug: "ship",
    operating_area: "duna",
    name_language: "en",
    available_languages: ["en", "hu"] as const,
  };
  expect(builtCatalogVesselLink(vessel, "duna", "de", paths)).toBe(
    "/en/hajos/ship/",
  );
  expect(builtCatalogVesselLink(vessel, "duna", "hu", paths)).toBe(
    "/hu/hajos/ship/",
  );
  for (const change of [
    { id: 8 },
    { slug: "new-slug" },
    { operating_area: "balaton" },
    { available_languages: ["de"] as const },
    { available_languages: [] },
  ]) {
    expect(
      builtCatalogVesselLink({ ...vessel, ...change }, "duna", "de", paths),
    ).toBeNull();
  }
  expect(builtCatalogVesselLink(vessel, "balaton", "en", paths)).toBeNull();
  // **A BALATONI HAJÓ NEM LINKELHETŐ A DUNA KATALÓGUSBÓL** (a
  // `funkcio-leiras` §1: a balatoni adatok nem publikálódnak) ->
  // **a terület-ellenőrzés aktív védelem**, nem elnéző kivétel.
  expect(
    builtCatalogVesselLink(
      { ...vessel, id: 8, slug: "observed", operating_area: "balaton" },
      "duna",
      "hu",
      paths,
    ),
  ).toBeNull();
  expect(
    builtCatalogVesselLink(
      { ...vessel, available_languages: ["de", "en"] },
      "duna",
      "de",
      paths,
    ),
  ).toBeNull();
});

it("rejects malformed or duplicate manifests instead of trusting links", async () => {
  vi.resetModules();
  const { fetchBuiltVesselPaths } =
    await import("../src/lib/port-vessel-links");
  const item = { id: 1, slug: "ship", area: "duna", lang: "hu" };
  for (const body of [[item, item], [{ ...item, slug: "../bad" }], {}]) {
    vi.stubGlobal("fetch", async () => new Response(JSON.stringify(body)));
    await expect(fetchBuiltVesselPaths()).rejects.toThrow();
  }
  vi.stubGlobal("fetch", async () => new Response("", { status: 503 }));
  await expect(fetchBuiltVesselPaths()).rejects.toThrow("HTTP 503");
});

it("downloads the manifest once per page and retries after a failure", async () => {
  vi.resetModules();
  const { fetchBuiltVesselPaths } =
    await import("../src/lib/port-vessel-links");
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(new Response("", { status: 503 }))
    .mockResolvedValue(
      new Response(
        JSON.stringify([{ id: 7, slug: "ship", area: "duna", lang: "en" }]),
      ),
    );
  vi.stubGlobal("fetch", fetcher);
  await expect(fetchBuiltVesselPaths()).rejects.toThrow("HTTP 503");
  const first = await fetchBuiltVesselPaths();
  const second = await fetchBuiltVesselPaths();
  expect(second).toBe(first);
  expect(first.size).toBe(1);
  expect(fetcher).toHaveBeenCalledTimes(2);
  expect(fetcher).toHaveBeenLastCalledWith("/vessel-paths.json");
});
