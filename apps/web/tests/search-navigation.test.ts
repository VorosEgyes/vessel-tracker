import { describe, expect, it } from "vitest";
import {
  searchReturnPath,
  validSearchContext,
  vesselPathWithSearch,
} from "../src/lib/search-navigation";

describe("search return navigation", () => {
  it("preserves the area and encodes the query for each detail language", () => {
    const path = vesselPathWithSearch(
      "/en/hajos/ship/",
      "balaton",
      "Árvíz & /?#",
    );
    const context = validSearchContext(
      new URL(path, "https://local").search,
      "balaton",
    );
    expect(context).not.toBeNull();
    expect(searchReturnPath("de", "balaton", context!)).toBe(
      "/de/balaton/kereses/?q=%C3%81rv%C3%ADz+%26+%2F%3F%23",
    );
    expect(validSearchContext(`?${context}`, "balaton")?.toString()).toBe(
      context!.toString(),
    );
  });

  it("rejects foreign, mismatched and ambiguous areas or queries", () => {
    for (const search of [
      "?search_area=//evil.test&search_query=ship",
      "?search_area=balaton&search_query=ship",
      "?search_area=duna&search_area=balaton&search_query=ship",
      "?search_area=duna&search_query=ship&search_query=other",
      "?search_area=duna&search_query=x",
      "?search_area=duna",
    ]) {
      expect(validSearchContext(search, "duna")).toBeNull();
    }
  });

  it("treats a URL-like query as data rather than a destination", () => {
    const context = validSearchContext(
      `?${new URLSearchParams({ search_area: "duna", search_query: "//evil.test/?x=1&y=2" })}`,
      "duna",
    );
    expect(searchReturnPath("hu", "duna", context!)).toBe(
      "/hu/duna/kereses/?q=%2F%2Fevil.test%2F%3Fx%3D1%26y%3D2",
    );
  });
});
