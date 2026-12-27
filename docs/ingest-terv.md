# Adatút: a vevőtől az adatbázisig

**Hatókör:** a jelenlegi budapesti adatút és a központi, önkéntes node-okból álló
hálózat tervezett adatútja.
**Kapcsolódó dokumentumok:** [vevő](ais-vevo-terv.md) · [Pi előállítás](pi-eloallitas.md) ·
[adatbetöltés](adatbetoltes-utmutato.md) · [pozíciomodell](pozicio-modell-terv.md) ·
[funkcióleírás](funkcio-leiras.md) · [fejlesztési irányok](fejlesztesi-iranyok.md)

## 1. A jelenlegi adatút

A termék **nem élő adatfolyammal** működik, hanem napi és heti lehúzással. A Pi soha
nem kap írási jogot a termékadatbázisra: helyben ír, és fájlokban küld.

```
Pi (AIS-catcher)                NAS                              termék
┌──────────────────┐   SSH     ┌──────────────────────┐        ┌────────────────┐
│ ais.db (nyers)   │──────────▶│ ais-<bélyeg>.db      │──┐     │ PostgreSQL     │
│ ais_state        │   SSH     │ state-<bélyeg>.csv   │──┼────▶│ vessel,        │
│ (hajónkénti      │──────────▶│ (35 nap megőrzés)    │  │     │ identifier,    │
│  állapot)        │           └──────────────────────┘  │     │ data_origin,   │
└──────────────────┘                                     │     │ last_*, job_run│
                                    load_state.py (napi) ─┘     └────────────────┘
                                    load_measurement.py (heti)          │
                                                                        ▼
                                                              API → statikus build
```

## 2. A vevő oldal

- Az AIS-catcher a nyers üzeneteket a helyi SQLite adatbázisba (`ais.db`) írja, és
  folyamatosan frissíti a hajónkénti összesített állapotot (`ais_state`).
- A **napi lehúzás** (04:17) az `ais_state` táblát exportálja CSV-be, és SSH-n a NAS
  fogadójának küldi; a fájl ~0,1 MB.
- A **heti lehúzás** (hétfő 04:23) a teljes SQLite adatbázis biztonsági másolatát küldi
  el, integritás-ellenőrzéssel.
- A boot utáni lehúzás egyszer fut le, külön service-ből.
- A Pi a NAS-ra az `ais_pull_key` kulccsal kapcsolódik; a NAS oldali `authorized_keys`
  `command=` korlátozása miatt a kulccsal csak a fogadó futtatható.

## 3. A NAS oldal

- A `nas_receive_ais.sh` az első bájtok alapján dönt CSV és SQLite között, `.part`
  fájlba ír, méretet, fejlécet és integritást ellenőriz, majd végleges névre nevezi át;
  az üres adatot elutasítja.
- A fogadott fájlok a `/volume1/docker/hermes/data/martin/work/ais-data/` könyvtárba
  kerülnek; a 35 naposnál régebbiek és az azonos napi duplikátumok törlődnek.
- A napi betöltést a host cron indítja 05:17-kor (`infra/load-state.sh`): a legfrissebb
  `state-*.csv`-t a futó API image-ével, migrációs jogú kapcsolattal tölti be.

## 4. A betöltés

- A `load_state.py` a CSV-ből dolgozik: létrehozza vagy frissíti a hajót, a magyar
  nevet, az azonosítókat (MMSI elsődleges, hívójel, opcionális IMO), a mezőeredeteket,
  a kanonikus méreteket és a `last_*` pozíciómezőket; a pozíciónál a frissebb nyer.
  A futás `job_run` bejegyzést ír.
- A `load_measurement.py` a heti nyers SQLite-ból dolgozik (5-ös, 8/200/10, 19, 24 és
  a pozícióüzenetek), ugyanazokba a kanonikus táblákba ír, és `data_quality_event`
  bejegyzéseket is rögzít.
- A betöltő kizárja a nem hajó AIS-állomásokat (`99`, `111`, `970`, `972`, `974`, `00`
  prefix), és a vevő csomóját m/s-re konvertálja.

## 5. Az API és a statikus build

