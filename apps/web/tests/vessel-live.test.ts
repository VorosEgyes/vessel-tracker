import { afterEach, expect, it, vi } from "vitest";
import { vesselLiveState } from "../src/lib/vessel";

/** **A DOM-HARC** -> **a letrejott csomagokkal** ->
 * **a pozicios sorok ellenorzhetok** (a sor a `<div>` burkolatban van,
 * a cimke es az ertek a gyereke). */
function createElement(tag: string) {
  const element: {
    tagName: string;
    textContent: string;
    lang: string;
    className: string;
    type: string;
    src: string;
    alt: string;
    loading: string;
    dataset: Record<string, string>;
    attributes: Record<string, string>;
    children: { textContent: string }[];
    append: (...nodes: { textContent: string }[]) => void;
    replaceChildren: () => void;
    setAttribute: (name: string, value: string) => void;
  } = {
    tagName: tag,
    textContent: "",
    lang: "",
    className: "",
    type: "",
    src: "",
    alt: "",
    loading: "",
    dataset: {},
    attributes: {},
    children: [],
    append: (...nodes: { textContent: string }[]) => {
      element.children.push(...nodes);
    },
    replaceChildren: () => {
      element.children = [];
    },
    setAttribute: (name: string, value: string) => {
      element.attributes[name] = value;
    },
  };
  return element;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.resetModules();
});

function timingNodes(position = { textContent: "" }) {
  return {
    "[data-ais-position]": position,
    "[data-ais-position-row]": { hidden: true },
    "[data-ais-reception]": { textContent: "" },
    "[data-ais-reception-row]": { hidden: true },
  };
}

