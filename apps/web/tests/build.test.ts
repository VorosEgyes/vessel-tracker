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
    url.pathname === "/api/v1/operators"
  ) {
    if (failEndpoint === url.pathname) {
      response.writeHead(503);
      response.end(JSON.stringify({ error: "unavailable" }));
      return;
    }
    const page = Number(url.searchParams.get("page") ?? 1);
    const lang = url.searchParams.get("lang");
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
    const data = url.pathname.endsWith("vessel-types")
      ? [
          {
            code: page === 5 ? "" : page === 6 ? " type /+ " : `type-${page}`,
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
      : [
          {
            id: page,
            name: page === 5 ? " \t" : `Operator <${page}> ${lang}`,
            legal_name: `Legal <${page}>`,
            name_language: nameLanguage,
            name_fallback: nameFallback,
          },
        ];
    response.end(
      JSON.stringify({
        data,
        meta: {
          page,
          per_page: 1,
          total: url.pathname.endsWith("vessel-types")
            ? 6
            : lang === "en"
              ? 4
              : 5,
          has_more:
            page <
            (url.pathname.endsWith("vessel-types") ? 6 : lang === "en" ? 4 : 5),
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
  const match =
    /^\/api\/v1\/vessels\/(\d+)(\/aliases|\/identifiers|\/certificates)?$/.exec(
      url.pathname,
    );
  const vessel = vessels.find((item) => item.id === Number(match?.[1]));
  if (!match || !vessel || failEndpoint === (match[2] ?? "detail")) {
    response.writeHead(503);
    response.end(JSON.stringify({ error: "unavailable" }));
    return;
  }
  if (match[2] === "/aliases") {
    const data =
      vessel.id === 3
        ? []
        : [
            {
              id: 1,
              name: "Old <name>",
              name_type: "former",
              valid_to: "2000-01-01",
            },
            {
              id: 2,
              name: "Official",
              name_type: "official",
              valid_from: "1980-01-01",
              valid_to: "1990-01-01",
            },
            {
              id: 3,
              name: "Shipyard",
              name_type: "shipyard",
              valid_to: "1979-01-01",
            },
            {
              id: 4,
              name: "Other",
              name_type: "other",
              valid_to: "1978-01-01",
            },
          ];
    response.end(
      JSON.stringify({
        data,
        meta: { total: data.length, page: 1, per_page: 50, has_more: false },
      }),
    );
    return;
  }
  if (match[2] === "/identifiers" || match[2] === "/certificates") {
    const data =
      vessel.id === 3
        ? []
        : match[2] === "/identifiers"
          ? [
              {
                id: 1,
                identifier_type: "national_reg_no",
                value: "<registry>",
                is_primary: true,
                origin: "official",
                source_name: "<registry office>",
                source_code: "<registry-code>",
                valid_from:
                  vessel.id === 4
                    ? "2099-01-01"
                    : vessel.id === 5
                      ? "1980-01-01"
                      : null,
                valid_to: vessel.id === 5 ? "2000-01-01" : null,
              },
              {
                id: 2,
                identifier_type: "other",
                value: "old-number",
                is_primary: false,
                origin: "other-origin",
                valid_from: "1980-01-01",
                valid_to: "2000-01-01",
              },
              ...(vessel.id === 4
                ? [
                    {
                      id: 3,
                      identifier_type: "national_reg_no",
                      value: "<old registry>",
                      is_primary: false,
                      origin: "official",
                      source_name: null,
                      valid_from: "1980-01-01",
                      valid_to: "2000-01-01",
                    },
                  ]
                : []),
            ]
          : [
              {
                id: 1,
                cert_type: "<permit>",
                authority: "Authority",
                issued_at: "2020-01-01",
                expires_at: "2022-01-01",
                document_ref: "Document 123",
              },
              {
                id: 2,
                cert_type: "unknown-dates",
                issued_at: null,
                expires_at: null,
              },
            ];
    response.end(
      JSON.stringify({
        data,
        meta: {
          total: data.length,
          page: 1,
          per_page: data.length,
          has_more: false,
        },
      }),
    );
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
        vessel_type_code: vessel.id === 1 ? "type-2" : "missing-type",
        vessel_type_name: vessel.id === 1 ? "Type <2> en" : "Ship",
        operator_id: vessel.id === 1 ? 2 : null,
        operator_name: vessel.id === 1 ? "Test operator" : null,
        operator_country_code: vessel.id === 1 ? "DE" : null,
        ...(vessel.id === 2 ? {} : { flag_country_code: "HU" }),
        flag_country_name: vessel.id === 2 ? "Legacy flag" : "old name",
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
        power_kw: vessel.id === 3 ? null : 0,
        // **A MOTOR LEIRASA** (a 2026-12-13-i bovites) -> **a
        // "Teljesitmeny" sor ezt mutatja, ha van** -> **a kW csak a
        // tartalék**.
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

it("keeps arbitrary type codes in safe, distinct, bounded route segments", () => {
  const slugs = ["", ".", "..", "a/b", " a/b ", "a".repeat(1000)].map(
    vesselTypeSlug,
  );
  expect(new Set(slugs).size).toBe(slugs.length);
  for (const slug of slugs) expect(slug).toMatch(/^t-[a-f0-9]{64}$/);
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
        built: "Gebaut",
        passengerCapacity: "Passengerkapazität",
        passengerUnit: "Pers.",
        open: "Nicht abgeschlossen",
        registry: "Nationale Registernummer",
        certificates: "Bescheinigungen",
        length: "Länge",
        beam: "Breite",
        draught: "Tiefgang",
        draughtReference: "Tiefgangsbezug",
        unknownReference: "Unbekannt",
        lakeReference: "Betreiberangabe, Seebezug",
        aisDimensionWarning:
          "Eine AIS-Abmessung kann sich auf einen Schiffsverband beziehen.",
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
      const html = await readFile(
        join(output, `${language}/${area}/hajok/index.html`),
        "utf8",
      );
      expect(html).toContain('<select name="status">');
      expect(html).toContain('<span lang="en"> Ship </span>');
      expect(html).toContain('<span lang="en"> Operator </span>');
      for (const name of ["Ship", "Operator"]) {
        const cell = html.match(
          new RegExp(`<td>\\s*<span lang="en"> ${name} </span>(.*?)</td>`),
        );
        expect(cell).not.toBeNull();
        expect(cell![1].trim()).toBe(
          language === "en" ? "" : `· ${expected.fallbackLanguage}: EN`,
        );
      }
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
      expect(html).toContain(
        '<select name="verification" aria-describedby="verification-help">',
      );
      expect(html).toContain('id="advanced-filters" class="advanced-filters"');
      expect(html).toContain('<option value="scrapped">');
      expect(html).toContain('<option value="ais_partial">');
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
      // **AZ AZONOSITOK A HAJONEV MELLETT** (a 2026-12-13-i keres) ->
      // **a tipus, az ertek es az ervenyesség** -> **a FORRAS NEM
      // LATSZIK** -> **a "Nyilvantrott azonositok" panel MEGSZUNIK** ->
      // **egy adat, egy hely**.
      expect(html).not.toContain("<h2>Nyilvántartott azonosítók</h2>");
      const identifiersList = html.match(
        /<ul class="vessel-identifiers">([\s\S]*?)<\/ul>/,
      )?.[1];
      if (vessel.id === 4) {
        const rows = [
          ...identifiersList!.matchAll(/<li>([\s\S]*?)<\/li>/g),
        ].map((match) => match[1]!);
        const future = rows.find((row) => row.includes("&lt;registry&gt;"))!;
        const old = rows.find((row) => row.includes("&lt;old registry&gt;"))!;
        expect(future).toContain(expected.date2099);
        expect(future).not.toContain(expected.date1980);
        expect(future).not.toContain("&lt;registry office&gt;");
        expect(future).not.toContain("&lt;registry-code&gt;");
        expect(old).toContain(expected.date1980);
        expect(old).toContain(expected.date2000);
        expect(old).not.toContain("&lt;registry office&gt;");
        expect(old).not.toContain("&lt;registry-code&gt;");
      } else if (vessel.id === 5) {
        expect(identifiersList).toContain("&lt;registry&gt;");
        expect(identifiersList).toContain(expected.date1980);
        expect(identifiersList).toContain(expected.date2000);
      } else if (vessel.id === 3) {
        // **A 3-AS HAJO AZONOSITO LISTAJA URES** (a mock ures listat
        // ad) -> **a hero-ban nincs azonosito-lista**.
        expect(identifiersList).toBeUndefined();
      }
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
      if (vessel.id === 3) {
        expect(html).not.toContain("Old &lt;name&gt;");
        expect(html).toMatch(
          new RegExp(
            `<h3>(?:Korábbi nevek|Former names|Frühere Namen)</h3>\\s*<p>${expected.missing}</p>`,
          ),
        );
      } else {
        const labels = {
          hu: ["Korábbi név", "Hivatalos név", "Gyári név"],
          en: ["Former name", "Official name", "Shipyard name"],
          de: ["Früherer Name", "Offizieller Name", "Werftname"],
        }[language]!;
        expect(html).toContain(`Old &lt;name&gt; · ${labels[0]}`);
        expect(html).toContain(`Official · ${labels[1]}`);
        expect(html).toContain(`Shipyard · ${labels[2]}`);
        expect(html).toContain("Other · other");
        const oldName = html.match(/Old &lt;name&gt;[\s\S]*?<\/li>/)?.[0];
        expect(oldName).toContain(expected.missing);
        expect(oldName).toContain(expected.date2000);
      }
      const history = html.match(
        /<h3>(?:Üzemeltetői időszakok|Operator periods|Betreiberzeiträume)<\/h3>([\s\S]*?)<\/section>/,
      )?.[1];
      expect(history).toBeDefined();
      expect(history).toMatch(/<span lang="en">\s*Operator\s*<\/span>/);
      expect(history).toContain(expected.translationMissing);
      if (language === "en")
        expect(history).not.toContain(`${expected.fallbackLanguage}: EN`);
      else expect(history).toContain(`${expected.fallbackLanguage}: EN`);
      const location = html.match(
        /<span lang="en">\s*Danube\s*<\/span>([\s\S]*?)<span lang="hu">\s*Szob–Budapest\s*<\/span>([\s\S]*?)<\/dd>/,
      );
      expect(location).not.toBeNull();
      if (vessel.id === 2) expect(location![1]).not.toContain("km");
      else expect(location![1]).toContain(vessel.id === 3 ? "0 km" : riverKm);
      expect(location![2]).toContain(expected.translationMissing);
      if (language !== "en")
        expect(location![1]).toContain(`${expected.fallbackLanguage}: EN`);
      if (language !== "hu")
        expect(location![2]).toContain(`${expected.fallbackLanguage}: HU`);
      // **A NULLA ERTEK IS KIJELEN** -> **a befogado kepeseg a
      // utaszammal es a mertekegyseggel** (a pl. "0 fo").
      expect(html).toMatch(
        new RegExp(
          `<dd[^>]*>\\s*<span>\\s*0\\s*${expected.passengerUnit}\\s*</span>`,
        ),
      );
      if (vessel.slug === "duna-one")
        expect(html).toContain(
          `href="/en/hajotipusok/${vesselTypeSlug("type-2")}/"`,
        );
      else expect(html).not.toContain('href="/en/hajotipusok/');
      if (vessel.id === 1)
        expect(html).toContain(`href="/${language}/duna/hajok/?operator=2"`);
      else expect(html).not.toContain("?operator=");
      expect(html).toContain(expected.translationMissing);
      if (language === "hu" || language === "de")
        expect(html).toContain(`${expected.fallbackLanguage}: EN`);
      else expect(html).not.toContain(`${expected.fallbackLanguage}: EN`);
      expect(html).toContain(expected.missing);
      // **A FRISSESSFIGYELMEZTETES KIESIK A FELULETRROL** (a
      // 2026-12-13-i keres) -> **a "Bizonyossag" sorban nincs
      // figyelmeztetes**.
      expect(html).not.toContain(expected.stale);
      expect(html).toContain(expected.recordUpdated);
      // **A MUSZAKI ADATOK SORRENDJE** (a 2026-12-13-i keres) ->
      // **epult, uzemelteto, teljesitmeny, hossz, szelesseg, merules,
      // befogado kepeseg** -> **az ures sorok kiesnek** -> **a maradok
      // a keres szerinti sorrendben allnak**.
      const technicalPanel = html.match(
        new RegExp(`<h2>${expected.technical}</h2>([\\s\\S]*?)<\\/section>`),
      )?.[1];
      expect(technicalPanel).toBeDefined();
      const technicalLabels = [
        ...technicalPanel!.matchAll(/<dt>([^<]*)<\/dt>/g),
      ].map((match) => match[1]!);
      const wantedLabels = [
        expected.built,
        expected.operatorLabel,
        expected.power,
        expected.length,
        expected.beam,
        expected.draught,
        expected.passengerCapacity,
      ];
      const labelPositions = wantedLabels
        .map((label) => technicalLabels.indexOf(label))
        .filter((index) => index >= 0);
      expect(labelPositions.length).toBeGreaterThan(0);
      expect(labelPositions).toEqual([...labelPositions].sort((a, b) => a - b));
      // **A BEFOGADO KEPESSEG AZ UTASLETSZAM** (a pl. "190 fo") ->
      // **a fo a mertekegyseg**.
      const technicalPassengerCell = technicalPanel!.match(
        new RegExp(
          `<dt>${expected.passengerCapacity}</dt>\\s*<dd[^>]*>([\\s\\S]*?)</dd>`,
        ),
      )?.[1];
      expect(technicalPassengerCell).toContain(`0 ${expected.passengerUnit}`);
      // **A TELJESITMENY A MOTOR LEIRASA, HA VAN** (a pl. "2x1544 LE")
      // -> **egyebkent a kW**.
      const technicalPowerCell = technicalPanel!.match(
        new RegExp(`<dt>${expected.power}</dt>\\s*<dd[^>]*>([\\s\\S]*?)</dd>`),
      )?.[1];
      if (vessel.id === 1) expect(technicalPowerCell).toContain("2x1544 LE");
      else if (technicalPowerCell)
        expect(technicalPowerCell).not.toContain("2x1544 LE");
      // **AZ URES SOROK KIESNEK** (a 2026-12-13-i
      // adatlap-egyszerusites) -> **a "Uzemelteto orszaga" sor csak
      // ott van, ahol van orszag**.
      if (vessel.id === 1) expect(html).toContain(expected.operatorCountry);
      else expect(html).not.toContain(`<dt>${expected.operatorCountry}</dt>`);
      const operatorCell = html.match(
        new RegExp(
          `<dt>${expected.operatorLabel}</dt>\\s*<dd[^>]*>([\\s\\S]*?)</dd>`,
        ),
      )?.[1];
      const sourcesPanel = html.slice(html.indexOf(expected.fieldSources));
      if (vessel.id === 1) {
        expect(operatorCell).toBeDefined();
        // **A CSEMPE A KOMPakt FORRASJELZOT** -> **a reszletes
        // forraslista a "A mezok forrasai" panelben van**.
        expect(operatorCell).toContain(expected.editorial);
        expect(operatorCell!.match(/UTC/g)).toHaveLength(1);
        expect(operatorCell).not.toContain("&lt;name source&gt;");
        // **A RESZLETES FORRASLISTA EGY HELYEN** -> **az
        // operator-kapcsolat forrasai is itt vannak**.
        expect(sourcesPanel).toContain("&lt;operator register&gt;");
        expect(sourcesPanel).toContain("&lt;operator editor&gt;");
        expect(sourcesPanel).toContain("&lt;name source&gt;");
        expect(sourcesPanel).toContain("&lt;unmapped&gt;");
      } else {
        // **A HAJONKENT NINCS UZEMELTETO** -> **a "Uzemelteto" sor
        // kiesik** -> **a panel csak a kitoltott sorokat mutatja**.
        expect(operatorCell).toBeUndefined();
        expect(html).not.toContain(`<dt>${expected.operatorLabel}</dt>`);
      }
      // **A CELALLOMAS / CELKIKOTO / VARHATO ERKEZES NEM JELENIK MEG A
      // HAJOADATLAPON** (a 2026-12-08-i keres: ezek az adatok nem
      // kellenek a nyilvanos adatlapon) -> **a teszt azt ellenorzi,
      // hogy a cel-ertekek SEM a panelben, SEM a forras-blokkban
      // nem jelennek meg**.
      for (const label of [
        expected.eta,
        expected.destinationPort,
        "Free-text destination",
      ]) {
        expect(html).not.toContain(`<dt>${label}</dt>`);
      }
      // **a hajo kozvetlen kozvetlen az "Uzemelteto" panel -> **a
      // celallomas/celkikoto/ETA nem lehet a panelekben sem.
      expect(html).not.toContain("&lt;eta ais&gt;");
      expect(html).not.toContain("&lt;eta editor&gt;");
      expect(html).not.toContain("&lt;missing eta source&gt;");
      // **A NYERS AIS CÉLADAT SEM JELENIK MEG** (a 2026-12-11-i döntés:
      // a „Nyers AIS-mérések" blokk sem mutathat célállomást/ETA-t) ->
      // **a fixture `ais.5.destination` és `ais.5.eta_month` originje
      // szűrve van**.
      expect(html).not.toContain("&lt;raw ais destination&gt;");
      expect(html).not.toContain("&lt;raw ais eta month&gt;");
      if (vessel.id === 1) {
        // **A BEVEZETO BLOKK FORRSAI A "TOVABBI MEZOK FORRSAI"
        // BLOKKBAN VANNAK** (a 2026-12-07-i hajoadatlap-egyszerusites:
        // **a forras-figyelmeztetesek a CIM alatt NEM jelennek meg** ->
        // **a "További hajoadatok" alatt vannak**) ->
        // **a teszt a bevezető blokk helyett ott ellenőriz**.
        // **A HERO BLOKK AZ UJ BEVEZETO** (a 2026-12-12-i ujrarajzolas:
        // a `.vessel-hero` a nev + a fotohely + a meta-lista).
        const intro = html.match(
          /<section class="vessel-hero">([\s\S]*?)<\/section>/,
        )?.[1];
        // **a bevezető blokk TISZTA** -> **nincs benne a forras-jelzes**
        expect(intro).not.toContain("field-origins");
        // **A FORRASLISTA EGY HELYEN** (a 2026-12-13-i
        // adatlap-egyszerusites) -> **a "A mezok forrasai" panel**
        // -> **a mezonek a LAP CIMKEJEVEL** (nem a nyers `name.hu`
        // vagy `eni` nevvel).
        const otherSources =
          html.match(
            new RegExp(
              `${expected.fieldSources}</h2>[\\s\\S]*?<ul class="field-origins"([\\s\\S]*?)</ul>`,
            ),
          )?.[1] ?? "";
        for (const field of [
          "operating_area",
          "vessel_type_code",
          "status",
          "is_passenger_certified",
        ]) {
          expect(otherSources).toContain(`&lt;${field} source&gt;`);
        }
        // **A MEZONEVEK OLVASHATOK** -> **a nyers mezonev helyett a
        // lap cimkje** -> **a "name.hu" a "Hajonev"**.
        expect(otherSources).not.toContain("name.hu");
        expect(otherSources).toContain(expected.vesselName);
        // **A KAPCSOLATOK FORRSAI A LISTABAN** -> **nem a cellaban**.
        expect(otherSources).toContain("&lt;home_port_id source&gt;");
        expect(otherSources).toContain("&lt;flag_country_code source&gt;");
        // **A CELLABA CSAK A KOMPakt FORRASJELZO KERUL**.
        for (const [label, field] of [
          [expected.homePort, "home_port_id"],
          [expected.flag, "flag_country_code"],
        ]) {
          const cell = html.match(
            new RegExp(`<dt>${label}</dt>\\s*<dd[^>]*>([\\s\\S]*?)</dd>`),
          )?.[1];
          expect(cell).not.toContain(`&lt;${field} source&gt;`);
        }
      } else if (vessel.id === 2) {
        // **NINCS HONOS KIKOTO** -> **a sor kiesik** -> **a
        // kapcsolat forrasa a reszletes forraslistaban van**.
        expect(html).not.toContain(`<dt>${expected.homePort}</dt>`);
        const sources = html.slice(html.indexOf(expected.fieldSources));
        expect(sources).toContain("&lt;port without name source&gt;");
        expect(sources).toContain("&lt;hidden reference text source&gt;");
      }
      expect(html).toContain(
        vessel.id === 2 ? "Legacy flag" : expected.flagCountry,
      );
      if (vessel.id === 1) expect(html).toContain(expected.germanCountry);
      // **A NYOMTATAS NINCS A HAJOADATLAPON** (a 2026-12-08-i keres:
      // a nyomtatasi lehetoseget nem kell) -> **a gomb es a
      // `@media print` CSS sem lehet a buildben**.
      expect(html).not.toContain("data-print");
      expect(html).not.toContain(expected.print);
      expect(html).toContain('id="correction-form"');
      expect(html).toContain('name="body"');
      expect(html).toContain('maxlength="2000"');
      expect(html).toContain('data-vessel-id="');
      expect(html).toContain('id="send-correction"');
      const stylesheetPath = html.match(
        /<link rel="stylesheet" href="([^"]+)"/,
      )?.[1];
      const printStyles = stylesheetPath
        ? await readFile(
            join(output, stylesheetPath.replace(/^\/+/, "")),
            "utf8",
          )
        : html.match(/<style>([\s\S]*?)<\/style>/)?.[1];
      expect(printStyles).not.toContain("@media print");
      expect(printStyles).not.toContain("print-button");
      // **A HERO META-LISTA CSAK A LENYEGES TENYEKET** (a
      // 2026-12-13-i adatlap-egyszerusites) -> **a "Szerep" sor csak
      // akkor latszik, ha a hajo NEM onjaro** -> **a default kiesik**.
      if (vessel.id === 3)
        expect(html).toMatch(
          new RegExp(
            `<dt>${expected.role}</dt>\\s*<dd[^>]*>\\s*${expected.notSelfPropelled}\\s*</dd>`,
          ),
        );
      else expect(html).not.toContain(`<dt>${expected.role}</dt>`);
      // **A SZEMELYHAJO-ENGEDELY SOR CSAK TANUSITOTT HAJONAL** ->
      // **a fixture egyik hajoja sem tanusitott** -> **a sor nincs a
      // lapon**.
      expect(html).not.toContain(`<dt>${expected.certification}</dt>`);
      expect(html).toContain('<time datetime="2026-01-01T12:00:00Z">');
      // **AZ URES CSEMPE KIESIK** -> **a 3-as hajon a "Teljesitmeny"
      // cimke nincs a lapon** (a fixtureben a power_kw null).
      // **A MOTOR LEIRASA VANNAK A FONTOSAN** -> **a "Teljesitmeny" sor
      // a motor leirasat mutatja** (a pl. "2x1544 LE") -> **egyebkent
      // a kW**.
      if (vessel.id === 3)
        expect(html).not.toContain(`<dt>${expected.power}</dt>`);
      else if (vessel.id === 1)
        expect(html).toMatch(
          new RegExp(
            `<dt>${expected.power}</dt>\\s*<dd[^>]*>\\s*<span>\\s*2x1544 LE\\s*</span>`,
          ),
        );
      else
        expect(html).toMatch(
          new RegExp(
            `<dt>${expected.power}</dt>\\s*<dd[^>]*>\\s*<span>\\s*0 kW\\s*</span>`,
          ),
        );
      const powerCell = html.match(
        new RegExp(`<dt>${expected.power}</dt>\\s*<dd[^>]*>([\\s\\S]*?)</dd>`),
      )?.[1];
      if (vessel.id === 3) {
        expect(powerCell).toBeUndefined();
      } else {
        expect(powerCell).toBeDefined();
        // **A FORRASJELZO** -> **a forras nelkuli ertek jelzese** ->
        // **a motor leirasa sajat mezo** -> **a fixtureben nincs valott
        // eredete** -> **a "Forras nelkül" jelzes**.
        expect(powerCell).toContain(expected.noSource);
      }
      if (vessel.available_languages.includes("de"))
        expect(html).toContain(`href="/de/hajos/${vessel.slug}/"`);
      expect(html).toContain(expected.certificates);
      const draughtCell = html.match(
        new RegExp(
          `<dt>${expected.draught}</dt>\\s*<dd[^>]*>([\\s\\S]*?)</dd>`,
        ),
      )?.[1];
      const beamCell = html.match(
        new RegExp(`<dt>${expected.beam}</dt>\\s*<dd[^>]*>([\\s\\S]*?)</dd>`),
      )?.[1];
      if (vessel.id === 3) {
        // **A HAJO SZELESSEGE NULLA** -> **a csempe latszik** ->
        // **a forras nelkuli jelzo a cellaban**.
        expect(beamCell).toContain("0 m");
        expect(beamCell).toContain(expected.noSource);
      } else {
        // **NINCS SZELESSEG** -> **a csempe kiesik** ->
        // **nincs "Nincs adat" csempe a lapon**.
        expect(beamCell).toBeUndefined();
      }
      if (vessel.id === 5) {
        // **NINCS MERULES** -> **a csempe kiesik** -> **a
        // referenciakapcsolat forrasa a reszletes listaban marad**.
        expect(draughtCell).toBeUndefined();
        expect(html.slice(html.indexOf(expected.fieldSources))).toContain(
          "&lt;hidden reference source&gt;",
        );
      } else {
        expect(draughtCell).toContain(expected.formattedDraught);
        expect(draughtCell).toContain(expected.draughtReference);
        expect(draughtCell).toContain(expected.noSource);
        // **A REFERENCIA FORRASA A RESZLETES LISTABAN** -> **nem a
        // cellaban**.
        expect(draughtCell).not.toContain(expected.draughtSource);
        if (vessel.id === 1) {
          const sources = html.slice(html.indexOf(expected.fieldSources));
          expect(sources).toContain("&lt;draught_reference source&gt;");
          expect(sources).toContain("&lt;draught_reference_text source&gt;");
        }
        expect(draughtCell).toContain(
          vessel.id === 1
            ? "RNW"
            : vessel.id === 3
              ? expected.lakeReference
              : expected.unknownReference,
        );
        if (vessel.id === 1)
          expect(draughtCell).toContain("Reference &lt;data&gt;");
      }
      if (vessel.id !== 3) {
        expect(html).toContain("UTC");
        expect(html).toContain("&lt;source&gt;");
        const lengthCell = html.match(
          new RegExp(
            `<dt>${expected.length}</dt>\\s*<dd[^>]*>([\\s\\S]*?)</dd>`,
          ),
        )?.[1];
        // **A HOSSZ CSAK AZ 1-ES HAJONAL VAN** -> **a csempe a
        // 2-es hajon kiesik** (a 3-as hajon nincs hossz sem).
        if (vessel.id === 1) {
          expect(lengthCell).toBeDefined();
          expect(lengthCell).toContain(expected.formattedLength);
          // **A CSEMPE CSAK A KOMPakt FORRASJELZOT** -> **a reszletes
          // forraslista a "A mezok forrasai" panelben van** ->
          // **a cellaban nincs a forras szerinti ertek, a forras neve
          // vagy a bizonyossag**.
          expect(lengthCell).not.toContain("87.00");
          expect(lengthCell).not.toContain("&lt;fleet&gt;");
          expect(lengthCell).not.toContain(expected.confidence);
          expect(lengthCell).not.toContain("<meter");
          // **A Nyers AIS-MERES ELTERESE A CSEMPEBEN** -> **a
          // kanonikus ertek mellett** -> **a "85.50" a nyers AIS-ertek
          // (nem a forras snapshotja)**.
          expect(lengthCell).toContain(expected.aisMeasurement);
        } else expect(lengthCell).toBeUndefined();
        const conflictHint = {
          hu: "Az aktuális forrásértékek eltérnek; az írásmód is okozhat eltérést.",
          en: "Current source values differ; formatting may also account for the difference.",
          de: "Aktuelle Quellenwerte unterscheiden sich; auch die Schreibweise kann die Abweichung verursachen.",
        }[language];
        if (vessel.id === 1) expect(lengthCell).not.toContain(conflictHint);
        // **A RESZLETES FORRASLISTA EGY HELYEN** -> **a hossz forrasai
        // a sajat snapshotokkal, a forras nevet es a bizonyossagot is
        // tartalmazzak**.
        const sources = html.slice(html.indexOf(expected.fieldSources));
        expect(sources).toContain("85.50");
        if (vessel.id !== 2) expect(sources).toContain("87.00");
        if (vessel.id === 2) expect(sources).not.toContain(conflictHint);
        else expect(sources).toContain(conflictHint);
        expect(sources).toContain("&lt;fleet&gt;");
        expect(sources).toContain("&lt;fleet-code&gt;");
        expect(sources).toContain(expected.missingSource);
        expect(sources).toContain(expected.confidence);
        expect(sources).toMatch(/<meter [^>]*value="0"/);
        expect(sources).toMatch(/<meter [^>]*value="1"/);
        expect(sources).toContain("&lt;unmapped&gt;");
        expect(sources).toContain(expected.missing);
        // **A KONVOJMERET-FELIRAT A MUSZAKI PANEL ELEJEN VAN**
        // (egyszer, a panel cime alatt) -> **a Hossz mez cellaja
        // alatt NEM ismetlodik** -> **a teszt a panelt ellenorzi**.
        if (vessel.id === 1)
          expect(lengthCell).not.toContain(expected.aisDimensionWarning);
        // **A KONVOJMERET-FELIRAT A MUSZAKI PANEL ELEJEN VAN**
        // (egyszer, a panel cime utan) -> **a nyelvfuggetlen
        // ellenorzes: a felirat a Hossz mezo cellaja ELOTT van**
        // (a cella a `<dl>`-ben van, a felirat a `<dl>` elott).
        const warningIndex = html.indexOf(expected.aisDimensionWarning);
        expect(warningIndex).toBeGreaterThan(-1);
        if (vessel.id === 1) {
          const lengthCellIndex = html.indexOf(lengthCell!);
          expect(warningIndex).toBeLessThan(lengthCellIndex);
        }
        // **a felirat EGYSZER jelenik meg** -> **a HTML-ben csak egy
        // elofordulas lehet**.
        expect(html.split(expected.aisDimensionWarning).length - 1).toBe(1);
        expect(html).toContain(expected.registry);
        // **A "Nincs lezarva" JELEZES MEGSZUNT** (a 2026-12-13-i
        // keres) -> **az ervenyesség a hero-ban a nyitott veget
        // "..."-szal jelzi**.
        expect(html).not.toContain(expected.open);
        expect(html).toContain("&lt;registry&gt;");
        // **A FORRAS NEM LATSZIK** (a 2026-12-13-i keres) -> **a
        // registry office neve nincs a lapon**.
        expect(html).not.toContain("&lt;registry office&gt;");
        expect(html).toContain("&lt;permit&gt;");
        expect(html).toContain(expected.date2000);
        expect(html).toContain(expected.date2022);
        // **AZ AZONOSITO EREDETE NEM LATSZIK** (a 2026-12-13-i keres)
        // -> **a hero-ban a tipus, az ertek es az ervenyeness van**.
        expect(html).not.toContain("other-origin");
        expect(html).toContain("unknown-dates");
      } else {
        expect(html).not.toContain("&lt;registry&gt;");
        // **NINCS FORRASA** -> **a forraspanel kiesik** -> **nincs
        // reszletes forras-lista a lapon** (a kompakt jelzok nem
        // szamitanak ide).
        expect(html).not.toMatch(/<ul class="field-origins" aria-label/);
        expect(html).not.toContain(expected.fieldSources);
        // **A FORRAS NELKULI ERTEK JELZESE** -> **a csempében**.
        expect(html).toContain(expected.noSource);
      }
      if (vessel.id === 3)
        expect(html).not.toContain(expected.aisDimensionWarning);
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
  expect(vesselWithPort).toMatch(
    /href="\/hu\/kikotok\/p-31\/" hreflang="hu">\s*<span lang="hu">Kikötő<\/span>\s*<\/a>/,
  );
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
  expect(vesselWithoutPortPage).toContain("A mezők forrásai");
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
  expect(vesselWithoutPortPage).toContain('href="/hu/zsilipek/z-43/"');
  expect(vesselWithPort).toContain('href="/hu/zsilipek/z-41/"');
  expect(vesselWithPort).toContain("Magyar zsilip");
  expect(vesselWithPort).toContain('href="/de/zsilipek/z-42/"');
  await expect(
    readFile(join(output, "en/hajos/balaton-one/index.html"), "utf8"),
  ).rejects.toThrow();
  const sitemapIndex = await readFile(join(output, "sitemap.xml"), "utf8");
  expect(sitemapIndex).toContain("https://vessel.example/sitemap-1.xml");
  const sitemap = await readFile(join(output, "sitemap-1.xml"), "utf8");
  expect(sitemap).toContain("https://vessel.example/hu/hajos/243123456/");
  expect(sitemap).not.toContain("/hajos/without-name/");
  expect(sitemap).not.toContain("https://vessel.example/hu/hajos/balaton-one/");
  expect(sitemap).not.toContain("https://vessel.example/en/hajos/balaton-one/");
  expect(sitemap).toContain('hreflang="hu"');
  expect(sitemap).toContain('hreflang="x-default"');
  const portDetail = await readFile(
    join(output, "de/kikotok/p-31/index.html"),
    "utf8",
  );
  expect(portDetail).toContain("Port &lt;BUD-1&gt;");
  expect(portDetail).toContain('action="/de/duna/kereses/"');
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
      // **A GYORSLINKEK MEGSZUNTENEK A KATALOGUS OLDALROL** (a
      // 2026-12-08-i keres) -> **a katalogus oldalrol a zsilipek oldal
      // NEM elerheto egy kattintassal** -> **a zsilip lista oldalon van**.
      expect(catalog).not.toContain(`href="/${lang}/zsilipek/"`);
    }
    const list = await readFile(
      join(output, `${lang}/zsilipek/index.html`),
      "utf8",
    );
    expect(list).toContain('name="robots" content="noindex"');
    expect(list).toContain('href="/hu/zsilipek/z-41/" lang="hu"');
    expect(list).toContain('href="/de/zsilipek/z-42/" lang="de"');
    expect(list).toContain("Deutsche Schleuse");
    expect(list).toContain("UNNAMED &lt;lock&gt;");
    expect(list).not.toContain("/zsilipek/z-46/");
    expect(list).not.toContain("/zsilipek/z-44/");
    expect(list).not.toContain("/zsilipek/z-45/");
    expect(list.match(/href="\/hu\/zsilipek\/z-41\/"/g)).toHaveLength(1);
    expect(sitemap).not.toContain(
      `https://vessel.example/${lang}/zsilipek/</loc>`,
    );
  }
  expect(lockDetail).toContain('href="/hu/kikotok/p-31/"');
  expect(lockDetail).toContain('action="/hu/duna/kereses/"');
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
    for (const section of [
      "cikkek",
      "kikotok",
      "hajotipusok",
      "uzemeltetok",
      "zsilipek",
    ]) {
      const contentPage = await readFile(
        join(output, `${lang}/${section}/index.html`),
        "utf8",
      );
      expect(contentPage).toContain(`action="/${lang}/duna/kereses/"`);
      expect(contentPage).not.toContain('name="area" required');
    }
  }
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
    expect(list).toContain(`action="/${language}/duna/kereses/"`);
    if (language !== "de") {
      const detail = await readFile(
        join(output, `${language}/szakaszok/s-1/index.html`),
        "utf8",
      );
      expect(detail).toContain(`action="/${language}/duna/kereses/"`);
    }
  }
  const firstType = vesselTypeSlug("type-1");
  const englishType = vesselTypeSlug("type-2");
  const specialType = vesselTypeSlug(" type /+ ");
  const emptyType = vesselTypeSlug("");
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
  expect(operatorList).toContain('name="robots" content="noindex"');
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
  invalidConfidence = true;
  await expect(
    exec("./node_modules/.bin/astro", buildArgs, { env }),
  ).rejects.toThrow("Invalid source confidence");
  invalidConfidence = false;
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
    "/identifiers",
    "/certificates",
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
      ["de", "Keine Schleusen sind verzeichnet."],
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
