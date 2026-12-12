# Pozíciómodellek terve — az előzménytábla megszüntetése

**Verzió:** 1.0 (2026-12-05)
**Kapcsolódó dokumentumok:** [`ingest-terv.md`](ingest-terv.md) (az adatút terve) ·
[`funkcio-leiras.md`](funkcio-leiras.md) (a hatókör) ·
[`release-terv.md`](release-terv.md) (a kiadás) ·
[`megvalosulas/README.md`](megvalosulas/README.md) (a fejlesztési index) ·
[`../CHANGELOG.md`](../CHANGELOG.md) (a változások)

> **A dokumentum a modellváltást írja le**, nem a készültségi igazolást.
> Az aktuális állapotot a kóddal és a [kiadási feltételekkel](release-terv.md)
> együtt vizsgáld.

---

## 0. A döntés egy mondatban

> **A `position` előzménytábla megszűnik: a katalógusnak a hajók
> LEGUTOLSÓ pozíciója kell, nem a mozgásuk története.** A nyers adat a
> vevőn marad, a termékadatbázisba **a legutolsó állapot** kerül — és
> ezzel megszűnik a VPS-méret blokkolója és a multi-node dedup-kérdés.

**A döntést a felhasználó hozta (2026-12-05):**
- a pozíció-előzmény **törölhető**;
- a frissítési gyakoriság **naponta** elég (nem kell élő adat);
- a folyó-km (`river_km`) **elhagyható**;
- a VPS-re költözés **a tesztek sikere után** történik.

---

## 1. Miért kell a változás

### 1.1 Az R1-ben nincs szükség a pozíció-történetre

**A funkcióleírás szerint** az R1-ben **nincs térkép és nincs
útvonaltervezés** → nincs trajektória.

**A kód szerint** a `position` tábla **egyetlen dolgot** szolgál ki:

| A felhasználás | Hogyan |
|---|---|
| a `vessel_last_position` nézet | `DISTINCT ON (vessel_id)` → **a legutolsó** |
| a `moving` szűrő (`vessel_repo.py`) | `last_position_ts > now() - 24h` **ÉS** `sog_mps > 0` → **egy pillanatnyi érték** |
| a hajóadatlap (`vessel_detail_repo.py`) | a nézet egy sora → **egy érték** |

**Egyetlen lekérdezés sem használja a `position` előzményét.**

### 1.2 A `position` előzmény a VPS-terv legnagyobb blokkolója

| | a mostani modell | az új modell |
|---|---|---|
| a `position` mérete (90 nap) | **~27 millió sor ≈ 5 GB/hó, 15–25 GB összesen** | **0** |
| a DB | növekszik, a TTL-re van hangolva | **fix, ~200 MB** (a 157 hajó + a referenciaadatok) |
| a VPS-lemezigény | DB + heti mentés + WAL-archive ≈ **a DB méretének 3×-a** | **a DB mérete** |
| a `deployment-first-run.md` | *„a VPS lemezméretének tervezése → **blokkoló**"* | **a blokkoló megszűnik** |

### 1.3 A multi-node dedup-kérdés

A `position` PRIMARY KEY `(vessel_id, ts)` **másodperces felbontású**. Két
node ugyanazt a hajót látva → **a második node üzenete konfliktusba
ütközik** → az `ON CONFLICT DO NOTHING` **eldobja** → élő adatnál ez
**vízvesztés**.

**Az új modellben nincs dedup-kulcs:** a frissebb `ts` nyer
(`WHERE EXCLUDED.last_position_ts > vessel.last_position_ts`) → **a
multi-node átfedés nem veszít adatot**.

> **A dedup-kérdés a `position` tábla eltávolításával megszűnik** →
> nem kell külön dönteni a PK-ről.

---

## 2. A mért tények

### 2.1 A vevő már most is előállítja a szükséges adatot

**A `bud01` vevő (AIS-catcher v0.71) az `ais_state` táblát folyamatosan
frissíti** — ez a vevő **összesített állapota hajónként**, nem a
nyers üzenetfolyam:

