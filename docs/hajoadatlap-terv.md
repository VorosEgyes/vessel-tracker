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

### 2.4. A katalógus rendezése

**A nevetelen hajók a lista elején jelentek meg** → **a rendezés a
`sort_name` oszlopra számított** → **a nevetelen hajók `sort_name`-je
üres string** → **az üres string az ABC elején van** → **a katalógus
50 eleme mind „MMSI xxxxx" nevet mutatott**.

**A javítás:** a rendezés kulcsa **előbb a „van neve?" flag** → **a
nevetelen hajók a nevszerinti sorrend UTÁN kerülnek** → **a lista
elején az igazi nevek vannak**.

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
| 4 | **Üzemeltető és út** | üzemeltető, ország, honos kikötő, lobogó | a céladat (célállomás, célkikötő, ETA) a 2026-12-08-i döntés óta nincs az adatlapon |
| 5 | **„További hajóadatok"** (részletek) | nyilvántartott azonosítók, engedélyek, hajtörténet, egyéb források, **a nyers AIS-mérések** | a forrás-figyelmeztetések is ide kerülnek |

### A hatás

| | most | utána |
|---|---|---|
| h2 blokk | 11 | **5** |
| dt sor | 37 | **~22** |
| „Nincs adat" | ~30 | **~8** |

---

## 3.1. A második egyszerűsítés (2026-12-13)

**A felhasználó visszajelzése:** „a hajóadatlap még mindig nem végig
gondolt". **A mért valóság (a staging DB, 655 hajó):**

| | érték |
|---|---|
| üzemeltetővel rendelkező hajó | **0** |
| honos kikötővel rendelkező hajó | **0** |
| lobogóval rendelkező hajó | **0** |
| hosszal rendelkező hajó | **188** |
| személyhajó-engedélyt tartó hajó | **0** |
| nem önjáró hajó | **0** |
| ismert helyű (folyó-km) hajó | **0** |

→ **a fenti táblázat szerint a lap nagy része mindig üres volt.**

### Az új szabályok

