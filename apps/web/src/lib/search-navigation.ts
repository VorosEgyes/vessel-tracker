import { areas, type Area, type Language } from "./catalog";

export function searchContext(area: Area, query: string): URLSearchParams {
  return new URLSearchParams({ search_area: area, search_query: query });
}

export function vesselPathWithSearch(
  path: string,
  area: Area,
  query: string,
): string {
  return `${path}?${searchContext(area, query)}`;
}

export function validSearchContext(
  search: string,
  detailArea: Area,
): URLSearchParams | null {
  const params = new URLSearchParams(search);
  const sourceAreas = params.getAll("search_area");
  const queries = params.getAll("search_query");
  const area = areas.find((item) => item === sourceAreas[0]);
  const query = queries[0]?.trim() ?? "";
  if (
    sourceAreas.length !== 1 ||
    queries.length !== 1 ||
    !area ||
    area !== detailArea ||
    [...query].length < 2
  )
    return null;
  return searchContext(area, query);
}

export function searchReturnPath(
  lang: Language,
  area: Area,
  context: URLSearchParams,
): string {
  const query = new URLSearchParams({ q: context.get("search_query") ?? "" });
  return `/${lang}/${area}/kereses/?${query}`;
}
