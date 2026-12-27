import { describe, expect, it, vi } from "vitest";
import {
  catalogPaginationPages,
  countryFlag,
  countryName,
  fetchCatalog,
  fetchCatalogOptions,
  formatAisDate,
  liveVesselPath,
  messages,
  missingVesselLanguages,
  parseQuery,
  referenceOptionLabel,
  sortReferenceOptions,
  translatedValue,
  vesselPath,
  vesselPathForLanguages,
  vesselStatuses,
  verificationLevels,
} from "../src/lib/catalog";
import {
  catalogContext,
  catalogReturnPath,
  vesselPathWithCatalog,
} from "../src/lib/catalog-navigation";
import {
  fetchVessel,
  formatTimestamp,
  identifierTypeLabel,
  listAllVessels,
  originLabel,
  vesselStaticPaths,
} from "../src/lib/vessel";
import {
  fetchPortPage,
  listPortsForBuild,
  portPath,
  portTypeLabel,
} from "../src/lib/ports";

describe("catalogue", () => {
  it("shows up to three pages on each side of the current one", () => {
    expect(catalogPaginationPages(5, 50, 833, true)).toEqual([
      2, 3, 4, 5, 6, 7, 8,
    ]);
    expect(catalogPaginationPages(1, 50, 833, true)).toEqual([1, 2, 3, 4]);
    expect(catalogPaginationPages(17, 50, 833, false)).toEqual([
      14, 15, 16, 17,
    ]);
    expect(catalogPaginationPages(3, 50, 200, true)).toEqual([1, 2, 3, 4]);
    // **Legfeljebb 7 oldalnál mindegyik látszik** -> **az első oldalon
    // is elérhető az utolsó oldal**.
    expect(catalogPaginationPages(1, 50, 235, true)).toEqual([1, 2, 3, 4, 5]);
    expect(catalogPaginationPages(5, 50, 235, false)).toEqual([1, 2, 3, 4, 5]);
    // **A `q`-keresésnél a `total` `null`** -> **csak a `has_more`-ból
    // ismert következő oldal jelenhet meg**.
    expect(catalogPaginationPages(4, 50, null, true)).toEqual([1, 2, 3, 4, 5]);
    expect(catalogPaginationPages(4, 50, null, false)).toEqual([1, 2, 3, 4]);
    expect(catalogPaginationPages(1, 50, 0, false)).toEqual([1]);
  });
  it("renders the flag and the localized country name from the MMSI country code", () => {
    expect(countryFlag("HU")).toBe("🇭🇺");
    expect(countryFlag("DE")).toBe("🇩🇪");
    expect(countryFlag("XX")).toBe("🇽🇽");
    expect(countryFlag("invalid")).toBe("");
    expect(countryFlag("H")).toBe("");
    expect(countryName("HU", "hu")).toBe("Magyarország");
    expect(countryName("HU", "en")).toBe("Hungary");
    expect(countryName("HU", "de")).toBe("Ungarn");
    expect(countryName("XX", "en")).toBe("XX");
    expect(countryName("bad", "en")).toBe("bad");
    expect(messages.hu.lastAisDate).toBe("AIS frissítés");
    expect(messages.en.lastAisDate).toBe("AIS update");
    expect(messages.de.lastAisDate).toBe("AIS-Aktualisierung");
  });
  it("provides an API-backed detail path for a vessel not present in the build", () => {
    expect(liveVesselPath("hu", 123)).toBe("/hu/hajoadatlap/?id=123");
    expect(() => liveVesselPath("hu", 0)).toThrow();
  });
  it("uses the same language preference for detail links as vessel names", () => {
    expect(vesselPathForLanguages("de", "ship", ["hu", "en"])).toBe(
      "/en/hajos/ship/",
    );
    expect(vesselPathForLanguages("de", "ship", ["hu"])).toBe(
      "/hu/hajos/ship/",
    );
    expect(vesselPathForLanguages("hu", "ship", ["de", "en"])).toBe(
      "/en/hajos/ship/",
    );
    expect(vesselPathForLanguages("hu", "ship", ["de"])).toBe(
      "/de/hajos/ship/",
    );
    expect(vesselPathForLanguages("de", "ship", ["hu", "en", "de"])).toBe(
      "/de/hajos/ship/",
    );
    expect(vesselPathForLanguages("hu", "ship", [])).toBe("/hu/hajos/ship/");
  });

  it("labels fallback and untranslated reference options without changing their values", () => {
    for (const lang of ["hu", "en", "de"] as const) {
      expect(
        referenceOptionLabel(
          { name: "Ship", name_fallback: false, name_language: lang },
          lang,
        ),
      ).toBe("Ship");
      expect(
        referenceOptionLabel(
          { name: "Ship", name_fallback: true, name_language: "en" },
          lang,
        ),
      ).toBe(`Ship · ${messages[lang].fallbackLanguage}: EN`);
      expect(
        referenceOptionLabel(
          { name: "CODE", name_fallback: true, name_language: null },
          lang,
        ),
      ).toBe(`CODE · ${messages[lang].translationMissing}`);
    }
  });
  it("sorts reference dropdown options alphabetically by their display label", () => {
    const options = [
      { name: "tankhajó", name_fallback: false, name_language: "hu" },
      { name: "Árvízi", name_fallback: false, name_language: "hu" },
      { name: "Csónak", name_fallback: false, name_language: "hu" },
      { name: "szállodahajó", name_fallback: false, name_language: "hu" },
    ];
    expect(
      sortReferenceOptions(options, "hu").map((item) => item.name),
    ).toEqual(["Árvízi", "Csónak", "szállodahajó", "tankhajó"]);
    const fallback = [
      { name: "Zulu", name_fallback: false, name_language: "en" },
      { name: "Alfa", name_fallback: true, name_language: "en" },
      { name: "Mikes", name_fallback: true, name_language: null },
    ];
    expect(
      sortReferenceOptions(fallback, "hu").map((item) => item.name),
    ).toEqual(["Alfa", "Mikes", "Zulu"]);
  });
  it("preserves only catalogue state in a safe internal return path", () => {
    const search =
      "?q=A%26B&type=cargo&operator=7&status=active&verification=name_only&sort=length&order=desc&page=3&extra=ignore";
    const detailUrl = vesselPathWithCatalog(
      "/hu/hajos/ship/",
      "balaton",
      search,
    );
    const context = detailUrl.slice(detailUrl.indexOf("?"));
    expect(catalogReturnPath("hu", "duna", context)).toBe(
      "/hu/balaton/hajok/?q=A%26B&sort=length&order=desc&status=active&verification=name_only&type=cargo&operator=7&page=3",
    );
    expect(catalogReturnPath("de", "duna", context)).toMatch(
      /^\/de\/balaton\/hajok\/\?/,
    );
    expect(
      catalogReturnPath(
        "hu",
        "duna",
        "?catalog_area=//evil.test&catalog_query=q%3Dtest",
      ),
    ).toBe("/hu/duna/hajok/");
    expect(catalogReturnPath("hu", "duna", "")).toBe("/hu/duna/hajok/");
    expect(catalogContext("duna", "").toString()).toBe("catalog_area=duna");
    const escaped = new URLSearchParams({
      catalog_area: "duna",
      catalog_query: "q=//evil.test%26page%3D2&redirect=https://evil.test",
    });
    expect(catalogReturnPath("en", "balaton", `?${escaped}`)).toBe(
      "/en/duna/hajok/?q=%2F%2Fevil.test%26page%3D2",
    );
  });

  it("validates URL state and preserves the selected area and language", () => {
    expect(
      parseQuery(
        new URLSearchParams("q=%20boat%20&sort=length&order=desc&page=2"),
        "duna",
        "en",
      ),
    ).toEqual({
      area: "duna",
      lang: "en",
      q: "boat",
      sort: "length",
      order: "desc",
      page: 2,
      per_page: 50,
    });
    for (const sort of ["name", "type", "operator", "updated_at"]) {
      expect(
        parseQuery(new URLSearchParams(`sort=${sort}&order=asc`), "duna", "hu")
          .sort,
      ).toBe(sort);
    }
    expect(
      parseQuery(
        new URLSearchParams("sort=unknown&order=sideways"),
        "duna",
        "hu",
      ),
    ).toMatchObject({ sort: "name", order: "asc" });
  });

  it("lists the vessel name languages missing from the editor sheet", () => {
    expect(missingVesselLanguages(["hu", "en", "de"])).toEqual([]);
    expect(missingVesselLanguages(["hu"])).toEqual(["en", "de"]);
    expect(missingVesselLanguages(["hu", "de"])).toEqual(["en"]);
    expect(missingVesselLanguages(["en"])).toEqual(["hu", "de"]);
    expect(missingVesselLanguages([])).toEqual(["hu", "en", "de"]);
  });

  it("drops the retired Balaton and section filters from the catalogue query", () => {
    // **AZ R1-BEN NINCS BALATONI SZURŐ** (a `funkcio-leiras` §3.1) ->
    // **a frontend nem építi be őket a kérésbe** -> **az API 422-t ad
    // rájuk**, ezért a kliens sem viszi tovább.
    const params = new URLSearchParams(
      "min_passengers=0&max_passengers=120&has_enclosed_deck=true&has_toilet=false&basin=7&section=5",
    );
    const query = parseQuery(params, "duna", "hu");
    expect(query).not.toHaveProperty("min_passengers");
    expect(query).not.toHaveProperty("max_passengers");
    expect(query).not.toHaveProperty("has_enclosed_deck");
    expect(query).not.toHaveProperty("has_toilet");
    expect(query).not.toHaveProperty("basin");
    expect(query).not.toHaveProperty("section");
    // **a katalógus-kontekxtus sem tartalmazza** -> **a visszatérés
    // nem hordozza a rejtett szűrőket**.
    const context = catalogContext("duna", params.toString());
    expect(context.get("catalog_query")).toBeNull();
    expect(catalogReturnPath("hu", "duna", context.toString())).toBe(
      "/hu/duna/hajok/",
    );
  });

  it("preserves exact nonempty type codes in catalogue requests and return links", async () => {
    const type = " cargo /+ ";
    const query = new URLSearchParams({ type });
    expect(parseQuery(query, "duna", "hu").type).toBe(type);
    const fetcher: typeof fetch = async (request) => {
      const url = new URL(
        request instanceof Request ? request.url : String(request),
      );
      expect(url.searchParams.get("type")).toBe(type);
      return Response.json({ data: [], meta: { page: 1, has_more: false } });
    };
    await fetchCatalog("https://example.test", "duna", "hu", query, fetcher);
    const detailUrl = vesselPathWithCatalog(
      "/hu/hajos/test/",
      "duna",
      `?${query}`,
    );
    const returnPath = catalogReturnPath(
      "hu",
      "duna",
      detailUrl.slice(detailUrl.indexOf("?")),
    );
    expect(
      new URL(returnPath, "https://example.test").searchParams.get("type"),
    ).toBe(type);
    expect(
      parseQuery(new URLSearchParams({ type: "   " }), "duna", "hu").type,
    ).toBe("   ");
    expect(
      parseQuery(new URLSearchParams({ type: "" }), "duna", "hu").type,
    ).toBeUndefined();
  });
});

