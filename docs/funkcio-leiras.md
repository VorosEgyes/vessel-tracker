# Funkcióleírás – Vessel Tracker

**Verzió:** 2.0 (2026-12-04)
**Hatókör:** R1 – a Duna egyetlen AIS-vevője által észlelt hajók katalógusa
**Kapcsolódó dokumentumok:** [kiadási feltételek](release-terv.md) ·
[fejlesztési index](megvalosulas/README.md) · [vevőterv](ais-vevo-terv.md) ·
[adatút](ingest-terv.md) · [vevő előállítása](pi-eloallitas.md) ·
[telepítés](deployment-first-run.md)

> **Ez a dokumentum az R1 hatókörének egyetlen érvényes leírása.** A
> 2026-12-03 előtti katalógus-, Balaton- és adatkör-fejezeteket felülvizsgáltuk:
> a régi hatókör — két vízterület elkülönített katalógusa, folyószakasz szerinti
> kizárás, kötelező kézi műszaki adatok, térkép, útvonaltervezés — **nem
> érvényes**. A dokumentum **célállapotot** ír le: nem igazolja a
> megvalósítást vagy a kiadási készenlétet; ahhoz a
> [kiadási feltételek](release-terv.md) kell.

---

## 1. Az egyetlen vevő

A rendszer **egyetlen AIS-vevőt** kezel: a budapesti Duna-vevőt (`bud01`).
Ez a hatókör legfontosabb megkötese, és minden más döntés levezethető
belőle:

- A katalógus **azt mutatja, amit ez a vevő lát** — nem egy teljes folyókínálat,
  hanem egy adott helyen, adott időben észlelt hajókat.
- **A Balaton nincs az R1-ben.** Nincs vevő a Balatonon, ezért nincs balatoni
  katalógus, balatoni szűrő vagy balatoni adatlap. A korábbi balatoni adatok
  az adatbázisban megmaradnak, de nem publikálódnak; a szűrők és a felületek
  **elrejtve** vannak, nem törölve.
- **Nincs folyószakasz szerinti kizárás.** A vevő egy helyen van; amit lát,
  azt mutatjuk. A folyószakaszok adatai megmaradnak az adatbázisban és az
  API-ban, de a nyilvános felületen nem szűrnek.
- A vevőn kívüli források (másik folyószakasz, másik folyó, külső feed)
  későbbi release-ekben jöhetnek; az R1-ben egyetlen forrás van.

## 2. Az R1 célja

Egy **kereshető, olvasható hajókatalógus** a vevő által észlelt hajókról,
melynek minden bejegyzése megmutatja, hogy **melyik adat mikor és honnan**
származik, és amelyben a szerkesztő javíthatja a hibás adatot — az
ellenőrzött adatok értéke megmarad.

## 3. Mi kerül a katalógusba

- Az AIS-üzenetből azonosítható hajók (MMSI alapján).
- A **név nélküli** hajók is: csak MMSI-vel jelennek meg, az ismeretlen mezők
  jelölve maradnak (nem találunk ki nevet).
- Az **aktuális merülés** a hajóhoz tartozó, időhöz kötött megfigyelésként, nem
  törzsadatként. **A hajó legnagyobb merülése viszont törzsadat** (a statikus
  AIS-merülésből, az `RNW`-referenciával) → **a hajóadatlap „Merülés" sora
  ezt mutatja**, a nyers AIS-blokkban a becsült aktuális merülés látszik.
  **A célállomás és az ETA a 2026-12-08-i döntés óta nem
  jelenik meg a hajóadatlapon** (a nyers AIS-blokkban sem); az adat a
  DB-ben megmarad.
- **A terület a hajó adata, nem a vétel ideje:** egy AIS-vétel nem vonja át a
  hajót a másik vízterületre -> **a duna katalógusban csak a `duna` területre
  jelölt hajók vannak**, a balatoni jelölésű hajók a balatoni katalógusban
  maradnak (a nyilvános felületen egyébként nincs is ilyen felület).

