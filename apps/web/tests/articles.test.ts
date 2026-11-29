import { expect, it } from "vitest";
import { renderArticleMarkdown } from "../src/lib/articles";

it("renders Markdown while removing raw HTML and dangerous URLs", async () => {
  const html = await renderArticleMarkdown(
    "# Heading\n\n**bold** [safe](https://example.com) [bad](javascript:alert%281%29)\n\n<script>alert(1)</script><img src=x onerror=alert(1)>",
  );
  expect(html).toContain("<h1>Heading</h1>");
  expect(html).toContain("<strong>bold</strong>");
  expect(html).toContain('href="https://example.com"');
  expect(html).not.toContain("javascript:");
  expect(html).not.toContain("<script");
  expect(html).not.toContain("onerror");
});
