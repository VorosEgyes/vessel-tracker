# A hajóadatlap felépítése

**Hatókör:** a hajóadatlap (`/{lang}/hajos/{slug}/`) és a dinamikus megfelelője
(`/{lang}/hajoadatlap/?id=N`) adatszerkezete és megjelenítése.
**Kapcsolódó dokumentumok:** [funkcióleírás](funkcio-leiras.md) ·
[fejlesztési irányok](fejlesztesi-iranyok.md)

## 1. Két nézet, egy szabálykészlet

| | Statikus adatlap | Dinamikus adatlap |
|---|---|---|
| Útvonal | `/{lang}/hajos/{slug}/` | `/{lang}/hajoadatlap/?id=N` |
| Adatforrás | a build idején az API-ból | a böngészőben, futásidőben az API-ból |
| Indexelhető | igen (canonical, `hreflang`, `x-default`, `Vehicle` JSON-LD) | nem (`noindex, nofollow`) |
| Nyelvek | csak azok, amelyeken a hajónak van neve (`available_languages`) | a kért nyelv, visszaeséssel |
| Cél | a keresőből és a katalógusból elérhető, gyors oldal | a build után felvett hajók |

Mindkét nézet ugyanazt a felépítést és ugyanazokat a megjelenítő segédfüggvényeket
használja (`apps/web/src/lib/vessel.ts`): a különbség az adatlekérés ideje és a
kiegészítő blokkok.

A statikus oldalak a buildkor készülnek, ezért a tartalmuk a következő buildig nem
frissül. A build után felvett hajó linkje a dinamikus oldalra vezet.

## 2. A felépítés (mindkét nézetben)

A lap a fotó-first elrendezést követi, a következő részekkel:

1. **Hero.** Teljes szélességű név és azonosítók, alattuk a kép és a
   kulcsadatok; keskeny képernyőn egymás alatt.
   - **Adatok:** a terület feletti sor (`dunaihajok.hu / <terület>`), a hajónév
     (`h1`) mellett a zászló (az ország nevével vagy `MMSI: <ország>` felirattal), a
     kategória (a katalógus kategória-szűrőjére linkelve) és az állapot, az
     üzemeltető (a katalógus üzemeltető-szűrőjére linkelve), majd az aktív
     azonosítók (`dl`, típus és érték; a forrás és az érvényesség nem látszik).
   - **Képanyag:** a fő kép nyitógombbal (forrás linkje és a felhasználási jog a kép
     alatt) és legfeljebb két galériakép bélyegképe; kattintásra a kép-néző nyílik
     meg. Kép nélkül az egész képblokk el van rejtve; monogramos helyőrző nincs.
   - **Kulcsadatok:** épült, hossz, befogadó képesség (ha nincs, szélesség), merülés.
2. **Hajótörténet.** A hajó leírása bekezdésekre bontva (üres sorok mentén); csak
   akkor jelenik meg, ha van leírás. A nyelvi visszaesés itt is jelzett.
3. **Műszaki adatok.** Három csoportban, összecsukható részletek nélkül:
   - **Méretek:** hossz, szélesség, merülés, merülés-referencia.
   - **Hajtás és kapacitás:** motor leírása, teljesítmény (kW), önjáró besorolás,
     befogadó képesség.
   - **Építés és besorolás:** épült, AIS-típus (a típusoldalra linkelve), üzemeltető
     (a katalógus szűrőjére linkelve), honos kikötő.
4. **Utolsó ismert helyzet.** Az AIS-vétel ideje, a pozíció ideje, a hely, a
   pozícióadatok (sebesség, haladási irány, orrirány, forrástípus), valamint az
   állapotsor és az újrapróbálás gomb. A statikus lapon a kliensoldali script
   frissíti az időket, a helyet, a pozícióadatokat és a képeket az
   `/api/v1/vessels/{id}` végpontról.
5. **Adatmódosítási javaslat.** Az oldal végén lévő gomb nyitja az egy
   szabadszöveges mezőt tartalmazó űrlapot. A beküldés a meglévő, limitált
   `POST /api/v1/feedback` végpontra történik, a hajó azonosítójával.
   JavaScript nélkül a beküldés nem használható, ezt az oldal jelzi.