### 3.1 Amit a katalógus nem mutat

- **A nem hajó AIS-állomások**: a navigációs lámpák, a bázisállomások és a
  SAR-repülők nem hajók. A mérési adatban 106 lámpaállomás van `992438xxx`
  MMSI-vel — ezeket a betöltőnek ki kell zárnia, különben a katalógusban
  megjelennek.
- A folyószakasz- és terület szerinti szűrési lehetőség.
- A Balaton bármilyen felülete.

## 4. Az adatlap

| Elv | Jelentés |
|---|---|
| **Az utolsó pozíció az egyetlen idő** | A pozíció ideje a hajót láttuk utolsó alkalommal; a nyers AIS-vétel microfontja nem tárolt. |
| **Egy adat, egy hely** | Az azonosítók (a hívójel, az ENI, az IMO, az MMSI) a `vessel_identifier` táblában élnek, és **egy** helyen jelennek meg: **a hajónév mellett, a hero-ban** (a típus, az érték és az érvényesség). |
| **A mező eredete megőrződik** | Minden ismert mezőhöz tartozik, hogy honnan és mikor származik (AIS-megfigyelés, szerkesztői javítás, operátori állítás). |
| **Az AIS nem írja felül a szerkesztői adatot** | Ha a szerkesztő ellenőrizte az adatot, az AIS-arrival érkező érték nem cseréli le csendben; az eltérés látható. |
| **A régebbi vagy üres adat nem írja felül az újabbat** | Csak az újabb, érvényes megfigyelés győzhet. |
| **A különböző üzenetek kiegészítik egymást** | Az 5-ös, a pozíció-, a 19-es és a 24-es üzenet más-más mezőt hordoz; ezek összegyűjtve adják az adatlapot. |
| **A nyers AIS-mérés a háttérben** | A tárolt érték a kanonikus; ha a nyers AIS-mérés eltér, a műszaki blokk külön jelöli. |
| **A kézi adatok opcionálisak** | Üzemeltető, építési év, befogadóképesség, leírás: ha nincs, nem akadály. |

**A blokkok:** a pozíció (a hely, a koordináták, a sebesség, az irány), a
műszaki adatok, az üzemeltető és az út — majd a „További hajóadatok" alatt a
engedélyek, a hajtörténet, a nyers AIS-mérések és a források.

