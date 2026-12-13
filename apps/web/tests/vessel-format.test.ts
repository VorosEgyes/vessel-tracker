import { describe, expect, it } from "vitest";
import {
  formatCountry,
  formatRiverKilometer,
  formatTimestamp,
  formatVesselDate,
  identifierRows,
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

describe("recorded identifier rows", () => {
  const identifier = {
    id: 1,
    identifier_type: "eni",
    origin: "ais",
    is_primary: true,
    value: "38601805",
  };

  it("drops the rows without data instead of showing a no-data wall", () => {
    expect(
      identifierRows(
        { ...identifier, source_name: null, valid_from: null, valid_to: null },
        "hu",
      ),
    ).toEqual([
      ["Eredet", "AIS"],
      ["Érvényesség vége", "Nincs lezárva"],
    ]);
  });

  it("keeps the source and the validity start when they have data", () => {
    expect(
      identifierRows(
        {
          ...identifier,
          source_name: "Saját AIS-vevő (budapest)",
          source_code: "own-ais-budapest",
          valid_from: "2026-12-01",
          valid_to: null,
        },
        "hu",
      ),
    ).toEqual([
      ["Eredet", "AIS"],
      ["Forrás", "Saját AIS-vevő (budapest) (own-ais-budapest)"],
      ["Érvényesség kezdete", "2026. dec. 1."],
      ["Érvényesség vége", "Nincs lezárva"],
    ]);
  });

  it("shows a closed validity period instead of the not-closed note", () => {
    const rows = identifierRows(
      {
        ...identifier,
        source_name: null,
        valid_from: "2026-12-01",
        valid_to: "2026-12-06",
      },
      "en",
    );
    expect(rows).toEqual([
      ["Origin", "AIS"],
      ["Valid from", "1 Dec 2026"],
      ["Valid to", "6 Dec 2026"],
    ]);
  });
});
