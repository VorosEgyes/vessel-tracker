# Központi AIS-hálózat és önkéntes node-ok

**Állapot:** a központ–önkéntes hálózat terve. A `0059` migráció az
alábbi adatmodell egy részét vezeti be; a jelentkezés, a letölthető firmware,
az MQTT-broker és az élő adatfogadás **még nem működik**. Az R1 jelenleg a
`bud01` napi/heti fájlos útját használja, lásd az [adatutat](ingest-terv.md).

## 1. Szerepek és határok

- **Központ:** a projekt üzemeltetője; kiadja a node szoftverét, jóváhagyja
  és kezeli a csatlakozásokat, fogadja és dolgozza fel a méréseket.
- **Közreműködő:** önkéntes személy vagy szervezet, aki saját berendezést és
  kapcsolatot biztosít. Nem kap automatikusan szerkesztői vagy adatbázisjogot.
- **Telephely:** fizikai vételi hely; egy telephelyhez több node tartozhat.
- **Node:** egyedileg azonosított, egy telephelyhez és legfeljebb egy
  közreműködőhöz rendelt berendezés. A központ saját node-jának nincs
  közreműködői hivatkozása.

Az önkéntes csatlakozás nem jelent automatikus nyilvános profil-, név- vagy
helymegjelenítést. Az R1 nyilvános területi és katalógusszabályai nem
változnak pusztán attól, hogy a jövőben több vevő áll rendelkezésre.

## 2. Adatmodell és jelenlegi megvalósítás

| Entitás | Feladat | Állapot |
|---|---|---|
| `ais_contributor` | Belső, egyedi kód, `pending`, `active`, `suspended` vagy `withdrawn` állapot és létrehozási idő. | A `0059` sémában; nincs jelentkezési vagy fiókkezelő szolgáltatás. |
| `ais_receiver_site` | Telephely, opcionális pontos hely és `data_source`-kapcsolat. | Meglévő tábla; a vízi út jelenleg kötelező. |
| `ais_receiver_node` | Egyedi belső kód, kötelező telephely, opcionális közreműködő, `pending`, `active`, `suspended` vagy `retired` állapot, jelentett firmware-verzió, utolsó kapcsolat és adat ideje. | A `0059` sémában; alapállapota `pending`. |
| `ais_message_raw.node_id` | A nyers vételhez kapcsolt node. | Opcionális FK: a korábbi adatok eredete nem találgatható. Író még nincs. |
| `data_source` / `vessel_data_origin` | Az adat forrása, illetve a hajómezők eredete. | Meglévő modell; a `data_source` nyilvános, ezért nem tartalmazhat nem jóváhagyott személyes vagy pontos helyadatot. |

A kapcsolatok `ais_contributor 1—N ais_receiver_node N—1
ais_receiver_site`, valamint `ais_receiver_node 1—N ais_message_raw`.
Az FK-k megakadályozzák a hivatkozott node, közreműködő vagy telephely
véletlen törlését. Nem jön létre automatikusan `bud01` node, mert a jelenlegi
fájlos adatokhoz nem lehet megbízhatóan node-azonosítót rendelni.

A két új tábla nem nyilvános; a meglévő alkalmazásszerepek nem kapnak rájuk
jogot. Később külön, legkisebb jogosultságú kezelő- és ingest-szerep kell.
A `code` csak azonosító, nem titok és nem hitelesítő adat. A modell nem tárol
nevet, e-mailt, IP-címet, jelszót vagy kulcsot; a kapcsolattartás és a
jogosultság-nyilvántartás külön tervezendő. A státuszok adatbázis-értékek:
az átmeneteket és az összetartozó állapotokat a jelenlegi séma nem kényszeríti ki.

Az új modell visszaléptetése csak üres node- és közreműködői táblákkal
engedett. Ha már van adat, a migráció megáll; mentés és külön jóváhagyott
adatmegőrzési döntés szükséges, nem automatikus törlés.

A jelenlegi napi betöltő a forráshoz rendelt **minden aktív telephely**
`last_seen_at` értékét frissíti, nem egy hitelesített node-ét. Új önkéntes
telephelyet ezért nem szabad a `bud01` adatforrásához rendelve aktívvá tenni:
ez téves heartbeatot okozna. Az önkéntes telephelyek aktiválásához és
forrás-hozzárendeléséhez előbb külön, node-azonosított betöltés és watchdog-
szabály szükséges.

