# A hajóadatlap egyszerűsítése — a duplikált adatok megszüntetése

**Verzió:** 1.0 (2026-12-07)
**Hatókör:** a hajóadatlap (`/{lang}/hajos/{slug}/`) adatszerkezete és
megjelenítése
**Miklós döntése (2026-12-07):**
1. a lapos azonosítómezők kiesnek → **a `vessel_identifier` a kanonikus**;
2. a műszaki adatok **egy blokk** → **a C) változat** (az AIS nyers értéke
   eltérésként jelölődik).

---

## 1. Miért kell (a valós állapot, nem a feltételezés)

A hajóadatlap **56 mezőt** kínál, de a staging DB-ben (477 hajó):
**a `CORVIN` adatlapján 37 címke, amiből ~30 „Nincs adat"**.

### Az öt valós duplikáció

| # | Duplikáció | Bizonyíték (a staging DB, 2026-12-07) |
|---|---|---|
| 1 | **a lapos `vessel.callsign` halott** | 0 / 477 kitöltve; a `vessel_identifier` táblában **171** hívójel van |
| 2 | **a lapos `vessel.eni` halott** | 0 / 477 kitöltve; a táblában 0 ENI |
| 3 | **a lapos `vessel.imo` duplikálja a táblát** | 4 / 477 mindkettőben; **0 eltérés** |
| 4 | **a lapos `vessel.mmsi` duplikálja a táblát** | 477 / 477 mindkettőben; **0 eltérés** |
| 5 | **a lapos `vessel.imo` duplikálja a táblát** | 4 / 477 mindkettőben; **0 eltérés** |
| 6 | **a `last_ais_received_at` == a `last_position_ts`** | **477/477 egyforma, 0 mp különbség** (ugyanabban az UPDATE-ben íródnak) |
| 7 | **a `location_parts` üres, pedig van pozíció** | a `last_river_km` 0 / 477; a koordináták viszont megvannak (47.509 / 19.040) |

**A lapos oszlopoknak három hibás fogyasztója van:**

- a hajóadatlap „Azonosítók" panelje → **mindig üres**;
- **a kereső** (`search_repo.py`) → a `Vessel.callsign.icontains(...)`
  NULL-on → **a hívójelre keresés soha nem talál**;
- a katalógus-szűrő (`vessel_repo.py`) → a `Vessel.imo == raw` /
  `Vessel.eni == raw` → **soha nem talál**.

> **A hívójel ADATA megvan és megbízható** (AIS-ből, 171 hajón) → **a
> lapos OSZLOP a halott, nem az adat.** → **a javítás a feltöltés, nem a
> törlés.**

### A gyökérok: a szinkronizáló trigger

A DB-ben **van egy trigger**, ami a `vessel_identifier` táblából
szinkronizálja a lapos oszlopokat (`sync_vessel_identifiers` +
`sync_vessel_from_identifiers`) → **a kanonikus tároló már a
`vessel_identifier`**, a lapos oszlopok a „gyors olvasás" pendulái.

**DE a trigger CSAK az `is_primary=true` sorokat vette** →
**a hívójel `is_primary=false`** → **soha nem jutott a lapos oszlopba**
→ **ettől volt halott a `vessel.callsign`**.

→ **a javítás maga a trigger** (nem a loader) → **a DB garantálja a
konzisztenciát** → **a loadernek nem kell a lapos oszlopokat kezelnie**.

### A `vessel_verification` nézet nem érintett

A nézet **már a `vessel_identifier` táblából olvas**
(`db/ddl/schema-source.md` → `CREATE VIEW vessel_verification`) →
**a lapos oszlopok eldobása NEM töri el a bizonyossági számítást.**

---

## 2. A célállapot

### 2.1. Az azonosítók (a B) döntés)

- **A `VesselDetail` API-ból kikerülnek** a lapos `mmsi`, `eni`, `imo`,
  `callsign` mezők → **egy adat, egy hely**.
- **A kanonikus hely a `vessel_identifier` tábla** → a
  `/api/v1/vessels/{id}/identifiers` végpont.
- **A hajóadatlap „Azonosítók" panelje KIESIK** → az azonosítók a
  „Nyilvántartott azonosítók" listában jelennek meg (a MMSI az
  `is_primary`-jal elöl).
