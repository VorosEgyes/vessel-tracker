# TypeScript API-kliens

A `@vessel-tracker/api-client` csomag a FastAPI OpenAPI-sémájából generált
típusokra épülő, `openapi-fetch` alapú kliens. Böngészőben és szerveroldalon is
használható. A csomag `private`: nincs publikálás, a repón belül a web
alkalmazás fogyasztja.

## A használat

```typescript
import { createApiClient } from "@vessel-tracker/api-client";

const client = createApiClient({ baseUrl: "http://localhost:8000" });
const { data, error, response } = await client.GET("/api/v1/vessels", {
  params: { query: { area: "duna", lang: "hu" } },
});
if (error) {
  console.error("API-hiba:", response.status, error);
} else {
  console.log(data.data);
}
```

HTTP-hiba esetén az `error` és a `response` tér vissza; hálózati hiba esetén a
kérés kivételt dob. A `baseUrl`-t a fogyasztó környezete adja meg.

A kliens autentikációt nem kezel: a szerkesztői végpontokhoz szükséges cookie-t
a hívó környezetnek kell biztosítania (böngészőben a `credentials` opció, a
statikus build idején a kliens nem hív szerkesztői végpontot).

## A generálás

A `src/generated.ts` a `docs/api/v1/openapi.json` sémából készül
(`openapi-typescript`), a `src/index.ts` pedig a `createApiClient` burkoló. A
generátor a `scripts/generate.mjs`:

- `pnpm api:generate` — frissíti a `docs/api/v1/openapi.json` sémát és a
  `src/generated.ts` típusokat;
- `pnpm api:check` — újragenerál, és hibával leáll, ha bármelyik eltér a kódtól.

Alapértelmezésben a generátor `uv run python`-t használ; meglévő Python
környezethez az `API_PYTHON` változóban adható meg az interpreter útvonala.
Adatbázis nem szükséges.

## A kapuk

| Kapu | Parancs |
|---|---|
| `just openapi` | `pnpm api:generate` |
| `just openapi-check` | `pnpm api:check` |
| `just test-api-client` | a csomag `vitest` tesztjei |
| `pnpm --filter @vessel-tracker/api-client typecheck` | `tsc --noEmit` |

Az `api:check` a `just check` része, ezért a kliens és az API eltérése a
fejlesztői kapun kiderül.

## A korlátok és a fejlesztési irányok

- A generált típusok csak fordítási időben védenek; a futásidejű válasz
  validálása nincs, így egy nem séma szerinti válasz csendben átcsúszik. Ha a
  kliens nyilvános fogyasztóhoz kerül, érdemes válaszvalidációt (vagy
  `zod`-sémát a generált típusok mellé) bevezetni.
- A `generated.ts` a repóban van, ezért a kliens és az API eltérése csak a
  generátor futtatásakor derül ki — a kapu ezt fedezi, de a generálás nem
  automatikus a szerkesztéskor.
- A csomag verziója `0.1.0`; a web alkalmazás a forrásból hivatkozik rá, így a
  törő változások a repón belül kezelhetők.
