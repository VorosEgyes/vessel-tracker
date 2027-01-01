import { afterEach, describe, expect, it, vi } from "vitest";
import { correctionMessages, submitCorrection } from "../src/lib/feedback";

const originalFetch = globalThis.fetch;

afterEach(() => {
  globalThis.fetch = originalFetch;
  vi.restoreAllMocks();
});

function mockFetch(status: number, body: unknown = {}) {
  const spy = vi.fn(
    async () =>
      new Response(JSON.stringify(body), {
        status,
        headers: { "Content-Type": "application/json" },
      }),
  );
  globalThis.fetch = spy as unknown as typeof fetch;
  return spy;
}

describe("feedback submission", () => {
  it("sends the photo with the consent declaration", async () => {
    const spy = mockFetch(201, { id: 5, status: "new" });
    const result = await submitCorrection("https://api.example.test/", 12, "", {
      content: "aGVsbG8=",
      source: "Fotós",
    });
    expect(result).toBe("success");
    const [url, init] = spy.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("https://api.example.test/api/v1/feedback");
    expect(JSON.parse(String(init.body))).toEqual({
      vessel_id: 12,
      subject: "data_correction",
      category: "data_correction",
      body: "",
      photo: {
        content: "aGVsbG8=",
        source: "Fotós",
        consent: true,
      },
    });
  });

  it("maps photo errors to their own messages", async () => {
    mockFetch(413);
    expect(
      await submitCorrection("https://api.example.test", 12, "szöveg", {
        content: "a",
        source: "x",
      }),
    ).toBe("tooLarge");
    mockFetch(422);
    expect(
      await submitCorrection("https://api.example.test", 12, "szöveg", {
        content: "a",
        source: "x",
      }),
    ).toBe("invalidPhoto");
    mockFetch(422);
    expect(
      await submitCorrection("https://api.example.test", 12, "szöveg"),
    ).toBe("error");
    mockFetch(429);
    expect(
      await submitCorrection("https://api.example.test", 12, "szöveg"),
    ).toBe("rateLimit");
  });

  it("has photo error messages in every language", () => {
    for (const lang of ["hu", "en", "de"] as const) {
      expect(correctionMessages[lang].invalidPhoto.length).toBeGreaterThan(0);
      expect(correctionMessages[lang].tooLarge.length).toBeGreaterThan(0);
    }
  });
});
