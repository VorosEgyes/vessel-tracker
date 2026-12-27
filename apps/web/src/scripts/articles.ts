import { createApiClient, type components } from "@vessel-tracker/api-client";
import { articleMessages, renderArticleMarkdown } from "../lib/articles";
import { locales, referenceOptionLabel, type Language } from "../lib/catalog";

const root = document.querySelector<HTMLElement>("#articles");
const status = document.querySelector<HTMLElement>("#articles-status");
const retry = document.querySelector<HTMLButtonElement>("#articles-retry");
const results = document.querySelector<HTMLUListElement>("#articles-results");
const detail = document.querySelector<HTMLElement>("#article-detail");
const title = document.querySelector<HTMLElement>("#article-title");
const translation = document.querySelector<HTMLElement>("#article-translation");
const metadata = document.querySelector<HTMLElement>("#article-meta");
const body = document.querySelector<HTMLElement>("#article-body");
const back = document.querySelector<HTMLAnchorElement>("#article-back");
const categoryFilter = document.querySelector<HTMLElement>(
  "#article-category-filter",
);
const categories = document.querySelector<HTMLElement>("#article-categories");
const categoriesStatus = document.querySelector<HTMLElement>(
  "#article-categories-status",
);
const categoriesList = document.querySelector<HTMLUListElement>(
  "#article-categories-list",
);
const categoriesPagination = document.querySelector<HTMLElement>(
  "#article-categories-pagination",
);
const categoriesPrevious = document.querySelector<HTMLButtonElement>(
  "#article-categories-previous",
);
const categoriesNext = document.querySelector<HTMLButtonElement>(
  "#article-categories-next",
);
const categoriesPageLabel = document.querySelector<HTMLElement>(
  "#article-categories-page",
);
const categoriesRetry = document.querySelector<HTMLButtonElement>(
  "#article-categories-retry",
);
const pagination = document.querySelector<HTMLElement>("#articles-pagination");
const previous =
  document.querySelector<HTMLAnchorElement>("#articles-previous");