- A publikus API a katalógust, a keresést, az adatlapot és a referenciaadatokat
  szolgálja ki; csak a `duna` terület publikálódik.
- A web statikus: az oldalak a build idején készülnek az API-ból, ezért adatváltozás
  után web rebuild és deploy szükséges.

## 6. A tervezett élő ingest

A későbbi irány a központba önkéntesen csatlakozó node-ok folyamatos betöltése.
A részletes modell, a firmware és a csatlakozás terve:
[közösségi AIS-hálózat](ais-kozossegi-halozat-terv.md).

- **Broker (MQTT)** a központban, egyedi node-hitelesítéssel és ACL-lel: egy node
  csak a saját adatát küldheti, és csak a saját nyugtáját kaphatja.
- **Ingest szolgáltatás**, amely a brokerből olvas, dekódol, dedupol, és a kanonikus
  táblákba ír.
- A `0059` séma a nyers üzenethez opcionális node-hivatkozást ad, de sem a
  nyers üzenetek írása, sem az idempotencia és a havi partíció-bootstrap nincs
  bekötve; mindhárom az élő ingest előfeltétele.

A közvetlen Postgres-kapcsolat a vevőről nem cél: a broker és az ACL választja el a
site-ot a termékadatbázistól.

## 7. Kiesés, újrajátszás, dedup

- A jelenlegi napi állapot a vevőn keletkezik; egy kimaradt lehúzás után egy
  következő állapotkép érkezhet, de ez nem garantálja minden köztes üzenet
  megőrzését. A jövőbeli node-ok pufferének korlátait külön kell meghatározni.
- A termékadatbázisban nincs dedup-kulcs a pozícióra: a frissebb `last_position_ts`
  nyer, így az átfedő vevők adata nem ütközik.
- A nyers üzenettárolóba jelenleg nincs bekötve írás, és nincs deduplikációt
  biztosító egyedi kulcs sem: a korábbi `(msg_hash, received_at)` indexet a
  `0055` migráció eltávolította. A tervezett idempotenciakulcs `(node, event_id)`;
  ennek tartós, tranzakciós megvalósítása még hiányzik.

## 8. Terhelés és sávszélesség

- A napi út ~0,1 MB, a heti út ~700 MB; a napi lehúzás másodpercek alatt lezajlik.
- A termékadatbázis mérete a pozíció-előzmény megszűnése óta nem nő a nyers adat
  mennyiségével; a nyers üzenetek megőrzési ideje 14 nap, a vízállásé 90 nap.

## 9. Az első éles fogadás ellenőrzőlistája

1. A napi CSV megérkezett a NAS-ra (`state-<bélyeg>.csv`), és a fogadó nem utasította el.
2. A `load_state` futás `job_run` bejegyzése sikeres, és a betöltött sorszám nem nulla.
3. A nem hajó AIS-állomások kimaradtak (a `99`, `111`, `970`, `972`, `974` és `00`
   prefixű MMSI-k nem jelennek meg hajóként).
4. A sebesség m/s-ben érkezett (a vevő csomóban adja, a betöltő konvertál).
5. A `draught` értelmezése: a `draught_reference` az `RNW`-re értendő-e — a magyar
   hajóknál értelmes érték, a Balatonnál `unknown` marad; a betöltő ennek megfelelően
   írja a legnagyobb merülést.
6. A web build újrafutott-e: a statikus oldalak a buildkori adatot mutatják, ezért
   adatváltozás után rebuild és deploy kell.

## 10. Forráshivatkozások

- [vevő](ais-vevo-terv.md) · [Pi előállítás](pi-eloallitas.md) ·
  [adatbetöltés](adatbetoltes-utmutato.md) · [pozíciomodell](pozicio-modell-terv.md)
- A betöltők: `scripts/dev/load_state.py`, `scripts/dev/load_measurement.py`
- A fogadó és a lehúzás: `scripts/ais-receiver/nas_receive_ais.sh`,
  `scripts/ais-receiver/ais-fetch-state.sh`, `scripts/ais-receiver/ais-fetch-weekly.sh`
- Az ütemezés: `infra/load-state.sh`, `infra/deploy.sh`
