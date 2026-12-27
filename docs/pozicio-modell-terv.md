# A pozíciomodell

**Hatókör:** a hajók legutolsó pozíciójának tárolása és a napi lehúzás.
**Kapcsolódó dokumentumok:** [adatút](ingest-terv.md) · [adatbetöltés](adatbetoltes-utmutato.md) ·
[funkcióleírás](funkcio-leiras.md) · [fejlesztési irányok](fejlesztesi-iranyok.md)

## 1. A modell egy mondatban

**A termékadatbázis a hajók legutolsó pozícióját tárolja, a mozgás történetét nem.**
A nyers adat a vevőn marad, a termékbe a legfrissebb állapot kerül.

## 2. A séma

- **Nincs pozíció-előzménytábla.** A `position` tábla és a partíciói nem léteznek; a
  legutolsó pozíció a `vessel` tábla `last_*` mezőiben van.
- A tárolt mezők: `last_position_ts` (a pozíció frissessége), `last_ais_received_at`
  (a vétel frissessége), `last_lat_e7` / `last_lon_e7`, `last_geom` (PostGIS pont),
  `last_sog_mps`, `last_cog_deg`, `last_heading_deg`, `last_nav_status`.
- A `last_river_km` oszlop megvan, de nincs kitöltve: a folyókilométer nem része az R1-nek.
- A `vessel_last_position` nézet a `vessel` soraira mutat, ezért a hajóadatlap és a
  `moving` szűrő egy lapos olvasásból kapja a pozíciót.
- **A sebesség mértékegysége m/s.** A vevő csomóban adja a sebességet, a betöltő
  konvertál (`×0,514444`).

## 3. A frissítés szabálya

A betöltő upsertet végez, és **a frissebb pozíció nyer**:

```sql
UPDATE vessel SET last_position_ts = :ts, ...
 WHERE id = :vessel_id
   AND (last_position_ts IS NULL OR last_position_ts < :ts)
```

Nincs dedup-kulcs, ezért két, egymást átfedő vevő ugyanarról a hajóról küldött adata
közül a régebbi nem írja felül a frissebbet, és nem vész el adat.

## 4. A szállítás

| | Napi út | Heti út |
|---|---|---|
| Forrás a vevőn | az `ais_state` tábla CSV-exportja (hajónkénti összesített állapot) | a teljes SQLite mérési adatbázis |
| Méret | ~0,1 MB | ~700 MB |
| Ideje | 04:17 (a vevő crontabjában) | hétfő 04:23 |
| Fogadás a NAS-on | `nas_receive_ais.sh` → `state-<bélyeg>.csv` | `nas_receive_ais.sh` → `ais-<bélyeg>.db` |
| Betöltés | `load_state.py` (05:17, a NAS cronjával) | `load_measurement.py` (kézi vagy ütemezett) |
| Eredmény | a `vessel` `last_*` mezői, `vessel_identifier`, `vessel_data_origin`, `job_run` | ugyanaz, plusz `data_quality_event` |

- A nyers SQLite a vevőn marad, a mérési elemzőeszközök (`scripts/ais-receiver/report_*`)
  továbbra is azon dolgoznak.
- A NAS-on tárolt fogadott fájlok megőrzési ideje 35 nap; az azonos napi duplikátumok
  törlődnek.
- A Pi a NAS-ra az `ais_pull_key` kulccsal kapcsolódik, és a NAS oldali
  `authorized_keys` `command=` korlátozása miatt csak a fogadót futtathatja.

## 5. Amit a modell nem ad

- **Nincs pozíciótörténet a termékadatbázisban.** Ha egy későbbi elemzéshez kell a
  mozgás története, az a vevőn és a NAS-on tárolt nyers fájlokból kérdezhető le, amíg
  azok megvannak.
- **Nincs folyókilométer.** A `last_river_km` üres, a katalógus nem szűr folyószakasz
  szerint.
- **Nincs élő stream.** A pozíció a napi betöltésből frissül, és a statikus oldal a
  buildkori állapotot mutatja, kliensoldali frissítéssel az utolsó ismert helyzetre.

## 6. Ismert hibák és fejlesztési irányok

- A `drop-position-partitions` pg_cron jobot a
  `20261226_0047_unschedule_position_retention.py` migráció törölte; a friss DDL már
  csak két jobot ütemez: `drop-raw-partitions`, `drop-water-level-partitions`.
- A `position` tábla a `0036` migrációval megszűnt; a nyers `ais_message_raw` írás és
  a havi partíció-bootstrap nincs bekötve egyik betöltőbe sem, és a P2 holt kód törlése
  a nem használt partíció-kezelő és nyers tároló modulokat (`ingest/partitions.py`,
  `ingest/raw_store.py`, `ingest/dedup.py`) is eltávolította — ezek a P3 élő ingesttel
  együtt épülnek újra.

A javítások és a hosszú távú irányok (élő ingest, több vevő) a
[fejlesztési irányok](fejlesztesi-iranyok.md) 2.1, 4. és 5. pontjában vannak.
