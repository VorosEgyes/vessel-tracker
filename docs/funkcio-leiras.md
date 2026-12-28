# Funkcióleírás – Vessel Tracker

**Hatókör:** R1 – a Duna egyetlen AIS-vevője által észlelt hajók katalógusa
**Kapcsolódó dokumentumok:** [kiadási feltételek](release-terv.md) ·
[fejlesztési index](megvalosulas/README.md) · [hajóadatlap](hajoadatlap-terv.md) ·
[vevő](ais-vevo-terv.md) · [adatút](ingest-terv.md) ·
[fejlesztési irányok](fejlesztesi-iranyok.md)

> Ez a dokumentum az R1 hatókörének leírása: azt mondja meg, mit mutat a termék és mit
> nem. A megvalósítás állapotát a kód, a nyitott hibákat a
> [fejlesztési irányok](fejlesztesi-iranyok.md) írja le.

## 1. Az egyetlen vevő

A rendszer **egyetlen AIS-vevőt** kezel: a budapesti Duna-vevőt (`bud01`). Ez a hatókör
legfontosabb megkötése, és minden más döntés levezethető belőle:

- A katalógus **azt mutatja, amit ez a vevő lát** — nem egy teljes folyókínálat, hanem
  egy adott helyen észlelt hajókat.
- **Csak a `duna` terület publikálódik.** A `balaton` területű hajók adatai az
  adatbázisban megmaradnak, de nem jelennek meg: a katalógus `area` paramétere csak
  `duna` lehet (minden más érték 422), a hajóadatlap és az al-végpontok területre
  szűrnek (a nem publikált hajó 404), a kereső nem árulja el a területet, és a build
  hibát dob, ha egy `duna` útvonalra nem `duna` területű hajó kerülne.
- **Nincs folyószakasz szerinti kizárás.** A vevő egy helyen van; amit lát, azt
  mutatjuk. A folyószakasz- és medenceadatok megmaradnak az adatbázisban és az
  API-ban, de a nyilvános felületen nem szűrnek.
- A vevőn kívüli források (másik folyószakasz, másik folyó, külső feed) későbbi
  release-ekben jöhetnek; az R1-ben egyetlen forrás van.

**A tervezett irány:** a központ saját vevői mellett mások önkéntes AIS-node-jai
is csatlakozhatnak letölthető, támogatott firmware-rel. Ez nem változtatja meg
észrevétlenül az R1-et; a firmware és a hálózati fogadás még nincs kész.
Részletek: [közösségi AIS-hálózat](ais-kozossegi-halozat-terv.md).

## 2. Az R1 célja

Egy **kereshető, olvasható hajókatalógus** a vevő által észlelt hajókról, melynek minden
bejegyzése megmutatja, hogy **melyik adat mikor és honnan** származik, és amelyben a
szerkesztő javíthatja a hibás adatot — az ellenőrzött adatok értéke megmarad.

## 3. Mi kerül a katalógusba

- Az AIS-üzenetből azonosítható hajók (MMSI alapján).
- A **név nélküli** hajók is: csak MMSI-vel jelennek meg, az ismeretlen mezők jelölve
  maradnak (nem találunk ki nevet).
- A **legnagyobb merülés** törzsadat (a statikus AIS-merülésből, az `RNW`-referenciával);
  az aktuális, időhöz kötött merülés megfigyelés, nem törzsadat.
- **A terület a hajó adata, nem a vétel ideje:** egy AIS-vétel nem vonja át a hajót a
  másik vízterületre.
- A katalógus lapozott (oldalanként 50 hajó), és szűrhető hajótípusra, kategóriára,
  üzemeltetőre, állapotra, bizonyossági szintre és a mozgó hajókra; a rendezés névre,
  típusra, üzemeltetőre, hosszra és a legutóbbi AIS-frissítésre kérhető.
- **Az ország és a zászló:** a hajó országa az MMSI első három jegyéből (ITU MID)
  származik; a katalóguslistában az üzemeltető után a zászló, az adatlapon a hajónév
  mellett a zászló (az ország nevével) jelenik meg. Ismeretlen MID esetén nincs adat.

