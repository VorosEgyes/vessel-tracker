import { execFile } from "node:child_process";
import { createServer } from "node:http";
import { mkdtemp, readFile, readdir, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { promisify } from "node:util";
import { afterAll, beforeAll, expect, it } from "vitest";
import { vesselTypeSlug } from "../src/lib/vessel-types";

const exec = promisify(execFile);
const vessels = [
  {
    id: 1,
    slug: "duna-one",
    operating_area: "duna",
    name: "Duna <ship>",
    available_languages: ["hu", "en", "de"],
  },
  {
    id: 2,
    slug: "duna-two",
    operating_area: "duna",
    name: "Second ship",
    available_languages: ["hu", "en"],
  },
  {
    id: 998,
    slug: "243123456",
    operating_area: "duna",
    name: "243123456",
    available_languages: [],
  },
  {
    id: 3,
    slug: "balaton-one",
    operating_area: "balaton",
    name: "Balaton ship",
    available_languages: ["hu"],
  },
  {
    id: 4,
    slug: "balaton-registered",
    operating_area: "balaton",
    name: "Registered ship",
    available_languages: ["hu", "en", "de"],
  },
  {
    id: 5,
    slug: "balaton-closed",
    operating_area: "balaton",
    name: "Former registration",
    available_languages: ["hu", "en", "de"],
  },
];
const ports = [
  {
    id: 31,
    code: "BUD-1",
    waterway_id: 1,
    available_languages: ["hu", "en", "de"],
  },
  {
    id: 32,
    code: "BAL </script> / 2",
    waterway_id: 2,
    available_languages: ["hu"],
  },
  {
    id: 33,
    code: "unnamed </script> /",
    waterway_id: 1,
    available_languages: [],
  },
  { id: 34, code: "bud-1", waterway_id: 1, available_languages: ["hu"] },
];
const lock = {
  id: 41,
  code: "LOCK-1",
  port_id: 31,
  name: "Magyar zsilip",
  name_language: "hu",
  name_fallback: false,
  available_languages: ["hu"],
  chamber_count: 2,
  chamber_length_m: "120.00",
  chamber_width_m: "15.00",
  max_draft_m: null,
  avg_transit_min: 30,
  operator_id: null,
  river_km: null,
};
const germanLock = {
  ...lock,
  id: 42,
  code: "LOCK-DE",
  name: "LOCK-DE",
  name_language: null,
  name_fallback: true,
  available_languages: ["de"],
};
const unnamedPortLock = {
  ...lock,
  id: 43,
  port_id: 33,
  code: "LOCK-UNNAMED-PORT",
  name: "Kikötő nélküli név zsilip",
};
const lakeLock = {
  ...lock,
  id: 44,
  port_id: 32,
  code: "LOCK-LAKE",
};
const unknownPortLock = {
  ...lock,
  id: 45,
  port_id: 999,
  code: "LOCK-UNKNOWN",
};
let failEndpoint = "";
let emptyLocks = false;
let invalidConfidence = false;
let inconsistentSection = false;
let inconsistentType = false;
let addPortDuringBuild = false;
let addedPort = false;
const latePort = {
  id: 35,
  code: "LATE",
  waterway_id: 1,
  available_languages: ["hu"],
};
const server = createServer((request, response) => {
  const url = new URL(request.url ?? "/", "http://localhost");
  response.setHeader("Content-Type", "application/json");
  if (url.pathname === "/api/v1/ports") {
    if (failEndpoint === url.pathname) {
      response.writeHead(503);
      response.end(JSON.stringify({ error: "unavailable" }));
      return;
    }
    const page = Number(url.searchParams.get("page") ?? 1);
    const matching = (addedPort ? [...ports, latePort] : ports).filter(
      (port) =>
        port.waterway_id === Number(url.searchParams.get("waterway_id")),
    );
    response.end(
      JSON.stringify({
        data: matching.slice(page - 1, page).map((port) => ({
          ...port,
          name: `Port <${port.code}>`,
          name_language: port.available_languages[0] ?? null,
          name_fallback: true,
          port_type: "public_port",
          country_code: "HU",
          is_active: true,
        })),
        meta: { page, has_more: page < matching.length },
      }),
    );
    if (
      addPortDuringBuild &&
      url.searchParams.get("waterway_id") === "2" &&
      page >= matching.length
    )
      addedPort = true;
    return;
  }
  const portMatch = /^\/api\/v1\/ports\/(\d+)$/.exec(url.pathname);
  if (portMatch) {
    const port = ports.find((item) => item.id === Number(portMatch[1]));
    if (!port || failEndpoint === "port-detail") {
      response.writeHead(503);
      response.end(JSON.stringify({ error: "unavailable" }));
      return;
    }
    response.end(
      JSON.stringify({
        data: {
          ...port,
          name: `Port <${port.code}>`,
          name_language: url.searchParams.get("lang"),
          name_fallback: false,
          port_type: "public_port",
          country_code: "HU",
          unlocode: null,
          river_km: null,
          is_active: true,
          berths: [],
          terminals: [],
          locks:
            port.id === 31
              ? [
                  {
                    ...lock,
                    name_fallback: url.searchParams.get("lang") !== "hu",
                  },
                  url.searchParams.get("lang") === "de"
                    ? {
                        ...germanLock,
                        name: "Deutsche Schleuse",
                        name_language: "de",
                        name_fallback: false,
                      }
                    : germanLock,
                ]
              : port.id === 33
                ? [
                    {
                      ...unnamedPortLock,
                      name_fallback: url.searchParams.get("lang") !== "hu",
                    },
                  ]
                : [],
        },
        meta: { total: 1 },
      }),
    );
    return;
  }
  if (url.pathname === "/api/v1/locks") {
    if (failEndpoint === url.pathname) {
      response.writeHead(503);
      response.end(JSON.stringify({ error: "unavailable" }));
      return;
    }
    const page = Number(url.searchParams.get("page") ?? 1);
    const locks = emptyLocks
      ? []
      : [
          lock,
          germanLock,
          unnamedPortLock,
          lakeLock,
          unknownPortLock,
          { ...lock, id: 46, code: "UNNAMED <lock>", available_languages: [] },
        ];
    response.end(
      JSON.stringify({
        data: locks.slice((page - 1) * 2, page * 2),
        meta: { page, total: locks.length, has_more: page * 2 < locks.length },
      }),
    );
    return;
  }
  if (url.pathname === "/api/v1/locks/41") {
    if (failEndpoint === "lock-detail") {
      response.writeHead(503);
      response.end(JSON.stringify({ error: "unavailable" }));
      return;
    }
    response.end(
      JSON.stringify({ data: { ...lock, statuses: [] }, meta: { total: 1 } }),
    );
    return;
  }
  if (url.pathname === "/api/v1/locks/42") {
    response.end(
      JSON.stringify({
        data: {
          ...germanLock,
          name: "Deutsche Schleuse",
          name_language: "de",
          name_fallback: false,
          statuses: [],
        },
        meta: { total: 1 },
      }),
    );
    return;
  }
  if (url.pathname === "/api/v1/locks/43") {
    response.end(
      JSON.stringify({
        data: { ...unnamedPortLock, statuses: [] },
        meta: { total: 1 },
      }),
    );
    return;
  }
  if (
    url.pathname === "/api/v1/locks/44" ||
    url.pathname === "/api/v1/locks/45"
  ) {
    const selected = url.pathname.endsWith("/44") ? lakeLock : unknownPortLock;
    response.end(
      JSON.stringify({
        data: { ...selected, statuses: [] },
        meta: { total: 1 },
      }),
    );
    return;
  }
  if (
    ["/api/v1/waterways", "/api/v1/river-sections", "/api/v1/basins"].includes(
      url.pathname,
    )
  ) {
    if (failEndpoint === url.pathname) {
      response.writeHead(503);
      response.end(JSON.stringify({ error: "unavailable" }));
      return;
    }
    const data =
      url.pathname === "/api/v1/waterways"
        ? [
            { id: 1, code: "DUNA" },
            { id: 2, code: "BALATON" },
          ]
        : url.pathname === "/api/v1/river-sections"
          ? [
              {
                id: 1,
                code:
                  inconsistentSection && url.searchParams.get("lang") === "en"
                    ? "CHANGED"
                    : "DUNA-1",
                waterway_id: 1,
                country_code: "HU",
                km_from: "1600.00",
                km_to: "1700.00",
                max_draft_m: null,
                name:
                  url.searchParams.get("lang") === "de"
                    ? " "
                    : `Section <${url.searchParams.get("lang")}>`,
                name_language: url.searchParams.get("lang"),
                name_fallback: false,
              },
              {
                id: 2,
                code: "LAKE-1",
                waterway_id: 2,
                country_code: "HU",
                km_from: "0",
                km_to: "1",
                max_draft_m: null,
                name: "Other",
                name_language: url.searchParams.get("lang"),
                name_fallback: false,
              },
            ]
          : [
              {
                id: 1,
                waterway_id: 1,
                name: "Danube location",
                name_fallback: false,
              },
              {
                id: 2,
                waterway_id: 2,
                name: "Balaton location",
                name_fallback: false,
              },
            ];
    response.end(
      JSON.stringify({
        data,
        meta: { page: 1, per_page: 200, total: 2, has_more: false },
      }),
    );
    return;
  }
  if (
    url.pathname === "/api/v1/vessel-types" ||
    url.pathname === "/api/v1/vessel-categories" ||
    url.pathname === "/api/v1/operators"
  ) {
    if (failEndpoint === url.pathname) {
      response.writeHead(503);
      response.end(JSON.stringify({ error: "unavailable" }));
      return;
    }
    const page = Number(url.searchParams.get("page") ?? 1);
    const lang = url.searchParams.get("lang");
    const isTypes = url.pathname.endsWith("vessel-types");
    const isCategories = url.pathname.endsWith("vessel-categories");
    const nameLanguage =
      page === 1
        ? lang
        : page === 2
          ? "en"
          : page === 3
            ? null
            : page === 4
              ? "<x&>"
              : "hu";
    const nameFallback = page > 2 || (page === 2 && lang !== "en");
    const data = isTypes
      ? [
          {
            code: page === 5 ? "" : page === 6 ? " type /+ " : `type-${page}`,
            category_code: "cat-1",
            name: `Type <${page}> ${lang}`,
            name_language: nameLanguage,
            name_fallback: page > 4 ? lang !== "hu" : nameFallback,
            is_self_propelled: !(
              inconsistentType &&
              page === 1 &&
              lang === "en"
            ),
            operating_area: "duna",
            un_code_28: null,
            ais_type_code: null,
            cargo_category: null,
          },
        ]
      : isCategories
        ? [
            {
              code: `cat-${page}`,
              sort_order: page,
              name: `Category <${page}> ${lang}`,
              name_language: nameLanguage,
              name_fallback: nameFallback,
            },
          ]
        : [
            {
              id: page,
              name: page === 5 ? " \t" : `Operator <${page}> ${lang}`,
              legal_name: `Legal <${page}>`,
              name_language: nameLanguage,
              name_fallback: nameFallback,
            },
          ];
    const totalPages = isTypes || isCategories ? 6 : lang === "en" ? 4 : 5;
    response.end(
      JSON.stringify({
        data,
        meta: {
          page,
          per_page: 1,
          total: totalPages,
          has_more: page < totalPages,
        },
      }),
    );
    return;
  }
  if (url.pathname === "/api/v1/ais-receivers") {
    if (failEndpoint === url.pathname) {
      response.writeHead(503);
      response.end(JSON.stringify({ error: "unavailable" }));
      return;
    }
    response.end(
      JSON.stringify({
        data: [
          {
            code: "bud01",
            name: "Budapest - bud01",
            status: "active",
            last_seen_at: "2026-12-29T03:17:39+00:00",
            latitude: 47.57512,
            longitude: 19.04679,
            position_offset_max_m: 500,
          },
        ],
        meta: { page: 1, per_page: 100, total: 1, has_more: false },
      }),
    );
    return;
  }
  if (url.pathname === "/api/v1/data-sources") {
    if (failEndpoint === url.pathname) {
      response.writeHead(503);
      response.end(JSON.stringify({ error: "unavailable" }));
      return;
    }
    const page = Number(url.searchParams.get("page") ?? 1);
    const sources = [
      {
        code: "own-ais-budapest",
        name: "Saját AIS-vevő (Budapest)",
        provider: "vessel-tracker",
        license_type: "own",
        license_ref: null,
        coverage_desc: "Budapest, a Duna belső szakasza",
        is_primary: true,
      },
      {
        code: "wikipedia",
        name: "Wikipédia & <forrás>",
        provider: "Wikimedia Foundation",
        license_type: "public",
        license_ref: "CC BY-SA 4.0",
        coverage_desc: "A Wikipédia szócikkei",
        is_primary: false,
      },
    ];
    response.end(
      JSON.stringify({
        data: sources.slice((page - 1) * 2, page * 2),
        meta: {
          page,
          per_page: 2,
          total: sources.length,
          has_more: page * 2 < sources.length,
        },
      }),
    );
    return;
  }
  if (url.pathname === "/api/v1/vessels") {
    const area = url.searchParams.get("area");
    const page = Number(url.searchParams.get("page") ?? 1);
    const items = vessels.filter((vessel) => vessel.operating_area === area);
    if (area === "duna")
      items.splice(1, 0, {
        ...items[0]!,
        id: 999,
        slug: "without-name",
        name: "NO <NAME>",
        available_languages: [],
      });
    const perPage = area === "duna" ? 4 : 2;
    response.end(
      JSON.stringify({
        data: items
          .slice((page - 1) * perPage, page * perPage)
          .map((vessel) => ({
            ...vessel,
            name_language:
              vessel.id === 998
                ? null
                : vessel.id === 999
                  ? "fr"
                  : [url.searchParams.get("lang"), "en", "hu", "de"].find(
                      (candidate) =>
                        vessel.available_languages.some(
                          (language) => language === candidate,
                        ),
                    ),
            name_fallback:
              vessel.id === 999 ||
              !vessel.available_languages.includes(
                url.searchParams.get("lang") as "hu" | "en" | "de",
              ),
            vessel_type_name: "Ship",
            vessel_type_name_language: "en",
            vessel_type_name_fallback: url.searchParams.get("lang") !== "en",
            vessel_category_code: "cat-1",
            vessel_category_name: "Category <1>",
            vessel_category_name_language: "en",
            vessel_category_name_fallback:
              url.searchParams.get("lang") !== "en",
            operator_name: "Operator",
            operator_name_translation: {
              requested: url.searchParams.get("lang"),
              used: "en",
              fallback: url.searchParams.get("lang") !== "en",
              missing: false,
            },
            status: "active",
            verification_level: "name_only",
            verification_source: "computed",
            mmsi_country_code: vessel.id === 1 ? "HU" : null,
            last_ais_received_at:
              vessel.id === 1
                ? "2026-01-05T10:30:00Z"
                : vessel.id === 2
                  ? "2026-01-04T08:15:00Z"
                  : null,
            last_position_ts: vessel.id === 1 ? "2026-01-05T10:30:00Z" : null,
            photo_count: vessel.id === 1 ? 1 : 0,
          })),
        meta: {
          total: items.length,
          page,
          per_page: perPage,
          has_more: page * perPage < items.length,
        },
      }),
    );
    return;
  }
  const match = /^\/api\/v1\/vessels\/(\d+)$/.exec(url.pathname);
  const vessel = vessels.find((item) => item.id === Number(match?.[1]));
  if (!vessel || failEndpoint === "detail") {
    response.writeHead(503);
    response.end(JSON.stringify({ error: "unavailable" }));
    return;
  }
  response.end(
    JSON.stringify({
      data: {
        ...vessel,
        name:
          vessel.id === 998
            ? vessel.name
            : `${vessel.name} ${url.searchParams.get("lang")}`,
        description:
          vessel.id === 1 ? "First <voyage>.\n\nSecond paragraph." : null,
        identifiers:
          vessel.id === 1
            ? [
                {
                  id: 1,
                  identifier_type: "national_reg_no",
                  value: "<registry>",
                  is_primary: true,
                  origin: "official",
                  source_name: "<registry office>",
                },
                {
                  id: 2,
                  identifier_type: "mmsi",
                  value: "243123456",
                  is_primary: false,
                  origin: "ais",
                },
              ]
            : [],
        photos:
          vessel.id === 1
            ? [
                {
                  id: 1,
                  position: 1,
                  source: "https://example.test/photo",
                  rights: "CC BY 4.0",
                  updated_at: "2026-01-01T12:00:00Z",
                },
              ]
            : [],
        vessel_type_code: vessel.id === 1 ? "type-2" : "missing-type",
        vessel_type_name: vessel.id === 1 ? "Type <2> en" : "Ship",
        vessel_category_code: vessel.id === 1 ? "cat-2" : "cat-1",
        vessel_category_name:
          vessel.id === 1 ? "Category <2> en" : "Category <1>",
        operator_id: vessel.id === 1 ? 2 : null,
        operator_name: vessel.id === 1 ? "Test operator" : null,
        operator_country_code: vessel.id === 1 ? "DE" : null,
        flag_country_code: "HU",
        mmsi_country_code: vessel.id === 1 ? "HU" : null,
        home_port_id: vessel.id === 1 ? 31 : vessel.id === 2 ? 33 : null,
        home_port_name: vessel.id === 2 ? null : "Kikötő",
        destination: "Free-text destination",
        destination_eta: vessel.id === 1 ? "2026-02-01T12:00:00Z" : null,
        destination_port_id: vessel.id === 1 ? 32 : vessel.id === 2 ? 33 : null,
        destination_port_name: vessel.id === 2 ? null : "Célkikötő neve",
        status: "active",
        verification_level: "name_only",
        verification_source: "stored_stale",
        is_passenger_certified: false,
        passenger_capacity: 0,
        has_toilet: vessel.id === 3 ? false : null,
        has_enclosed_deck: null,
        length_m: vessel.id === 1 ? "1250.50" : null,
        beam_m: vessel.id === 3 ? "0" : null,
        draught_max_m: vessel.id === 5 ? null : "2.50",
        draught_reference:
          vessel.id === 1 ? "RNW" : vessel.id === 3 ? "lake_operator" : null,
        draught_reference_text: vessel.id === 1 ? "Reference <data>" : null,
        build_year: vessel.id === 1 ? 1985 : null,
        power_kw: vessel.id === 3 ? null : 0,
        engine_description: vessel.id === 1 ? "2x1544 LE" : null,
        updated_at: "2026-01-01T12:00:00Z",
        is_self_propelled: vessel.id !== 3,
        location_text: "Danube, 1642 km, Szob–Budapest",
        location_parts: [
          {
            kind: "waterway",
            text: "Danube",
            translation: {
              requested: url.searchParams.get("lang"),
              used: "en",
              fallback: url.searchParams.get("lang") !== "en",
              missing: false,
            },
          },
          ...(vessel.id === 2
            ? []
            : [
                {
                  kind: "river_km",
                  text: vessel.id === 3 ? "0 km" : "1642 km",
                  translation: null,
                },
              ]),
          {
            kind: "section",
            text: "Szob–Budapest",
            translation: {
              requested: url.searchParams.get("lang"),
              used: "hu",
              fallback: url.searchParams.get("lang") !== "hu",
              missing: false,
            },
          },
          {
            kind: "basin",
            text: null,
            translation: {
              requested: url.searchParams.get("lang"),
              used: null,
              fallback: false,
              missing: true,
            },
          },
        ],
        ownership: [
          {
            operator_name: "Operator",
            operator_name_translation: {
              requested: url.searchParams.get("lang"),
              used: "en",
              fallback: url.searchParams.get("lang") !== "en",
              missing: false,
            },
            valid_from: "2000-01-01",
            valid_to: null,
          },
          {
            operator_name: null,
            operator_name_translation: {
              requested: url.searchParams.get("lang"),
              used: null,
              fallback: false,
              missing: true,
            },
            valid_from: "1990-01-01",
            valid_to: "1999-12-31",
          },
        ],
        origins:
          vessel.id === 3
            ? []
            : [
                ...(vessel.id === 1
                  ? [
                      {
                        field_name: "power_kw",
                        origin: "official",
                        is_current: true,
                        observed_at: "2026-01-03T12:00:00Z",
                        value_snapshot: "0",
                      },
                    ]
                  : []),
                {
                  field_name: "name",
                  origin: "ais",
                  is_current: false,
                  observed_at: "2026-01-01T12:00:00Z",
                  value_snapshot: "<source>",
                },
                {
                  field_name: "length_m",
                  origin: "ais",
                  is_current: true,
                  observed_at: "2026-01-01T12:00:00Z",
                  value_snapshot: "85.50",
                  confidence: invalidConfidence ? 1.5 : 0,
                },
                // **A NYERS AIS-MERES** (a `ais.5.length_m` alak ->
                // **a loader igy irja be** (a `load_measurement.py`)
                // -> **a "konvojmeret" felirat a MERETEK alatt
                // jelenik meg** (a technikai panel elejen) ->
                // **a fixture is ezt tartalmazza**.
                {
                  field_name: "ais.5.length_m",
                  origin: "ais",
                  is_current: true,
                  observed_at: "2026-01-01T12:00:00Z",
                  value_snapshot: "85.50",
                  confidence: 0,
                },
                {
                  field_name: "length_m",
                  origin: "operator_claimed",
                  is_current: true,
                  observed_at: "2026-01-02T12:00:00Z",
                  value_snapshot: vessel.id === 2 ? " 85.50 " : "87.00",
                  source_name: "<fleet>",
                  source_code: "<fleet-code>",
                  confidence: 1,
                },
                ...(vessel.id === 1
                  ? [
                      {
                        field_name: "operator_id",
                        origin: "official",
                        is_current: true,
                        observed_at: "2026-01-03T12:00:00Z",
                        value_snapshot: "2",
                        source_name: "<operator register>",
                      },
                      {
                        field_name: "operator_id",
                        origin: "editorial",
                        is_current: true,
                        observed_at: "2026-01-04T12:00:00Z",
                        value_snapshot: "3",
                        source_name: "<operator editor>",
                      },
                      {
                        field_name: "operator_name",
                        origin: "editorial",
                        is_current: true,
                        observed_at: "2026-01-05T12:00:00Z",
                        value_snapshot: "<name source>",
                      },
                      {
                        field_name: "destination_eta",
                        origin: "ais",
                        is_current: true,
                        observed_at: "2026-01-03T12:00:00Z",
                        value_snapshot: "2026-02-01T12:00:00Z",
                        source_name: "<eta ais>",
                      },
                      {
                        field_name: "destination_eta",
                        origin: "editorial",
                        is_current: true,
                        observed_at: "2026-01-04T12:00:00Z",
                        value_snapshot: "2026-02-02T12:00:00Z",
                        source_name: "<eta editor>",
                      },
                      // **A NYERS AIS CÉLADAT** (a `load_measurement.py`
                      // ilyen alakban írja) -> **a 2026-12-11-i döntés
                      // szerint a nyers AIS-blokkban SEM jelenik meg** ->
                      // **a teszt ezen ellenőrzi a szűrést**.
                      {
                        field_name: "ais.5.destination",
                        origin: "ais",
                        is_current: true,
                        observed_at: "2026-01-03T12:00:00Z",
                        value_snapshot: "<raw ais destination>",
                        source_name: "<raw ais destination source>",
                      },
                      {
                        field_name: "ais.5.eta_month",
                        origin: "ais",
                        is_current: true,
                        observed_at: "2026-01-03T12:00:00Z",
                        value_snapshot: "<raw ais eta month>",
                        source_name: "<raw ais eta source>",
                      },
                      ...[
                        "operating_area",
                        "vessel_type_code",
                        "status",
                        "is_passenger_certified",
                        "home_port_id",
                        "destination_port_id",
                        "flag_country_code",
                        "draught_reference",
                        "draught_reference_text",
                      ].map((field_name) => ({
                        field_name,
                        origin: "official",
                        is_current: true,
                        observed_at: "2026-01-03T12:00:00Z",
                        value_snapshot: `<${field_name} source>`,
                      })),
                    ]
                  : vessel.id === 2
                    ? [
                        {
                          field_name: "operator_id",
                          origin: "official",
                          is_current: true,
                          observed_at: "2026-01-03T12:00:00Z",
                          value_snapshot: null,
                          source_name: "<missing operator source>",
                        },
                        {
                          field_name: "destination_eta",
                          origin: "official",
                          is_current: true,
                          observed_at: "2026-01-03T12:00:00Z",
                          value_snapshot: null,
                          source_name: "<missing eta source>",
                        },
                        {
                          field_name: "home_port_id",
                          origin: "official",
                          is_current: true,
                          observed_at: "2026-01-03T12:00:00Z",
                          value_snapshot: "33",
                          source_name: "<port without name source>",
                        },
                        {
                          field_name: "draught_reference_text",
                          origin: "official",
                          is_current: true,
                          observed_at: "2026-01-03T12:00:00Z",
                          value_snapshot: "<hidden reference text source>",
                        },
                      ]
                    : []),
                ...(vessel.id === 2
                  ? [
                      {
                        field_name: "draught_max_m",
                        origin: "ais",
                        is_current: false,
                        observed_at: "2025-01-01T12:00:00Z",
                      },
                    ]
                  : []),
                {
                  field_name: "<unmapped>",
                  origin: "official",
                  is_current: true,
                  observed_at: "2026-01-02T12:00:00Z",
                  value_snapshot: null,
                  confidence: null,
                },
                ...(vessel.id === 5
                  ? [
                      {
                        field_name: "draught_reference",
                        origin: "official",
                        is_current: true,
                        observed_at: "2026-01-03T12:00:00Z",
                        value_snapshot: "<hidden reference source>",
                      },
                    ]
                  : []),
              ],
      },
      meta: {
        total: 1,
        translation_fallback: {
          vessel_type_name: {
            requested: url.searchParams.get("lang"),
            used: "en",
            fallback: url.searchParams.get("lang") !== "en",
            missing: false,
          },
          vessel_category_name: {
            requested: url.searchParams.get("lang"),
            used: "en",
            fallback: url.searchParams.get("lang") !== "en",
            missing: false,
          },
          operator_name: {
            requested: url.searchParams.get("lang"),
            used: null,
            fallback: false,
            missing: true,
          },
          home_port_name: {
            requested: url.searchParams.get("lang"),
            used: "hu",
            fallback: url.searchParams.get("lang") !== "hu",
            missing: false,
          },
          destination_port_name: {
            requested: url.searchParams.get("lang"),
            used: "hu",
            fallback: url.searchParams.get("lang") !== "hu",
            missing: false,
          },
        },
      },
    }),
  );
});
let apiBase = "";
let output = "";

beforeAll(async () => {
  output = await mkdtemp(join(tmpdir(), "vt-web-build-test-"));
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  if (!address || typeof address === "string")
    throw new Error("Missing test API port");
  apiBase = `http://127.0.0.1:${address.port}`;
});

afterAll(async () => {
  await new Promise<void>((resolve, reject) =>
    server.close((error) => (error ? reject(error) : resolve())),
  );
  if (output) await rm(output, { recursive: true, force: true });
});

/** **A belső linkek perjel-ellenőrzése** -> **a perjel nelkuli URL-re a
 *  web kontener nginx-e 301-et ad** -> **a default absolute redirect a
 *  `http://<host>/...` URL-t allitja be, A PORT NELKUL** -> **a
 *  Dockerben a kontener a 80-on hallgat, a Caddy proxy viszont a
 *  9443-on** -> **a link a 80-as portra ugrik es nem nyithato meg**
 *  -> **MINDEN belső linknek a zaro perjeles utvonalra kell
 *  mutatnia** (a `try_files` a `$uri/` direktoryumot is nezi ->
 *  **a perjeles URL redirect nelkul kiszolgal**). */
async function expectTrailingSlashedLinks(dir: string): Promise<void> {
  const files = (await readdir(dir, { recursive: true })).filter((name) =>
    name.endsWith(".html"),
  );
  const offenders: string[] = [];
  expect(files.length).toBeGreaterThan(0);
  for (const name of files) {
    const html = await readFile(join(dir, name), "utf8");
    for (const match of html.matchAll(/href="(\/[^"#?]*)"/g)) {
      const href = match[1]!;
      if (href === "/" || href.startsWith("/_astro/")) continue;
      if (href.includes(".")) continue;
      if (!href.endsWith("/")) offenders.push(`${name} -> ${href}`);
    }
  }
  expect(offenders).toEqual([]);
}

it("builds readable, safe, bounded type slugs with a code fallback", () => {
  expect(vesselTypeSlug("Szállodahajó", "ERI_8443")).toBe("szallodahajo");
  expect(vesselTypeSlug(" type /+ ", "X")).toBe("type");
  expect(vesselTypeSlug(undefined, "")).toBe("tipus");
  const slugs = [
    vesselTypeSlug(undefined, "ERI_8443"),
    vesselTypeSlug(undefined, "SOLAS_60"),
    vesselTypeSlug(undefined, "a/b"),
    vesselTypeSlug("a".repeat(1000), "X"),
  ];
  expect(slugs.slice(0, 3)).toEqual(["eri-8443", "solas-60", "a-b"]);
  for (const slug of slugs) {
    expect(slug).toMatch(/^[a-z0-9]+(?:-[a-z0-9]+)*$/);
    expect(slug.length).toBeLessThanOrEqual(80);
  }
});

it("builds localized catalogues and every detail page, failing on API errors", async () => {
  const env = {
    ...process.env,
    API_BASE_URL: apiBase,
    SITE_URL: "https://vessel.example",
    ASTRO_TELEMETRY_DISABLED: "1",
  };
  const buildArgs = ["build", "--outDir", output];
  addPortDuringBuild = true;
  await exec("./node_modules/.bin/astro", buildArgs, { env });
  addPortDuringBuild = false;
  addedPort = false;
  const manifest: unknown = JSON.parse(
    await readFile(join(output, "vessel-paths.json"), "utf8"),
  );
  const expectedPaths = vessels
    .filter((vessel) => vessel.operating_area === "duna")
    .flatMap((vessel) =>
      (vessel.id === 998 ? ["hu", "en", "de"] : vessel.available_languages).map(
        (lang) => ({
          id: vessel.id,
          slug: vessel.slug,
          area: vessel.operating_area,
          lang,
        }),
      ),
    );
  expect(manifest).toHaveLength(expectedPaths.length);
  expect(manifest).toEqual(expect.arrayContaining(expectedPaths));
  for (const language of ["hu", "en", "de"]) {
    const riverKm = {
      hu: "1\u00a0642 km",
      en: "1,642 km",
      de: "1.642 km",
    }[language];
    const expected = {
      hu: {
        missing: "Nincs adat",
        stale: "Az eltárolt szint eltér",
        technical: "Műszaki adatok",
        aisType: "AIS hajótípus",
        built: "Épült",
        passengerCapacity: "Befogadó képesség",
        passengerUnit: "fő",
        open: "Nincs lezárva",
        registry: "Nemzeti lajstromszám",
        certificates: "Engedélyek",
        length: "Hossz",
        beam: "Szélesség",
        draught: "Merülés",
        draughtReference: "Merülés referenciája",
        unknownReference: "Ismeretlen",
        lakeReference: "Üzemeltetői adat, balatoni referencia",
        aisDimensionWarning: "Az AIS-forrású méret konvojméretet is jelenthet.",
        missingOrigin: "Az adat aktuális eredete nincs megadva.",
        missingSource: "A pontos forrás nincs megadva.",
        fieldSources: "A mezők forrásai",
        operatorSources: "Az üzemeltetőkapcsolat forrásai",
        operatorLabel: "Üzemeltető",
        eta: "Várható érkezés",
        homePort: "Honos kikötő",
        destinationPort: "Célkikötő",
        flag: "Lobogó",
        typeSource: "A hajótípuskód forrásai",
        areaSource: "A vízterület forrásai",
        statusSource: "Az állapot forrásai",
        certificationSource: "A személyhajó-engedély forrásai",
        homePortSource: "A honos kikötő kapcsolatának forrásai",
        destinationPortSource: "A célkikötő kapcsolatának forrásai",
        draughtSource: "A merülési referencia forrásai",
        draughtTextSource: "A merülési referencia szövegének forrásai",
        confidence: "Forrás megbízhatósága",
        fallbackLanguage: "Más nyelven",
        translationMissing: "Nincs fordítás",
        recordUpdated: "Utolsó módosítás",
        role: "Szerep",
        certification: "Személyhajó-engedély",
        power: "Teljesítmény",
        selfPropelled: "Önjáró",
        notSelfPropelled: "Nem önjáró",
        noSource: "Forrás nélkül",
        editorial: "Szerkesztői adat",
        aisMeasurement: "AIS szerint",
        vesselName: "Hajónév",
        typeLabel: "Típus",
        identifierLabel: "ENI azonosító",
        country: "Ország",
        hungary: "Magyarország",
        search:
          "Keresés hajónévre vagy pontos azonosítóra (MMSI, ENI, IMO, hívójel)",
        lastAisDate: "AIS frissítés",
        print: "Adatlap nyomtatása / mentése PDF-ként",
        date1980: "1980. jan. 1.",
        date2000: "2000. jan. 1.",
        date2022: "2022. jan. 1.",
        date2099: "2099. jan. 1.",
        formattedLength: "1\u00a0250,50 m",
        formattedDraught: "2,50 m",
        operatorCountry: "Üzemeltető országa",
        germanCountry: "Németország (DE)",
        flagCountry: "Magyarország (HU)",
        languages: "Nyelvek",
      },
      en: {
        missing: "No data",
        stale: "Stored verification differs",
        technical: "Technical details",
        aisType: "AIS vessel type",
        built: "Built",
        passengerCapacity: "Passenger capacity",
        passengerUnit: "persons",
        open: "Not closed",
        registry: "National registration number",
        certificates: "Certificates",
        length: "Length",
        beam: "Beam",
        draught: "Draught",
        draughtReference: "Draught reference",
        unknownReference: "Unknown",
        lakeReference: "Operator-provided lake reference",
        aisDimensionWarning: "An AIS-derived dimension may describe a convoy.",
        missingOrigin: "The current origin of this value is not recorded.",
        missingSource: "The specific source is not recorded.",
        fieldSources: "Field sources",
        operatorSources: "Sources for the operator relationship",
        operatorLabel: "Operator",
        eta: "Estimated arrival",
        homePort: "Home port",
        destinationPort: "Destination port",
        flag: "Flag",
        typeSource: "Sources for the vessel type code",
        areaSource: "Sources for the waterway area",
        statusSource: "Sources for the status",
        certificationSource: "Sources for passenger certification",
        homePortSource: "Sources for the home port relationship",
        destinationPortSource: "Sources for the destination port relationship",
        draughtSource: "Sources for the draught reference",
        draughtTextSource: "Sources for the draught reference text",
        confidence: "Source confidence",
        fallbackLanguage: "Other language",
        translationMissing: "Translation unavailable",
        recordUpdated: "Last updated",
        role: "Role",
        certification: "Passenger certificate",
        power: "Power",
        selfPropelled: "Self-propelled",
        notSelfPropelled: "Not self-propelled",
        noSource: "No source",
        editorial: "Editorial",
        aisMeasurement: "According to AIS",
        vesselName: "Vessel name",
        typeLabel: "Type",
        identifierLabel: "ENI identifier",
        country: "Country",
        hungary: "Hungary",
        search:
          "Search by vessel name or exact identifier (MMSI, ENI, IMO, call sign)",
        lastAisDate: "AIS update",
        print: "Print / save as PDF",
        date1980: "1 Jan 1980",
        date2000: "1 Jan 2000",
        date2022: "1 Jan 2022",
        date2099: "1 Jan 2099",
        formattedLength: "1,250.50 m",
        formattedDraught: "2.50 m",
        operatorCountry: "Operator country",
        germanCountry: "Germany (DE)",
        flagCountry: "Hungary (HU)",
        languages: "Languages",
      },
      de: {
        missing: "Keine Daten",
        stale: "Gespeicherte Bewertung abweichend",
        technical: "Technische Daten",
        aisType: "AIS-Schiffstyp",
        built: "Gebaut",
        passengerCapacity: "Fahrgastkapazität",
        passengerUnit: "Pers.",
        open: "Nicht abgeschlossen",
        registry: "Nationale Registernummer",
        certificates: "Bescheinigungen",
        length: "Länge",
        beam: "Breite",
        draught: "Tiefgang",
        draughtReference: "Tiefgangsbezug",
        unknownReference: "Unbekannt",
        lakeReference: "Betreiberangabe, Balaton-Bezug",
        aisDimensionWarning:
          "Eine aus AIS stammende Abmessung kann sich auf einen Schiffsverband beziehen.",
        missingOrigin: "Die aktuelle Herkunft dieses Wertes ist nicht erfasst.",
        missingSource: "Die genaue Quelle ist nicht erfasst.",
        fieldSources: "Feldquellen",
        operatorSources: "Quellen der Betreiberzuordnung",
        operatorLabel: "Betreiber",
        eta: "Voraussichtliche Ankunft",
        homePort: "Heimathafen",
        destinationPort: "Zielhafen",
        flag: "Flagge",
        typeSource: "Quellen des Schiffstypcodes",
        areaSource: "Quellen des Fahrtgebiets",
        statusSource: "Quellen des Status",
        certificationSource: "Quellen der Fahrgastzulassung",
        homePortSource: "Quellen der Heimathafenzuordnung",
        destinationPortSource: "Quellen der Zielhafenzuordnung",
        draughtSource: "Quellen des Tiefgangsbezugs",
        draughtTextSource: "Quellen des Tiefgangsbezugstextes",
        confidence: "Vertrauen in die Quelle",
        fallbackLanguage: "Andere Sprache",
        translationMissing: "Übersetzung nicht verfügbar",
        recordUpdated: "Letzte Änderung",
        role: "Rolle",
        certification: "Fahrgastzulassung",
        power: "Leistung",
        selfPropelled: "Selbstfahrend",
        notSelfPropelled: "Nicht selbstfahrend",
        noSource: "Keine Quelle",
        editorial: "Redaktionelle Angabe",
        aisMeasurement: "Laut AIS",
        vesselName: "Schiffsname",
        typeLabel: "Typ",
        identifierLabel: "ENI-Kennung",
        country: "Land",
        hungary: "Ungarn",
        search:
          "Suche nach Schiffsnamen oder genauer Kennung (MMSI, ENI, IMO, Rufzeichen)",
        lastAisDate: "AIS-Aktualisierung",
        print: "Datenblatt drucken / als PDF speichern",
        date1980: "1. Jan. 1980",
        date2000: "1. Jan. 2000",
        date2022: "1. Jan. 2022",
        date2099: "1. Jan. 2099",
        formattedLength: "1.250,50 m",
        formattedDraught: "2,50 m",
        operatorCountry: "Land des Betreibers",
        germanCountry: "Deutschland (DE)",
        flagCountry: "Ungarn (HU)",
        languages: "Sprachen",
      },
    }[language]!;
    for (const area of ["duna"]) {
      const searchPage = await readFile(
        join(output, `${language}/${area}/kereses/index.html`),
        "utf8",
      );
      expect(searchPage).toContain(
        `class="languages" aria-label="${expected.languages}"`,
      );
      expect(searchPage).toContain('class="site-header__banner"');
      expect(searchPage).toContain('class="global-search"');
      const html = await readFile(
        join(output, `${language}/${area}/hajok/index.html`),
        "utf8",
      );
      expect(html).toContain('id="clear-filters"');
      expect(html).not.toContain('<select name="status">');
      expect(html).not.toContain("dunaihajok.hu /");
      expect(html).toContain("<thead>");
      expect(html).toContain('<th scope="col" aria-sort="ascending">');
      expect(html).toContain(
        `<th scope="col">${expected.identifierLabel}</th>`,
      );
      expect(html).toContain(`<th scope="col">${expected.country}</th>`);
      for (const [key, label] of [
        ["name", expected.vesselName],
        ["type", expected.typeLabel],
        ["operator", expected.operatorLabel],
        ["updated_at", expected.lastAisDate],
      ] as const) {
        expect(html).toContain(`data-sort-key="${key}"`);
        expect(html).toContain(label);
      }
      expect(html).not.toContain('<select name="sort">');
      expect(html).not.toContain('<select name="order">');
      expect(html.match(/class="sort-button"/g)).toHaveLength(4);
      expect(html).toContain(expected.search);
      expect(html.match(/class="vessel-flag"/g)).toHaveLength(1);
      expect(html).toContain(`aria-label="${expected.hungary}"`);
      expect(html).toContain("🇭🇺");
      expect(html).toContain('<span lang="en"> Operator </span>');
      const operatorCell = html.match(
        /<td>\s*<span lang="en"> Operator <\/span>(.*?)<\/td>/,
      );
      expect(operatorCell).not.toBeNull();
      expect(operatorCell![1].trim()).toBe(
        language === "en" ? "" : `· ${expected.fallbackLanguage}: EN`,
      );
      expect(html).not.toContain('<span lang="en"> Ship </span>');
      expect(html).toContain(
        `<option value="type-1"> Type &lt;1&gt; ${language} </option>`,
      );
      expect(html).toContain(
        `<option value="type-2"> Type &lt;2&gt; ${language}${language === "en" ? "" : ` · ${expected.fallbackLanguage}: EN`} </option>`,
      );
      expect(html).toContain(
        `<option value="2"> Operator &lt;2&gt; ${language}${language === "en" ? "" : ` · ${expected.fallbackLanguage}: EN`} </option>`,
      );
      expect(html).toContain(
        `<option value="type-3"> Type &lt;3&gt; ${language} · ${expected.translationMissing} </option>`,
      );
      expect(html).toContain(
        `<option value="3"> Operator &lt;3&gt; ${language} · ${expected.translationMissing} </option>`,
      );
      expect(html).toContain(
        `<option value="type-4"> Type &lt;4&gt; ${language} · ${expected.fallbackLanguage}: &lt;X&amp;&gt; </option>`,
      );
      expect(html).not.toContain('name="verification"');
      expect(html).not.toContain('name="moving"');
      expect(html).not.toContain('id="advanced-filters"');
      expect(html).not.toContain('<option value="scrapped">');
      expect(html).not.toContain('<option value="ais_partial">');
      const vessel = vessels.find((item) => item.operating_area === area)!;
      const linkLanguage = vessel.available_languages.includes(language)
        ? language
        : vessel.available_languages[0];
      expect(html).toContain(`href="/${linkLanguage}/hajos/${vessel.slug}/"`);
      if (area === "duna") {
        const unavailable = {
          hu: "Adatlap nem érhető el: nincs név támogatott nyelven.",
          en: "Detail unavailable: no name in a supported language.",
          de: "Detailseite nicht verfügbar: kein Name in einer unterstützten Sprache.",
        }[language];
        const fallback = {
          hu: "Más nyelven",
          en: "Other language",
          de: "Andere Sprache",
        }[language];
        expect(html).toMatch(/<span lang="fr">\s*NO &lt;NAME&gt;\s*<\/span>/);
        expect(html).toContain(`${fallback}: FR`);
        expect(html).toContain(unavailable);
        expect(html).not.toContain("/hajos/without-name/");
        expect(html).toContain(`href="/${language}/hajos/243123456/"`);
        if (language === "de")
          expect(html).toContain('href="/en/hajos/duna-two/"');
      }
      expect(html).toContain(`<html lang="${language}">`);
      expect(html).toContain(
        `class="languages" aria-label="${expected.languages}"`,
      );
      expect(html).toContain(
        `<link rel="canonical" href="https://vessel.example/${language}/${area}/hajok/">`,
      );
      for (const alternateLanguage of ["hu", "en", "de"]) {
        expect(html).toContain(
          `<link rel="alternate" hreflang="${alternateLanguage}" href="https://vessel.example/${alternateLanguage}/${area}/hajok/">`,
        );
      }
      expect(html).toContain(
        `<link rel="alternate" hreflang="x-default" href="https://vessel.example/hu/${area}/hajok/">`,
      );
    }
    for (const vessel of vessels.filter(
      (item) =>
        item.operating_area === "duna" &&
        item.available_languages.includes(language),
    )) {
      const html = await readFile(
        join(output, `${language}/hajos/${vessel.slug}/index.html`),
        "utf8",
      );
      expect(html).toContain(`<html lang="${language}">`);
      expect(html).toContain(
        `class="languages" aria-label="${expected.languages}"`,
      );
      expect(html).toContain(
        `<link rel="canonical" href="https://vessel.example/${language}/hajos/${vessel.slug}/">`,
      );
      for (const alternateLanguage of vessel.available_languages) {
        expect(html).toContain(
          `<link rel="alternate" hreflang="${alternateLanguage}" href="https://vessel.example/${alternateLanguage}/hajos/${vessel.slug}/">`,
        );
      }
      expect(html).toContain(
        `<link rel="alternate" hreflang="x-default" href="https://vessel.example/${vessel.available_languages[0]}/hajos/${vessel.slug}/">`,
      );
      expect(html).toContain('<script type="application/ld+json">');
      expect(html).not.toContain("dunaihajok.hu /");
      const identifiersList = html.match(
        /<dl class="vessel-identifiers"[^>]*>([\s\S]*?)<\/dl>/,
      )?.[1];
      expect(html).toContain(`aria-label="${expected.hungary}"`);
      expect(html).toContain("🇭🇺");
      if (vessel.id === 1) {
        expect(identifiersList).toContain("&lt;registry&gt;");
        expect(identifiersList).not.toContain("&lt;registry office&gt;");
        expect(identifiersList).toContain("243123456");
        expect(identifiersList).not.toContain("vessel-flag");
        expect(html).toMatch(
          /<p>First &lt;voyage&gt;\.<\/p>\s*<p>Second paragraph\.<\/p>/,
        );
        expect(html.indexOf('class="vessel-hero__media"')).toBeLessThan(
          html.indexOf('class="vessel-facts"'),
        );
        expect(html.indexOf('class="vessel-history"')).toBeLessThan(
          html.indexOf('class="vessel-technical"'),
        );
      } else {
        expect(identifiersList).toBeUndefined();
        expect(html).not.toContain('class="vessel-history"');
      }
      expect(html.indexOf('class="vessel-technical"')).toBeLessThan(
        html.indexOf('class="detail-panel vessel-ais"'),
      );
      expect(html).toContain('"@type":"Vehicle"');
      expect(html).toContain(
        `"url":"https://vessel.example/${language}/hajos/${vessel.slug}/"`,
      );
      expect(html).toContain(
        `${vessel.name.replace("<ship>", "&lt;ship&gt;")} ${language}`,
      );
      expect(html).toContain(
        `href="/${language}/${vessel.operating_area}/hajok/"`,
      );
      expect(html).toContain('data-detail-lang="');
      expect(html).toContain('<script type="module"');
      expect(html).not.toContain(expected.fieldSources);
      expect(html).not.toContain("field-origins");
      expect(html).not.toContain("data-print");
      expect(html).toContain('id="correction-form"');
      expect(html.indexOf('id="correction-form"')).toBeGreaterThan(
        html.indexOf('class="detail-panel vessel-ais"'),
      );
      // **A kep forrasmezojenek a `pattern`-je ep marad** (a sima HTML-
      // attributumbol az Astro a `\S`-t `S`-re forditotta -> a mezo egy
      // nagy S-t kovetelt, a "teszt2" nem ment at).
      expect(html).toMatch(
        /<input[^>]*id="correction-photo-source"[^>]*pattern="\.\*\\S\.\*"/,
      );
      expect(html).not.toContain('name="length_m"');
      expect(html).not.toContain("additional-details");
      expect(html).not.toContain(`<dt>${expected.recordUpdated}</dt>`);
      expect(html).not.toContain(`<dt>${expected.operatorCountry}</dt>`);
      expect(html).not.toContain(`<dt>${expected.flag}</dt>`);
      expect(html).not.toContain(`<dt>${expected.role}</dt>`);
      expect(html).not.toContain(`<dt>${expected.certification}</dt>`);
      expect(html).not.toContain(expected.stale);
      // **A HELY ES A POZICIO A PANELBEN MARAD.**
      const location = html.match(
        /<span lang="en">\s*Danube\s*<\/span>([\s\S]*?)<span lang="hu">\s*Szob–Budapest\s*<\/span>([\s\S]*?)<\/dd>/,
      );
      expect(location).not.toBeNull();
      if (vessel.id === 2) expect(location![1]).not.toContain("km");
      else expect(location![1]).toContain(vessel.id === 3 ? "0 km" : riverKm);
      const technicalPanel = html.match(
        /<section class="vessel-technical"[\s\S]*?(?=<section class="detail-panel vessel-ais")/,
      )?.[0];
      expect(technicalPanel).toContain(expected.technical);
      expect(technicalPanel).not.toContain("<details");
      const cell = (label: string) =>
        technicalPanel?.match(
          new RegExp(`<dt>${label}</dt>\\s*<dd[^>]*>([\\s\\S]*?)</dd>`),
        )?.[1];
      expect(cell(expected.passengerCapacity)).toContain(
        `0 ${expected.passengerUnit}`,
      );
      expect(cell(expected.power)).toContain("0 kW");
      expect(cell(expected.aisType)).toBeDefined();
      expect(cell(expected.beam)).toBeUndefined();
      expect(cell(expected.draught)).toContain(expected.formattedDraught);
      if (vessel.id === 1) {
        expect(cell(expected.built)).toContain("1985");
        expect(cell(expected.operatorLabel)).toContain("Test operator");
        expect(cell(expected.homePort)).toContain("Kikötő");
        expect(cell(expected.draughtReference)).toContain("RNW");
        expect(technicalPanel).toContain("2x1544 LE");
        expect(cell(expected.length)).toContain(expected.formattedLength);
        expect(cell(expected.length)).not.toContain("87.00");
        expect(technicalPanel).not.toContain("&lt;fleet&gt;");
        expect(html).toContain(`href="/${language}/uzemeltetok/2/"`);
      } else {
        expect(cell(expected.operatorLabel)).toBeUndefined();
        expect(cell(expected.length)).toBeUndefined();
        expect(cell(expected.draughtReference)).toBeUndefined();
        expect(html).not.toContain("?operator=");
      }
      expect(html).not.toContain(expected.aisDimensionWarning);
      expect(html).not.toContain(expected.noSource);
      expect(html).not.toContain(expected.certificates);
    }
  }
  await expect(
    readFile(join(output, "en/balaton/hajok/index.html"), "utf8"),
  ).rejects.toThrow();
  await expect(
    readFile(join(output, "hu/hajos/balaton-one/index.html"), "utf8"),
  ).rejects.toThrow();
  const vesselWithPort = await readFile(
    join(output, "de/hajos/duna-one/index.html"),
    "utf8",
  );
  expect(vesselWithPort).not.toContain('href="/hu/kikotok/p-31/"');
  // **A CELALLOMAS NEM JELENIK MEG A HAJOADATLAPON** (a
  // 2026-12-08-i keres) -> **a szabad szoveges celallomas sem**.
  expect(vesselWithPort).not.toContain("Free-text destination");
  expect(vesselWithPort).not.toContain('href="/hu/kikotok/p-32/"');
  const vesselWithoutPortPage = await readFile(
    join(output, "hu/hajos/duna-two/index.html"),
    "utf8",
  );
  // **A FORRÁSOK EGY PANELBEN** (a 2026-12-13-i adatlap-egyszerusites)
  // -> **a "További mezők forrásai" és a "Bevezető adatok forrásai"
  // panel osszekapcsolodott** -> **a per-mezo "nincs megadva"
  // jelzes kiesett**.
  expect(vesselWithoutPortPage).not.toContain("A vízterület forrásai:");
  expect(vesselWithoutPortPage).not.toContain("A mezők forrásai");
  expect(vesselWithoutPortPage).not.toContain('href="/hu/kikotok/p-33/"');
  // **A CELALLOMAS / CELKIKOTO NEM JELENIK MEG A HAJOADATLAPON**
  // (a 2026-12-08-i keres) -> **a teszt azt ellenorzi, hogy a
  // megfelelo <dt> CIMEK HIANYOZNAK**.
  expect(vesselWithoutPortPage).not.toContain("<dt>Célkikötő</dt>");
  expect(vesselWithoutPortPage).not.toContain("<dt>Célállomás</dt>");
  expect(vesselWithoutPortPage).not.toContain(
    "A célkikötő kapcsolatának forrásai: Az adat aktuális eredete nincs megadva.",
  );
  // **NINCS UZEMELTETO** -> **a sor kiesik** -> **a cella nincs a
  // lapon**.
  expect(vesselWithoutPortPage).not.toContain("<dt>Üzemeltető</dt>");
  expect(vesselWithoutPortPage).not.toContain('href="/hu/zsilipek/z-43/"');
  expect(vesselWithPort).not.toContain('href="/hu/zsilipek/z-41/"');
  expect(vesselWithPort).not.toContain("Magyar zsilip");
  expect(vesselWithPort).not.toContain('href="/de/zsilipek/z-42/"');
  await expect(
    readFile(join(output, "en/hajos/balaton-one/index.html"), "utf8"),
  ).rejects.toThrow();
  const rootLanding = await readFile(join(output, "index.html"), "utf8");
  expect(rootLanding).toContain('http-equiv="refresh"');
  expect(rootLanding).toContain("url=/hu/");
  expect(rootLanding).toContain(
    '<link rel="canonical" href="https://vessel.example/hu/">',
  );
  for (const language of ["hu", "en", "de"]) {
    const home = await readFile(join(output, `${language}/index.html`), "utf8");
    expect(home).toContain(`<html lang="${language}">`);
    expect(home).toContain(
      `<link rel="canonical" href="https://vessel.example/${language}/">`,
    );
    expect(home).toContain(
      'hreflang="x-default" href="https://vessel.example/hu/"',
    );
    expect(home).toContain('"@type":"CollectionPage"');
    expect(home).toContain('"@type":"ItemList"');
    expect(home).toContain(`href="/${language}/duna/hajok/"`);
    expect(home).toContain('class="catalog-cta"');
    expect(home).not.toContain('class="info-links"');
    expect(home).not.toContain(`href="/${language}/uzemeltetok/"`);
    expect(home).not.toContain("Nincs adat");
    expect(home).not.toContain("No data");
    expect(home).not.toContain("Keine Daten");
  }
  const homeHu = await readFile(join(output, "hu/index.html"), "utf8");
  expect(homeHu).toContain("Hajók a Dunán, nemrég észlelve");
  expect(homeHu).toContain("Nemrég észlelt hajók");
  expect(homeHu).toContain("4 hajó a katalógusban");
  expect(homeHu).toContain('href="/hu/hajos/duna-one/"');
  expect(homeHu).toContain("/api/v1/vessels/1/photos/1?v=");
  expect(homeHu).toContain("1985");
  expect(homeHu).toContain("1\u00a0250,50 m");
  expect(homeHu).toContain("First &lt;voyage&gt;.");
  expect(homeHu).toContain('datetime="2026-01-05T10:30:00Z"');
  expect(homeHu).toContain('href="/hu/"');
  expect(homeHu).not.toContain("/hajos/without-name/");
  const homeEn = await readFile(join(output, "en/index.html"), "utf8");
  expect(homeEn).toContain("Vessels on the Danube, recently observed");
  expect(homeEn).toContain("Recently observed vessels");
  const homeDe = await readFile(join(output, "de/index.html"), "utf8");
  expect(homeDe).toContain("Schiffe auf der Donau, zuletzt erfasst");
  const notFound = await readFile(join(output, "404.html"), "utf8");
  expect(notFound).toContain("Az oldal nem található");
  expect(notFound).toContain('href="/hu/duna/hajok/"');
  expect(notFound).toContain('href="/hu/duna/kereses/"');
  expect(notFound).toContain('name="robots" content="noindex"');
  // **A FAVICON** -> **a `public/` mappabol a dist gyokerebe masolodik** ->
  // **a katalogus oldal es a 404 is `<link rel="icon">`-nal hivatkozik ra**.
  expect(await readFile(join(output, "favicon.svg"), "utf8")).toContain(
    'viewBox="0 0 64 64"',
  );
  expect((await readFile(join(output, "favicon.ico"))).subarray(0, 4)).toEqual(
    Buffer.from([0, 0, 1, 0]),
  );
  const catalogHu = await readFile(
    join(output, "hu/duna/hajok/index.html"),
    "utf8",
  );
  for (const html of [catalogHu, notFound]) {
    expect(html).toContain('rel="icon" href="/favicon.svg"');
    expect(html).toContain('rel="icon" href="/favicon.ico"');
  }
  const sitemapIndex = await readFile(join(output, "sitemap.xml"), "utf8");
  expect(sitemapIndex).toContain("https://vessel.example/sitemap-1.xml");
  const sitemap = await readFile(join(output, "sitemap-1.xml"), "utf8");
  expect(sitemap).toContain("<loc>https://vessel.example/hu/</loc>");
  expect(sitemap).toContain("<loc>https://vessel.example/en/</loc>");
  expect(sitemap).toContain("<loc>https://vessel.example/de/</loc>");
  expect(sitemap).toContain(
    'hreflang="x-default" href="https://vessel.example/hu/"',
  );
  expect(sitemap).not.toContain("<loc>https://vessel.example/</loc>");
  expect(sitemap).toContain("https://vessel.example/hu/hajos/243123456/");
  expect(sitemap).not.toContain("/hajos/without-name/");
  expect(sitemap).not.toContain("https://vessel.example/hu/hajos/balaton-one/");
  expect(sitemap).not.toContain("https://vessel.example/en/hajos/balaton-one/");
  expect(sitemap).toContain('hreflang="hu"');
  expect(sitemap).toContain('hreflang="x-default"');
  expect(sitemap).toContain("https://vessel.example/hu/cikkek/");
  expect(sitemap).toContain("https://vessel.example/en/cikkek/");
  expect(sitemap).toContain("https://vessel.example/de/cikkek/");
  expect(sitemap).toContain("https://vessel.example/hu/uzemeltetok/");
  expect(sitemap).toContain("https://vessel.example/de/uzemeltetok/5/");
  expect(sitemap).toContain("https://vessel.example/en/uzemeltetok/4/");
  expect(sitemap).not.toContain("https://vessel.example/en/uzemeltetok/5/");
  const portDetail = await readFile(
    join(output, "de/kikotok/p-31/index.html"),
    "utf8",
  );
  expect(portDetail).toContain("Port &lt;BUD-1&gt;");
  expect(portDetail).toContain('class="site-header__banner"');
  expect(portDetail).not.toContain('role="search"');
  expect(portDetail).toContain("https://vessel.example/de/kikotok/p-31/");
  expect(portDetail).toMatch(
    /href="\/hu\/zsilipek\/z-41\/" lang="hu">\s*Magyar zsilip\s*<\/a>\s* · Andere Sprache: HU/,
  );
  const lockDetail = await readFile(
    join(output, "hu/zsilipek/z-41/index.html"),
    "utf8",
  );
  expect(lockDetail).toContain("Magyar zsilip");
  expect(lockDetail).toContain('href="/hu/zsilipek/"');
  for (const lang of ["hu", "en", "de"]) {
    for (const area of ["duna"]) {
      const catalog = await readFile(
        join(output, `${lang}/${area}/hajok/index.html`),
        "utf8",
      );
      // **A GYORSLINKEK MEGSZUNTENEK A KATALOGUS OLDAL TARTALMABOL**
      // (a 2026-12-08-i és 2026-12-27-i keres) -> **a katalógus <main>
      // tartalma fultiszta marad**. A közös fejlécmenü (SiteMenu) viszont
      // minden nyilvános oldal közös navigációja, ezért azok a linkek a
      // <header>-ben ott vannak.
      const catalogMain = catalog.slice(
        catalog.indexOf("<main"),
        catalog.indexOf("</main>"),
      );
      expect(catalogMain).not.toContain(`href="/${lang}/zsilipek/"`);
      expect(catalogMain).not.toContain(`href="/${lang}/cikkek/"`);
      expect(catalogMain).not.toContain(`href="/${lang}/uzemeltetok/"`);
      expect(catalog).not.toContain(`href="/${lang}/uzemeltetok/"`);
    }
    const list = await readFile(
      join(output, `${lang}/zsilipek/index.html`),
      "utf8",
    );
    expect(list).not.toContain('name="robots" content="noindex"');
    expect(list).toContain('name="robots" content="index, follow');
    expect(list).toContain(
      `<link rel="canonical" href="https://vessel.example/${lang}/zsilipek/">`,
    );
    expect(list).toContain(
      `<link rel="alternate" hreflang="x-default" href="https://vessel.example/hu/zsilipek/">`,
    );
    expect(list).toContain('href="/hu/zsilipek/z-41/" lang="hu"');
    expect(list).toContain('href="/de/zsilipek/z-42/" lang="de"');
    expect(list).toContain("Deutsche Schleuse");
    expect(list).toContain("UNNAMED &lt;lock&gt;");
    expect(list).not.toContain("/zsilipek/z-46/");
    expect(list).not.toContain("/zsilipek/z-44/");
    expect(list).not.toContain("/zsilipek/z-45/");
    expect(list.match(/href="\/hu\/zsilipek\/z-41\/"/g)).toHaveLength(1);
    expect(sitemap).toContain(`https://vessel.example/${lang}/zsilipek/</loc>`);
    for (const section of [
      "about",
      "ais-vevo",
      "forrasok",
      "visszajelzes",
      "hajotipusok",
      "kikotok",
      "szakaszok",
    ]) {
      expect(sitemap).toContain(
        `https://vessel.example/${lang}/${section}/</loc>`,
      );
    }
  }
  expect(lockDetail).toContain('href="/hu/kikotok/p-31/"');
  expect(lockDetail).toContain('class="site-header__banner"');
  expect(lockDetail).not.toContain('role="search"');
  const liveDetail = await readFile(
    join(output, "hu/hajoadatlap/index.html"),
    "utf8",
  );
  expect(liveDetail).toContain('id="dynamic-vessel"');
  expect(liveDetail).toContain('name="robots" content="noindex, nofollow"');
  await expect(
    readFile(join(output, "hu/zsilipek/z-44/index.html")),
  ).rejects.toThrow();
  await expect(
    readFile(join(output, "hu/zsilipek/z-45/index.html")),
  ).rejects.toThrow();
  for (const lang of ["hu", "en", "de"]) {
    const redirectPage = await readFile(
      join(output, `${lang}/kereses/index.html`),
      "utf8",
    );
    expect(redirectPage).toContain("<noscript>");
    expect(redirectPage).toContain('class="global-search"');
    for (const section of [
      "about",
      "ais-vevo",
      "cikkek",
      "forrasok",
      "kikotok",
      "hajotipusok",
      "uzemeltetok",
      "visszajelzes",
      "zsilipek",
    ]) {
      const contentPage = await readFile(
        join(output, `${lang}/${section}/index.html`),
        "utf8",
      );
      expect(contentPage).toContain('class="site-header__banner"');
      expect(contentPage).not.toContain('role="search"');
      expect(contentPage).not.toContain('name="area" required');
    }
    const sourcesPage = await readFile(
      join(output, `${lang}/forrasok/index.html`),
      "utf8",
    );
    expect(sourcesPage).toContain(`href="/${lang}/ais-vevo/"`);
    const aisPage = await readFile(
      join(output, `${lang}/ais-vevo/index.html`),
      "utf8",
    );
    expect(aisPage).toContain("bud01");
    const feedbackPage = await readFile(
      join(output, `${lang}/visszajelzes/index.html`),
      "utf8",
    );
    expect(feedbackPage).toContain('id="feedback-form"');
    expect(feedbackPage).toContain('id="feedback-body"');
  }
  const sourcesHu = await readFile(
    join(output, "hu/forrasok/index.html"),
    "utf8",
  );
  expect(sourcesHu).toContain("Adatforrások");
  expect(sourcesHu).toContain("Saját AIS-vevő (Budapest)");
  expect(sourcesHu).toContain("Elsődleges forrás");
  expect(sourcesHu).toContain("Wikipédia &amp; &lt;forrás&gt;");
  expect(sourcesHu).toContain("CC BY-SA 4.0");
  const aisHu = await readFile(join(output, "hu/ais-vevo/index.html"), "utf8");
  expect(aisHu).toContain("AIS vevő");
  expect(aisHu).toContain(
    "Forrás: saját AIS vevőhálózat, Budapest - bud01, {időpont}",
  );
  expect(aisHu).toContain("Utolsó betöltés");
  expect(aisHu).toContain("GPS-koordináta (közelítő)");
  expect(aisHu).toContain("47.57512, 19.04679");
  expect(aisHu).toContain("kb. 500 méteres véletlenszerű eltolással");
  expect(aisHu).toContain(
    '<link rel="canonical" href="https://vessel.example/hu/ais-vevo/">',
  );
  expect(aisHu).toContain(
    '<link rel="alternate" hreflang="x-default" href="https://vessel.example/hu/ais-vevo/">',
  );
  expect(aisHu).toContain('property="og:title"');
  expect(aisHu).toContain('property="og:description"');
  expect(aisHu).toContain('property="og:locale" content="hu_HU"');
  expect(aisHu).toContain('<meta name="twitter:card" content="summary">');
  expect(aisHu).toContain("AIS vevő · dunaihajok.hu</title>");
  expect(aisHu).not.toContain('name="robots" content="noindex"');
  expect(aisHu).toContain('<script type="application/ld+json">');
  expect(aisHu).toContain('"@type":"ItemList"');
  expect(aisHu).toContain('"@type":"BreadcrumbList"');
  const aisEn = await readFile(join(output, "en/ais-vevo/index.html"), "utf8");
  expect(aisEn).toContain("Last upload");
  expect(aisEn).toContain("about 500 metres");
  const aisDe = await readFile(join(output, "de/ais-vevo/index.html"), "utf8");
  expect(aisDe).toContain("Letzte Aktualisierung");
  expect(aisDe).toContain("etwa 500 Metern");
  const feedbackHu = await readFile(
    join(output, "hu/visszajelzes/index.html"),
    "utf8",
  );
  expect(feedbackHu).toContain("Észrevétel");
  expect(feedbackHu).toContain("Vissza a katalógushoz");
  const aboutHu = await readFile(join(output, "hu/about/index.html"), "utf8");
  expect(aboutHu).toContain("Mi ez az oldal?");
  expect(aboutHu).toContain("Licenc – csak magáncélú felhasználás");
  expect(aboutHu).toContain("kizárólag személyes, magáncélú használatra");
  expect(aboutHu).toContain('"@type":"AboutPage"');
  expect(aboutHu).toContain(
    '<link rel="canonical" href="https://vessel.example/hu/about/">',
  );
  expect(aboutHu).toContain(
    'name="description" content="A dunaihajok.hu független, nem hivatalos, saját célú projekt',
  );
  expect(aboutHu).not.toContain('name="robots" content="noindex"');
  const aboutMain = aboutHu.slice(
    aboutHu.indexOf("<main"),
    aboutHu.indexOf("</main>"),
  );
  expect(aboutMain).not.toContain('class="info-links"');
  expect(aboutMain).not.toContain('href="/hu/ais-vevo/"');
  expect(aboutMain).not.toContain('href="/hu/forrasok/"');
  expect(aboutMain).not.toContain('href="/hu/visszajelzes/"');
  const aboutEn = await readFile(join(output, "en/about/index.html"), "utf8");
  expect(aboutEn).toContain("License – private use only");
  const aboutDe = await readFile(join(output, "de/about/index.html"), "utf8");
  expect(aboutDe).toContain("Lizenz – nur für privaten Gebrauch");
  expect(lockDetail).toContain("https://vessel.example/hu/zsilipek/z-41/");
  expect(lockDetail).not.toContain('hreflang="en"');
  expect(sitemap).toContain("https://vessel.example/hu/zsilipek/z-41/");
  expect(sitemap).not.toContain("https://vessel.example/en/zsilipek/z-41/");
  expect(sitemap).toContain("https://vessel.example/de/zsilipek/z-42/");
  const section = await readFile(
    join(output, "hu/szakaszok/s-1/index.html"),
    "utf8",
  );
  expect(section).toContain("Section &lt;hu&gt;");
  expect(section).toContain('href="/hu/duna/hajok/"');
  expect(section).toContain('hreflang="en"');
  expect(section).not.toContain('hreflang="de"');
  expect(sitemap).toContain("https://vessel.example/hu/szakaszok/s-1/");
  expect(sitemap).toContain("https://vessel.example/en/szakaszok/s-1/");
  expect(sitemap).not.toContain("/de/szakaszok/s-1/");
  expect(sitemap).not.toContain("/szakaszok/s-2/");
  await expect(
    readFile(join(output, "de/szakaszok/s-1/index.html"), "utf8"),
  ).rejects.toThrow();
  const sectionList = await readFile(
    join(output, "de/szakaszok/index.html"),
    "utf8",
  );
  expect(sectionList).toContain('href="/hu/szakaszok/s-1/" lang="hu"');
  for (const language of ["hu", "en", "de"]) {
    const list = await readFile(
      join(output, `${language}/szakaszok/index.html`),
      "utf8",
    );
    expect(list).toContain('class="site-header__banner"');
    expect(list).not.toContain('role="search"');
    if (language !== "de") {
      const detail = await readFile(
        join(output, `${language}/szakaszok/s-1/index.html`),
        "utf8",
      );
      expect(detail).toContain('class="site-header__banner"');
      expect(detail).not.toContain('role="search"');
    }
  }
  const firstType = vesselTypeSlug("Type <1> hu", "type-1");
  const englishType = vesselTypeSlug("Type <2> en", "type-2");
  const specialType = vesselTypeSlug("Type <6> hu", " type /+ ");
  const emptyType = vesselTypeSlug("Type <5> hu", "");
  const typeDetail = await readFile(
    join(output, `hu/hajotipusok/${specialType}/index.html`),
    "utf8",
  );
  expect(typeDetail).toContain("Type &lt;6&gt; hu");
  expect(typeDetail).toContain(`href="/hu/duna/hajok/?type=+type+%2F%2B+"`);
  expect(typeDetail).not.toContain('hreflang="en"');
  const emptyTypeDetail = await readFile(
    join(output, `hu/hajotipusok/${emptyType}/index.html`),
    "utf8",
  );
  expect(emptyTypeDetail).toContain(
    "Üres típuskódra a katalógusban nem lehet szűrni.",
  );
  expect(emptyTypeDetail).not.toContain("?type=");
  expect(sitemap).toContain(`/hu/hajotipusok/${firstType}/`);
  expect(sitemap).toContain(`/en/hajotipusok/${englishType}/`);
  expect(sitemap).not.toContain(`/hu/hajotipusok/${englishType}/`);
  await expect(
    readFile(join(output, `en/hajotipusok/${specialType}/index.html`), "utf8"),
  ).rejects.toThrow();
  const typeList = await readFile(
    join(output, "de/hajotipusok/index.html"),
    "utf8",
  );
  expect(typeList).toContain(
    `href="/en/hajotipusok/${englishType}/" lang="en"`,
  );
  const operatorList = await readFile(
    join(output, "de/uzemeltetok/index.html"),
    "utf8",
  );
  expect(operatorList).toContain("Legal &lt;5&gt;");
  expect(operatorList).toContain("Übersetzung nicht verfügbar");
  expect(operatorList).toContain('href="/de/duna/hajok/?operator=5"');
  expect(operatorList).not.toContain('href="/de/balaton/hajok/?operator=5"');
  const operatorDetail = await readFile(
    join(output, "de/uzemeltetok/5/index.html"),
    "utf8",
  );
  expect(operatorDetail).toContain('href="/hu/uzemeltetok/5/"');
  expect(operatorDetail).not.toContain('href="/en/uzemeltetok/5/"');
  expect(operatorDetail).toContain(
    '<link rel="canonical" href="https://vessel.example/de/uzemeltetok/5/">',
  );
  expect(operatorDetail).toContain(
    '<link rel="alternate" hreflang="hu" href="https://vessel.example/hu/uzemeltetok/5/">',
  );
  expect(operatorDetail).toContain(
    '<link rel="alternate" hreflang="x-default" href="https://vessel.example/hu/uzemeltetok/5/">',
  );
  expect(operatorDetail).not.toContain('hreflang="en"');
  expect(operatorList).not.toContain('name="robots" content="noindex"');
  expect(operatorList).toContain(
    '<link rel="canonical" href="https://vessel.example/de/uzemeltetok/">',
  );
  const articleList = await readFile(
    join(output, "hu/cikkek/index.html"),
    "utf8",
  );
  expect(articleList).toContain(
    '<link rel="canonical" href="https://vessel.example/hu/cikkek/">',
  );
  expect(articleList).toContain(
    '<link rel="alternate" hreflang="en" href="https://vessel.example/en/cikkek/">',
  );
  expect(articleList).not.toContain('name="robots" content="noindex"');
  const hungarianPort = await readFile(
    join(output, "hu/kikotok/p-31/index.html"),
    "utf8",
  );
  expect(hungarianPort).toContain('href="/de/zsilipek/z-42/"');
  expect(hungarianPort).toContain("Deutsche Schleuse");
  await expect(
    readFile(join(output, "en/zsilipek/z-41/index.html"), "utf8"),
  ).rejects.toThrow();
  await expect(
    readFile(join(output, "hu/kikotok/p-32/index.html"), "utf8"),
  ).rejects.toThrow();
  await expect(
    readFile(join(output, "en/kikotok/p-32/index.html"), "utf8"),
  ).rejects.toThrow();
  await expect(
    readFile(join(output, "hu/kikotok/p-33/index.html"), "utf8"),
  ).rejects.toThrow();
  expect(sitemap).not.toContain("https://vessel.example/hu/kikotok/p-32/");
  expect(sitemap).not.toContain("https://vessel.example/en/kikotok/p-32/");
  expect(sitemap).not.toContain("/kikotok/p-35/");
  await expect(
    readFile(join(output, "hu/kikotok/p-35/index.html"), "utf8"),
  ).rejects.toThrow();
  const portList = await readFile(
    join(output, "hu/kikotok/index.html"),
    "utf8",
  );
  expect(portList).not.toContain('"code":"LATE"');
  expect(portList).toContain('"code":"unnamed \\u003c/script> /"');
  expect(
    await readFile(join(output, "hu/kikotok/p-34/index.html"), "utf8"),
  ).toContain("bud-1");
  const robots = await readFile(join(output, "robots.txt"), "utf8");
  expect(robots).toContain("Sitemap: https://vessel.example/sitemap.xml");
  expect(robots).toContain("Allow: /");
  expect(robots).toContain("Disallow: /szerkeszto/");
  const llms = await readFile(join(output, "llms.txt"), "utf8");
  expect(llms).toContain("# dunaihajok.hu");
  expect(llms).toContain(
    "[Hajókatalógus](https://vessel.example/hu/duna/hajok/)",
  );
  expect(llms).toContain("[Főoldal](https://vessel.example/hu/)");
  expect(llms).toContain("[Magyar](https://vessel.example/hu/)");
  expect(llms).toContain("[AIS vevő](https://vessel.example/hu/ais-vevo/)");
  expect(llms).toContain("[Sitemap](https://vessel.example/sitemap.xml)");
  expect(llms).toContain("kizárólag személyes, magáncélú használatra");
  await expectTrailingSlashedLinks(output);
  inconsistentSection = true;
  await expect(
    exec("./node_modules/.bin/astro", buildArgs, { env }),
  ).rejects.toThrow("Inconsistent river section data");
  inconsistentSection = false;
  inconsistentType = true;
  await expect(
    exec("./node_modules/.bin/astro", buildArgs, { env }),
  ).rejects.toThrow("Inconsistent vessel type data");
  inconsistentType = false;
  for (const endpoint of [
    "detail",
    "/api/v1/ais-receivers",
    "/api/v1/vessel-types",
    "/api/v1/operators",
    "/api/v1/waterways",
    "/api/v1/river-sections",
    "/api/v1/ports",
    "port-detail",
    "/api/v1/locks",
    "lock-detail",
  ]) {
    failEndpoint = endpoint;
    await expect(
      exec("./node_modules/.bin/astro", buildArgs, { env }),
    ).rejects.toThrow();
  }

  failEndpoint = "";
  await expect(
    exec("./node_modules/.bin/astro", buildArgs, {
      env: { ...env, API_BASE_URL: "http://127.0.0.1:1" },
    }),
  ).rejects.toThrow();
}, 240_000);

it("renders all three empty lock lists without broken detail links", async () => {
  emptyLocks = true;
  try {
    await exec("./node_modules/.bin/astro", ["build", "--outDir", output], {
      env: {
        ...process.env,
        API_BASE_URL: apiBase,
        SITE_URL: "https://vessel.example",
        ASTRO_TELEMETRY_DISABLED: "1",
      },
    });
    for (const [lang, message] of [
      ["hu", "Nincs nyilvántartott zsilip."],
      ["en", "No locks are registered."],
      ["de", "Es sind keine Schleusen verzeichnet."],
    ]) {
      const html = await readFile(
        join(output, `${lang}/zsilipek/index.html`),
        "utf8",
      );
      expect(html).toContain(message);
      expect(html).not.toContain('id="lock-list"');
      expect(html).not.toMatch(/href="[^"]*\/zsilipek\/z-/);
    }
  } finally {
    emptyLocks = false;
  }
}, 30_000);
