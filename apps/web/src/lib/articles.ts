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
    empty: "Nincs megjeleníthető cikk ezen az oldalon.",
    error: "A cikkek nem érhetők el. Próbáld újra később.",
    missing: "A cikk nem található vagy már nem érhető el.",
    nojs: "A cikkek megjelenítéséhez JavaScript szükséges.",
    back: "Vissza a cikkekhez",
    page: "Oldal",
    category: "Kategória",
    published: "Közzétéve",
  },
  en: {
    title: "Articles",
    loading: "Loading articles…",
    empty: "No articles are available on this page.",
    error: "Articles are unavailable. Please try again later.",
    missing: "This article was not found or is no longer available.",
    nojs: "JavaScript is required to display articles.",
    back: "Back to articles",
    page: "Page",
    category: "Category",
    published: "Published",
  },
  de: {
    title: "Artikel",
    loading: "Artikel werden geladen…",
    empty: "Auf dieser Seite sind keine Artikel verfügbar.",
    error:
      "Artikel sind nicht verfügbar. Bitte versuchen Sie es später erneut.",
    missing:
      "Dieser Artikel wurde nicht gefunden oder ist nicht mehr verfügbar.",
    nojs: "Für die Anzeige der Artikel ist JavaScript erforderlich.",
    back: "Zurück zu den Artikeln",
    page: "Seite",
    category: "Kategorie",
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
