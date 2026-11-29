import { createApiClient, type components } from "@vessel-tracker/api-client";
import { articleMessages, renderArticleMarkdown } from "../lib/articles";
import { locales, referenceOptionLabel, type Language } from "../lib/catalog";

const root = document.querySelector<HTMLElement>("#articles");
const status = document.querySelector<HTMLElement>("#articles-status");
const results = document.querySelector<HTMLUListElement>("#articles-results");
const detail = document.querySelector<HTMLElement>("#article-detail");
const title = document.querySelector<HTMLElement>("#article-title");
const translation = document.querySelector<HTMLElement>("#article-translation");
const metadata = document.querySelector<HTMLElement>("#article-meta");
const body = document.querySelector<HTMLElement>("#article-body");
const back = document.querySelector<HTMLAnchorElement>("#article-back");
const pagination = document.querySelector<HTMLElement>("#articles-pagination");
const previous =
  document.querySelector<HTMLAnchorElement>("#articles-previous");
const next = document.querySelector<HTMLAnchorElement>("#articles-next");
const pageLabel = document.querySelector<HTMLElement>("#articles-page");
if (
  !root ||
  !status ||
  !results ||
  !detail ||
  !title ||
  !translation ||
  !metadata ||
  !body ||
  !back ||
  !pagination ||
  !previous ||
  !next ||
  !pageLabel
)
  throw new Error("Article page is incomplete");

const lang = root.dataset.lang as Language;
const t = articleMessages[lang];
const client = createApiClient({
  baseUrl: root.dataset.apiBase || location.origin,
});
const query = new URLSearchParams(location.search);
const slug = query.get("slug");
for (const link of document.querySelectorAll<HTMLAnchorElement>(
  "[data-article-language]",
)) {
  link.search = query.toString();
}

function articleUrl(slugValue: string): string {
  return `/${lang}/cikkek/?${new URLSearchParams({ slug: slugValue })}`;
}

function pageUrl(page: number): string {
  return `/${lang}/cikkek/?${new URLSearchParams({ page: String(page) })}`;
}

function categoryContent(article: components["schemas"]["ArticleSummary"]) {
  const fragment = document.createDocumentFragment();
  fragment.append(`${t.category}: `);
  const name = document.createElement("span");
  name.textContent = article.category_name;
  if (article.category_name_translation.used)
    name.lang = article.category_name_translation.used;
  fragment.append(name);
  const label = referenceOptionLabel(
    {
      name: article.category_name,
      name_language: article.category_name_translation.used ?? null,
      name_fallback:
        article.category_name_translation.fallback ||
        article.category_name_translation.missing,
    },
    lang,
  );
  fragment.append(label.slice(article.category_name.length));
  return fragment;
}

let generation = 0;
let activeRequest: AbortController | undefined;

async function load() {
  activeRequest?.abort();
  const controller = new AbortController();
  activeRequest = controller;
  const currentGeneration = ++generation;
  status!.textContent = t.loading;
  try {
    if (slug !== null) {
      back!.hidden = false;
      const response = await client.GET("/api/v1/article", {
        params: { query: { slug, lang } },
        cache: "no-store",
        signal: controller.signal,
      });
      if (currentGeneration !== generation) return;
      if (response.response.status === 404) {
        status!.textContent = t.missing;
        return;
      }
      if (!response.response.ok || !response.data)
        throw new Error(
          `Article request failed: HTTP ${response.response.status}`,
        );
      const article = response.data.data;
      const rendered = await renderArticleMarkdown(article.body_md);
      if (currentGeneration !== generation) return;
      title!.textContent = article.title;
      title!.lang = article.name_language;
      body!.lang = article.name_language;
      body!.innerHTML = rendered;
      translation!.textContent = referenceOptionLabel(
        {
          name: article.title,
          name_language: article.name_language,
          name_fallback: article.name_fallback,
        },
        lang,
      )
        .slice(article.title.length)
        .replace(/^ · /, "");
      metadata!.replaceChildren(categoryContent(article));
      if (article.published_at)
        metadata!.append(
          ` · ${t.published}: ${new Intl.DateTimeFormat(locales[lang], { dateStyle: "medium", timeZone: "UTC" }).format(new Date(article.published_at))}`,
        );
      detail!.hidden = false;
      status!.textContent = "";
      return;
    }

    const rawPage = query.get("page") ?? "1";
    if (!/^[1-9]\d*$/.test(rawPage) || !Number.isSafeInteger(Number(rawPage)))
      throw new Error("Invalid article page");
    const page = Number(rawPage);
    const response = await client.GET("/api/v1/articles", {
      params: { query: { lang, page, per_page: 50 } },
      cache: "no-store",
      signal: controller.signal,
    });
    if (currentGeneration !== generation) return;
    if (
      !response.response.ok ||
      !response.data ||
      response.data.meta.page !== page
    )
      throw new Error(
        `Articles request failed: HTTP ${response.response.status}`,
      );
    const list = document.createDocumentFragment();
    for (const article of response.data.data) {
      const item = document.createElement("li");
      const link = document.createElement("a");
      link.href = articleUrl(article.slug);
      link.textContent = article.title;
      link.lang = article.name_language;
      item.append(link);
      const label = referenceOptionLabel(
        {
          name: article.title,
          name_language: article.name_language,
          name_fallback: article.name_fallback,
        },
        lang,
      );
      item.append(document.createTextNode(label.slice(article.title.length)));
      item.append(" · ", categoryContent(article));
      if (article.summary) {
        const summary = document.createElement("p");
        summary.lang = article.name_language;
        summary.textContent = article.summary;
        item.append(summary);
      }
      list.append(item);
    }
    results!.replaceChildren(list);
    status!.textContent = response.data.data.length ? "" : t.empty;
    pageLabel!.textContent = `${t.page} ${page}`;
    previous!.hidden = page === 1;
    previous!.href = pageUrl(page - 1);
    next!.hidden = !response.data.meta.has_more;
    next!.href = pageUrl(page + 1);
    pagination!.hidden = page === 1 && !response.data.meta.has_more;
  } catch (error) {
    if (currentGeneration !== generation) return;
    console.error("Article request failed", error);
    status!.textContent = t.error;
  }
}

void load();
window.addEventListener("pagehide", () => {
  generation++;
  activeRequest?.abort();
  detail.hidden = true;
  body.replaceChildren();
  results.replaceChildren();
});
window.addEventListener("pageshow", (event) => {
  if (event.persisted) void load();
});