describe("port list", () => {
  it("uses safe IDs even for arbitrary or case-colliding port codes", async () => {
    expect(portPath("hu", 123)).toBe("/hu/kikotok/p-123/");
    expect(() => portPath("hu", -1)).toThrow("Invalid port ID");
    const fetcher: typeof fetch = async (request) => {
      const url = new URL(
        request instanceof Request ? request.url : String(request),
      );
      if (url.pathname.endsWith("/waterways"))
        return Response.json({
          data: [
            { id: 1, code: "DUNA" },
            { id: 2, code: "BALATON" },
          ],
          meta: { page: 1, has_more: false },
        });
      const id = Number(url.searchParams.get("waterway_id"));
      return Response.json({
        data: [{ id, waterway_id: id, code: id === 1 ? "PT 1/" : "pt 1/" }],
        meta: { page: 1, has_more: false },
      });
    };
    const entries = await listPortsForBuild("https://example.test", fetcher);
    expect(entries.map(({ port }) => portPath("hu", port.id))).toEqual([
      "/hu/kikotok/p-1/",
    ]);
  });

  it("resolves the selected waterway across pages and requests one port page", async () => {
    const fetcher: typeof fetch = async (request) => {
      const url = new URL(
        request instanceof Request ? request.url : String(request),
      );
      const page = Number(url.searchParams.get("page"));
      if (url.pathname.endsWith("/waterways"))
        return Response.json({
          data: [{ id: page, code: page === 1 ? "DUNA" : "BALATON" }],
          meta: { page, has_more: page === 1 },
        });
      expect(url.searchParams.get("waterway_id")).toBe("2");
      expect(url.searchParams.get("lang")).toBe("de");
      expect(page).toBe(2);
      return Response.json({
        data: [{ id: 8, waterway_id: 2 }],
        meta: { page, has_more: false },
      });
    };
    expect(
      (await fetchPortPage("https://example.test", "balaton", "de", 2, fetcher))
        .data,
    ).toHaveLength(1);
    expect(portTypeLabel("de", "marina")).toBe("Marina");
    expect(portTypeLabel("en", "unknown")).toBe("unknown");
  });

  it("rejects failed, malformed or wrong-waterway results", async () => {
    const fetcher =
      (portResponse: Response): typeof fetch =>
      async (request) => {
        const url = new URL(
          request instanceof Request ? request.url : String(request),
        );
        return url.pathname.endsWith("/waterways")
          ? Response.json({
              data: [{ id: 1, code: "DUNA" }],
              meta: { page: 1, has_more: false },
            })
          : portResponse;
      };
    await expect(
      fetchPortPage(
        "https://example.test",
        "duna",
        "hu",
        1,
        fetcher(new Response(null, { status: 503 })),
      ),
    ).rejects.toThrow("HTTP 503");
    await expect(
      fetchPortPage(
        "https://example.test",
        "duna",
        "hu",
        1,
        fetcher(
          Response.json({
            data: [{ id: 1, waterway_id: 2 }],
            meta: { page: 1, has_more: false },
          }),
        ),
      ),
    ).rejects.toThrow("Invalid port page");
    await expect(
      fetchPortPage(
        "https://example.test",
        "duna",
        "hu",
        1,
        fetcher(Response.json({ data: [], meta: { page: 1, has_more: true } })),
      ),
    ).rejects.toThrow("Invalid port page");
    await expect(
      fetchPortPage(
        "https://example.test",
        "balaton",
        "hu",
        1,
        fetcher(
          Response.json({ data: [], meta: { page: 1, has_more: false } }),
        ),
      ),
    ).rejects.toThrow("Missing or ambiguous waterway");
  });
});

