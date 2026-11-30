# Fejlesztési dokumentáció

Az R1 célja a háromnyelvű Duna- és Balaton-hajókatalógus.
A térkép, az élő pozíciók megjelenítése és az útvonaltervezés későbbi
release-ek feladata. A részletes követelmények és a kiadási feltételek:
[funkcióleírás](../funkcio-leiras.md), [release-terv](../release-terv.md).

## Mi az aktuális?

- **Működés és korlátok:** [ALLAPOT.md](ALLAPOT.md). Az R1 nem kész:
  a hiteles adatok, a release-tesztek és az igazolt telepítés még
  hiányoznak; a szerkesztői alap (a bejelentkezés, a jelszócsere, a
  mezőjavítás, a kérelmek, a konfliktusok, az import) elkészült.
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

## Munka egy feladaton

Az AI-végrehajtás rövid szabályai: [AGENTS.md](../../AGENTS.md).
A konkrét felhasználói kérés jelöli ki a határt; általános folytatáskérésnél
egy kicsi R1-szelet elegendő. Csak az érintett állapotot, követelményt és
kódot kell elolvasni; a régi tervek nem automatikus munkalisták.

Változtatáskor a meglévő megoldást és a célzott ellenőrzéseket részesítsd
előnyben. A kapcsolódó dokumentációt akkor frissítsd, ha a leírt szerződés
vagy korlát változik; nem kell minden ütemből munkanaplót készíteni.
API-séma változásakor az OpenAPI és a generált kliens együtt frissítendő;
migrációnál a tényleges migrációs láncot kell vizsgálni.
Második agent csak akkor szükséges, ha a feladat vagy a felhasználó kéri;
közös munkafán a [két-agent szabályok](ket-agent-munkafolyamat.md) védenek.

### Ellenőrzések és óvintézkedések

- A helyi teljes fejlesztői kapu: `just check`; egy célzott változtatás
  ellenőrzésére nem kell automatikusan minden lépését futtatni.
  `DATABASE_URL` nélkül az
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

**Az első telepítés és ellenőrzés:** a
[telepítési útmutató](../deployment-first-run.md) — **a helyi ellenőrzés
először** (a teljes lánc a saját gépeden), majd a staging, a
DB-szerepek, a `.env`, a gyakori csapdák és a rollback.

Az egyes követelmények tervbeli megfeleltetése:
[funkcióelemzés](../funkcio-elemzes.md). Közös munkafa használatakor:
[két-agent munkafolyamat](ket-agent-munkafolyamat.md).

## Szűk fejlesztési fókusz

Az R1-en belül a meglévő katalógus és szerkesztői alap biztonságos
befejezése, a valós adatok és a kiadási kapuk igazolása az elsődleges.
Ne bővítsük ezt térképpel, ETA-val, push-értesítéssel vagy B2B API-val.
Az offline CSV-elővalidátor **nem** import vagy dry-run; a szezonális
szűrés szabályai és a tényleges publikálási infrastruktúra még nyitottak.

A szerkesztői login, a hiteles forrásadatok és a statikus publikálás nyitott
területek, nem automatikusan elindítandó feladatok. Az adatok, hozzáférések
és deployment hiányát nem lehet tesztekkel pótolni.
Az élő MQTT-worker R2; előtte a tényleges üzenetszerződés, forrásazonosítás
és írási/idempotencia-viselkedés tisztázandó. Rebuild-hookhoz előbb a
deploy-platformot, eseményforrást és jogosultságot kell meghatározni;
ezeket nem szabad kitalálni.
