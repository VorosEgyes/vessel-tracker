import { execFile } from "node:child_process";
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { promisify } from "node:util";
import { afterAll, beforeAll, expect, it } from "vitest";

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
    available_languages: ["hu", "en", "de"],
  },
  {
    id: 3,
    slug: "balaton-one",
    operating_area: "balaton",
    name: "Balaton ship",
    available_languages: ["hu"],
  },
];
let failEndpoint = "";
let invalidConfidence = false;
const server = createServer((request, response) => {
  const url = new URL(request.url ?? "/", "http://localhost");
  response.setHeader("Content-Type", "application/json");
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
      page === 1 ? lang : page === 2 ? "en" : page === 3 ? null : "<x&>";
    const nameFallback = page > 2 || (page === 2 && lang !== "en");
    const data = url.pathname.endsWith("vessel-types")
      ? [
          {
            code: `type-${page}`,
            name: `Type <${page}> ${lang}`,
            name_language: nameLanguage,
            name_fallback: nameFallback,
          },
        ]
      : [
          {
            id: page,
            name: `Operator <${page}> ${lang}`,
            name_language: nameLanguage,
            name_fallback: nameFallback,
          },
        ];
    response.end(
      JSON.stringify({
        data,
        meta: { page, per_page: 1, total: 4, has_more: page < 4 },
      }),
    );
    return;
  }
  if (url.pathname === "/api/v1/vessels") {
    const area = url.searchParams.get("area");
    const page = Number(url.searchParams.get("page") ?? 1);
    const items = vessels.filter((vessel) => vessel.operating_area === area);
    response.end(
      JSON.stringify({
        data: items.slice(page - 1, page).map((vessel) => ({
          ...vessel,
          vessel_type_name: "Ship",
          status: "active",
          verification_level: "name_only",
          verification_source: "computed",
        })),
        meta: {
          total: items.length,
          page,
          per_page: 1,
          has_more: page < items.length,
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
    response.end(
      JSON.stringify({
        data: [
          {
            id: 1,
            name: "Old <name>",
            name_type: "former",
            valid_to: "2000-01-01",
          },
        ],
        meta: { total: 1, page: 1, per_page: 1, has_more: false },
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
                valid_from: null,
                valid_to: null,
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
        name: `${vessel.name} ${url.searchParams.get("lang")}`,
        vessel_type_name: "Ship",
        home_port_name: "Kikötő",
        status: "active",
        verification_level: "name_only",
        verification_source: "stored_stale",
        is_passenger_certified: false,
        passenger_capacity: 0,
        length_m: null,
        power_kw: vessel.id === 3 ? null : 0,
        updated_at: "2026-01-01T12:00:00Z",
        is_self_propelled: vessel.id !== 3,
        ownership: [
          {
            operator_name: "Operator",
            valid_from: "2000-01-01",
            valid_to: null,
          },
        ],
        origins:
          vessel.id === 3
            ? []
            : [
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
                {
                  field_name: "length_m",
                  origin: "operator_claimed",
                  is_current: true,
                  observed_at: "2026-01-02T12:00:00Z",
                  value_snapshot: "87.00",
                  source_name: "<fleet>",
                  confidence: 1,
                },
                {
                  field_name: "<unmapped>",
                  origin: "official",
                  is_current: true,
                  observed_at: "2026-01-02T12:00:00Z",
                  value_snapshot: null,
                  confidence: null,
                },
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
        },
      },
    }),
  );
});
let apiBase = "";

beforeAll(async () => {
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
});

it("builds localized catalogues and every detail page, failing on API errors", async () => {
  const env = {
    ...process.env,
    API_BASE_URL: apiBase,
    SITE_URL: "https://vessel.example",
    ASTRO_TELEMETRY_DISABLED: "1",
  };
  await exec("./node_modules/.bin/astro", ["build"], { env });
  for (const language of ["hu", "en", "de"]) {
    const expected = {
      hu: {
        missing: "Nincs adat",
        stale: "Az eltárolt szint eltér",
        open: "Nincs lezárva",
        registry: "Nemzeti lajstromszám",
        certificates: "Engedélyek",
        length: "Hossz",
        other: "További mezők forrásai",
        confidence: "Forrás megbízhatósága",
        fallbackLanguage: "Más nyelven",
        translationMissing: "Nincs fordítás",
        recordUpdated: "Hajó törzsadatának módosítása",
        role: "Szerep",
        power: "Teljesítmény",
        selfPropelled: "Önjáró",
        notSelfPropelled: "Nem önjáró",
        notPassengerCertified: "Nincs személyhajó-engedély",
        print: "Adatlap nyomtatása / mentése PDF-ként",
      },
      en: {
        missing: "No data",
        stale: "Stored verification differs",
        open: "Not closed",
        registry: "National registration number",
        certificates: "Certificates",
        length: "Length",
        other: "Sources for other fields",
        confidence: "Source confidence",
        fallbackLanguage: "Other language",
        translationMissing: "Translation unavailable",
        recordUpdated: "Vessel record updated",
        role: "Role",
        power: "Power",
        selfPropelled: "Self-propelled",
        notSelfPropelled: "Not self-propelled",
        notPassengerCertified: "Not passenger certified",
        print: "Print / save as PDF",
      },
      de: {
        missing: "Keine Daten",
        stale: "Gespeicherte Bewertung abweichend",
        open: "Nicht abgeschlossen",
        registry: "Nationale Registernummer",
        certificates: "Bescheinigungen",
        length: "Länge",
        other: "Quellen weiterer Felder",
        confidence: "Vertrauen in die Quelle",
        fallbackLanguage: "Andere Sprache",
        translationMissing: "Übersetzung nicht verfügbar",
        recordUpdated: "Schiffsstammdaten aktualisiert",
        role: "Rolle",
        power: "Leistung",
        selfPropelled: "Selbstfahrend",
        notSelfPropelled: "Nicht selbstfahrend",
        notPassengerCertified: "Nicht für Fahrgastbetrieb zertifiziert",
        print: "Datenblatt drucken / als PDF speichern",
      },
    }[language]!;
    for (const area of ["duna", "balaton"]) {
      const html = await readFile(
        `dist/${language}/${area}/hajok/index.html`,
        "utf8",
      );
      expect(html).toContain('<select name="status">');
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
      expect(html).toContain('<option value="scrapped">');
      expect(html).toContain('<option value="ais_partial">');
      const vessel = vessels.find((item) => item.operating_area === area)!;
      const linkLanguage = vessel.available_languages.includes(language)
        ? language
        : vessel.available_languages[0];
      expect(html).toContain(`href="/${linkLanguage}/hajos/${vessel.slug}/"`);
      expect(html).toContain(`<html lang="${language}">`);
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
    for (const vessel of vessels.filter((item) =>
      item.available_languages.includes(language),
    )) {
      const html = await readFile(
        `dist/${language}/hajos/${vessel.slug}/index.html`,
        "utf8",
      );
      expect(html).toContain(`<html lang="${language}">`);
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
      expect(html).toContain('"@type":"Vehicle"');
      expect(html).toContain(
        `"url":"https://vessel.example/${language}/hajos/${vessel.slug}/"`,
      );
      expect(html).toContain(
        `${vessel.name.replace("<ship>", "&lt;ship&gt;")} ${language}`,
      );
      expect(html).toContain(
        `href="/${language}/${vessel.operating_area}/hajok"`,
      );
      expect(html).toContain('data-detail-lang="');
      expect(html).toContain('<script type="module"');
      expect(html).toContain("Old &lt;name&gt;");
      expect(html).toMatch(/<dd>\s*<span>\s*0\s*<\/span>\s*<\/dd>/);
      expect(html).toContain('<span lang="en">Ship</span>');
      expect(html).toContain(expected.translationMissing);
      if (language === "hu" || language === "de")
        expect(html).toContain(`${expected.fallbackLanguage}: EN`);
      else expect(html).not.toContain(`${expected.fallbackLanguage}: EN`);
      expect(html).toContain(expected.missing);
      expect(html).toContain(expected.stale);
      expect(html).toContain(expected.recordUpdated);
      expect(html).toContain(
        '<button class="print-button" type="button" data-print>',
      );
      expect(html).toContain(expected.print);
      expect(html).toContain('id="correction-form"');
      expect(html).toContain('name="body"');
      expect(html).toContain('maxlength="2000"');
      expect(html).toContain('data-vessel-id="');
      expect(html).toContain('id="send-correction"');
      const stylesheetPath = html.match(
        /<link rel="stylesheet" href="([^"]+)"/,
      )?.[1];
      const printStyles = stylesheetPath
        ? await readFile(`dist/${stylesheetPath.replace(/^\/+/, "")}`, "utf8")
        : html.match(/<style>([\s\S]*?)<\/style>/)?.[1];
      expect(printStyles).toContain("@media print");
      expect(printStyles).toContain(
        ".site-header,.back-link,.print-button,.feedback-panel{display:none!important}",
      );
      expect(printStyles).toContain("break-inside:avoid");
      expect(html).toContain(
        `${expected.role}: ${vessel.id === 3 ? expected.notSelfPropelled : expected.selfPropelled} · ${expected.notPassengerCertified}`,
      );
      expect(html).toContain('<time datetime="2026-01-01T12:00:00Z">');
      expect(html).toMatch(
        new RegExp(
          `<dt>${expected.power}</dt>\\s*<dd>\\s*<span>\\s*${vessel.id === 3 ? expected.missing : "0 kW"}\\s*</span>`,
        ),
      );
      if (vessel.available_languages.includes("de"))
        expect(html).toContain(`href="/de/hajos/${vessel.slug}/"`);
      expect(html).toContain(expected.certificates);
      if (vessel.id !== 3) {
        expect(html).toContain("UTC");
        expect(html).toContain("&lt;source&gt;");
        const lengthCell = html.match(
          new RegExp(`<dt>${expected.length}</dt>\\s*<dd>([\\s\\S]*?)</dd>`),
        )?.[1];
        expect(lengthCell).toBeDefined();
        expect(lengthCell).toContain("85.50");
        expect(lengthCell).toContain("87.00");
        expect(lengthCell).toContain("&lt;fleet&gt;");
        expect(lengthCell).toContain(expected.confidence);
        expect(lengthCell).toMatch(/<meter [^>]*value="0"/);
        expect(lengthCell).toMatch(/<meter [^>]*value="1"/);
        expect(lengthCell).not.toContain("&lt;unmapped&gt;");
        const otherSection = html.slice(html.indexOf(expected.other));
        expect(otherSection).toContain("&lt;unmapped&gt;");
        expect(otherSection).not.toContain("85.50");
        expect(otherSection).toContain(expected.missing);
        expect(otherSection).not.toContain("<meter");
        expect(html).toContain(expected.registry);
        expect(html).toContain(expected.open);
        expect(html).toContain("&lt;registry&gt;");
        expect(html).toContain("&lt;registry office&gt;");
        expect(html).toContain("&lt;permit&gt;");
        expect(html).toContain("2000-01-01");
        expect(html).toContain("2022-01-01");
        expect(html).toContain("other-origin");
        expect(html).toContain("unknown-dates");
      } else {
        expect(html).not.toContain("&lt;registry&gt;");
        expect(html).not.toContain('<ul class="field-origins"');
        expect(html.slice(html.indexOf(expected.other))).toContain(
          expected.missing,
        );
      }
    }
  }
  const balatonEnglishCatalogue = await readFile(
    "dist/en/balaton/hajok/index.html",
    "utf8",
  );
  expect(balatonEnglishCatalogue).toContain('href="/hu/hajos/balaton-one/"');
  await expect(
    readFile("dist/en/hajos/balaton-one/index.html", "utf8"),
  ).rejects.toThrow();
  const sitemapIndex = await readFile("dist/sitemap.xml", "utf8");
  expect(sitemapIndex).toContain("https://vessel.example/sitemap-1.xml");
  const sitemap = await readFile("dist/sitemap-1.xml", "utf8");
  expect(sitemap).toContain("https://vessel.example/hu/hajos/balaton-one/");
  expect(sitemap).not.toContain("https://vessel.example/en/hajos/balaton-one/");
  expect(sitemap).toContain('hreflang="hu"');
  expect(sitemap).toContain('hreflang="x-default"');
  const robots = await readFile("dist/robots.txt", "utf8");
  expect(robots).toContain("Sitemap: https://vessel.example/sitemap.xml");
  invalidConfidence = true;
  await expect(
    exec("./node_modules/.bin/astro", ["build"], { env }),
  ).rejects.toThrow("Invalid source confidence");
  invalidConfidence = false;
  for (const endpoint of [
    "detail",
    "/identifiers",
    "/certificates",
    "/api/v1/vessel-types",
    "/api/v1/operators",
  ]) {
    failEndpoint = endpoint;
    await expect(
      exec("./node_modules/.bin/astro", ["build"], { env }),
    ).rejects.toThrow();
  }
  failEndpoint = "";
  await expect(
    exec("./node_modules/.bin/astro", ["build"], {
      env: { ...env, API_BASE_URL: "http://127.0.0.1:1" },
    }),
  ).rejects.toThrow();
}, 60_000);