| A `ais_state` mezője | Jelentés |
|---|---|
| `mmsi` | a hajó azonosítója (a kulcs) |
| `received_at` | **a frissesség** (a vevő folyamatosan írja) |
| `first_seen` | mikor láttuk először |
| `lat`, `lon` | a legutolsó pozíció |
| `speed`, `course`, `heading`, `status` | a mozgás |
| `shipname`, `callsign`, `shiptype`, `imo` | a hajó adatai |
| `to_bow`, `to_stern`, `to_port`, `to_starboard` | a méretek |
| `destination`, `draught`, `eta` | az út adatai |
| `station_id` | a vevő (a `bud01` → `1`) |

**A mérés (2026-12-05, a `bud01`):**

| | |
|---|---|
| az `ais_state` sorszáma | **572** (a hajók száma) |
| a frissesség | **folyamatos** (percenként 1–66 sor frissül) |
| a `shipname`-et tartalmazó hajók | 297 |
| az `ais_state` mérete | **~0,1 MB** |

### 2.2 A terhelés

| | a nyers `ais.db` | az `ais_state` |
|---|---|---|
| a fájl mérete a Pi-n | **821 MB** | ~0,1 MB |
| a napi lehúzás ideje | **~4 perc** (a 762 MB-os másolat + a 762 MB-os átvitel) | **~1 másodperc** |
| a heti lehúzás fájlja a NAS-on | 762 MB | ~0,1 MB |

**A napi lehúzás a `ais_state`-tel: a nyers adat helyett a kész állapot
megy át** → a NAS/VPS lemezigénye a nyers fájlok nélkül ~0.

> **A nyers `ais.db` a Pi-n marad** → a mérési elemzés megmarad, a
> `scripts/ais-receiver/report_*.sh` eszközök működnek.

### 2.3 A sebesség egysége

**A vevő a `speed` mezőt KNOTBAN adja** (a mérésben 0,1–72,3 knot, az
átlag 10,9) → a termékadatbázis `sog_mps`-t vár (m/s) → **a betöltő
konvertál** (×0,514444).

> **A `0035_speed_unit_mps` migráció ezt a konverziót egyszer elvégezte
> a meglévő sorokon** → **a séma és a betöltő egysége már `m/s`.**

---

## 3. Az új modell

### 3.1 A séma-változás

**A `vessel` tábla kapja a legutolsó pozíció mezőit:**

```sql
ALTER TABLE vessel ADD COLUMN last_lat_e7       integer;
ALTER TABLE vessel ADD COLUMN last_lon_e7       integer;
ALTER TABLE vessel ADD COLUMN last_sog_mps     numeric(5,2);
ALTER TABLE vessel ADD COLUMN last_cog_deg     numeric(5,2);
ALTER TABLE vessel ADD COLUMN last_heading_deg numeric(5,2);
ALTER TABLE vessel ADD COLUMN last_nav_status  integer;
ALTER TABLE vessel ADD COLUMN last_geom        geometry(Point,4326);
```

**A `last_position_ts` és a `last_river_km` már megvan** a `vessel`
táblában → **nem kell új oszlop rájuk**.

| A mező | A forrás | A jelentése |
|---|---|---|
| `last_position_ts` | az állapot `received_at` | **a pozíció frissessége** |
| `last_ais_received_at` | az állapot `received_at` | **a vétel frissessége** (a `0033` migráció óta van) |
| `last_lat_e7` / `last_lon_e7` | `lat`/`lon` × 1e7 | a pozíció (egészre kerekítve) |
| `last_geom` | `lat`/`lon` | **a PostGIS pont** (a térképes kereséshez) |
| `last_sog_mps` | `speed` × 0,514444 | a sebesség (m/s) |
| `last_cog_deg` | `course` | a pályairány |
| `last_heading_deg` | `heading` | a fejirány |
| `last_nav_status` | `status` | a hajó AIS-állapota |
| `last_river_km` | — | **NULL marad** (a folyó-km nem R1) |

