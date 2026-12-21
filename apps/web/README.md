# Hajókatalógus frontend

Astro statikus katalógus magyar, angol és német nyelven. A hajó-, kikötő-, zsilip-,
szakasz- és hajótípus-oldalak a build idején készülnek az API-ból; a keresés, a
katalógus szűrése és lapozása, a kikötőlista, a cikkek és a visszajelzés a böngészőből
az élő API-t használják.

**Hatókör:** egyetlen publikált terület van, a `duna`. A `balaton` területhez nem
készül oldal, és a build hibát dob, ha egy `duna` útvonalra nem `duna` területű hajó
kerülne (`src/lib/vessel.ts`, `collectVesselStaticPaths`).

## Fejlesztés

```sh
pnpm install --frozen-lockfile
API_BASE_URL=http://localhost:8000 pnpm --filter @vessel-tracker/web dev
SITE_URL=http://localhost:4321 API_BASE_URL=http://localhost:8000 pnpm --filter @vessel-tracker/web build
pnpm --filter @vessel-tracker/web preview
```

- `API_BASE_URL` — a build és a dev szerver számára elérhető API-cím, megadása kötelező.
- `PUBLIC_API_BASE_URL` — a böngészőben futó kódba épülő API-cím; alapértelmezésben
  ugyanazon eredeten az `/api/v1` útvonalat hívja, élesben a reverse proxy irányítja az
  API-ra. Eltérő eredet esetén az API CORS-beállításában a webes originnek szerepelnie
  kell.
- `SITE_URL` — a production buildnél kötelező, az oldal HTTPS-originje útvonal nélkül;
  az Astro ellenőrzi az alakját, és hibával leáll, ha hiányzik.
- `DATA_VERSION` — a Docker build argumentuma, a statikus build gyorsítótár-kulcsának
  része, hogy az adatváltozás újrafuttassa a buildet.

Az API hibája a buildet megszakítja, a böngészőben pedig hibaüzenetet jelenít meg.

## Oldalak

| Útvonal | Típus | Indexelhető |
|---|---|---|
| `/` | nyelvválasztó | igen |
| `/{lang}/duna/hajok/` | katalógus: buildkori első oldal, kliensoldali szűrés és lapozás (50/oldal) | igen |
| `/{lang}/duna/kereses/` | találati oldal (`/api/v1/search`, legfeljebb 100 találat) | nem |
| `/{lang}/kereses/` | átirányító, csak `?area=duna` esetén | nem |
| `/{lang}/hajos/{slug}/` | statikus hajóadatlap | igen |
| `/{lang}/hajoadatlap/?id=N` | dinamikus adatlap | nem |
| `/{lang}/hajotipusok/` és `/{lang}/hajotipusok/{slug}/` | hajótípusok | lista nem, adatlap igen |
| `/{lang}/kikotok/` és `/{lang}/kikotok/p-{id}/` | kikötők | lista nem, adatlap igen |
| `/{lang}/zsilipek/` és `/{lang}/zsilipek/z-{id}/` | zsilipek | lista nem, adatlap igen |
| `/{lang}/szakaszok/` és `/{lang}/szakaszok/s-{id}/` | folyószakaszok | lista nem, adatlap igen |
| `/{lang}/uzemeltetok/` és `/{lang}/uzemeltetok/{id}/` | üzemeltetők és flottaoldalak | nem |
| `/{lang}/cikkek/` | cikkek (kliensoldali) | nem |
| `/szerkeszto/*` | szerkesztői felület (magyar, `/api/admin/v1/*` + CSRF) | nem |
| `/robots.txt`, `/sitemap.xml`, `/sitemap-{n}.xml`, `/vessel-paths.json` | generált végpontok | – |

A hajóadatlap szerkezetét a [hajóadatlap-dokumentum](../../docs/hajoadatlap-terv.md) írja
le.

## Viselkedés