A statikus lapon nincs külön „Nyilvántartott azonosítók", „Engedélyek", „A mezők
forrásai" vagy „Adatforrások" blokk, és nincs bizonyossági
szintet vagy frissességi figyelmeztetést mutató sor sem.

## 3. A dinamikus adatlap

A dinamikus nézet ugyanazt a hajót és ugyanazt a felépítést jeleníti meg, de
futásidőben kérdezi le, és két olyan blokkal egészül ki, amely a statikus lapon
nincs:

- **Nyers AIS-mérések.** Összecsukható (`<details>`) blokk a tárolt nyers
  értékekkel, a célállomás és az ETA mezői nélkül (`ais-observations.ts`).

A módosítási javaslat mindkét változaton ugyanazt a `VesselCorrection`
komponenst használja. A szerkesztő a visszajelzések között olvashatja el a
javaslatot, és a kapcsolt hajó szerkesztői adatlapjára léphet. Az elfogadás csak a
visszajelzés állapotát változtatja meg: a hajó adatainak átvezetése külön,
szerkesztői művelet.

A dinamikus nézet a helyet csak a `location_text` mezőből mutatja, a statikus lap a
tagolt `location_parts` listát használja (ha van), és csak akkor esik vissza a
`location_text`-re.

## 4. Az azonosítók

- A kanonikus tároló a `vessel_identifier` tábla; a lapos `vessel.mmsi`, `vessel.eni`,
  `vessel.imo` és `vessel.callsign` oszlopokat a `sync_vessel_identifiers` trigger
  tartja szinkronban.
- A `VesselDetail` API-válasz `identifiers` mezője csak az aktív (`valid_to IS NULL`)
  sorokat adja vissza.
- A hero a típust és az értéket mutatja; a `valid_from` / `valid_to` érvényesség és a
  forrás nem látszik. A sorrend: ENI, MMSI, hívójel, IMO, nemzeti lajstromszám, belső
  azonosító, majd az ismeretlen típusok.
- A keresés és a katalógus-szűrő az azonosítókat a `vessel_identifier` táblán keresztül
  éri el.

## 5. A képek

- Hajónként legfeljebb három kép van: az 1-es pozíció a fő kép, a 2-es és a 3-as a
  galéria; a `(vessel_id, position)` egyedi.
- A feltöltés a kiválasztott helyet foglalja el, a korábbi kép tartalma elvész.
- A bélyegkép gomb saját nevet kap („Fotó 2 megtekintése"), a bélyegkép `alt` attribútuma
  üres, mert dekoratív.
- A kép-néző natív `<dialog>` elem, lapozással (gombok és nyílbillentyűk), számlálóval
  és forrásfelirattal; a forrás link, a felhasználási jog a kép alatt látszik.
- Az élő frissítő a galériakonténer rejtett állapotát és a bélyegkép-listát is
  frissíti, így a feltöltött kép nem vár a következő buildre.

## 6. Megjelenítési szabályok és ismert korlátok

- **Az üres sor kiesik:** a műszaki csoportokban, a kulcsadatok sávjában és a
  pozícióblokkban csak a kitöltött értékek jelennek meg; üres csoport nem áll elő.
- **A konstans tény nem látszik:** a csak akkor megjelenő tartalmak (leírás,
  azonosítók, képek, honos kikötő) akkor látszanak, ha van értékük.
- **A `destination_*` eredet-mezők** az adatbázisban megmaradnak, de a hajóadatlapon
  és a nyers AIS-blokkban sem jelennek meg.
- **A dinamikus hely-megjelenítés** csak a `location_text`-et használja (lásd a
  3. pontot).
- **A statikus oldal egy kérést végez a hajóra:** a `fetchVessel` csak a
  `GET /api/v1/vessels/{id}?lang=` végpontot hívja; az `aliases` és a `certificates`
  külön lekérése megszűnt.

## 7. Fejlesztési irányok

A hajóadatlapot érintő nyitott hibák és irányok (a felesleges build-kérések) a
[fejlesztési irányok](fejlesztesi-iranyok.md) 4. pontjában vannak; a 3.2 pont (a
cikkek és az üzemeltetői oldalak elérhetősége, a saját 404 oldal, az akadálymentességi
javítások) javítva.