- **A kereső a `vessel_identifier`-ra JOIN-ol** → **a hívójelre
  keresés működik**.
- **A katalógus-szűrő (`vessel_repo.py`) is a `vessel_identifier`-ra
  JOIN-ol** → az ENI/IMO szűrés működik.

### 2.2. A műszaki adatok (a C) döntés)

**Egy blokk**, amelyben:
- a kanonikus érték (`vessel.length_m` stb.) látszik;
- ha a nyers AIS-mérés (`ais.5.length_m`) **eltér** → **a blokk
  jelzi** („AIS szerint: X").

> **A nyers AIS-mérések (`ais.5.*`, `ais.19.*`, `ais.24.*`) nem
> vesznek el** → **a „További hajóadatok" alatt maradnak**, ahol
> minden egyéb forrás-metaadat is van.

### 2.3. A pozíció (a B) döntés: a pozíció ideje)

- **Az „AIS-vétel ideje" sor KIESIK** → **a pozíció ideje az egyetlen
  idő.**
- **Az „Utolsó ismert hely" és az „AIS-vétel" blokk EGYESZÜL** → egy
  pozícióblokk: idő + koordináták + sebesség + irány + forrástípus +
  (ha van) folyó-km / szakasz.

---

## 3. A panelek új sorrendje

| # | Panel | Tartalom | Megjegyzés |
|---|---|---|---|
| 1 | **bevezető** | név, típus, állapot, szerep, bizonyosság | a forrás-figyelmeztetések **nem** itt vannak |
| 2 | **Pozíció** | a pozíció ideje, koordináták, sebesség, irány, forrás, hely | a korábbi „AIS-vétel" + „Utolsó ismert hely" |
| 3 | **Műszaki adatok** | hossz, szélesség, merülés, űrtartalom, hordképesség, teljesítmény, TEU, utas, építési év | **egy blokk**, az AIS-eltérés jelölésével |
| 4 | **Üzemeltető és út** | üzemeltető, ország, honos kikötő, lobogó, célállomás, célkikötő, ETA | változatlan |
| 5 | **„További hajóadatok"** (részletek) | nyilvántartott azonosítók, engedélyek, hajtörténet, egyéb források, **a nyers AIS-mérések** | a forrás-figyelmeztetések is ide kerülnek |

### A hatás

| | most | utána |
|---|---|---|
| h2 blokk | 11 | **5** |
| dt sor | 37 | **~22** |
| „Nincs adat" | ~30 | **~8** |

---

## 4. A megvalósítás lépései (mindegyik külön commit)

1. **a `VesselDetail` séma** → a lapos `mmsi`/`eni`/`imo`/`callsign`
   kikerül → a `vessel_detail_repo.py` nem SELECT-eli őket.
2. **a kereső és a katalógus-szűrő** → a `vessel_identifier`-ra
   JOIN (a `vessel_identifier_active_uniq` index használható).
3. **a hajóadatlap** → a panelek új sorrendje, az üres panél kiesik,
   az „AIS-vétel ideje" sor kiesik, a pozíció és a hely egy blokk,
   a műszaki blokk AIS-eltéréssel.
4. **a dokumentáció** → a `docs/funkcio-leiras.md` (a F-DET leírások) és
   a `CHANGELOG.md`.

---

## 5. A nyitott kérdés (a megvalósítás előtt)

**A lapos `vessel.mmsi` oszlop törlése a DB-ből** → **a `vessel.mmsi` a
kulcsos oszlop** (a `vessel_id` keresés és az `ON CONFLICT (mmsi)`
miatt) → **ez NEM törlődik**, csak a **lapos `callsign`/`eni`/`imo`**
törlődik (a `0037` migráció).

**A `vessel.callsign` oszlop feltöltése:** a loader (`load_state.py`)
a hívójelet **a `vessel_identifier` táblába** írja → **a lapos
oszlopba is írnia kell**, hogy a kereső működjön → **ez a javítás
része** (a `0037` migráció az oszlopot **megtartja** és **feltölti** a
táblából).

> **A séma-migráció a `0036` után a `0037`** → a `vessel.callsign` és
> `vessel.imo` **feltöltése** a `vessel_identifier`-ból (a `valid_to IS
> NULL` sorokból, az `is_primary`-jal) → **a `vessel.eni` törlése**
> (nincs adatforrása, és a nézet sem használja).
