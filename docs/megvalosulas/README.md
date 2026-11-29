# Fejlesztési dokumentáció

Az R1 célja a háromnyelvű Duna- és Balaton-hajókatalógus.
A térkép, az élő pozíciók megjelenítése és az útvonaltervezés későbbi
release-ek feladata. A részletes követelmények és a kiadási feltételek:
[funkcióleírás](../funkcio-leiras.md), [release-terv](../release-terv.md).

## Mi az aktuális?

- **Működés és korlátok:** [ALLAPOT.md](ALLAPOT.md). Az R1 nem kész:
  bejelentkezés és szerkesztői írások, hiteles adatok, release-tesztek
  és igazolt telepítés még hiányoznak.
- **Tényleges API-szerződés:** a [generált OpenAPI](../api/v1/openapi.json)
  és az [API-kód](../../apps/api/src/duna/api/).
- **Adatbázis:** a [migrációk](../../db/migrations/versions/); az alap-DDL
  a 02-es tervből generált [schema-v1.1.sql](../../db/ddl/schema-v1.1.sql),
  a későbbi migrációk ezt módosítják.
- **Parancsok és ellenőrzések:** a [justfile](../../justfile) és a
  [CI workflow-k](../../.github/workflows/). A korábbi tesztszámok és
  teljesítménymérések nem bizonyítják a jelenlegi munkafa vagy éles
  környezet állapotát.

A részletes tervek követelményeket és történeti megoldási javaslatokat
is tartalmaznak: egy tervben szereplő endpoint, diagram, példa vagy
„kész” jelölés önmagában **nem bizonyítja**, hogy a funkció működik.
Eltérés esetén a kódot, a szerződést és az állapotot együtt kell ellenőrizni.
A tervekből ne töröljünk géppel feldolgozott DDL- vagy seedblokkokat:
ezeket a generátor és a mérési betöltő használja.

## Folytatás fejlesztőnek vagy AI-agentnek

1. Olvasd el a [release-követelményeket](../release-terv.md), majd az
   [állapot](ALLAPOT.md) érintett részét; ellenőrizd a munkafát és a
   tényleges kódot. A történeti tervek állításait ne tekintsd aktuális
   telepítési vagy tesztigazolásnak.
2. Válassz egy körülhatárolt R1-szeletet, írd le az elfogadási feltételét,
   függőségeit és az adat- vagy jogosultsági korlátait. Nyitott üzleti vagy
   üzemeltetési döntést ne helyettesíts feltételezéssel.
3. Kövesd a meglévő adatútját: FastAPI router → service → repository a
   [backendben](../../apps/api/src/duna/), statikus Astro-oldal és böngészős
   kód a [frontendben](../../apps/web/src/). A buildkori adatok nem
   frissülnek automatikusan; a böngészős keresés és feedback élő API-t igényel.
4. Változás után futtasd a releváns célzott teszteket, és frissítsd az
   állapotot a bizonyított eredménnyel és a megmaradt korlátokkal. API-séma
   változásakor a generált OpenAPI és kliens együtt frissítendő;
   migráció esetén a tényleges migrációs láncot vizsgáld, ne csak az alap-DDL-t.
5. Közös munkafán az írói jogot és a generált kimeneteket előbb egyeztesd:
   [két-agent munkafolyamat](ket-agent-munkafolyamat.md).

### Ellenőrzések és óvintézkedések

- A helyi fejlesztői kapu: `just check`. `DATABASE_URL` nélkül az
  integrációs segédek saját ideiglenes PostgreSQL-t indítanak; ellenőrizd
  a környezetet, mielőtt meglévő adatbázist adnál meg.
- A frontend tesztjei: `pnpm test`; az izolált statikus build és böngészős
  E2E: `just build-frontend`, majd `just test-e2e`, **egymás után**.
  A build és az E2E közös Astro-köztes fájlokat használhat.
- A `just check-release` a fejlesztői kapun túl alkalmazás-, E2E-,
  teljesítmény- és mérési regressziós ellenőrzést is kér. Fejlesztői
  tesztsiker nem jelent release-jóváhagyást.
- `just down`, `just db-reset`, `just db-migrate-down` és `just
  test-reversible` adatvesztést okozhatnak. A visszafordítási teszt csak
  kifejezetten engedélyezett, eldobható adatbázison futtatható. Éles vagy
  megosztott adatot ne használj hozzájuk.
- A helyi függőségek beállítását a [justfile](../../justfile) és a
  [frontend README](../../apps/web/README.md) írja le. Ne másolj
  hitelesítő adatot a dokumentációba vagy a repóba.

## Tervek

| Téma | Dokumentum | Elsősorban |
|---|---|---|
| Stack és szerkezet | [01](megvalosulas-01-stack-es-struktura.md) | architektúra, R1-határok |
| Adatbázis | [02](megvalosulas-02-adatbazis-ddl.md) | alap-DDL, indexek, szerepek, seed |
| API | [03](megvalosulas-03-api-specifikacio.md) | tervezett szerződések |
| AIS | [04](megvalosulas-04-ais-parser.md) | parser és mérési adatút |
| Frontend | [05](megvalosulas-05-frontend-arkitektura.md) | Astro, nyelvek, SEO |
| Szerkesztő | [06](megvalosulas-06-szerkesztoi-felulet.md) | jogosultságok, feedback, import |
| CI/CD | [07](megvalosulas-07-ci-cd-es-kornyezetek.md) | ellenőrzés és tervezett telepítés |
| Tesztelés | [08](megvalosulas-08-teszt-strategia.md) | tesztek és release-kapuk |
| Üzemeltetés | [09](megvalosulas-09-uzemeltetés-es-observability.md) | mentés, monitorozás, üzemeltetés |

Az egyes követelmények tervbeli megfeleltetése:
[funkcióelemzés](../funkcio-elemzes.md). Közös munkafa használatakor:
[két-agent munkafolyamat](ket-agent-munkafolyamat.md).

## Szűk fejlesztési fókusz

Az R1-en belül a meglévő katalógus és szerkesztői alap biztonságos
befejezése, a valós adatok és a kiadási kapuk igazolása az elsődleges.
Ne bővítsük ezt térképpel, ETA-val, push-értesítéssel vagy B2B API-val.
Az offline CSV-elővalidátor **nem** import vagy dry-run; a szezonális
szűrés szabályai és a tényleges publikálási infrastruktúra még nyitottak.

Következő munkához a szerkesztői login és jelszócsere biztonságos teljes
bekötése, a hiteles forrásadatok rendezése, valamint a statikus publikálás
és visszavonás üzemeltetési szerződése külön-külön vizsgálandó. Az
adatok, hozzáférések és deployment hiányát nem lehet tesztekkel pótolni.