> **A `last_ais_received_at` és a `last_position_ts` a mérés jelenlegi
> állapotban mind NULL** (a 157 hajón) → **a `moving` szűrő mindig
> hamis** → **a katalógusban egyetlen hajó sem jelenik meg mozgóként**.
> **Ez meglévő hiba, amit az új betöltő megjavít.**

### 3.2 A `position` tábla és a partíciók

| Az objektum | Az új modellben |
|---|---|
| a `position` tábla | **törlendő** (`DROP TABLE position CASCADE` → a partíciók is) |
| a `position_p20261101`, `position_p20261201`, `position_default` | **törlendők** |
| a `drop_expired_partitions()` függvény | **marad** (a `water_level` és az `ais_message_raw` használja) |
| a `pg_cron` job (a `position` tisztítása) | **törlendő** |
| a `vessel_last_position` nézet | **átalakul** → a `vessel` soraira mutat |

**A `vessel_last_position` nézet új definíciója:**

```sql
CREATE VIEW vessel_last_position AS
SELECT id AS vessel_id,
       last_position_ts AS ts,
       last_geom AS geom,
       last_sog_mps AS sog_mps,
       last_river_km AS river_km,
       home_river_section_id AS river_section_id,
       home_basin_id AS basin_id,
       NULL::numeric AS shoreline_km,
       'ais'::text AS source_kind,
       now() - last_position_ts AS age
FROM vessel;
```

> **A `DISTINCT ON` megszűnik** → a nézet egy lapos szkennelés → **a
> hajóadatlap és a `moving` szűrő is gyorsabb**.

### 3.3 A betöltő

**A `load_measurement.py` két dolgot csinál most, és egyet a jövőben:**

| | most | az új modellben |
|---|---|---|
| a **hajók** létrehozása (a statikus üzenetekből) | ✅ | ✅ **változatlan** |
| a **pozíciók** betöltése (`COPY` a staging táblába) | ✅ | ❌ **nincs** |
| a **legutolsó pozíció** beírása | ❌ | ✅ **upsert** a `vessel` mezőire |

**Az upsert szabálya (a multi-node helyes viselkedése):**

```sql
UPDATE vessel SET
    last_position_ts = :ts,
    last_lat_e7 = :lat_e7, ...
WHERE id = :vessel_id
  AND (last_position_ts IS NULL OR last_position_ts < :ts)
```

**→ a régebbi node üzenete NEM írja felül a frissebbet.**

### 3.4 A szállítás

**A napi lehúzás a `state` adataira:**

```
Pi                                  NAS/VPS
┌────────────────────────┐          ┌──────────────────────────┐
│ AIS-catcher            │          │ a fogadó                 │
│  └─ ais_state (572 sor)│──JSON───▶│  → upsert a vessel-re   │
│     (folyamatosan él)  │  SSH     └──────────────────────────┘
└────────────────────────┘
```

**A gyakoriság: napi.** A Pi **folyamatosan fut** → a boot utáni
lehúzás **nem triggerel** → **a `miklos` crontab-ja az egyetlen út**.

> **A heti cron (`17 4 * * 1`) napi gyakoriságra módosul**
> (`17 4 * * *`).

**A biztonsági modell változatlan:** a Pi a `~/.ssh/ais_pull_key`
kulccsal a NAS/VPS-re kapcsolódik → a fogadó `authorized_keys`-ben a
`command="..."` korlátozással → **a Pi csak a fogadót futtathatja**.

---

## 4. A VPS-topológia

### 4.1 Mi változik a VPS-tervben

