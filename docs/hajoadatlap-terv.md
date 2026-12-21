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
| Cél | a keresőből és a katalógusból elérhető, gyors oldal | a build után felvett hajók és a részletesebb nyers adatok |

A statikus oldalak a buildkor készülnek, ezért a tartalmuk a következő buildig nem
frissül. A build után felvett hajó linkje a dinamikus oldalra vezet.

## 2. A statikus adatlap

A lap a buildkori API-válaszokból épül, és a következő részekből áll:

1. **Hero.** A hajónév (`h1`), a kategória és az állapot, valamint az azonosítók.
2. **Képek.** A fő kép és legfeljebb két galériakép bélyegképe; a képre kattintva
   a kép-néző nyílik meg.
3. **Utolsó ismert helyzet.** A buildkori pillanatkép (idő, koordináták, sebesség,
   irány), amelyet a kliensoldali script frissít az `/api/v1/vessels/{id}` végpontról.
4. **Műszaki adatok.** Hét sor: épült, üzemeltető, teljesítmény, hossz, szélesség,
   merülés, befogadó képesség. A teljesítmény a motor szöveges leírását mutatja, ha van,
   különben a kW értéket. Az üzemeltető a katalógus szűrőjére linkel.
5. **Hajótípus.** Az AIS-típus és az önjáró besorolás, a típusoldalra linkelve.

A pozícióblokk alatt megjelenhet a `positionSpeedNote` adatminőségi megjegyzés; ez
belső jelzés, nem felhasználói információ (lásd a 6. pontot).

## 3. A dinamikus adatlap

A dinamikus nézet ugyanazt a hajót jeleníti meg, de futásidőben kérdezi le, és
kiegészül két olyan blokkal, amely a statikus lapon nincs:

- **Nyers AIS-mérések.** A tárolt nyers értékek mezőnként, a célállomás és az ETA
  mezői nélkül.
- **Adatforrások.** A nem AIS eredetű mezőeredetek listája (mezőnév, érték, forrás,
  megfigyelési idő, megbízhatóság).

A lapon van a javító észrevétel űrlapja is, amely a `POST /api/v1/feedback` végpontra
küld.

## 4. Az azonosítók

- A kanonikus tároló a `vessel_identifier` tábla; a lapos `vessel.mmsi`, `vessel.eni`,
  `vessel.imo` és `vessel.callsign` oszlopokat a `sync_vessel_identifiers` trigger
  tartja szinkronban.
- A statikus adatlap a hajónév mellett mutatja a típust, az értéket és az érvényességet;
  a forrás nem látszik. A sorrend: ENI, MMSI, hívójel, IMO, majd a többi.
- Az érvényesség a `valid_from` / `valid_to` oszlopokból jön; a nyitott végét „…"
  jelöli, a hiányzó dátum csendben marad.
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
- Az élő frissítő létrehozza a bélyegkép-listát, ha az a buildkor még nem létezett, így
  a feltöltött galériakép nem vár a következő buildre.

## 6. Megjelenítési szabályok és ismert korlátok

- **Az üres sor kiesik:** a műszaki listában és a pozícióblokkban csak a kitöltött
  értékek jelennek meg.
- **A konstans tény nem látszik:** a csak akkor megjelenő sorok (szerep, tanúsítás,
  pozíció forrástípusa) akkor látszanak, ha az értékük érdemi.
- **A bizonyossági szint látszik, a frissességi figyelmeztetés nem.**
- **A statikus oldal két kérést eldob:** a build lekéri az `aliases` és a `certificates`
  választ, de a lap nem jeleníti meg őket (a javítás a
  [fejlesztési irányok](fejlesztesi-iranyok.md) 4. pontjában szerepel).
- **A dinamikus oldal forráslistája** nem szűri a `destination_*` eredet-mezőket, így
  azok megjelenhetnek, ha az adatbázisban van ilyen sor.
- **A `positionSpeedNote`** belső adatminőségi figyelmeztetés, amely minden adatlapon
  megjelenhet; felhasználói szöveggé alakítása vagy elrejtése nyitott kérdés.

## 7. Fejlesztési irányok

A hajóadatlapot érintő nyitott hibák és irányok (a cikkek és az üzemeltetői oldalak
elérhetősége, a saját 404 oldal, az akadálymentességi javítások, a német
fordítási hiba, a felesleges build-kérések) a
[fejlesztési irányok](fejlesztesi-iranyok.md) 3.2 és 4. pontjában vannak.
