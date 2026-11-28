import { areas, catalogFormFields, type Area, type Language } from "./catalog";

export function catalogContext(area: Area, search: string): URLSearchParams {
  const source = new URLSearchParams(search);
  const filters = new URLSearchParams();
  for (const name of [...catalogFormFields, "page"]) {
    const value = source.get(name);
    if (value) filters.set(name, value);
  }
  const context = new URLSearchParams({ catalog_area: area });
  if (filters.size) context.set("catalog_query", filters.toString());
  return context;
}

export function catalogReturnPath(
  lang: Language,
  defaultArea: Area,
  search: string,
): string {
  const input = new URLSearchParams(search);
  const area = areas.find((item) => item === input.get("catalog_area"));
  if (!area) return `/${lang}/${defaultArea}/hajok`;
  const context = catalogContext(area, input.get("catalog_query") ?? "");
  const query = context.get("catalog_query");
  return `/${lang}/${area}/hajok${query ? `?${query}` : ""}`;
}

export function vesselPathWithCatalog(
  path: string,
  area: Area,
  search: string,
): string {
  return `${path}?${catalogContext(area, search)}`;
}
