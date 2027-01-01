import type { Language } from "./catalog";

/** **A LEGÖRDÜLŐ EGY OPCIÓJA** -> **az érték és a megjelenített címke**. */
export type OptionEntry = readonly [value: string, label: string];

/** **A LEGÖRDÜLŐK ABC-SORRENDJE** -> **a megjelenített címke szerint
 * rendez** (a magyar a megfelelő `lang` kolációt használja) -> **a
 * rendezés stabil** (azonos címke esetén az érték dönt). */
export function compareOptionLabels(
  left: string,
  right: string,
  lang: Language = "hu",
): number {
  return left.localeCompare(right, lang);
}

/** **A LEGÖRDÜLŐ ÉRTÉKKÉSZLETE** -> **a megjelenített címke szerint
 * ABC-sorrendben** -> **a rendezés a másolatot nem állítja át**. */
export function sortOptionEntries(
  entries: readonly OptionEntry[],
  lang: Language = "hu",
): OptionEntry[] {
  return [...entries].sort(
    (left, right) =>
      compareOptionLabels(left[1], right[1], lang) ||
      left[0].localeCompare(right[0], lang),
  );
}
