# Vessel Tracker

**Hajókatalógus a Dunához – egyetlen AIS-vevőből.**

A projekt a budapesti Duna-vevő (`bud01`) által észlelt hajók kereshető,
háromnyelvű (hu · en · de) katalógusa, szerkesztői felülettel és
nyilvános API-val.

**Hatókör:** R1 – az egyetlen vevő észlelt hajói, forrással és idővel jelölt
adatokkal, a szerkesztő javítható adataival. Nincs térkép, nincs útvonal,
nincs Balaton-katalógus, nincs élő pozíció-stream. A pontos szabályok:
[funkcióleírás](docs/funkcio-leiras.md).

> **Az R1 még nem kész.** A kód működik, de a kiadási kapu piros; a nyitott
> blokkolók (a terület-szivárgás, a kiadási infrastruktúra) listája a
> [kiadási feltételekben](docs/release-terv.md) van. A dokumentumok
> **célállapotot** írnak le, nem készültségi igazolást.

## Gyors indítás

```bash
just setup          # a Python virtuális környezet + a frontend függőségek
just up             # a helyi compose + a migrációk
just check          # a fejlesztői kapu (lint, típus, tesztek, DDL, OpenAPI)
```

A `just`, az `uv` és a `pnpm` telepítése nélkül a receptek egyenértékűek
közvetlenül is futtathatók — a konkrét parancsok a
[fejlesztési indexben](docs/megvalosulas/README.md#3-a-kapuk) vannak.

## A repó térképe

| Útvonal | Mi van benne |
|---|---|
| `apps/api/` | A FastAPI alkalmazás (a végpontok, az ORM, a dekóler, a szolgáltatások). |
| `apps/web/` | Az Astro statikus frontend (a katalógus, a kereső, az adatlap, a szerkesztő). |
| `packages/api-client/` | A generált TypeScript kliens. |
| `db/migrations/` | Az Alembic migrációk. |
| `db/ddl/` | A séma forrásfájlja és a belőle generált DDL. |
| `db/tools/` | A DDL-generátor és a DDL-validátor. |
| `scripts/ci/` | A kapu futtatók és a minőségi riportok. |
| `scripts/dev/` | A mérés betöltője. |
| `scripts/ais-receiver/` | A vevő oldali eszközök. |
| `infra/` | A compose fájlok (local, staging, production). |
| `docs/` | A hatókör, a kiadási feltételek, a vevő, az adatút, a telepítés. |

## A dokumentáció

| Dokumentum | Tartalom |
|---|---|
| [docs/funkcio-leiras.md](docs/funkcio-leiras.md) | **A hatókör.** Mit mutat a katalógus, mi az adatlap szabály, mi nincs az R1-ben. |
| [docs/release-terv.md](docs/release-terv.md) | **A kiadás.** A kapuk, a feltételek, a nyitott blokkolók. |
| [docs/megvalosulas/README.md](docs/megvalosulas/README.md) | **A fejlesztés.** A repó térképe, a kapuk, a séma, a mérés betöltése. |
| [docs/ais-vevo-terv.md](docs/ais-vevo-terv.md) | A vevő: a hardver, a szoftver, a telephely. |
| [docs/ingest-terv.md](docs/ingest-terv.md) | Az adatút: a vevőtől az adatbázisig. |
| [docs/pi-eloallitas.md](docs/pi-eloallitas.md) | A vevő előállítása (AIS + ADS-B egy Pi-on). |
| [docs/deployment-first-run.md](docs/deployment-first-run.md) | Az első telepítés lépésről lépésre. |
| [docs/api/v1/openapi.json](docs/api/v1/openapi.json) | A generált API-szerződés. |
| [docs/megvalosulas/ket-agent-munkafolyamat.md](docs/megvalosulas/ket-agent-munkafolyamat.md) | A két-agent munkafolyamat szabályai. |

> **A repóban nincs történeti anyag.** A korábbi mérési jelentések, a
> munkanaplók és a lecserélt terv-sorozat törlendő: ami korábbi döntés kell,
> a git-történet a helye. A dokumentáció a jelenlegi állapotot írja le.

## Az adatok

- **Egy forrás:** a budapesti AIS-vevő. A korábbi mérési futások eredménye
  történelmi adat, nem terméktartalom.
- **A mező eredete megmarad:** minden ismert értékhez tudjuk, hogy AIS-
  megfigyelés, szerkesztői javítás vagy operátori állítás, és mikor származott.
- **A kézi adatok opcionálisak**, a keresés, a biztonságos szerkesztés és az
  import megmarad.