- **Katalógus:** a szűrők (hajótípus, kategória, üzemeltető, állapot, bizonyosság,
  mozgó hajók) és a rendezés az URL-ben maradnak lapozás és visszalépés közben. A
  szűrőopciók a buildkor betöltött referencialistákból jönnek, ezért a következő
  buildig nem frissülnek; a hiányzó fordítást a felület jelzi.
- **Keresés:** a fejléc keresője névre vagy pontos azonosítóra keres, a találati oldal
  legfeljebb 100 találatot mutat, és pontosabb keresést kér, ha több van.
- **Hajóadatlap:** a statikus oldal a buildkori adatot mutatja, az „Utolsó ismert
  helyzet" blokkot kliensoldali script frissíti az `/api/v1/vessels/{id}` végpontról.
  A statikus oldal csak azokon a nyelveken készül el, amelyeken a hajónak van neve.
- **Képek:** hajónként legfeljebb három kép (fő kép és két galériakép), a kép-néző
  natív `<dialog>`, lapozással és billentyűzettel.
- **Visszajelzés:** az adatlap és a kereső űrlapja a `POST /api/v1/feedback` végpontra
  küld. Az API a hajó létezését az olvasási kapcsolattal ellenőrzi, a visszajelzést
  külön, minimális jogosultságú `anon` kapcsolaton írja; ehhez futásidőben
  `ANON_DATABASE_URL` szükséges, hiányában a végpont 503-at ad. A beküldés IP-címenként
  óránként legfeljebb öt kérésre korlátozott, a szöveg legfeljebb 2000 karakter. A
  korlát egy API-workerre érvényes; több worker esetén megosztott tárolóra kell váltani.
- **Nyelv:** a nyelvváltás URL-prefixxel történik; a `site_lang` cookie csak a kezdőlap
  ajánlásához kell.

## Nemzetközi működés és indexelhetőség

- Az i18n modulonkénti `as const` szótárakban él (`src/lib/*.ts`), a kulcshalmaz
  mindhárom nyelven azonos; a hiányzó fordítást a `TranslationNotice` jelzi.
- A katalógus- és részoldalak canonical és `hreflang` linkeket kapnak, az adatlap
  `x-default` linket és `Vehicle` JSON-LD leírást is.
- A sitemap-index és a 45 000 URL-enként darabolt sitemap ugyanazt a nyelvhalmazt
  használja; a `robots.txt` a sitemap-indexre mutat.
- A keresőoldal, a szekciólisták, a cikkek és a szerkesztői oldalak `noindex` jelölést
  kapnak.

## Build és kiszolgálás

- A build `node:22-alpine` képen fut, a kimenetet `nginx:alpine` szolgálja ki.
- A buildoldali hívások modul-szintű Promise-gyorsítótárat használnak; bármely API-hiba
  vagy inkonzisztens válasz kivételt dob, tehát nincs csendes, hiányos oldal.
- Az nginx `try_files $uri $uri/ $uri/index.html =404` szabállyal szolgál ki, az
  `absolute_redirect off` beállítással a 301 relatív marad (a host és a port megmarad),
  a HTML `no-cache`, a `/_astro/` egy évig immutable, a `/vessel-paths.json` `no-cache`.
- Saját 404 oldal nincs; a hiányzó útvonal az nginx alapértelmezett 404-ét adja.

## Ismert korlátok

- A statikus tartalom csak rebuilddel frissül; automatikus rebuild-hook nincs, és a
  build után felvett hajó linkje a dinamikus oldalra vezet.
- JavaScript nélkül a buildkori lista és az adatlapok láthatók, az interaktív szűrés,
  a lapozás, a keresés, a kikötőlista és a cikkek nem működnek.
- A szekciók (cikkek, üzemeltetők) befelé mutató linkje és sitemap-bejegyzése hiányzik;
  a javítás a [fejlesztési irányok](../../docs/fejlesztesi-iranyok.md) 3.2 pontjában van.