it("refreshes the last position and allows retry after a failure", async () => {
  const root = { dataset: { vesselId: "7", detailLang: "hu", apiBase: "" } };
  const position = { textContent: "snapshot position" };
  const positionData = { replaceChildren: vi.fn(), append: vi.fn() };
  const location = {
    textContent: "snapshot location",
    replaceChildren: vi.fn(),
    append: vi.fn(),
  };
  const observations = { replaceChildren: vi.fn(), append: vi.fn() };
  const photoImage = { src: "", removeAttribute: vi.fn() };
  // **A FORRAS LINK** (a 2026-12-13-i adatlap-egyszerusites) -> **a
  // szoveg es a href is frissul**.
  const photoSource = { textContent: "", href: "", removeAttribute: vi.fn() };
  const photoRights = { textContent: "" };
  // **AZ URES HELY SOR** -> **a sor elrejtese es megjelenitese**.
  const locationRow = { hidden: true };
  const photo = {
    hidden: true,
    querySelector: (selector: string) =>
      ({
        "[data-photo-image]": photoImage,
        "[data-photo-source]": photoSource,
        "[data-photo-rights]": photoRights,
      })[selector],
  };
  const gallery = { hidden: true, dataset: {}, append: vi.fn() };
  const status = { textContent: "snapshot", hidden: false };
  let retryClick: () => void = () => {};
  const retry = {
    hidden: true,
    addEventListener(_event: string, handler: () => void) {
      retryClick = handler;
    },
  };
  const timing = timingNodes(position);
  const nodes: Record<string, object> = {
    ...timing,
    "[data-ais-position-data]": positionData,
    "[data-ais-status]": status,
    "[data-ais-retry]": retry,
  };
  const panel = {
    dataset: { positionTs: "2026-11-30T10:00:00Z" },
    querySelector: (selector: string) => nodes[selector],
  };
  vi.stubGlobal("window", { location: { origin: "https://example.test" } });
  vi.stubGlobal("document", {
    createElement: (tag: string) => createElement(tag),
    querySelector: (selector: string) =>
      ({
        "[data-vessel-id]": root,
        "#live-ais": panel,
        "#vessel-photo": photo,
        "[data-ais-location]": location,
        "[data-ais-location-row]": locationRow,
        "[data-ais-observations]": observations,
        "[data-photo-gallery]": gallery,
      })[selector],
  });
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(new Response(null, { status: 503 }))
    .mockResolvedValueOnce(
      Response.json({
        data: {
          id: 7,
          last_ais_received_at: "2026-11-30T12:00:00Z",
          last_position_ts: "2026-11-30T13:00:00Z",
          last_position_lat_e7: 475000000,
          last_position_lon_e7: 190000000,
          last_position_sog_mps: "0.00",
          last_position_cog_deg: null,
          last_position_heading_deg: "90.00",
          last_position_source_kind: "ais",
          location_text: "Duna",
          location_parts: [],
          origins: [
            {
              field_name: "ais.inland.convoy_length_m",
              value_snapshot: "100.0",
              origin: "ais",
              observed_at: "2026-11-30T12:00:00Z",
              source_name: "Vevő",
            },
            ...["raim", "dte", "assigned"].map((flag) => ({
              field_name: `ais.19.${flag}`,
              value_snapshot: "0",
              origin: "ais",
              observed_at: "2026-11-30T12:00:00Z",
              source_name: "Vevő",
            })),
            {
              field_name: "ais.class_a.turn_code",
              value_snapshot: "-128",
              origin: "ais",
              observed_at: "2026-11-30T12:00:00Z",
              source_name: "Vevő",
            },
          ],
          // **A KEPEK** (a `0039` bovites) -> **a pozicio 1 a FO KEP** ->
          // **a 2-3 a galeria**.
          photos: [
            {
              id: 21,
              position: 1,
              source: "Fotós",
              rights: "Engedéllyel",
              updated_at: "2026-11-30T12:00:00Z",
            },
            {
              id: 22,
              position: 2,
              source: "Másik fotós",
              rights: "Másik engedéllyel",
              updated_at: "2026-11-30T12:00:00Z",
            },
          ],
        },
      }),
    );
  vi.stubGlobal("fetch", fetcher);
  vi.spyOn(console, "error").mockImplementation(() => {});
  await import("../src/scripts/vessel-live");
  await vi.waitFor(() => expect(retry.hidden).toBe(false));
  expect(status.hidden).toBe(false);
  expect(position.textContent).toBe("snapshot position");

  retryClick();
  await vi.waitFor(() => expect(status.hidden).toBe(true));
  expect(position.textContent).toContain("13:00");
  expect(timing["[data-ais-position-row]"].hidden).toBe(false);
  expect(timing["[data-ais-reception]"].textContent).toContain("12:00");
  expect(timing["[data-ais-reception-row]"].hidden).toBe(false);
  // **A SOROK A `<div>` BURKOLATBAN** (a 2026-12-13-i
  // adatlap-egyszerusites) -> **a cimke es az ertek a gyereke** ->
  // **a hianyzo ertekek sorai kiesnek** (a "Haladasi irany" a
  // fixtureben null, a forras-tipus AIS -> **egyik sem latszik**).
  const positionRowTexts = positionData.append.mock.calls.map(
    (call: unknown[]) =>
      (call[0] as { children: { textContent: string }[] }).children
        .map((child) => child.textContent)
        .join(" | "),
  );
  expect(positionRowTexts).toContain("Szélesség | 47.5000000");
  expect(positionRowTexts).toContain("Sebesség a talajhoz képest (m/s) | 0.00");
  expect(positionRowTexts).not.toContain("Haladási irány (°)");
  expect(positionRowTexts).not.toContain("Nincs adat");
  // **A HELY SOR** -> **a hajon van hely** -> **a sor latszik**.
  expect(locationRow.hidden).toBe(false);
  expect(location.textContent).toBe("Duna");
  expect(photo.hidden).toBe(false);
  expect(gallery.hidden).toBe(false);
  expect(photoSource.textContent).toBe("Fotós");
  expect(photoRights.textContent).toBe("Engedéllyel");
  expect(photoImage.src).toContain("/api/v1/vessels/7/photos/21?v=");
  expect(observations.append).toHaveBeenCalledWith(
    expect.objectContaining({ textContent: "Belvízi kötelék hossza (m)" }),
    expect.objectContaining({
      textContent: expect.stringContaining("100.0 · Vevő"),
    }),
  );
  for (const label of [
    "19-es RAIM-jelzés (0/1)",
    "19-es terminálkészültségi kód (0/1)",
    "19-es kijelölt üzemmód jelzése (0/1)",
  ]) {
    expect(observations.append).toHaveBeenCalledWith(
      expect.objectContaining({ textContent: label }),
      expect.objectContaining({
        textContent: expect.stringContaining("0 · Vevő"),
      }),
    );
  }
  expect(observations.append).toHaveBeenCalledWith(
    expect.objectContaining({
      textContent: "A osztályú fordulási kód (nem fok/perc; -128: nincs adat)",
    }),
    expect.objectContaining({
      textContent: expect.stringContaining("-128 · Vevő"),
    }),
  );
  expect(fetcher).toHaveBeenCalledTimes(2);
});