### 3.1 Amit a katalógus nem mutat

- **A nem hajó AIS-állomások**: a navigációs lámpák (`99` prefix), a SAR-repülők
  (`111`), a vészjelzők (`970`, `972`, `974`) és a bázisállomások (`00`) nem hajók; a
  betöltő kizárja őket. A `98` prefix nem kizárt: az a szülő hajóhoz tartozó segédeszköz.
- **Az érvénytelen MMSI-jű állomások**: csak a 9 jegyű, kiosztott ITU MID-del
  kezdődő MMSI lehet hajó; a rövid vagy nem kiosztott MID-del kezdődő (pl. `444`)
  MMSI-jű sor nem kerül a `vessel` táblába, így a torz nevet sugárzó készülékek
  sem jelennek meg a katalógusban.
- **A folyószakasz- és terület szerinti szűrési lehetőség.**
- **A Balaton bármilyen felülete.**
- **A célállomás és az ETA.** Az adat az adatbázisban megmarad, de a hajóadatlapon nem
  jelenik meg; a nyers AIS-mérések blokkja a dinamikus nézetben szűri ezeket a mezőket.

## 4. Az adatlap

| Elv | Jelentés |
|---|---|
| **Az utolsó pozíció az egyetlen idő** | A pozíció ideje a hajó utolsó ismert helyzete. |
| **Egy adat, egy hely** | Az azonosítók (a hívójel, az ENI, az IMO, az MMSI) a `vessel_identifier` táblában élnek, és a hajónév mellett jelennek meg (típus, érték); a forrás és az érvényesség nem látszik. A hajó leírása a „Hajótörténet" szakaszban jelenik meg. |
| **A mező eredete megőrződik** | Minden ismert mezőhöz tartozik, hogy honnan és mikor származik (AIS-megfigyelés, szerkesztői javítás, operátori állítás). |
| **Az AIS nem írja felül a szerkesztői adatot** | Ha a szerkesztő ellenőrizte az adatot, az AIS-ből érkező érték nem cseréli le csendben; az eltérés konfliktusként jelenik meg. |
| **A régebbi vagy üres adat nem írja felül az újabbat** | Csak az újabb, érvényes megfigyelés győzhet. |
| **A különböző üzenetek kiegészítik egymást** | Az 5-ös, a pozíció-, a 19-es és a 24-es üzenet más-más mezőt hordoz; ezek összegyűjtve adják az adatlapot. |
| **A kézi adatok opcionálisak** | Üzemeltető, építési év, befogadóképesség, leírás: ha nincs, nem akadály. |

A részletes szerkezet (a statikus és a dinamikus nézet, a panelek, a képek, a
megjelenítési szabályok): [hajóadatlap](hajoadatlap-terv.md).

### 4.1 Nyilvános tájékoztató oldalak

- **AIS vevő** (`/{lang}/ais-vevo/`): az egyetlen vevő (`bud01`) és a kötelező
  forrásmegjelölés bemutatása.
- **Adatforrások** (`/{lang}/forrasok/`): az aktív `data_source` sorok leírása és
  felhasználási feltételei (`GET /api/v1/data-sources`).
- **Észrevétel** (`/{lang}/visszajelzes/`): általános javítási kérés űrlapja a
  `POST /api/v1/feedback` végpontra.
- **About** (`/{lang}/about/`): mi ez az oldal valójában, mire nem jó, és a
  licenc: a tartalom és az adatok **csak magáncélú használatra** vehetők igénybe.
- **Még hiányzó (jogilag szükséges) elemek:** impresszum, adatvédelmi
  tájékoztató és kapcsolat oldal; ezek üzemeltetői adatokat igényelnek.

## 5. A szerkesztő

- A szerkesztő **javíthatja** a hajó adatait; a javítás auditált, és a
  `vessel_data_origin` mezőnkénti eredet-tábla őrzi, hogy mi honnan jött.
