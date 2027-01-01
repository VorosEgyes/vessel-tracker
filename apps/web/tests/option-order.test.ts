import { describe, expect, it } from "vitest";
import {
  compareOptionLabels,
  sortOptionEntries,
  type OptionEntry,
} from "../src/lib/option-order";

describe("dropdown option order", () => {
  it("sorts the entries by the displayed label", () => {
    const entries: OptionEntry[] = [
      ["ERI_8430", "tolóhajó (ERI_8430)"],
      ["ERI_8000", "a hajó típusa ismeretlen (belvízi)"],
      ["ERI_8030", "konténerhajó (ERI_8030)"],
    ];
    expect(sortOptionEntries(entries).map((entry) => entry[1])).toEqual([
      "a hajó típusa ismeretlen (belvízi)",
      "konténerhajó (ERI_8030)",
      "tolóhajó (ERI_8430)",
    ]);
  });

  it("does not modify the given list", () => {
    const entries: OptionEntry[] = [
      ["b", "Balaton"],
      ["a", "Duna"],
    ];
    sortOptionEntries(entries);
    expect(entries.map((entry) => entry[0])).toEqual(["b", "a"]);
  });

  it("uses the Hungarian collation for the accented letters", () => {
    expect(compareOptionLabels("Balaton", "Duna")).toBeLessThan(0);
    expect(compareOptionLabels("Ismeretlen", "RNW")).toBeLessThan(0);
    expect(compareOptionLabels("RNW", "Üzemeltetői adat")).toBeLessThan(0);
  });

  it("breaks the tie of the equal labels by the value", () => {
    const entries: OptionEntry[] = [
      ["2", "Duna"],
      ["1", "Duna"],
    ];
    expect(sortOptionEntries(entries).map((entry) => entry[0])).toEqual([
      "1",
      "2",
    ]);
  });
});