describe("vessel pages", () => {
  it("encodes links and rejects invalid path segments", () => {
    expect(vesselPath("en", "a b/<ship>")).toBe(
      "/en/hajos/a%20b%2F%3Cship%3E/",
    );
    expect(() => vesselPath("hu", "..")).toThrow("Invalid vessel slug");
  });

  it("reads every catalogue page and rejects repeated or inconsistent pages", async () => {
    const fetcher: typeof fetch = async (request) => {
      const url = new URL(
        request instanceof Request ? request.url : String(request),
      );
      const page = Number(url.searchParams.get("page"));
      return Response.json({
        data: [
          { id: page, slug: `ship-${page}`, available_languages: ["hu", "en"] },
        ],
        meta: { page, total: 2, per_page: 1, has_more: page === 1 },
      });
    };
    expect(
      (await listAllVessels("https://example.test", "duna", fetcher)).map(
        (item) => item.id,
      ),
    ).toEqual([1, 2]);
    await expect(
      listAllVessels("https://example.test", "duna", async () =>
        Response.json({ data: [], meta: { page: 1, has_more: true } }),
      ),
    ).rejects.toThrow("Invalid catalogue pagination");
    await expect(
      listAllVessels("https://example.test", "duna", async (request) => {
        const url = new URL(
          request instanceof Request ? request.url : String(request),
        );
        const page = Number(url.searchParams.get("page"));
        return Response.json({
          data: [{ id: 1, available_languages: ["hu"] }],
          meta: { page, has_more: page === 1 },
        });
      }),
    ).rejects.toThrow("Repeated vessel");
  });

  it("shares one catalogue download between build snapshots", async () => {
    const fetchSpy = vi.fn(async () =>
      Response.json({
        data: [
          {
            id: 1,
            slug: "ship-1",
            operating_area: "duna",
            available_languages: ["hu", "en"],
          },
        ],
        meta: { page: 1, total: 1, per_page: 1, has_more: false },
      }),
    );
    vi.stubGlobal("fetch", fetchSpy);
    try {
      const first = await listAllVessels("https://cache.example", "duna");
      const second = await listAllVessels("https://cache.example", "duna");
      expect(first.map((item) => item.id)).toEqual([1]);
      expect(second).toBe(first);
      expect(fetchSpy).toHaveBeenCalledTimes(1);
      const paths = await vesselStaticPaths("https://cache.example");
      expect(paths.filter((path) => path.props.vesselId === 1)).toHaveLength(2);
      expect(fetchSpy).toHaveBeenCalledTimes(1);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("propagates a detail request failure", async () => {
    const detailFailure: typeof fetch = async () =>
      new Response(null, { status: 503 });
    await expect(
      fetchVessel("https://example.test", 1, "hu", detailFailure),
    ).rejects.toThrow("HTTP 503");
  });

  it("reads active identifiers and history with the main detail", async () => {
    const requested: string[] = [];
    const data = {
      id: 1,
      identifiers: [{ identifier_type: "eni", value: "01234567" }],
      description: "Hajótörténet",
    };
    const fetcher: typeof fetch = async (request) => {
      requested.push(
        request instanceof Request ? request.url : String(request),
      );
      return Response.json({ data, meta: {} });
    };
    const { vessel } = await fetchVessel(
      "https://example.test",
      1,
      "hu",
      fetcher,
    );
    expect(vessel).toEqual(data);
    expect(requested).toEqual([
      "https://example.test/api/v1/vessels/1?lang=hu",
    ]);
  });

  it("translates known identifier and origin labels without hiding unknown codes", () => {
    expect(identifierTypeLabel("national_reg_no", "hu")).toBe(
      "Nemzeti lajstromszám",
    );
    expect(identifierTypeLabel("mmsi", "de")).toBe("MMSI");
    expect(identifierTypeLabel("unknown", "en")).toBe("unknown");
    expect(identifierTypeLabel("constructor", "en")).toBe("constructor");
    expect(originLabel("official", "de")).toBe("Behördliche Angabe");
    expect(originLabel("unknown", "en")).toBe("unknown");
    expect(originLabel("__proto__", "en")).toBe("__proto__");
  });

  it("formats timestamps in UTC and distinguishes missing from invalid data", () => {
    expect(formatTimestamp(null, "hu")).toBe("Nincs adat");
    expect(formatTimestamp("2026-01-01T12:00:00Z", "en")).toContain("UTC");
    expect(() => formatTimestamp("invalid", "en")).toThrow("Invalid timestamp");
  });
  it("rejects colliding and invalid static routes", async () => {
    const api =
      (slug: string): typeof fetch =>
      async (request) => {
        const url = new URL(
          request instanceof Request ? request.url : String(request),
        );
        return Response.json({
          data: [1, 2].map((id) => ({
            id,
            operating_area: url.searchParams.get("area"),
            slug,
            available_languages: ["hu"],
          })),
          meta: { page: 1, has_more: false },
        });
      };
    await expect(
      vesselStaticPaths("https://example.test", api("same")),
    ).rejects.toThrow("Duplicate vessel slug");
    await expect(
      vesselStaticPaths("https://example.test", api("../bad")),
    ).rejects.toThrow("Invalid vessel slug");
  });
  it("generates detail routes only for available vessel-name translations", async () => {
    const fetcher: typeof fetch = async (request) => {
      const url = new URL(
        request instanceof Request ? request.url : String(request),
      );
      return Response.json({
        data:
          url.searchParams.get("area") === "duna"
            ? [
                {
                  id: 1,
                  operating_area: "duna",
                  slug: "translated-vessel",
                  available_languages: ["hu", "en"],
                },
              ]
            : [],
        meta: { page: 1, has_more: false },
      });
    };
    const paths = await vesselStaticPaths("https://example.test", fetcher);
    expect(paths.map(({ params }) => params.lang)).toEqual(["hu", "en"]);
  });
  it("generates detail routes for vessels without a known name", async () => {
    const fetcher: typeof fetch = async () =>
      Response.json({
        data: [
          {
            id: 1,
            operating_area: "duna",
            slug: "243123456",
            name_language: null,
            available_languages: [],
          },
          {
            id: 2,
            operating_area: "duna",
            slug: "foreign-name",
            name_language: "fr",
            available_languages: [],
          },
        ],
        meta: { page: 1, has_more: false },
      });
    const paths = await vesselStaticPaths("https://example.test", fetcher);
    expect(paths.map(({ params }) => params)).toEqual([
      { lang: "hu", slug: "243123456" },
      { lang: "en", slug: "243123456" },
      { lang: "de", slug: "243123456" },
    ]);
  });
});

describe("catalogue query and translations", () => {
  it("passes supported filters and drops invalid values", async () => {
    const fetcher: typeof fetch = async (request) => {
      const url = new URL(
        request instanceof Request ? request.url : String(request),
      );
      expect(url.searchParams.get("status")).toBe("inactive");
      expect(url.searchParams.get("verification")).toBe("ais_partial");
      expect(url.searchParams.get("page")).toBe("3");
      expect(url.searchParams.get("category")).toBe("cruise_ship");
      expect(url.searchParams.get("type")).toBe("cargo");
      expect(url.searchParams.get("operator")).toBe("7");
      expect(url.searchParams.get("moving")).toBe("false");
      expect(url.searchParams.has("section")).toBe(false);
      return Response.json({
        data: [],
        meta: { page: 3, total: 0, per_page: 50, has_more: false },
      });
    };
    await fetchCatalog(
      "https://example.test",
      "duna",
      "hu",
      new URLSearchParams(
        "status=inactive&verification=ais_partial&page=3&category=cruise_ship&type=cargo&operator=7&moving=false&section=5",
      ),
      fetcher,
    );
    const invalid = parseQuery(
      new URLSearchParams("status=bad&verification=bad"),
      "duna",
      "hu",
    );
    expect(invalid.status).toBeUndefined();
    expect(invalid.verification).toBeUndefined();
    const all = parseQuery(
      new URLSearchParams("status=&verification="),
      "duna",
      "hu",
    );
    expect(all.status).toBeUndefined();
    expect(all.verification).toBeUndefined();
    expect(
      parseQuery(new URLSearchParams("moving=true"), "duna", "hu").moving,
    ).toBe(true);
    expect(
      parseQuery(new URLSearchParams("moving=false"), "duna", "hu").moving,
    ).toBe(false);
    expect(
      parseQuery(new URLSearchParams("moving=invalid"), "duna", "hu").moving,
    ).toBeUndefined();
    for (const operator of ["0", "-1", "1.5", "1e2", "9007199254740992", ""]) {
      expect(
        parseQuery(new URLSearchParams({ operator }), "duna", "hu").operator,
      ).toBeUndefined();
    }
    for (const status of vesselStatuses) {
      expect(
        parseQuery(new URLSearchParams({ status }), "duna", "hu").status,
      ).toBe(status);
    }
    for (const verification of verificationLevels) {
      expect(
        parseQuery(new URLSearchParams({ verification }), "duna", "en")
          .verification,
      ).toBe(verification);
    }
  });

  it("loads every localized reference page and rejects bad pagination and failures", async () => {
    const fetcher: typeof fetch = async (request) => {
      const url = new URL(
        request instanceof Request ? request.url : String(request),
      );
      expect(url.searchParams.get("lang")).toBe("de");
      expect(url.searchParams.get("per_page")).toBe("200");
      expect(url.searchParams.get("has_vessels")).toBe(
        url.pathname.endsWith("vessel-types") ||
          url.pathname.endsWith("vessel-categories") ||
          url.pathname.endsWith("operators")
          ? "true"
          : null,
      );
      const page = Number(url.searchParams.get("page"));
      return Response.json({
        data: [
          url.pathname.endsWith("waterways")
            ? {
                id: page,
                code: page === 1 ? "DUNA" : "BALATON",
                name: `waterway ${page}`,
              }
            : url.pathname.endsWith("river-sections") ||
                url.pathname.endsWith("basins")
              ? { id: page, waterway_id: page, name: `location ${page}` }
              : url.pathname.endsWith("vessel-categories")
                ? {
                    code: `cat-${page}`,
                    sort_order: page,
                    name: `category ${page}`,
                  }
                : url.pathname.endsWith("operators")
                  ? { id: page, name: `operator ${page}` }
                  : { code: `type-${page}`, name: `type ${page}` },
        ],
        meta: { page, has_more: page === 1 },
      });
    };
    const options = await fetchCatalogOptions(
      "https://example.test",
      "de",
      "duna",
      fetcher,
    );
    expect(options.types.map((item) => item.code)).toEqual([
      "type-1",
      "type-2",
    ]);
    expect(options.categories.map((item) => item.code)).toEqual([
      "cat-1",
      "cat-2",
    ]);
    expect(options.operators.map((item) => item.id)).toEqual([1, 2]);
    expect(options.locations.map((item) => item.id)).toEqual([1]);
    const balaton = await fetchCatalogOptions(
      "https://example.test",
      "de",
      "balaton",
      fetcher,
    );
    expect(balaton.locations.map((item) => item.id)).toEqual([2]);
    await expect(
      fetchCatalogOptions(
        "https://example.test",
        "hu",
        "duna",
        async () => new Response(null, { status: 503 }),
      ),
    ).rejects.toThrow("HTTP 503");
    await expect(
      fetchCatalogOptions("https://example.test", "hu", "duna", async () =>
        Response.json({ data: [], meta: { page: 1, has_more: true } }),
      ),
    ).rejects.toThrow("pagination");
    const empty = await fetchCatalogOptions(
      "https://example.test",
      "hu",
      "duna",
      async (request) => {
        const url = new URL(
          request instanceof Request ? request.url : String(request),
        );
        return Response.json({
          data: url.pathname.endsWith("waterways")
            ? [{ id: 1, code: "DUNA" }]
            : [],
          meta: { page: 1, has_more: false },
        });
      },
    );
    expect(empty).toEqual({
      types: [],
      categories: [],
      operators: [],
      locations: [],
    });
    await expect(
      fetchCatalogOptions("https://example.test", "hu", "duna", async () =>
        Response.json({ data: [], meta: { page: 2, has_more: false } }),
      ),
    ).rejects.toThrow("pagination");
    await expect(
      fetchCatalogOptions(
        "https://example.test",
        "hu",
        "duna",
        async (request) => {
          const url = new URL(
            request instanceof Request ? request.url : String(request),
          );
          const page = Number(url.searchParams.get("page"));
          return Response.json({
            data: [
              url.pathname.endsWith("operators")
                ? { id: 1 }
                : { code: "repeated" },
            ],
            meta: { page, has_more: page === 1 },
          });
        },
      ),
    ).rejects.toThrow("Repeated");
  });

  it("falls back for invalid URL state", () => {
    expect(
      parseQuery(
        new URLSearchParams("sort=bad&order=bad&page=-5"),
        "duna",
        "hu",
      ),
    ).toMatchObject({
      sort: "name",
      order: "asc",
      page: 1,
    });
  });

  it("formats the last AIS date per language and hides missing values", () => {
    expect(formatAisDate("2026-12-19T03:16:40Z", "hu")).toBe("2026. dec. 19.");
    expect(formatAisDate("2026-12-19T03:16:40Z", "en")).toBe("19 Dec 2026");
    expect(formatAisDate("2026-12-19T03:16:40Z", "de")).toBe("19.12.2026");
    expect(formatAisDate(null, "hu")).toBe("Nincs adat");
    expect(formatAisDate(undefined, "en")).toBe("No data");
    expect(formatAisDate("not-a-date", "de")).toBe("Keine Daten");
  });

  it("fetches with typed query parameters and propagates HTTP and network errors", async () => {
    const fetcher: typeof fetch = vi.fn(async (request) => {
      expect(
        new URL(
          request instanceof Request ? request.url : String(request),
        ).searchParams.get("area"),
      ).toBe("duna");
      return Response.json({
        data: [],
        meta: { page: 1, total: 0, per_page: 50, has_more: false },
      });
    });
    const data = await fetchCatalog(
      "https://example.test",
      "duna",
      "de",
      new URLSearchParams(),
      fetcher,
    );
    expect(data.data).toEqual([]);
    await expect(
      fetchCatalog(
        "https://example.test",
        "duna",
        "hu",
        new URLSearchParams(),
        async () => new Response(null, { status: 503 }),
      ),
    ).rejects.toThrow("HTTP 503");
    await expect(
      fetchCatalog(
        "https://example.test",
        "duna",
        "hu",
        new URLSearchParams(),
        async () => {
          throw new Error("offline");
        },
      ),
    ).rejects.toThrow("offline");
  });

  it("has translated labels for all catalogue languages", () => {
    for (const lang of ["hu", "en", "de"] as const) {
      expect(translatedValue(lang, "active")).toBe(messages[lang].active);
      expect(translatedValue(lang, "unknown")).toBe("unknown");
    }
  });
});