it("creates the gallery list when the page was built without one", async () => {
  const root = { dataset: { vesselId: "7", detailLang: "hu", apiBase: "" } };
  const status = { textContent: "", hidden: false };
  const panelNodes: Record<string, object> = {
    ...timingNodes(),
    "[data-ais-position-data]": { replaceChildren: vi.fn(), append: vi.fn() },
    "[data-ais-status]": status,
    "[data-ais-retry]": { addEventListener: vi.fn() },
  };
  const photo = {
    hidden: true,
    querySelector: (selector: string) =>
      ({
        "[data-photo-image]": { src: "", removeAttribute: vi.fn() },
        "[data-photo-source]": {
          textContent: "",
          href: "",
          removeAttribute: vi.fn(),
        },
        "[data-photo-rights]": { textContent: "" },
      })[selector],
  };
  // **A HERO-MEDIA KONTÉNER** -> **a lapot galéria nélkül építettük** ->
  // **a `[data-photo-thumbs]` lista nem létezik** -> **a live frissítés
  // létrehozza** -> **a feltöltött galéria kép azonnal látszik**.
  const container = {
    hidden: true,
    dataset: {} as Record<string, string>,
    append: vi.fn(),
  };
  vi.stubGlobal("window", { location: { origin: "https://example.test" } });
  vi.stubGlobal("document", {
    createElement: (tag: string) => createElement(tag),
    querySelector: (selector: string) =>
      ({
        "[data-vessel-id]": root,
        "#live-ais": {
          querySelector: (inner: string) => panelNodes[inner],
        },
        "#vessel-photo": photo,
        "[data-ais-location]": {
          textContent: "",
          replaceChildren: vi.fn(),
          append: vi.fn(),
        },
        "[data-ais-location-row]": { hidden: true },
        "[data-photo-gallery]": container,
      })[selector],
  });
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      Response.json({
        data: {
          id: 7,
          last_position_ts: "2026-11-30T12:00:00Z",
          last_position_lat_e7: 475000000,
          last_position_lon_e7: 190000000,
          location_text: null,
          location_parts: [],
          origins: [],
          photos: [
            {
              id: 22,
              position: 2,
              source: "Másik fotós",
              rights: "Másik engedéllyel",
              updated_at: "2026-11-30T12:00:00Z",
            },
          ],
        },
      }),
    ),
  );
  await import("../src/scripts/vessel-live");
  await vi.waitFor(() => expect(status.hidden).toBe(true));
  expect(container.hidden).toBe(false);
  expect(photo.hidden).toBe(true);
  expect(container.append).toHaveBeenCalled();
  const list = container.append.mock.calls[0]?.[0] as {
    className: string;
    hidden: boolean;
    children: { children: { dataset: Record<string, string> }[] }[];
  };
  expect(list.className).toBe("vessel-gallery");
  expect(list.hidden).toBe(false);
  expect(list.children).toHaveLength(1);
  expect(list.children[0]!.children[0]!.dataset.photoOpen).toBe("0");
  // **A LIGHTBOX LISTÁJA** -> **a mindig aktuális** (a három kép a
  // lapozáshoz).
  expect(container.dataset.photos).toContain('"position":2');
});

it("keeps working when the optional raw AIS panel is missing", async () => {
  const root = { dataset: { vesselId: "7", detailLang: "hu", apiBase: "" } };
  const status = { hidden: false };
  const positionData = { replaceChildren: vi.fn(), append: vi.fn() };
  const panelNodes: Record<string, object> = {
    ...timingNodes(),
    "[data-ais-position-data]": positionData,
    "[data-ais-status]": status,
    "[data-ais-retry]": { addEventListener: vi.fn() },
  };
  const photo = {
    hidden: true,
    querySelector: (selector: string) =>
      ({
        "[data-photo-image]": { src: "", removeAttribute: vi.fn() },
        "[data-photo-source]": {
          textContent: "",
          href: "",
          removeAttribute: vi.fn(),
        },
        "[data-photo-rights]": { textContent: "" },
      })[selector],
  };
  const gallery = { hidden: false, dataset: {} };
  vi.stubGlobal("window", { location: { origin: "https://example.test" } });
  vi.stubGlobal("document", {
    createElement: (tag: string) => createElement(tag),
    querySelector: (selector: string) =>
      ({
        "[data-vessel-id]": root,
        "#live-ais": {
          querySelector: (inner: string) => panelNodes[inner],
        },
        "#vessel-photo": photo,
        "[data-ais-location]": {
          textContent: "",
          replaceChildren: vi.fn(),
          append: vi.fn(),
        },
        "[data-ais-location-row]": { hidden: true },
        "[data-photo-gallery]": gallery,
      })[selector],
  });
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      Response.json({
        data: {
          id: 7,
          last_position_ts: "2026-11-30T12:00:00Z",
          last_position_lat_e7: 475000000,
          last_position_lon_e7: 190000000,
          location_text: null,
          location_parts: [],
          origins: [],
          photos: [],
        },
      }),
    ),
  );
  // **AZ URES BLOKK KIESIK** (a 2026-12-13-i adatlap-egyszerusites) ->
  // **a nyers AIS-panel hiányozhat** -> **a script nem dobhat
  // hibát** -> **a pozicios sorok ettol meg frissulnek**.
  await expect(import("../src/scripts/vessel-live")).resolves.toBeDefined();
  await vi.waitFor(() => expect(status.hidden).toBe(true));
  expect(gallery.hidden).toBe(true);
  expect(positionData.append).toHaveBeenCalledWith(
    expect.objectContaining({
      children: expect.arrayContaining([
        expect.objectContaining({ textContent: "Szélesség" }),
      ]),
    }),
  );
});