const next = document.querySelector<HTMLAnchorElement>("#articles-next");
const pageLabel = document.querySelector<HTMLElement>("#articles-page");
if (
  !root ||
  !status ||
  !retry ||
  !results ||
  !detail ||
  !title ||
  !translation ||
  !metadata ||
  !body ||
  !back ||
  !categoryFilter ||
  !categories ||
  !categoriesStatus ||
  !categoriesList ||
  !categoriesPagination ||
  !categoriesPrevious ||
  !categoriesNext ||
  !categoriesPageLabel ||
  !categoriesRetry ||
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
const category = query.get("category");
const pageValues = query.getAll("page");
const rawPage = pageValues[0] ?? "1";
const parsedPage = Number(rawPage);
const page =
  pageValues.length <= 1 &&
  /^[1-9]\d*$/.test(rawPage) &&
  Number.isSafeInteger(parsedPage) &&
  Number.isSafeInteger((parsedPage - 1) * 50) &&
  Number.isSafeInteger(parsedPage + 1)
    ? parsedPage
    : null;
for (const link of document.querySelectorAll<HTMLAnchorElement>(
  "[data-article-language]",
)) {
  link.search = query.toString();
}

function articleUrl(slugValue: string, listPage: number): string {
  return `/${lang}/cikkek/?${new URLSearchParams({
    slug: slugValue,
    ...(listPage > 1 ? { page: String(listPage) } : {}),
    ...(category !== null ? { category } : {}),
  })}`;
}

function pageUrl(listPage: number, listCategory: string | null): string {
  const params = new URLSearchParams();
  if (listPage > 1) params.set("page", String(listPage));
  if (listCategory !== null) params.set("category", listCategory);
  const search = params.toString();
  return `/${lang}/cikkek/${search ? `?${search}` : ""}`;
}

function categoryContent(article: components["schemas"]["ArticleSummary"]) {
  const fragment = document.createDocumentFragment();
  fragment.append(`${t.category}: `);
  const name = document.createElement("span");
  name.textContent = article.category_name;
  if (article.category_name_translation.used)
    name.lang = article.category_name_translation.used;
  if (article.category_name.trim()) {
    const link = document.createElement("a");
    link.href = pageUrl(1, article.category);
    link.append(name);
    fragment.append(link);
  } else {
    fragment.append(name);
  }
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
let categoriesGeneration = 0;
let categoriesRequest: AbortController | undefined;
let categoriesPage = 1;
let categoriesRetryPage = 1;

async function loadCategories(targetPage: number) {
  categoriesRequest?.abort();
  const controller = new AbortController();
  categoriesRequest = controller;
  const current = ++categoriesGeneration;
  categoriesRetryPage = targetPage;
  categories!.hidden = false;
  categoriesList!.replaceChildren();
  categoriesPagination!.hidden = true;
  categoriesRetry!.hidden = true;
  categoriesStatus!.textContent = t.loading;
  try {
    const response = await client.GET("/api/v1/article-categories", {
      params: { query: { lang, page: targetPage, per_page: 50 } },
      cache: "no-store",
      signal: controller.signal,
    });
    if (current !== categoriesGeneration) return;
    if (
      !response.response.ok ||
      !response.data ||
      response.data.meta.page !== targetPage
    )
      throw new Error(
        `Article categories request failed: HTTP ${response.response.status}`,
      );
    for (const item of response.data.data) {
      const row = document.createElement("li");
      const link = document.createElement("a");
      link.href = pageUrl(1, item.code);
      if (item.code === category) link.setAttribute("aria-current", "page");
      link.textContent = item.name.trim() ? item.name : t.categoryUnnamed;
      if (item.name_translation.used) link.lang = item.name_translation.used;
      row.append(link);
      if (item.name.trim())
        row.append(
          referenceOptionLabel(
            {
              name: item.name,
              name_language: item.name_translation.used ?? null,
              name_fallback:
                item.name_translation.fallback || item.name_translation.missing,
            },
            lang,
          ).slice(item.name.length),
        );
      categoriesList!.append(row);
    }
    categoriesPage = targetPage;
    categoriesStatus!.textContent = response.data.data.length
      ? ""
      : t.categoryEmpty;
    categoriesPageLabel!.textContent = `${t.page} ${targetPage}`;
    categoriesPrevious!.disabled = targetPage <= 1;
    categoriesNext!.disabled = !response.data.meta.has_more;
    categoriesPagination!.hidden =
      targetPage === 1 && !response.data.meta.has_more;
  } catch (error) {
    if (current !== categoriesGeneration) return;
    console.error("Article categories request failed", error);
    categoriesStatus!.textContent = t.categoryError;
    categoriesRetry!.hidden = false;
  }
}

categoriesPrevious.addEventListener(
  "click",
  () => void loadCategories(categoriesPage - 1),
);
categoriesNext.addEventListener(
  "click",
  () => void loadCategories(categoriesPage + 1),
);
categoriesRetry.addEventListener(
  "click",
  () => void loadCategories(categoriesRetryPage),
);

async function load(reloadCategories = true) {
  activeRequest?.abort();
  const controller = new AbortController();
  activeRequest = controller;
  const currentGeneration = ++generation;
  status!.textContent = t.loading;
  retry!.textContent = t.retry;
  retry!.hidden = true;
  try {
    if (slug !== null) {
      back!.href = pageUrl(page ?? 1, category);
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

    categoryFilter!.hidden = category === null;
    if (reloadCategories) void loadCategories(1);
    if (page === null) {
      results!.replaceChildren();
      pagination!.hidden = true;
      status!.textContent = t.invalidPage;
      retry!.textContent = t.resetPage;
      retry!.hidden = false;
      return;
    }
    const response = await client.GET("/api/v1/articles", {
      params: {
        query: {
          lang,
          page,
          per_page: 50,
          ...(category !== null ? { category } : {}),
        },
      },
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
      link.href = articleUrl(article.slug, page);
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
    previous!.href = pageUrl(page - 1, category);
    next!.hidden = !response.data.meta.has_more;
    next!.href = pageUrl(page + 1, category);
    pagination!.hidden = page === 1 && !response.data.meta.has_more;
  } catch (error) {
    if (currentGeneration !== generation) return;
    console.error("Article request failed", error);
    status!.textContent = t.error;
    retry!.hidden = false;
  }
}

retry.addEventListener("click", () => {
  if (slug === null && page === null) {
    location.href = pageUrl(1, category);
    return;
  }
  void load(false);
});
void load();
window.addEventListener("pagehide", () => {
  generation++;
  activeRequest?.abort();
  categoriesGeneration++;
  categoriesRequest?.abort();
  detail.hidden = true;
  body.replaceChildren();
  results.replaceChildren();
});
window.addEventListener("pageshow", (event) => {
  if (event.persisted) void load();
});