## 3. Jelentkezés és életciklus – tervezett

1. Az önkéntes jelentkezik, megismeri az adatkezelési és részvételi feltételeket;
   a központ előzetesen ellenőrzi és jóváhagyja a csatlakozást.
2. A központ létrehozza vagy hozzárendeli a telephelyet, a közreműködőt és a
   `pending` node-ot. A kötelező víziutat meg kell adni; a koordináta opcionális.
3. Az önkéntes a kompatibilis berendezésre telepíti a kiadott képfájlt. Egy
   időben és felhasználásban korlátozott, külön csatornán átadott aktiválási
   lehetőséggel node-onként külön hitelesítő adatot kap.
4. Csak jóváhagyott közreműködő, aktív node és érvényes hitelesítő adat együtt
   küldhet. A központ ellenőrzi a kapcsolatot és a próbavételt, majd aktiválja.
5. Hiba, visszaélés vagy kérés esetén a központ felfüggeszti a hozzáférést;
   visszavonáskor az összes érintett node hitelesítő adatát is érvényteleníti.
   Kulcscsere egyetlen node-ra is lehetséges, a többire nem terjed ki.
6. Kivonáskor meg kell határozni a kapcsolati adatok, naplók és mérések
   törlését vagy további megőrzését. Ennek jogalapját, határidejét és
   technikai folyamatát az indulás előtt külön jóvá kell hagyni.

Ezek szolgáltatási követelmények, nem meglevő automatikus folyamatok. A
státuszátállítás önmagában ma nem tilt le MQTT-hitelesítő adatot.

## 4. Letölthető firmware és helyi működés – tervezett

A „firmware” itt elsőként egy támogatott hardverre készített, verziózott,
letölthető rendszerkép és rajta futó AIS-vevő/forwarder; nem feltételezünk
tetszőleges mikrovezérlő-támogatást. A pontos hardverlista, képfájlformátum,
kiadási hely és telepítési útmutató még nyitott. A meglévő Pi-eszközök
nem kész, általánosan telepíthető firmware-t jelentenek.

- A képfájl nem tartalmaz közös jelszót, beégetett hozzáférést vagy másik
  node titkát. A helyi hálózat és az aktiválás beállítása telepítés után történik.
- A kiadás verzióját, kompatibilitását és hitelességét ellenőrizni kell;
  az aláírás terjesztése, kulcskezelése és a biztonságos frissítési/rollback
  eljárás megvalósítási és kiadási feltétel, még nem létező funkció.
- A vevő az AIS-üzenetet helyben fogadja, ellenőrzi, és tartós helyi sorba
  teszi. Kiesés után az el nem ismert tételeket újraküldi. Áramvesztés,
  hibás adathordozó vagy megtelt sor ellen nincs korlátlan adatgarancia:
  kapacitást, megőrzési szabályt, veszteségjelzést és helyi megfigyelhetőséget
  bevezetés előtt meg kell határozni és tesztelni.
- A node nem kapcsolódik a központi PostgreSQL-hez, nem kap szerkesztői
  hozzáférést és nem igényel bejövő kapcsolatot az önkéntes hálózatába.
- A `last_contact_at` a központ által észlelt kapcsolat/heartbeat ideje;
  `last_data_at` a központ által elfogadott utolsó adat ideje. A node saját
  órája nem bizonyítja ezeket. Egyelőre egyik mezőt sem frissíti szolgáltatás.

## 5. Adatút és üzenetszerződés – tervezett v1

Javasolt adatút: `AIS vevő → helyi tartós sor → MQTT/TLS → központi ingest
→ nyers tárolás → dekóder és kanonikus adatok`. A broker csak közvetít; a
broker nyugtája nem bizonyít adatbázis-commitot.

Egy megfigyelés tervezett envelope-ja:

```json
{
  "schema_version": 1,
  "event_id": "648cecd0-9c2a-4a2d-b291-5ad44d1d23d9",
  "observed_at": "2026-01-01T12:00:00Z",
  "encoding": "nmea0183-ais",
  "sentences": ["<eredeti, checksumos AIS NMEA-fragmentum>"]
}
```

- Az `event_id` node-on belül egyedi, a megfigyeléshez létrehozott és a
  tartós sorban megőrzött UUID; újraküldéskor nem változik. A node azonosítóját
  a központ a **hitelesített kapcsolatból**, nem a kliens állításából rendeli.