it("refreshes location and preserves translation notices even when the position time is unchanged", async () => {
  const location = {
    textContent: "",
    replaceChildren: vi.fn(),
    append: vi.fn(),
  };
  const root = { dataset: { vesselId: "7", detailLang: "hu", apiBase: "" } };
  const status = { hidden: false };
  const panelNodes: Record<string, object> = {
    ...timingNodes({ textContent: "2026-11-30T12:00:00Z" }),
    "[data-ais-position-data]": { replaceChildren: vi.fn(), append: vi.fn() },
    "[data-ais-status]": status,
    "[data-ais-retry]": { addEventListener: vi.fn() },
  };
  const panel = {
    querySelector: (selector: string) => panelNodes[selector],
  };
  const photo = {
    querySelector: () => ({ removeAttribute: vi.fn() }),
  };
  // **AZ URES HELY SOR** -> **a sor elrejtese es megjelenitese**.
  const locationRow = { hidden: true };
  vi.stubGlobal("window", { location: { origin: "https://example.test" } });
  vi.stubGlobal("document", {
    createElement: (tag: string) => createElement(tag),
    querySelector: (selector: string) =>
      ({
        "[data-vessel-id]": root,
        "#live-ais": panel,
        "#vessel-photo": photo,
        "[data-ais-location]": location,
        "[data-ais-location-row]": locationRow,
        "[data-ais-observations]": {
          replaceChildren: vi.fn(),
          append: vi.fn(),
        },
        "[data-photo-gallery]": { hidden: true, dataset: {} },
      })[selector],
  });
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      Response.json({
        data: {
          id: 7,
          last_position_ts: "2026-11-30T12:00:00Z",
          location_text: "Danube, 1200 km",
          location_parts: [
            {
              kind: "waterway",
              text: "Danube",
              translation: { used: "en", fallback: true, missing: false },
            },
            { kind: "river_km", text: "1200 km", translation: null },
            {
              kind: "section",
              text: null,
              translation: { used: null, fallback: false, missing: true },
            },
          ],
          origins: [],
          photos: [],
        },
      }),
    ),
  );
  await import("../src/scripts/vessel-live");
  await vi.waitFor(() => expect(status.hidden).toBe(true));
  // **A HELY SOR LATSZIK** -> **a hajon van hely**.
  expect(locationRow.hidden).toBe(false);
  expect(location.append).toHaveBeenCalledTimes(7);
  expect(location.replaceChildren).toHaveBeenCalled();
  expect(location.append).toHaveBeenCalledWith(
    expect.objectContaining({ textContent: "Danube", lang: "en" }),
  );
  expect(location.append).toHaveBeenCalledWith(
    expect.objectContaining({
      className: "translation-notice",
      textContent: "Más nyelven: EN",
    }),
  );
  expect(location.append).toHaveBeenCalledWith(
    expect.objectContaining({ textContent: "1 200 km" }),
  );
  expect(location.append).toHaveBeenCalledWith(
    expect.objectContaining({
      className: "translation-notice",
      textContent: "Nincs fordítás",
    }),
  );
});

function snapshotFor(vessel: Record<string, unknown>) {
  return JSON.stringify(
    vesselLiveState(
      vessel as unknown as Parameters<typeof vesselLiveState>[0],
      "hu",
    ),
  );
}