| | a mostani terv | az új modell |
|---|---|---|
| a VPS-lemezigény | DB (~15–25 GB) + mentés + WAL ≈ **3× a DB mérete** | **a DB mérete** (~200 MB) |
| a `position` TTL blokkoló | **igen** | **nem** |
| a broker (MQTT) | a tervben benne, de nem R1 | **nem kell** (a napi lehúzás elég) |
| a heti lehúzás a VPS-re | **nem vihető át** (a NAS-specifikus `command=` a NAS-hoz köti) | **vihető át** (a fogadó a VPS-en is felállítható) |
| a TLS | kell (Let's Encrypt) | kell (a böngészős HTTPS) |
| a `pg_basebackup` | a kliens verziójának egyeznie kell a DB image-ével | **ugyanaz** |

> **A heti lehúzás a VPS-re:**
> a `command=` korlátozás **nem NAS-specifikus** → a fogadó script a
> VPS-en is telepíthető → **ugyanaz a mechanizmus**.

### 4.2 A fogadó helye

**A fogadó a hoston fut** → a `psql` kliensnek a DB image verziójával
kell egyeznie → **a NAS-on a DSM `psql` kliens régi** (a
`deployment-first-run.md`: *„incompatible server version"*).

**Ezért a fogadó a konténerben fut:**
- a `docker compose exec -T postgres psql` a DB image saját kliensét
  használja → **verzió-egyeztetés automatikus**;
- vagy egy dedikált `ingest` service a compose-ban.

> **A `COPY` a fogadáshoz:** a JSON → CSV → `COPY` a leggyorsabb
> (a `psql \copy` a stdin-en) → a 572 sor azonnal megy.

### 4.3 A VPS kiválasztása (nem most)

**A te döntésed: „később, a tesztek sikere után".** A modellváltás
**a VPS-méret kérdést is lezárja** → a kiválasztás szempontjai:

| A szempont | A határ |
|---|---|
| a lemez | a DB (~200 MB) + a mentés + a WAL ≈ **1 GB** → **a lemez nem döntő** |
| a RAM | a `pool_size=10` + `max_overflow=5` → **1 GB elég** |
| a CPU | a build a CI-ban fut → **a VPS nem buildel** |
| a hálózat | a Pi a VPS-re TLS-en kapcsolódik → **a kimenő forgalom a tét** |

> **A modellváltás után a VPS kiválasztása egy hétköznapi döntés** →
> a „2 GB-os VPS" korábbi becslés **a `position` miatt volt szükséges**.

---

## 5. A megvalósítás lépései

| # | A lépés | A fájlok | A kockázat |
|---|---|---|---|
| 1 | a `0036_drop_position_history` migráció | `db/migrations/versions/` | **a pozíció-előzmény elvész** (a fájlok megmaradnak) |
| 2 | a `vessel_last_position` nézet átalakítása | `db/ddl/schema-source.md` + `db/views.py` | a hajóadatlap |
| 3 | a `vessel` új mezői az ORM-ben | `apps/api/src/duna/db/models.py` | a `models-check` kapu |
| 4 | a betöltő: a `position` törlése helyett upsert | `scripts/dev/load_measurement.py` | a betöltés |
| 5 | a `moving` szűrő és a hajóadatlap átállása | `apps/api/src/duna/repositories/` | a katalógus |
| 6 | a Pi: a `state` exportja a napi lehúzásban | `scripts/ais-receiver/ais-fetch-weekly.sh` | a vevő oldal |
| 7 | a fogadó: a fogadott `state` → upsert | `scripts/ais-receiver/nas_receive_ais.sh` | a fogadó |
| 8 | a `pg_cron` jobok: a `position` job törlése | a migráció | |
| 9 | a tesztek: a `position`-t érintő fájlok átírása | `apps/api/tests/` | ~8 tesztfájl |
| 10 | a `CHANGELOG` + a `release-terv` frissítése | a repó gyökere | |

**A kapuk:** `just check` (a teljes) → `just ddl-validate` ·
`just ddl-diff` · `just models-check` · `just test-reversible`.

---

## 6. A kockázatok

| A kockázat | A hatás | A mérséklés |
|---|---|---|
| **a pozíció-előzmény elvész** | a mérési 1,49 M pozíció nem kérdezhető le a DB-ből | **a nyers fájlok megmaradnak** a `ais-data/`-ban (35 nap) → a loader újrafuttatható; **a jövőbeli elemzést** a `scripts/ais-receiver/analyze_measurement.py` a fájlokon végzi |
| a `position` DROP **hosszú** (1,49 M sor, 357 MB) | a migráció perceket vehet igénybe | a `DROP TABLE` a `CASCADE`-szel gyors → **a `VACUUM` később** |
| a `vessel_last_position` nézet átalakítása | a hajóadatlap elhetetlen | a `just test-integration` és az E2E fognak |
| a `moving` szűrő megváltozik | a katalógus szűrése más eredményt ad | a `last_position_ts` most NULL → **a jelenlegi viselkedés a hibás**; az új a helyes |
| a napi lehúzás kimarad | a katalógus elavul | **a watchdog figyeli** (`last_ais_received_at` frissessége) → a riasztás |

> **A visszafelé nem kompatibilis:** a `position` törlése után a régi
> adatok nem állíthatók vissza a DB-be **külön lépésben** → **a
> migráció előtt a mentés kötelező.**

---

## 7. Amit a modellváltás NEM old meg

| A kérdés | A maradék feladat |
|---|---|
| a VPS kiválasztása | a te döntésed: a tesztek után |
| a domain és a TLS | a `SITE_URL` a `staging`-en megvan → a productionben kell |
| a heti mentés | a `backup.sh` **a NAS-on nem futott** (a `/var/log/duna-backup.log` hiányzik) → **a VPS-en is ezt kell megjavítani** |
| a restore-próba | **blokkolva** (a `restore-drill.sh` a `staging` helyreállítási útvonalat vár) |
| a riasztás | **a csatorna a napló** (a watchdog a `stderr`-re ír -> a cron naplója) → **a Telegram-riasztás nem kell** (a felhasználó döntése, 2026-12-12) |

---

## 8. A nyitott pontok

| # | A kérdés | A döntés |
|---|---|---|
| 1 | a `position` előzmény törlése | ✅ **elfogadva** (2026-12-05) |
| 2 | a `last_geom` a `vessel` táblán | ✅ **elfogadva** |
| 3 | a napi lehúzás időpontja | ✅ **a `04:17` marad, napi gyakorisággal** |
| 4 | a folyó-km (`river_km`) | ✅ **elhagyható** → a `last_river_km` NULL marad |
| 5 | a `vessel.status` (`active`/`dissolved`) a mozgásból | a jelenlegi `CHECK` csak e kettőt engedi → **a mozgó/álló nem itt van** (`moving` a szűrő) → **nem kell változtatni** |

---

## 9. A kapcsolódó fájlok

| A fájl | A szerepe |
|---|---|
| [`db/ddl/schema-source.md`](../db/ddl/schema-source.md) | a séma kanonikus forrása |
| [`db/migrations/versions/`](../db/migrations/versions/) | az Alembic migrációk |
| [`apps/api/src/duna/db/models.py`](../apps/api/src/duna/db/models.py) | az ORM-modellek |
| [`apps/api/src/duna/db/views.py`](../apps/api/src/duna/db/views.py) | a `vessel_last_position` nézet |
| [`apps/api/src/duna/repositories/vessel_repo.py`](../apps/api/src/duna/repositories/vessel_repo.py) | a katalógus és a `moving` szűrő |
| [`apps/api/src/duna/repositories/vessel_detail_repo.py`](../apps/api/src/duna/repositories/vessel_detail_repo.py) | a hajóadatlap |
| [`scripts/dev/load_measurement.py`](../scripts/dev/load_measurement.py) | a betöltő |
| [`scripts/ais-receiver/ais-fetch-weekly.sh`](../scripts/ais-receiver/ais-fetch-weekly.sh) | a lehúzás (a Pi oldalán) |
| [`scripts/ais-receiver/nas_receive_ais.sh`](../scripts/ais-receiver/nas_receive_ais.sh) | a fogadó (a NAS/VPS oldalán) |