**A műszaki adatok sorrendje (a 2026-12-13-i kérés):** **Épült, Üzemeltető
(cégnév), Teljesítmény (a motor leírása, pl. „2x1544 LE"), Hossz, Szélesség,
Merülés, Befogadó képesség (az utaslétszám, pl. „190 fő")** → **a többi
műszaki mező (a bruttó űrtartalom, a hordképesség, a TEU) ezek után
marad**.

**A frissességi figyelmeztetés nem látszik (a 2026-12-13-i kérés):** a
bizonyossági szint igen, de az „eltárolt szint eltér" figyelmeztetés
egyik felületen sem jelenik meg.

**Az azonosítók a hajónév mellé kerültek (a 2026-12-13-i kérés):** a hero
mutatja az ENI-t, az MMSI-t, a hívójelet (és az IMO-t) **az érvényességükkel**
— **a forrásuk nem látszik** → **a „Nyilvántartott azonosítók" panel megszűnt**
(a részletes forráslista a „További hajóadatok" alatt marad).

**Az üres blokk nem látszik (a 2026-12-13-i egyszerűsítés):** ha a panel
minden értéke hiányzik, a panel kiesik; a sorok szintén kiesnek, ha az értékük
hiányzik. **A konstans tény sem jelenik meg:** a „Szerep", a „Személyhajó-
engedély" és a „Pozíció forrástípusa" csak akkor látszik, ha értékes (nem
önjáró, tanúsított, nem AIS-ből származó pozíció).

**A mező eredete két szinten látszik:** a mezőnél egy soros jelölő (honnan és
mikor származik az adat), a „További hajóadatok" → „A mezők forrásai" panelben
pedig a teljes forráslistasor (a forrás szerinti érték, a forrás neve, a
megfigyelés ideje, a forrás megbízhatósága) — **a mező neve helyett a lap
címkéje** („Hajónév", „ENI").

**A képek (a 2026-12-13-i galéria):** hajónként **legfeljebb három kép** —
**a fő kép** (a hero-ban) és **két galéria kép** (a bélyegképek a fő oldalon)
→ **a képekre kattintva megnyílik a kép-néző**, ahol **lapozással** (a
nyílbillentyűkkel vagy a gombokkal) mindhárom kép megtekinthető → **a kép
forrása link**, a felhasználási jog a képalatt marad.

> **A részletes hájóadatlap-szerkezet:**
> [hajóadatlap-terv](hajoadatlap-terv.md)

## 5. A szerkesztő

- A szerkesztő **javíthatja** a hajó adatait; a javítás auditált, és a
  `vessel_data_origin` mezőnkénti eredet-tábla őrzi, hogy mi honnan jött.
- A szerkesztő **képet tölthet fel és távolíthat el**; a kép **forrását és
  felhasználási jogosultságát kötelező** megadni, a módosítás auditált, a
  nyilvános adatlapon megjelenik.
- **A három képhely kezelhető** (a fő kép, a két galéria helye) → **a
  feltöltés a kiválasztott helyen lévő korábbi képet cseréli le** → **a
  helyek listája mutatja, mi van betöltve**.
- A **CSV-import** megmarad: a hibás sorok kimaradnak és felsorolódnak, a
  jólvalid sorok bekerülnek.
- A **nem szükséges felületeket elrejtjük, az adataikat nem töröljük.**
- Az **észrevétel** (javítási kérés) a nyilvános adatlapról és a keresőből is
  érkezhet, és a szerkesztő dönt róla.

## 6. A nyelv

A termék háromnyelvű: **magyar, angol, német**. A kulcs nyelvfüggetlen, a
szöveg a `*_i18n` táblákban van; a hiányzó fordítás nem akadály (a hiánylista a
szerkesztőben kezelhető).

## 7. Amit az R1 nem tartalmaz

- **Térkép és útvonaltervezés.**
- **Folyamatos élő frissítés.** Az adatlap betöltéskori adatot mutat; nincs
  automatikus pozíció-stream.
- **A Balaton katalógusa** és minden balatoni felület.
- **Utazás- és ETA-tervezés** (a saját ETA-előrejelzés). Az AIS-ból érkező
  ETA a hajóadatlapon nem jelenik meg (a 2026-12-08-i döntés).
- **B2B API, értesítések, kedvencek, konvoj-felbontás.**
- **A folyószakasz- és terület szerinti szűrés** a nyilvános felületen.

## 8. Az adatok: mi a forrás, mi a zaj

| Típus | Sorsa |
|---|---|
| A vevő **aktuális** AIS-üzenetei | Az R1 adata. Ez az egyetlen élő forrás. |
| A korábbi **mérési futások** eredményei | **Történelmi adat — zaj.** Nem terméktartalom, nem publikálódik, és a termék nem épül rá. Az egyetlen haszna: az egyszeri betöltés kiindulópontja. |
| A **szerkesztői** javítások | A legmagasabb bizonyosságú értékek; ezek élnek túl az AIS-adatot. |
| Az **operátori állítások** | A konfliktusok kezelésének inputja; a döntést a szerkesztő rögzíti. |
| A **nem hajó AIS-állomások** | Nem kerülnek a katalógusba. |

## 9. Amit ez a leírás nem dönt el

- A **központi, élő ingest** (MQTT → központi betöltés) nincs kész; az R1
  offline betöltővel dolgozik. Az adatút terve: [ingest-terv.md](ingest-terv.md).
- A **mentés-visszaállítás** működését külön kell igazolni.
- A kiadási kapu feltételei: [release-terv.md](release-terv.md).
