# Vessel Tracker

**Hajókatalógus a Dunához – egyetlen AIS-vevőből.**

A projekt a budapesti Duna-vevő (`bud01`) által észlelt hajók kereshető,
háromnyelvű (hu · en · de) katalógusa, szerkesztői felülettel és nyilvános API-val.

**Hatókör:** R1 – az egyetlen vevő észlelt hajói, forrással és idővel jelölt adatokkal,
a szerkesztő javítható adataival. Nincs térkép, nincs útvonal, nincs Balaton-katalógus,
nincs élő pozíció-stream. A pontos szabályok: [funkcióleírás](docs/funkcio-leiras.md).

## Gyors indítás

```bash
just setup          # a Python virtuális környezet + a frontend függőségek
just up             # a helyi compose + a migrációk
just check          # a fejlesztői kapu (lint, típus, tesztek, DDL, OpenAPI)
```

A `just`, az `uv` és a `pnpm` telepítése nélkül a receptek egyenértékűek közvetlenül
is futtathatók — a konkrét parancsok a
[fejlesztési indexben](docs/megvalosulas/README.md#3-a-kapuk) vannak.

## A repó térképe

| Útvonal | Mi van benne |
|---|---|
| `apps/api/` | A FastAPI alkalmazás (a végpontok, az ORM, a dekóder, a szolgáltatások). |
| `apps/web/` | Az Astro statikus frontend (a katalógus, a kereső, az adatlap, a szerkesztő). |
| `packages/api-client/` | A generált TypeScript kliens. |
| `db/migrations/` | Az Alembic migrációk. |
| `db/ddl/` | A séma forrásfájlja és a belőle generált DDL. |
| `db/tools/` | A DDL-generátor és a DDL-validátor. |
| `scripts/ci/` | A kapu futtatók, a build segédek és a minőségi riportok. |
| `scripts/dev/` | A betöltők (a napi állapot, a mérés, a képek). |
| `scripts/ais-receiver/` | A vevő oldali eszközök. |
| `infra/` | A compose fájlok, a deploy, a mentés, a watchdog. |
| `docs/` | A hatókör, a kiadás, a vevő, az adatút, a telepítés, a fejlesztési irányok. |

## A dokumentáció

| Dokumentum | Tartalom |
|---|---|
| [docs/funkcio-leiras.md](docs/funkcio-leiras.md) | **A hatókör.** Mit mutat a katalógus, mi az adatlap szabálya, mi nincs az R1-ben. |
| [docs/release-terv.md](docs/release-terv.md) | **A kiadás.** A kapuk, a feltételek, a deploy menete. |
| [docs/fejlesztesi-iranyok.md](docs/fejlesztesi-iranyok.md) | **A következő lépések.** A kódreview megállapításai, súlyosság szerint rendezve. |
| [docs/megvalosulas/README.md](docs/megvalosulas/README.md) | **A fejlesztés.** A repó térképe, a kapuk, a séma, az adatút. |
| [docs/hajoadatlap-terv.md](docs/hajoadatlap-terv.md) | A hajóadatlap felépítése (a statikus és a dinamikus nézet). |
| [docs/pozicio-modell-terv.md](docs/pozicio-modell-terv.md) | A pozíciomodell: a legutolsó pozíció tárolása, a napi lehúzás. |
| [docs/ais-vevo-terv.md](docs/ais-vevo-terv.md) | A vevő: a hardver, a szoftver, a telephely. |
| [docs/ingest-terv.md](docs/ingest-terv.md) | Az adatút: a vevőtől az adatbázisig. |
| [docs/adatbetoltes-utmutato.md](docs/adatbetoltes-utmutato.md) | Az adatbetöltés üzemeltetése lépésről lépésre. |
| [docs/pi-eloallitas.md](docs/pi-eloallitas.md) | A vevő előállítása (AIS + ADS-B egy Pi-on). |
| [docs/deployment-first-run.md](docs/deployment-first-run.md) | Az első telepítés lépésről lépésre. |
| [docs/megvalosulas/09-uzemeltetés-es-observability.md](docs/megvalosulas/09-uzemeltetés-es-observability.md) | Az üzemeltetés, a mentés, a watchdog. |
| [docs/megvalosulas/ket-agent-munkafolyamat.md](docs/megvalosulas/ket-agent-munkafolyamat.md) | A két-agent munkafolyamat szabályai. |
| [docs/api/v1/openapi.json](docs/api/v1/openapi.json) | A generált API-szerződés. |

> **A repóban nincs történeti anyag.** A dokumentumok a jelenlegi állapotot írják le;
> ami korábbi döntés, annak a git-történet a helye. A `CHANGELOG.md` az egyetlen
> történeti jellegű fájl.

## Az üzem

- **Két környezet, egy gép:** a staging és a production ugyanazon a NAS-on fut, LAN-címen
  érhető el. A GitHub-hosted runner nem éri el a NAS-t, ezért a deploy a LAN-on lévő
  gépről indul (`just deploy-staging`, `just deploy-production`).
- **A production kapuja:** a `release/*` ág és a GitHub `production` environment
  jóváhagyása; a deploy előtt a `infra/check-production-approval.sh` ellenőrzi a
  jóváhagyott SHA-t.
- **A napi adatút:** a vevő hajnalban elküldi a hajónkénti állapotot (CSV), a NAS
  fogadja, a napi betöltő 05:17-kor írja az adatbázisba, és `job_run` bejegyzést hagy.
- **A web statikus:** az oldalak a build idején készülnek az API-ból, ezért adatváltozás
  után web rebuild és deploy kell, különben a felület a régi adatot szolgálja ki.

## Az adatok

- **Egy forrás:** a budapesti AIS-vevő. A korábbi mérési futások eredménye történelmi
  adat, nem terméktartalom.
- **A mező eredete megmarad:** minden ismert értékhez tudjuk, hogy AIS-megfigyelés,
  szerkesztői javítás vagy operátori állítás, és mikor származott.
- **A kézi adatok opcionálisak**, a keresés, a biztonságos szerkesztés és az import
  megmarad.