- Az `observed_at` vételi idő UTC-ben és ellenőrizendő kliensadat; az átvétel
  központi idejét külön kell rögzíteni. Az óraeltérés, a jövőbeli/régi idő és
  az idő nélkül küldött adat kezelési küszöbei még meghatározandók.
- A `sentences` egy teljes AIS-vétel sorrendben megőrzött, eredeti NMEA-sorai,
  több fragmentum esetén is. A formátum és a méret korlátozott, a checksum és
  az összefűzés ellenőrzendő. Az összefűzés node-onként elkülönített, kezeli a
  párhuzamos fragmentumokat és a hiányos üzenetek lejáratát. A mai SQLite
  `nmea` mezőjének fizikai hatbites
  kódolása eltérhet a szabványos NMEA armorjától: konverzió és tesztvektor
  nélkül a két forrás nem kezelhető azonosként.
- Az MQTT topic, a keretek legnagyobb mérete, a batch-formátum, az óraeltérés,
  a kvóták és a verziókompatibilitás végleges szerződése még nincs jóváhagyva.
  Ismeretlen verzió vagy hibás üzenet nem kerülhet csendben a kanonikus adatokba.

### Megbízhatóság és többszörös vétel

A cél legalább egyszeri kézbesítés. A központ alkalmazásszintű ACK-ot csak a
nyers adat és a tartósan újraindítható feldolgozás tranzakciós rögzítése után
ad; az újraküldött azonos
`(node, event_id)` esetén ugyanazt az eredményt adja. Azonos azonosítóval
eltérő tartalom protokollhiba, nem új adat. Az érvénytelen tétel végleges
elutasítását és az indokot tartósan, titkok nélkül rögzíteni kell; átmeneti
hiba vagy tárolási hiba esetén nem adható hamis siker.

Külön node-ok azonos AIS-adása **külön vételi megfigyelés**: a forrásokat
meg kell őrizni. A hajó kanonikus értékeinek összefésülése külön lépés,
nem törölheti a másik node eredetét és nem írhat felül ellenőrzött szerkesztői
adatot régebbi vagy üres méréssel.

A mai `ais_message_raw` idő szerint partícionált, nincs replay-azonosítója és
nincs hatékony, globális idempotenciakulcsa. A `0059` ezt nem oldja meg.
Éles ingest előtt külön tartós, `(node_id, event_id)` egyediséget biztosító
nyilvántartás, tranzakciós ACK-kezelés és havi partíciók kezelése szükséges.
Az idempotencia-nyilvántartás megőrzési idejét össze kell hangolni a node
legnagyobb újraküldési idejével és a 14 napos nyersadat-retencióval; ezen
kívüli újrajátszásra explicit, tesztelt szabály kell.

## 6. Biztonság, adatvédelem és üzem – indulási feltételek

- TLS szerverazonosság-ellenőrzéssel; node-onként külön, cserélhető és
  visszavonható hitelesítő adat. A broker ACL-je csak az adott node
  adatküldését és saját ACK-jának fogadását engedheti. A node nem
  írhat másik node nevében. A konkrét hitelesítési mód és titoktároló még
  kiválasztandó.
- A közreműködő és a node állapotát a broker/ingest valóban érvényesítse;
  kvóta, méretkorlát, naplózott visszautasítás és visszaélés elleni védelem
  szükséges. A napló nem tartalmazhat hitelesítő adatot.
- A pontos helyet, kapcsolati adatokat és a vételhez kötött egyéb személyes
  információt hozzáférés-korlátozással és minimalizálva kell kezelni.
  Közzététel csak külön meghatározott, jóváhagyott szabály szerint történhet;
  a személyes adatok kezelése és az AIS-adatok további felhasználhatósága
  az indulás előtt jogi és üzemeltetői felülvizsgálatot igényel.
- Node-onként legyen megfigyelhető a kapcsolat, utolsó elfogadott adat,
  helyi puffer, elutasítások, ismétlések és az ingest késése. A napi
  `bud01`-betöltő jelenlegi heartbeatja nem általános node-heartbeat.
- A bevezetés feltétele többek között: izolált több-node teszt, ACL- és
  visszavonási próba, offline/újrajátszási és megtelt puffer teszt, duplikációs
  és partícióhatár-teszt, mentés/visszaállítás, valamint a jelenlegi R1
  regressziója. A firmware, broker, szolgáltatás és telepített állapot
  ezek nélkül nem tekinthető késznek.