1. **Az üres blokk kiesik.** Ha a panel minden értéke hiányzik, a panel
   nem jelenik meg (a „Üzemeltető és út", az „Engedélyek", a
   „Hajótörténet").
2. **Az üres sor kiesik.** A műszaki rácsban csak a kitöltött csempék
   látszanak; a pozícióban a hiányzó adatok sora kiesik; a nyilvántartott
   azonosítók listájában a forrás és az érvényesség kezdete sora csak akkor
   látszik, ha van adat (a „Nincs lezárva" viszont érték, az marad).
3. **A konstans érték kiesik.** Ha a tény minden hajónál ugyanaz (a
   „Szerep: önjáró", a „Személyhajó-engedély: nincs", a „Pozíció
   forrástípusa: AIS"), a sor nem jelenik meg; csak akkor látszik, ha
   értékes (nem önjáró, tanúsított, kézi pozíció).
4. **A források egy helyen vannak.** A mezőnél egy soros forrásjelölő
   („honnan" + „mikor"), a részletes lista (a forrás szerinti érték, a
   forrás neve, a megfigyelés ideje, a megbízhatóság) a „További
   hajóadatok" → „A mezők forrásai" panelben.
5. **A mező neve a lap címkéje.** A nyers `name.hu` vagy `eni` helyett
   „Hajónév" vagy „ENI" látszik.
6. **A sorok egységesek.** A `dt`/`dd` párok minden panelben a
   `<div>` burkolatban vannak → a címke balra, az érték jobbra.

### A hatás (a böngészőben mérve, a `SIRONA` és a `CORVIN` adatlapján)

| | előtte | utána |
|---|---|---|
| hero meta-elem | 4 | **2** |
| h2 blokk | 10 | **6** |
| dt sor (a nyers AIS-mérések nélkül) | 33 | **17** |
| „Nincs adat" (a megjelenített szövegben) | 19 | **0** |
| forráspanel | 2 | **1** |

**A „Nincs adat" száma a `SIRONA` és a `CORVIN` adatlapján is 19 → 0.** A
nyers AIS-mérések panelje változatlan (29 sor) → a mérőszám a nyers
mérések nélkül érti a „dt sor"-t.

---

## 3.2. A képgaléria (2026-12-13)

**A felhasználó kérése:** „van egy fő kép, de legyen meg két galériaképként
a fő oldalon; képekre kattintva lapozással nézhető a 3 kép".

### Az adatmodell

**A `0034` migráció EGY képet tárolt** (a `vessel_id` a PRIMARY KEY) → **a
`0039` migráció LEGFELJebb HÁROMAT** → **a `position` (1-3) a hely** → **az
1-es pozíció a FŐ KÉP**, **a 2-es és a 3-as a galéria** → **a
`(vessel_id, position)` egyedi** → **a sajt `id` a primary key** (a
`vessel_id` csak az összekötés).

| | a `0034` után | a `0039` után |
|---|---|---|
| kulcs | `vessel_id` | `id` (identity) + `(vessel_id, position)` egyedi |
| képek hajónként | 1 | **legfeljebb 3** |
| a hely jelentése | nincs | **1 = fő kép**, 2-3 = galéria |
| a feltöltés | felülír | **a kiválasztott helyet foglalja el** |

**A meglévő képek a FŐ KÉP helyére kerülnek** (a `position` 1) → **a
nyilvános oldal nem törik el** → **a `downgrade` a galéria képekre
megáll** (nem férnek a régi sémába), a fő képű adatbázison viszont
visszafordítható.

### A felület

- **a hero** → a fő kép (a pozíció 1) → **a kép egy gombban** → **a
  kattintás a kép-nézőt nyitja**;
- **a galéria** → a további két kép bélyegképe → **a kattintás a
  kép-nézőt nyitja**;
- **a kép-néző** (a natív `<dialog>`) → **a három kép lapozással** (a
  gombokkal és a nyílbillentyűkkel) → **a számláló és a forrás felirat**;
- **a forrás link**, a felhasználási jog a képalatt;
- **a bélyegkép dekoratív** (üres `alt`) → **a gombnak saját neve van**
  („Fotó 2 megtekintése") → **a képernyőolvasó is megnevezi a képet**
  (a WCAG 2.1 A).

**A két nézet ugyanaz** (a statikus adatlap és a dinamikus
`/hajoadatlap/?id=N`) → **a közös `photoParts`/`renderPhotoThumbs` helper**
→ **az élő frissítő is a galériát újrarajzolja**.

**AZ ÉLŐ FRISSÍTŐ A LISTÁT IS LÉTREHOZZA:** a statikus lapot **galéria
nélkül** építhettük (a szerkesztőben utólag jött a második kép) → **a
`[data-photo-thumbs]` lista ekkor nem létezik a HTML-ben** → **a live
frissítő (`ensureThumbs`) létrehozza** (a helyőrző monogram elé) →
**a feltöltött galéria kép azonnal látszik**, nem kell rá a következő
buildre.

---

## 3.3. A hero és a műszaki adatok új tartalma (2026-12-13)

**A felhasználó kérése:** „Ne jelenjen meg a felületen fressness
figyelmeztetés, A Név környékére kerüljön be az ENI, MMSI, Hívójel ezek
érvényességére, forrására vonatkozó adatot nem kell megjeleníteni. A
műszaki adatok közé kerüljön be teljesítmény = ide jön a motor pl 2x1544
LE, Befogadó képesség = ide jön az utaslétszám ha értelmezhető pl 190 fő.
Épült = évszám pl 1985, Üzemeltető: cégnév, pl Viking River Cruises AG.
Sorrend ez legyen: Épült, üzemeltető, teljesítmény, hossz, szélesség,
merülés, befogadó képesség".

### A frissességi figyelmeztetés kiesik

**A `vessel_verification` nézet számolja a bizonyossági szintet** → **a
tárolt `vessel.verification_level` oszloppal eltérés esetén a badge
„Az eltárolt szint eltér" figyelmeztetést adott** → **a felhasználó nem
akarja ezt a figyelmeztetést** → **a badge kiesik MINDEN felületről** (a
hasonlat adatlapról, a katalóguslistából, az üzemeltetői flotta listából
és az üzemeltetői oldalról) → **a bizonyossági SZINT maga megmarad**
(a hero meta-listájában) → **a `verification_source` mező az API-ban
marad** (a szerkesztő és a riportok használják), **a felület nem
mutatja**.

### Az azonosítók a hajónév mellé

| | előtte | utána |
|---|---|---|
| **hol** | a „További hajóadatok" → „Nyilvántartott azonosítók" panel | **a hero-ban, a hajónév alatt** (a `.vessel-identifiers` lista) |
| **mit mutat** | a típus, az érték, az „Elsődleges" jelölés, az eredet, a forrás, az érvényesség | **a típus, az érték és az érvényesség** |
| **a forrás** | látszik (a forrás neve és kódja) | **nem látszik** (a felhasználó ezt kérte) |
| **a sorrend** | az API visszaadott sorrendje (`is_primary` elöl) | **az ENI, az MMSI, a hívójel, az IMO, majd a többi** (a `sortIdentifiers` helper) |

**A „Nyilvántartott azonosítók" panel MEGSZŰNT** → **egy adat, egy hely**
→ **a részletes forráslista a „A mezők forrásai" panelben marad** (az
azonosítóknak nincs `vessel_data_origin` sora, így a forrásuk a
`vessel_identifier.source_id`-ból jön, és a hero-ban nem is látszik).

**Az érvényesség a `vessel_identifier.valid_from`/`valid_to` oszlopokból
jön** → **a nyitott végét a „…" jelöli** → **a mérési adatban egyetlen
azonosítónak sincs érvénességi ideje** (a 1019 sorból 0), **a megjelenítés
úgy van megírva, hogy a hiány csendben marad**.

### A műszaki adatok új sorrendje és tartalma

| # | Sor | Forrás | Megjegyzés |
|---|---|---|---|
| 1 | **Épült** | `vessel.build_year` | évszám (a pl. 1985) |
| 2 | **Üzemeltető** | `operator.display_name` | **a cégnév** (a pl. Viking River Cruises AG) → **a „Üzemeltető és út" panelből átkerült ide** |
| 3 | **Teljesítmény** | `vessel.engine_description` | **a motor leírása** (a pl. „2x1544 LE") → **ha nincs szöveges motor, a `power_kw` látszik (kW)** |
| 4 | **Hossz** | `vessel.length_m` | |
| 5 | **Szélesség** | `vessel.beam_m` | |
| 6 | **Merülés** | `vessel.draught_max_m` | |
| 7 | **Befogadó képesség** | `vessel.passenger_capacity` | **az utaslétszám** (a pl. „190 fő") → **a mértékegység a nyelvvel változik** (fő / persons / Pers.) |
| 8+ | a többi műszaki mező | | a bruttó űrtartalom, a hordképesség, a TEU és a balatoni kiegészítő sorok **a 7 után maradnak** |

**A „Teljesítmény" sor két adatot takar:** a `power_kw` egy **SZÁM** (a
szűrésre és az összehasonlításra) → **a szabad szöveges motorleírás
külön oszlop** (`vessel.engine_description`, a `0040` migráció) → **a
felület a szöveget mutatja, ha van, egyébként a kW-ot**.

**A „Befogadó képesség" a szerkesztőben a `passenger_capacity` mező** (a
szám) → **a felületen a szám + a mértékegység** → **az üres érték kiesik**
(a szabály a többi soréval azonos).

**A hero meta-listája változatlanul a bizonyosságot, az utolsó
módosítást és a nem önjáró/tanúsított jelölést mutatja** → **a frissességi
figyelmeztetés nélkül**.

### A dinamikus nézet

**A `/hajoadatlap/?id=N` nézet ugyanazt a műszaki sorrendet építi** → **a
„Teljesítmény" sor itt is a motor leírását mutatja** (ha van) → **a
„Befogadó képesség" itt is a mértékegységgel** → **az azonosítók itt nem
jelennek meg** (a dinamikus nézet szándékosan nem kéri az
`/identifiers` végpontot: a pozíció és a készlet a fő végpontból jön).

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

## 5. A megvalósítás eredménye

**Egyetlen oszlop sem törlődik a DB-ből.** A `vessel.mmsi` a kulcsos
oszlop, a `vessel.eni`-t a statikus import és a minőségi riport olvassa,
a `vessel.imo`-t és a `vessel.callsign`-et a trigger tartja szinkronban.
**A `0037` migráció nem az adatbázis szerkezetét változtatja meg, hanem
a hibás viselkedést javítja:**

1. **a trigger javítása** → a hívójel (`is_primary=false`) is bekerül a
   lapos `vessel.callsign` oszlopba → **a hívójelre keresés működik**;
2. **a halott lapos oszlopok feltöltése** → a `vessel.callsign` és a
   `vessel.imo` a `vessel_identifier` táblából (a `valid_to IS NULL`
   sorokból, az `is_primary`-jal);
3. **a felület átalakítása** → a `VesselDetail` API-ból kikerülnek a
   lapos azonosítómezők → **a hajóadatlap az `/identifiers` végpontból
   olvas** → **egy adat, egy hely a képernyőn**.