- A szerkesztő **képet tölthet fel és távolíthat el**; a kép **forrását és felhasználási
  jogosultságát kötelező** megadni, a módosítás auditált, a nyilvános adatlapon
  megjelenik. Hajónként legfeljebb három kép van: az 1-es pozíció a fő kép, a 2-es és a
  3-as a galéria; a feltöltés a kiválasztott helyen lévő képet cseréli le.
- A **CSV-import** megmarad: a hibás sorok kimaradnak és felsorolódnak, a jól valid
  sorok bekerülnek.
- Az **adatütközéseket** (AIS vs. szerkesztői vs. operátori állítás) a szerkesztő dönti
  el; a döntés auditált.
- Az **észrevétel** (javítási kérés) a nyilvános adatlapról és a keresőből is érkezhet,
  és a szerkesztő dönt róla. Az operátori adatigény (claim) külön folyamat.
- A szerkesztő **karbantartja az üzemeltetőket**: az „Üzemeltetők karbantartása”
  menüpontban a törzsadatok (jogi név, ország, weboldal, alapítás éve) és a nyelvi
  megnevezések, leírások szerkeszthetők; a módosítás auditált.
- A szerkesztői oldalak fejléce **megmutatja, ki van bejelentkezve** (e-mail-cím és
  szerep); bejelentkezve a „Bejelentkezés” link nem jelenik meg, kijelentkezve a
  fejlécből érhető el.
- **A nem szükséges felületeket elrejtjük, az adataikat nem töröljük.**

## 6. A nyelv

A termék háromnyelvű: **magyar, angol, német**. A kulcs nyelvfüggetlen, a szöveg a
`*_i18n` táblákban van; a hiányzó fordítás nem akadály (a hiánylista a szerkesztőben
kezelhető, a felület jelzi a visszaesést). A statikus hajóadatlap csak azokon a
nyelveken készül el, amelyeken a hajónak ténylegesen van neve.

## 7. Amit az R1 nem tartalmaz

- **Térkép és útvonaltervezés.**
- **Folyamatos élő frissítés.** Az adatlap a buildkori adatot mutatja, kliensoldali
  frissítéssel az utolsó ismert helyzetre; nincs automatikus pozíció-stream.
- **A Balaton katalógusa** és minden balatoni felület.
- **Utazás- és ETA-tervezés**, és az AIS-ból érkező ETA megjelenítése.
- **B2B API, értesítések, kedvencek, konvoj-felbontás.**
- **A folyószakasz- és terület szerinti szűrés** a nyilvános felületen.

## 8. Az adatok: mi a forrás, mi a zaj

| Típus | Sorsa |
|---|---|
| A vevő **aktuális** AIS-üzenetei | Az R1 adata. Ez az egyetlen élő forrás. |
| A korábbi **mérési futások** eredményei | Történelmi adat — zaj. Nem terméktartalom, nem publikálódik; az egyetlen haszna a betöltés kiindulópontja. |
| A **szerkesztői** javítások | A legmagasabb bizonyosságú értékek; ezek élnek túl az AIS-adatot. |
| Az **operátori állítások** | A konfliktusok kezelésének inputja; a döntést a szerkesztő rögzíti. |
| A **nem hajó AIS-állomások** | Nem kerülnek a katalógusba. |

## 9. Nyitott kérdések

A hatókörhöz tartozó, de meg nem valósított irányok és a kódban talált hibák listája a
[fejlesztési irányok](fejlesztesi-iranyok.md) dokumentumban van. A legfontosabb
hatóköri korlátok:

- A **központi, élő ingest** nincs kész; az R1 napi CSV-lehúzással és offline betöltővel
  dolgozik. Az adatút: [ingest-terv](ingest-terv.md).
- A **mentés-visszaállítás** a heti teljes mentés drillje és a céldátumos PITR
  visszajátszási eszköz része; az USB-offsite másolat egyezését a backup ellenőrzi,
  és a restore-drill használhatja; éles pont-helyreállítási próba, távoli telephelyi
  másolat és titkosítás még üzemeltetői igazolást igényel.
- A **nyilvános domain és TLS** nincs beállítva; a staging és a production LAN-címen
  érhető el.
