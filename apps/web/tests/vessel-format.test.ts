import { describe, expect, it } from "vitest";
import {
  formatCountry,
  formatRiverKilometer,
  formatTimestamp,
  formatVesselDate,
  identifierValidity,
  photoParts,
  photoUrl,
  sortIdentifiers,
  splitPhotos,
  formatVesselNumber,
} from "../src/lib/vessel";

describe("vessel localization", () => {
  it("shows a localized operator country without guessing from the vessel flag", () => {
    expect(formatCountry("DE", "hu")).toBe("Németország (DE)");
    expect(formatCountry("DE", "de")).toBe("Deutschland (DE)");
    expect(formatCountry("DE", "en")).toBe("Germany (DE)");
    expect(formatCountry("XX", "en")).toBe("XX");
    expect(formatCountry(null, "en")).toBe("No data");
    expect(() => formatCountry("invalid", "en")).toThrow();
  });
  it("formats exact decimal strings without losing digits", () => {
    expect(formatVesselNumber("1250.50", "hu")).toBe("1\u00a0250,50");
    expect(formatVesselNumber("1250.50", "de")).toBe("1.250,50");
    expect(formatVesselNumber("1250.50", "en")).toBe("1,250.50");
    expect(formatVesselNumber("9007199254740993123.01", "en")).toBe(
      "9,007,199,254,740,993,123.01",
    );
    expect(formatVesselNumber("-0.05", "hu")).toBe("-0,05");
    expect(formatVesselNumber(0, "en")).toBe("0");
    expect(() => formatVesselNumber("not-a-number", "en")).toThrow();
    expect(() => formatVesselNumber(0.1, "en")).toThrow();
  });

  it("localizes the API's rounded river kilometer without changing its value", () => {
    expect(formatRiverKilometer("1642 km", "hu")).toBe("1\u00a0642 km");
    expect(formatRiverKilometer("1642 km", "de")).toBe("1.642 km");
    expect(formatRiverKilometer("1642 km", "en")).toBe("1,642 km");
    expect(formatRiverKilometer("0 km", "en")).toBe("0 km");
    expect(formatRiverKilometer("-1642 km", "en")).toBe("-1,642 km");
    expect(() => formatRiverKilometer("invalid", "en")).toThrow();
  });

  it("formats date-only values in UTC and rejects invalid dates", () => {
    expect(formatVesselDate("2026-05-14", "hu")).toBe("2026. máj. 14.");
    expect(formatVesselDate("2026-05-14", "de")).toBe("14. Mai 2026");
    expect(formatVesselDate("2026-05-14", "en")).toBe("14 May 2026");
    expect(formatVesselDate(null, "en")).toBe("No data");
    expect(() => formatVesselDate("2026-02-30", "en")).toThrow();
    expect(() => formatVesselDate("2026-05-14T00:00:00Z", "en")).toThrow();
    expect(formatTimestamp("2026-05-14T12:00:00Z", "en")).toContain("14 May");
  });
});

describe("vessel identifiers", () => {
  const identifier = {
    id: 1,
    identifier_type: "eni",
    origin: "ais",
    is_primary: true,
    value: "38601805",
  };

  it("shows no validity when the period is unknown", () => {
    expect(
      identifierValidity(
        { ...identifier, valid_from: null, valid_to: null },
        "hu",
      ),
    ).toBeNull();
  });

  it("marks the open end of the validity period", () => {
    expect(
      identifierValidity(
        { ...identifier, valid_from: "2026-12-01", valid_to: null },
        "hu",
      ),
    ).toBe("érvényes 2026. dec. 1. – …");
  });

  it("shows a closed validity period", () => {
    expect(
      identifierValidity(
        { ...identifier, valid_from: "2026-12-01", valid_to: "2026-12-06" },
        "en",
      ),
    ).toBe("valid 1 Dec 2026 – 6 Dec 2026");
  });

  it("puts the ENI, the MMSI and the call sign first", () => {
    const sorted = sortIdentifiers([
      { ...identifier, id: 3, identifier_type: "callsign" },
      { ...identifier, id: 2, identifier_type: "mmsi" },
      { ...identifier, id: 4, identifier_type: "internal_code" },
      { ...identifier, id: 1, identifier_type: "eni" },
    ]);
    expect(sorted.map((entry) => entry.identifier_type)).toEqual([
      "eni",
      "mmsi",
      "callsign",
      "internal_code",
    ]);
  });
});

describe("vessel photos", () => {
  const photo = (id: number, position: number) => ({
    id,
    position,
    source: "Fotós (https://example.test/photo.jpg)",
    rights: "Engedéllyel",
    updated_at: "2026-12-13T10:00:00Z",
  });

  it("separates the main photo from the gallery", () => {
    const { main, gallery } = splitPhotos([
      photo(3, 3),
      photo(1, 1),
      photo(2, 2),
    ]);
    expect(main?.id).toBe(1);
    expect(gallery.map((entry) => entry.id)).toEqual([2, 3]);
  });

  it("has no main photo when the first position is empty", () => {
    const { main, gallery } = splitPhotos([photo(2, 2)]);
    expect(main).toBeNull();
    expect(gallery.map((entry) => entry.id)).toEqual([2]);
  });

  it("asks for the photo by its own identity", () => {
    const entry = photo(7, 1);
    expect(photoUrl("https://api.test", 9, entry)).toBe(
      "https://api.test/api/v1/vessels/9/photos/7?v=2026-12-13T10%3A00%3A00Z",
    );
  });

  it("keeps the source link and the rights apart", () => {
    const parts = photoParts("https://api.test", 9, photo(7, 2));
    expect(parts.sourceLabel).toBe("Fotós");
    expect(parts.sourceUrl).toBe("https://example.test/photo.jpg");
    expect(parts.rights).toBe("Engedéllyel");
    expect(parts.position).toBe(2);
  });
});
