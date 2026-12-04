import { expect, it, vi } from "vitest";

it("resolves requested, fallback and missing lock languages without inventing links", async () => {
  vi.resetModules();
  const locks = [
    { id: 1, code: "<lock>", port_id: 1, available_languages: ["hu", "de"] },
    { id: 2, code: "fallback", port_id: 1, available_languages: ["en"] },
    { id: 3, code: "missing", port_id: 1, available_languages: [] },
    { id: 4, code: "lake-lock", port_id: 2, available_languages: ["hu"] },
  ];
  const fetcher = vi
    .spyOn(globalThis, "fetch")
    .mockImplementation(async (input) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      if (url.pathname === "/api/v1/waterways")
        return Response.json({
          data: [{ id: 1, code: "DUNA" }],
          meta: { page: 1, has_more: false },
        });
      if (url.pathname === "/api/v1/ports")
        return Response.json({
          data: [{ id: 1, waterway_id: 1 }],
          meta: { page: 1, has_more: false },
        });
      if (url.pathname === "/api/v1/locks")
        return Response.json({
          data: locks,
          meta: { page: 1, has_more: false },
        });
      const lock = locks.find((item) => url.pathname.endsWith(`/${item.id}`))!;
      const language = url.searchParams.get("lang");
      return Response.json({
        data: {
          ...lock,
          name: `<${language}>`,
          name_language: language,
          name_fallback: false,
        },
        meta: { total: 1 },
      });
    });
  try {
    const { lockListForBuild } = await import("../src/lib/locks");
    expect(await lockListForBuild("https://locks.test", "de")).toEqual([
      { id: 1, code: "<lock>", link: { id: 1, name: "<de>", language: "de" } },
      {
        id: 2,
        code: "fallback",
        link: { id: 2, name: "<en>", language: "en" },
      },
      { id: 3, code: "missing", link: null },
    ]);
    expect(
      fetcher.mock.calls.some(([input]) => {
        const url = new URL(
          input instanceof Request ? input.url : String(input),
        );
        return url.pathname === "/api/v1/locks/3";
      }),
    ).toBe(false);
  } finally {
    fetcher.mockRestore();
  }
});

it("rejects a detail response that cannot represent the generated language", async () => {
  vi.resetModules();
  const lock = { id: 1, code: "lock", port_id: 1, available_languages: ["de"] };
  const fetcher = vi
    .spyOn(globalThis, "fetch")
    .mockImplementation(async (input) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      if (url.pathname === "/api/v1/waterways")
        return Response.json({
          data: [{ id: 1, code: "DUNA" }],
          meta: { page: 1, has_more: false },
        });
      if (url.pathname === "/api/v1/ports")
        return Response.json({
          data: [{ id: 1, waterway_id: 1 }],
          meta: { page: 1, has_more: false },
        });
      return Response.json(
        url.pathname === "/api/v1/locks"
          ? { data: [lock], meta: { page: 1, has_more: false } }
          : {
              data: {
                ...lock,
                name: "Wrong language",
                name_language: "hu",
                name_fallback: true,
              },
            },
      );
    });
  try {
    const { lockListForBuild } = await import("../src/lib/locks");
    await expect(
      lockListForBuild("https://inconsistent.test", "de"),
    ).rejects.toThrow("Inconsistent lock data");
  } finally {
    fetcher.mockRestore();
  }
});

it("returns an empty lock list", async () => {
  vi.resetModules();
  const fetcher = vi
    .spyOn(globalThis, "fetch")
    .mockImplementation(async (input) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      return Response.json({
        data:
          url.pathname === "/api/v1/waterways" ? [{ id: 1, code: "DUNA" }] : [],
        meta: { page: 1, has_more: false },
      });
    });
  try {
    const { lockListForBuild } = await import("../src/lib/locks");
    expect(await lockListForBuild("https://empty.test", "hu")).toEqual([]);
  } finally {
    fetcher.mockRestore();
  }
});