function livePage(
  root: { dataset: Record<string, string> },
  options: {
    vessel: Record<string, unknown>;
    position?: { textContent: string };
    location?: {
      textContent: string;
      replaceChildren: ReturnType<typeof vi.fn>;
      append: ReturnType<typeof vi.fn>;
    };
  },
) {
  const position = options.position ?? { textContent: "snapshot position" };
  const positionData = { replaceChildren: vi.fn(), append: vi.fn() };
  const location = options.location ?? {
    textContent: "snapshot location",
    replaceChildren: vi.fn(),
    append: vi.fn(),
  };
  const observations = { replaceChildren: vi.fn(), append: vi.fn() };
  const gallery = { hidden: true, dataset: {} as Record<string, string> };
  const status = { textContent: "snapshot", hidden: false };
  const retry = { hidden: true, addEventListener: vi.fn() };
  const locationRow = { hidden: true };
  const timing = timingNodes(position);
  const panelNodes: Record<string, object> = {
    ...timing,
    "[data-ais-position-data]": positionData,
    "[data-ais-status]": status,
    "[data-ais-retry]": retry,
  };
  const panel = {
    querySelector: (selector: string) => panelNodes[selector],
  };
  const photo = {
    hidden: true,
    querySelector: () => ({ removeAttribute: vi.fn() }),
  };
  vi.stubGlobal("window", { location: { origin: "https://example.test" } });
  vi.stubGlobal("document", {
    createElement: (tag: string) => createElement(tag),
    querySelector: (selector: string) =>
      ({
        "[data-vessel-id]": root,
        "#live-ais": panel,
        "#vessel-photo": photo,
        "[data-ais-location]": location,
        "[data-ais-location-row]": locationRow,
        "[data-ais-observations]": observations,
        "[data-photo-gallery]": gallery,
      })[selector],
  });
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(Response.json({ data: options.vessel })),
  );
  return {
    position,
    positionData,
    location,
    observations,
    gallery,
    status,
    locationRow,
    timing,
  };
}

it("leaves the DOM untouched when the live response matches the build snapshot", async () => {
  const vessel = {
    id: 7,
    last_position_ts: "2026-11-30T12:00:00Z",
    last_ais_received_at: "2026-11-30T12:00:00Z",
    location_text: "Duna",
    location_parts: [],
    origins: [],
    photos: [],
  };
  const root = {
    dataset: {
      vesselId: "7",
      detailLang: "hu",
      apiBase: "",
      liveState: snapshotFor(vessel),
    },
  };
  const page = livePage(root, { vessel });
  await import("../src/scripts/vessel-live");
  await vi.waitFor(() => expect(page.status.hidden).toBe(true));
  expect(page.position.textContent).toBe("snapshot position");
  expect(page.location.textContent).toBe("snapshot location");
  expect(page.location.replaceChildren).not.toHaveBeenCalled();
  expect(page.positionData.replaceChildren).not.toHaveBeenCalled();
  expect(page.positionData.append).not.toHaveBeenCalled();
  expect(page.observations.replaceChildren).not.toHaveBeenCalled();
  expect(page.gallery.dataset.photos).toBeUndefined();
});

it("updates only the changed part of the DOM", async () => {
  const vessel = {
    id: 7,
    last_position_ts: "2026-11-30T12:00:00Z",
    last_ais_received_at: "2026-11-30T12:00:00Z",
    last_position_lat_e7: 475000000,
    last_position_lon_e7: 190000000,
    location_text: "Duna",
    location_parts: [],
    origins: [],
    photos: [],
  };
  const snapshot = {
    ...(JSON.parse(snapshotFor(vessel)) as Record<string, unknown>),
    position: "2026-11-30T10:00:00Z",
  };
  const root = {
    dataset: {
      vesselId: "7",
      detailLang: "hu",
      apiBase: "",
      liveState: JSON.stringify(snapshot),
    },
  };
  const page = livePage(root, { vessel });
  await import("../src/scripts/vessel-live");
  await vi.waitFor(() => expect(page.status.hidden).toBe(true));
  expect(page.position.textContent).toContain("12:00");
  expect(page.timing["[data-ais-position-row]"].hidden).toBe(false);
  expect(page.timing["[data-ais-reception]"].textContent).toBe("");
  expect(page.location.replaceChildren).not.toHaveBeenCalled();
  expect(page.positionData.replaceChildren).not.toHaveBeenCalled();
  expect(page.observations.replaceChildren).not.toHaveBeenCalled();
  expect(page.gallery.dataset.photos).toBeUndefined();
});
