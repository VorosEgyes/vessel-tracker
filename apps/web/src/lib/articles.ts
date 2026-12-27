import { unified } from "unified";
import remarkParse from "remark-parse";
import remarkGfm from "remark-gfm";
import remarkRehype from "remark-rehype";
import rehypeSanitize from "rehype-sanitize";
import rehypeStringify from "rehype-stringify";
import type { Language } from "./catalog";

export const articleMessages = {
  hu: {
    title: "Cikkek",
    loading: "Cikkek betöltése…",
    retry: "Újrapróbálás",
    empty: "Nincs megjeleníthető cikk ezen az oldalon.",
    error: "A cikkek nem érhetők el. Próbáld újra később.",
    invalidPage: "Érvénytelen oldalszám.",
    resetPage: "Vissza az első oldalra",
    missing: "A cikk nem található vagy már nem érhető el.",
    nojs: "A cikkek megjelenítéséhez JavaScript szükséges.",
    back: "Vissza a cikkekhez",
    page: "Oldal",
    category: "Kategória",
    categoryFilter: "Kategóriaszűrés aktív.",
    allCategories: "Összes cikk",
    categoryList: "Cikk-kategóriák",
    categoryError: "A kategóriák nem érhetők el.",
    categoryEmpty: "Nincs elérhető kategória.",
    categoryUnnamed: "Névtelen kategória",
    categoryRetry: "Kategóriák újrapróbálása",
    published: "Közzétéve",
  },
  en: {
    title: "Articles",
    loading: "Loading articles…",
    retry: "Try again",
    empty: "No articles are available on this page.",
    error: "Articles are unavailable. Please try again later.",
    invalidPage: "Invalid page number.",
    resetPage: "Return to the first page",
    missing: "This article was not found or is no longer available.",
    nojs: "JavaScript is required to display articles.",
    back: "Back to articles",
    page: "Page",
    category: "Category",
    categoryFilter: "Category filter active.",
    allCategories: "All articles",
    categoryList: "Article categories",
    categoryError: "Categories are unavailable.",
    categoryEmpty: "No categories are available.",
    categoryUnnamed: "Unnamed category",
    categoryRetry: "Retry categories",
    published: "Published",
  },
  de: {
    title: "Artikel",
    loading: "Artikel werden geladen…",
    retry: "Erneut versuchen",
    empty: "Auf dieser Seite sind keine Artikel verfügbar.",
    error:
      "Artikel sind nicht verfügbar. Bitte versuchen Sie es später erneut.",
    invalidPage: "Ungültige Seitenzahl.",
    resetPage: "Zurück zur ersten Seite",
    missing:
      "Dieser Artikel wurde nicht gefunden oder ist nicht mehr verfügbar.",
    nojs: "Für die Anzeige der Artikel ist JavaScript erforderlich.",
    back: "Zurück zu den Artikeln",
    page: "Seite",
    category: "Kategorie",
    categoryFilter: "Kategorienfilter aktiv.",
    allCategories: "Alle Artikel",
    categoryList: "Artikelkategorien",
    categoryError: "Kategorien sind nicht verfügbar.",
    categoryEmpty: "Keine Kategorien verfügbar.",
    categoryUnnamed: "Unbenannte Kategorie",
    categoryRetry: "Kategorien erneut laden",
    published: "Veröffentlicht",
  },
} satisfies Record<Language, Record<string, string>>;

const markdown = unified()
  .use(remarkParse)
  .use(remarkGfm)
  .use(remarkRehype)
  .use(rehypeSanitize)
  .use(rehypeStringify);

export async function renderArticleMarkdown(source: string): Promise<string> {
  return String(await markdown.process(source));
}
