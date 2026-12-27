# Saját AIS vevőhálózat

**Kapcsolódó dokumentumok:** [`funkcio-leiras.md`](funkcio-leiras.md) (a hatókör) ·
[`release-terv.md`](release-terv.md) (a kiadás) ·
[`pi-eloallitas.md`](pi-eloallitas.md) (a Pi előkészítése) ·
[`adatbetoltes-utmutato.md`](adatbetoltes-utmutato.md) (az adatút) ·
[`../README.md`](../README.md)

> **Hatókör:** egyetlen vevő, a Duna. A vevőtől elvárt **folyószakasz- és
> fantomszűrés nem R1** — a katalógus azt mutatja, amit a vevő lát. A szabályok:
> [funkcióleírás](funkcio-leiras.md).

---

## 0. A döntés és a jelenlegi állapot

> **A termék saját AIS-vevőkre épül, nem szolgáltatói feedre és nem scrapingre.**

Az irány a központi vevők mellett önkéntesek által üzemeltetett node-okat is
magában foglal. A csatlakozás és a letölthető firmware terve:
[közösségi AIS-hálózat](ais-kozossegi-halozat-terv.md). A leírásban szereplő
egyetlen vevő a jelenlegi R1-állapotot jelenti.

**A jelenlegi állapot:** egyetlen vevő, a `bud01` (Budapest, 3. emelet, Pi 4 +
RTL2832U dongle). Az adatút: a vevő helyi SQLite-ja → napi CSV és heti nyers
SQLite a NAS-ra → a `load_state.py` és a `load_measurement.py` a PostgreSQL-be.
Nincs MQTT, nincs Parquet-archívum, nincs pozíció-előzménytábla.

### Miért a saját vevő a jobb alap

| Szempont | Fizetős aggregátor (S-AIS/földi mix) | Saját vevőhálózat |
|---|---|---|
| Statikus adat (ENI, típus, méret) | **csak a szerződés kezdetétől** – hetek-hónapok a teljes katalógusig | **a vevő üzembe helyezése pillanatától** – nincs várakozás |
| Historikus nyers NMEA | a szolgáltató birtokolja, korlátozott hozzáférés | **nálunk van, korlátlan**, visszakereshető |
| Terjesztési jog | külön megvásárolható, hajónkénti/területi korlátokkal | a fogadott adat közvetlenül nyilvános |
| Hosszú távú költség | hajószámonkénti/hónaponkénti díj, növekszik a flottával | fix hardverköltség + egy site ~30 €/hó |
| Vendor-lock | a szolgáltató megszűnése = adatvesztés | nincs |
| Adatminőség | a szolgáltató feldolgozása (dedup, „ghost" szűrés) – nem kontrollálható | **mi írjuk a szűrőt és a validációt** |
| Extrák | a legtöbb szolgáltató nem adja a belső FI 10 mezőket strukturálva | a nyers AIS-ből **minden** kinyerhető, ahogy a specifikáció mondja |

### Miért nem a scraping

A nyilvános hajóoldalak (MarineTraffic, VesselFinder, ShipSpotting stb.)
**programozott kiolvasása a felhasználási feltételek megsértését jelenti**, és a
hajószám-adatbázisok többségének licencfeltétele ezt tiltja. A scrapingre épülő
termék **nem skálázódik és nem finanszírozható**, és egy jogi felszólítás az egész
adatbázist fenyegeti. Az AIS-adat maga szabadon hozzáférhető – **a fogadását nem
kell megvásárolni**, csak a vevőt kell felépíteni.

### Amit a saját vevő nem old meg

- **A teljes Duna lefedettségét** – a folyó ~2 850 km hosszú, és minden telephely
  csak ~30–45 km-t lát. A teljes lefedettség 15–20 site (és nemzetközi
  együttműködést) igényel. **Ez a projekt legnagyobb kockázata**, és az 5. fejezet
  mérési protokollja dönti el.
- **A Balaton kis hajóit** – ezeket kizártuk a katalógusból, és a Balaton jelentős
  hajói 1–2 vevővel elérhetők.
- **A hajótörténetet** – az AIS-ből nincs.

---

## 1. Jogi keret

| Kérdés | Válasz | Alap |
|---|---|---|
| Kell-e rádióengedély a vevőre? | **Nem.** A vevő **nem adóállomás**, nem sugároz. Az EU rádióeszköz-jogszabály a vevők konformitását, az engedélyezési kötelezettséget az **adó** berendezésekhez köti | A vevő kizárólag fogad |
| Szabad-e az AIS-adat fogadása és felhasználása? | **Igen.** A hajófelügyeleti (VTMIS) adatok – köztük az AIS-adat – az EU-ban nyilvánosan hozzáférhetők | 2002/59/EK + 2014/100/EU |
| Korlátozza-e valami a **közzétételét**? | A nyers AIS-adat közvetlen közreadása szabad, de az IMO 2004-es (MSC.79) állásfoglalása a nyilvános internetes AIS-közzétételt **biztonsági és verseny-problémaként** jelölte | IMO MSC.79 |
| Mi a gyakorlati következménye? | **Ne ingyenes, nyílt térképet építs.** A termék legyen fizetős, és adjon értéket (katalógus, ETA, útvonaltervezés, adatelemzés). Az ingyenes réteg legyen korlátozott | Stratégia, nem jogi kényszer |
| Telepítés az állami vízparton / kikötőben | **A hely tulajdonosának engedélye** (vízügyi igazgatóság, kikötő, önkormányzat, magánvállalkozás). Antenna-építési engedély 20 m felett | Helyi függőség, telepítésenként |
| Antenna zavarja a hajóforgalmat? | A szárazföldi vevő nem zavar (nincs adás). Közvetlenül a parton, nem a hajóút közepén | – |
| A fogadott adat újraközzététele | A gyűjtési mód és a forrás megjelölése kötelező: *„Forrás: saját AIS vevőhálózat, {telephely}, {időpont}"* | Az adatvédelmi és hitelességi alapelv |

> **A jogi kockázat nem a vevő, hanem a közzététel módja.** Ezért van a termékben
> forrásjelölés és a fizetős modell.

---

## 2. A lefedettség megtervezése

### 2.1 A fizikai alap

A VHF-jel horizontja rádióhorizont-törvénnyel közelíthető:

```
d_rádióhorizont (km) ≈ 4,12 · √h (h = antenna magassága méterben)
teljes látótávolság = d_vevő + d_hajó
```

| Eset | Vevő antenna | Hajó antenna | Rádióhorizont | Tényleges lefedettség a folyón (víz + visszaverés) |
|---|---|---|---|---|
| Kezdő site | 5 m (tető) | 5 m | ~18 km | **15–25 km** |
| Standard site | 12 m (oszlop) | 5 m | ~27 km | **25–35 km** |
| Emelt site | 20–25 m (parti magaslat) | 5 m | ~32 km | **30–45 km** |

A gyakorlati érték a rádióhorizontnál nagyobb a víz feletti visszaverés miatt, de
a folyó **kanyarú szakaszain a geometria szűkít** – ott a horizont-limit közel van
a tényleges távolsághoz. **Ez a legfontosabb tervezési korlát: a lefedettség a
folyó alakjától függ, nem csak a számoktól.**

### 2.2 A magyar Duna szakaszai és a javasolt telephelyek

| Telephely | Duna-km | Jelentőség |
|---|---|---|
| Győr / Komárom | 1767–1809 | a Rába torkolata, a nemzetközi forgalom belépési pontja |
| Budapest | 1758 | **a legforgalmasabb szakasz**, a budai hídlők |
| Dunaújváros | 1447 | Szigetköz, Paks, a középső szakasz |
| Baja / Mohács | 1335–1370 | a legfontosabb magyar teherkikötők (MAHAP) |
| Szeged | ~1290 | a Tisza torkolata, a déli határ |

**A magyar Duna szakasza ~580 km**, tehát:

| Fázis | Site-ek | Várható lefedettség |
|---|---|---|
| **F1** | Budapest, Dunaújváros, Szeged | a forgalom ~60–70%-a |
| **F2** | F1 + Komárom/Győr, Baja/Mohács | a forgalom ~85–90%-a |
| **F3** | F2 + a maradék szakaszok (Esztergom, Szob, Tata, Sümeg…) | gyakorlatilag teljes |
| **B1** (Balaton) | Siófok, Keszthely/Balatonfüred | a Balaton jelentős hajói (~100) |

> **Megfontolandó:** a telephelyek helyét **nem térképen, hanem méréssel** kell
> kiválasztani. A „leggyorsabb forgalmi pont" nem feltétlenül a legjobb rádiópont
> (a part menti emelkedés, a kikötő épületei, a fák takarhatnak). Az 5. fejezet
> mérési protokollja ezt kezeli.

### 2.3 A telephelyek kiválasztásának szempontjai

| Szempont | Követelmény |
|---|---|
| Antenna magassága | min. 10 m, ideális 20 m felett (parti magaslat, torony, kémény – de a zavarosság és a megfelelés miatt csak tulajdonosi engedéllyel) |
| Tiszta horizont | ne legyen nagy fa, épület vagy domb a víz felé; a 360°-os horizont átlátszó |
| Vízközelség | a parttól néhány száz méteren belül, de ne a hullámzó parton (a talaj minősége) |
| Elektromos | hálózati áram, stabil internet (vagy LTE), szünetmentesítés |
| Biztonság | zárt, IP65 doboz, megközelíthető szerelési hely (tető/technikai tér) |
| Tulajdonos | önkormányzat, kikötő, vízügyi objektum, magánpartner – **ki kell kérni az engedélyt** |

---

## 3. Hardver – telephelyenként

| Elem | Specifikáció | Közelítő ár (EUR) |
|---|---|---|
| AIS vevő | 2 csatornás (161,975 + 162,025 MHz), NMEA 0183 kimenet (UDP vagy USB-sorozat), folyamatos üzem | 150–400 |
| VHF antenna | AIS-re hangolt, fix, függőleges polarizáció, ~3 dB erősítés | 80–250 |
| Antennaoszlop + rögzítés | 6–12 m acéloszlop, alapozás, guajszalás | 150–400 |
| Koax | RG-58/U (max. ~10 m), hosszabb kábelhez RG-213 + alacsony veszteségű csatlakozók | 20–60 |
| Viharvédelem | Földelés, SPD (túlfeszültség-levezető), biztonsági kötés | 40–100 |
| Számítógép | ipari mini PC vagy Raspberry Pi 4/5, 2 GB RAM, 64 GB eMMC/SSD, Linux | 120–300 |
| Hálózat | 4G/5G modem + SIM (vagy DSL), VPN (WireGuard) a központba | 15–40/hó |
| Tároló | szekrény (IP65), 230 V tápegység, akkumulátor (UPS) | 80–200 |
| **Összesen / site** | | **~700–1 700 EUR** + telepítés |

**Telepítési költség:** kivitelező, út/állás megközelítés, antenna-szerelés
(magasban) – **~500–1 500 EUR / site**. Az antenna oszlopos, magasban történő
szerelése a legdrágább tétel (daruklift, bontás nélkül).

**Karbantartás:** SIM (30 €/hó), éves ellenőrzés (antenna, kábel, táp,
hőmérséklet), helyszíni hiba esetén csere. **~100–200 EUR / site / év.**

### 3.1 Alternatíva: „külső antenna, házban a vevő"

Ha a telephely nem ad magas antenna helyet, a vevő a házban van, és csak az
antenna + koax kerül ki. A koax vesztesége miatt **a hosszú kábel rontja a
hatótávot** – ezért a vevőt a lehető legközelebb kell tenni az antennához.

---

## 4. Szoftver és adatút

> **A konkrét átvitel, a fogadó és a betöltés lépései:**
> [`adatbetoltes-utmutato.md`](adatbetoltes-utmutato.md). Az alábbiak a vázlat.

```
[vevő telephely]
  AIS vevő → AIS-catcher (a Pi-n) → helyi SQLite (/var/lib/ais/ais.db, RETENTION 35)
      → napi CSV (az ais_state exportja) ──┐
      → heti nyers SQLite (a teljes DB)  ──┴→ SSH a NAS-ra (command= korlátozással)
                                                ↓
                                     nas-receive-ais.sh → ais-data/
                                                ↓
                          load_state.py (napi) / load_measurement.py (heti)
                                                ↓
                     Postgres: vessel, vessel_i18n, vessel_identifier,
                               vessel_data_origin, job_run
```

### 4.1 Komponensek

| Komponens | Választás | Megjegyzés |
|---|---|---|
| NMEA-dekódolás | AIS-catcher v0.71 (a Pi-n) | nyílt forráskód; a belvízi FI 10 dekódolás kell az ENI-hez |
| Helyi tárolás | SQLite (`ais_message`, `ais_state`, `ais_stats_hourly`) | a Pi **soha nem ír** a termékadatbázisba |
| Átvitel | SSH a NAS-ra, a standard inputon | a NAS oldali `command=` korlátozás miatt a Pi csak a fogadót futtathatja |
| Időszinkron | NTP (a Pi), GNSS-idő a hajópozícióban | a pozíció időbélyege a hajó GNSS-jéből jön – ezt nem kell szinkronizálni |
| Központi tárolás | PostgreSQL (a termékadatbázis) + a NAS `ais-data/` archívum | a nyers SQLite a NAS-on, a normalizált állapot a Postgresben |
| Dedup | a betöltő a frissebb megfigyelést tartja meg (`vessel_data_origin`) | azonos szabály a napi és a heti úton |
| Monitorozás | a NAS host cronja: mentés, visszaállítási próba, napi betöltés, watchdog | a vevő heartbeatja a napi betöltőből frissül (`ais_receiver_site.last_seen_at`), a watchdog A3 riaszt |

### 4.2 A „ghost" hajók kiszűrése

A szárazföldi vevők a parton állva **a szárazföldön ülő hajók pozícióját is
látják** (a belső GPS hibája, vagy a hajó valóban a parton van). A mérés
elemzője (`scripts/ais-receiver/analyze_measurement.py`) négy szabályt alkalmaz:

1. **Sebesség-ellenőrzés:** a `sog` értéke 0 és **12 csomó** között van-e (a Duna
   legnagyobb hajói is lassabbak).
2. **Állási idő:** a hajó **5+ napig** ugyanott áll-e.
3. **Folyó-km sáv:** a pozíció a Duna **1500–1900 folyó-km** sávjába esik-e
   (Sulina = 0).
4. **Korridor:** a pozíció a folyó-korridoron belül van-e (**±3 km** félszélesség
   a középvonal körül).

> **A termékben ma nem fut fantomszűrés:** a katalógus azt mutatja, amit a vevő
> lát. A betöltő oldalon a szűrők: a nem hajó MMSI-prefixek kizárása
> (`00`, `99`, `111`, `970`, `972`, `974`), a 9 jegyű tartomány és a kiosztott
> ITU MID ellenőrzése, valamint a torz MMSI-jű állapotsorok
> `IGNORED_STATE_MMSI` listája. A szabályok a
> [funkcióleírásban](funkcio-leiras.md) rögzített hatókör szerint nem R1
> feladatok.

A saját vevő előnye itt is látszik: **minden üzenetet mi tárolunk**, így a
szűrőután is visszakereshető, és a későbbi elemzések nem torzulnak.

---

## 5. A mérési protokoll (go/no-go)

> **Mielőtt bármit építünk, mérünk.** 30 nap, 1 próbavevő, a legforgalmasabb
> szakaszon. A `bud01` mérése lezárult; a nyers adat a NAS `ais-data/`
> mappájában, a kiértékelés a `scripts/ais-receiver/analyze_measurement.py`-vel
> futtatható.

### 5.1 A mérés beállítása

| Elem | Beállítás |
|---|---|
| Helyszín | Budapest (a legforgalmasabb szakasz), a parttól ~2 km-re, 3. emelet |
| Időtartam | **30 nap** folyamatos rögzítés |
| Mentés | minden NMEA üzenet a helyi SQLite-ba, plusz óránkénti statisztika |

### 5.2 A mérésből számolt metrikák

A `analyze_measurement.py` hat metrikát számol:

| # | Metrika | Kérdés, amire választ ad | Küszöb |
|---|---|---|---|
| 1 | **az üzenetek száma** | mennyi forgalmat lát a vevő? | a napi 0 üzenet = a vevő leállt |
| 2 | **az üzenettípusok megoszlása** | érkeznek-e statikus (5-ös, 24-es) és belvízi (FI 10) üzenetek? | a statikus arány nő, ahogy gyűlik |
| 3 | **a hibás üzenetek aránya** | mennyi a dekódolási hiba? | < 0,1% |
| 4 | **a dekódolható statikus adatok aránya** | hány hajóról van ENI / IMO / név / méret? | az ENI-arány ≥ 50% |
| 5 | **a pozíciók minősége** | a pozíciók a folyó-korridoron belül vannak-e? | a többség a 30 km-es határon belül |
| 6 | **a ghost hajók aránya** | hány hajó esik át a 4.2 szűrőszabályokon? | — |

**A lefedettségi küszöbök (a hálózat bővítéséhez):**

| Metrika | Kérdés | Küszöb |
|---|---|---|
| **Hétköznapi látható MMSI-k száma** | Hány magyar (243-as MID) hajót látunk egy napon? | ≥ 120 |
| **A magyar flotta lefedettsége** | A napi látott magyar hajók aránya a teljes magyar AIS-flotta ~1 300-hoz képest | ≥ 50% |
| **ENI-arány** | A látott hajók közül hány ad FI 10-et (tehát ENI-t)? | ≥ 50% |
| **Adatveszteség** | Kiesett-e üzenet (hálózat, táp)? | < 1% |
| **Éjszakai lefedettség** | Van-e különbség nappal/éjjel? (zaj, interferencia) | nincs szignifikáns különbség |

> **A hibás üzenetek aránya a DB-ből nem mérhető:** az AIS-catcher v0.71 csak a
> sikeresen dekódolt üzeneteket tárolja. Az elemző ilyenkor „nem mérhető"-ként
> jelzi, nem hamis 0%-kal.

### 5.3 A go/no-go döntés

| Eredmény | Döntés |
|---|---|
| A lefedettség ≥ 50%, és a statikus adatok elegendő mennyiségben érkeznek | **Saját vevőhálózat** – F1 (3 site) azonnal építhető |
| A lefedettség 25–50% | **Hibrid**: saját vevők + S-AIS feed kiegészítésként (az S-AIS a szárazföldi hézagokat tölti be) |
| A lefedettség < 25% | **S-AIS feed kell**, a saját vevő csak kiegészítés (a folyó menti VHF-lefedettség nem elég) |
| Bármely esetben | **A Duna teljes lefedettsége soha nem egyetlen vevővel** – a site-hálózat a cél, a mérés csak a méretezést szolgálja |

> **A döntés státusza:** a `bud01` mérése lezárult, de a go/no-go döntés nem
> szerepel a repóban. A bővítés (F1) előtt a döntést a mérési metrikákból
> dokumentálni kell — lásd a 9. fejezetet.

---

## 6. Költség és időtartam

### 6.1 Egyszeri beruházás

| Fázis | Site | Hardver + telepítés | Hálózat (első év) |
|---|---|---|---|
| **F0** (mérés) | 1 | ~2 000 EUR | ~40 EUR |
| **F1** | 3 (+1) | ~8 000 EUR | ~160 EUR |
| **F2** | 8 | ~20 000 EUR | ~400 EUR |
| **F3** | 15 | ~38 000 EUR | ~750 EUR |
| **B1** (Balaton) | 2 | ~5 000 EUR | ~100 EUR |

### 6.2 Folyó költség (F2, 8 site)

| Tétel | Éves költség |
|---|---|
| SIM és hálózat | ~500 EUR |
| Karbantartás, alkatrész | ~1 500 EUR |
| Akkumulátor/csere | ~300 EUR |
| **Összesen** | **~2 300 EUR/év** |

**Összehasonlítás:** egy kereskedelmi AIS-feed hajószámonkénti díja 8 site
lefedettséggel (a magyar flotta nagyjából 1 300 hajó) **évi öt számjegyű összeget**
jelenthet – a saját hálózat ugyanezt a lefedettséget évi ~2 300 EUR-ral adja, plusz
korlátlan historikus nyers adattal és a cég saját adatbázisával.

### 6.3 Időtartam

| Hónap | Tevékenység |
|---|---|
| 1 | hardver beszerzés, 1 próbavevő telepítése (Budapest), NMEA-parser, nyers mentés |
| 2 | **mérés folytatódik**; közben a központi ingest és az adatbázis-váz elkészül |
| 3 | **go/no-go döntés**; F1 site-ek kiválasztása és telepítése (2–3 site/hónap) |
| 4–5 | F1/F2 bővítés; a statikus hajóadat gyűlik; a katalógus épül |
| 6 | **R1 katalógus** a begyűjtött adatból |

---

## 7. Kockázatok

| Kockázat | Valószínűség | Hatás | Mitigáció |
|---|---|---|---|
| A lefedettség a mérés alapján nem elég | közepes | a katalógus hiányos | a mérés a 2. hónap végére kész; a döntés ekkor van |
| Telepítési engedély elakad | közepes | egy site csúszik | a site-ok listáján legyen 2–3 tartalék telephely; a kikötők és vízügyi objektumok a legegyszerűbbek |
| Antenna viharban megsérül | közepes | adatlyuk | villámvédelem + biztonsági kötés; a site-ok redundánciája |
| Site kiesése (táp/hálózat) | magas | adatlyuk | heartbeat-riasztás, UPS, távoli újraindítás; ha hosszabb kiesés, a szomszédos site átveszi |
| A szomszédos site-ok sem fedik le a kanyart | közepes | „lyuk" a folyón | a mérés kimutatja; a site-ok távolságát a kanyarus szakaszokon döntsük el, nem a km szerint |
| A szolgáltatói feedre való átállás kelleni fog | alacsony | a hálózat elpazarolja a ráfordítást | a vevőhálózat **önmagában is hasznos**: a statikus katalógus és a nyers archívum önmagában is a termék alapja |

---

## 8. Miért éri meg a vevő a saját adatbázis miatt

A vevő nem csak adatot ad – **adatarchívumot** épít, amit a termék később újra
felhasználhat:

| Termékfunkció | A vevő adta előny |
|---|---|
| ETA-modell | a historikus pozíciósor a saját tréningadatunk – nem kell külső modellt fizetni |
| Zsilipvárakozási elemzés | a valós áthaladási idők historikus sorból |
| Útvonal-tervezés | a leggyakoribb útvonalak a saját forgalmunkból |
| Szezon- és trendelemzés | a hajók aktivitása, a flotta terhelése |
| B2B adatértékesítés | historikus forgalmi statisztika (a Duna Bizottság statisztikáinak valós idejű megfelelője) |

> **Ez az igazi üzleti indoklás:** a fizetős feedből *pillanatnyi* adatot kapnál;
> a saját vevőből **történet** lesz, és a történet értékesebb, mint a pillanat.
> A nyers archívum ma a NAS `ais-data/` mappájában van (a heti SQLite
> másolatokkal) — a pozíció-előzmény visszaépítése ebből lehetséges.

---

## 9. A következő lépések

| # | Feladat | Miért |
|---|---|---|
| 1 | **A go/no-go döntés dokumentálása** a `bud01` mérés metrikáiból | a bővítés (F1) előfeltétele; a döntés ma nincs a repóban |
| 2 | **A vevő heartbeatja** (kész): a `20261229_0051` migráció `bud01` sora és a napi betöltő írja az `ais_receiver_site.last_seen_at`-et; a watchdog A3 `STALE_RECEIVER_INTERVAL=30 hours` mellett riaszt | a vevő kiesése már nem néma adatveszteség |
| 3 | **A `check-pull.sh` ütemezése** a NAS-on | a heti lehúzás elmaradása ma nem riaszt |
| 4 | **A valódi AIS-vevő** az SDR-dongle helyett | két csatorna, nagyobb érzékenység, nincs ppm-drift; a feltétel az Inland AIS FI 10 kimenet |
| 5 | **A 162 MHz SAW szűrő** telepítése | a túlterhelés és az LO-szivárgás ellen |
| 6 | **A `ais-data/` takarítása** | a fogadó nem töröl, a mappa korlátlanul nő |
| 7 | **Az F1 site-ek kiválasztása** a mérési eredmény alapján, tulajdonosi egyeztetés | a lefedettség bővítése |
| 8 | **A telephely-mérés protokollja** site-onként (a `msg/hajó` arány) | az F1 küszöb a teljes hálózatra vonatkozik |

A kapcsolódó kód- és üzemeltetési hibák a
[fejlesztési irányok](fejlesztesi-iranyok.md) dokumentumban vannak.

---

## 10. A Budapesti vevő – a jelenlegi konfiguráció

**A `bud01`:** egyetlen vevő, Budapest, a parttól ~2 km-re, egy lakóház 3.
emeletén. Hardver: Raspberry Pi 4 + RTL2832U USB dongle + AIS-re hangolt antenna.

> **A konkrét telepítési lépések** (OS, SDR-driver, AIS-catcher, systemd, hűtés,
> biztonság): [`pi-eloallitas.md`](pi-eloallitas.md) és
> [`PI-TELEPITES.md`](../scripts/ais-receiver/PI-TELEPITES.md).

### 10.1 A lefedettség – a konkrét számok

| Elem | Érték |
|---|---|
| Antenna magassága (3. emelet) | ~10–12 m a vízszint felett |
| Rádióhorizont a vevőtől | 4,12 × √12 ≈ **14,3 km** |
| Rádióhorizont a hajótól (5 m antennával) | 4,12 × √5 ≈ **9,2 km** |
| Teljes rádióhorizont | **~23,5 km** |
| A parttól mért távolság | **−2 km** (a legközelebbi folyószakasz is 2 km-re van) |
| **Hasznos folyólefedettség** | **~15–20 km a folyó mentén, mindkét irányban** |

**Két dolog, amit ez jelent:**

1. **A 2 km távolság a látómező elejét „elvágja".** A vevő a hozzá legközelebbi
   2 km folyószakaszt **nem látja** – pont azokat a hajókat, amelyek a kikötő
   közelében vannak. Ez a „luk" a katalógusban és a térképen is látszik.
2. **A 3. emelet nem elég.** Ha az antenna a tető fölé kerül (3–5 m-rel
   magasabbra), a horizont 14,3 km-ről ~17 km-re nő, ami **+2–3 km mindkét
   irányban**. Ez olcsó és gyors nyereség.

**Ellenőrizendő helyszínen:** ha a lakás a **budai oldalon** van, a **Gellért-hegy
(210 m)** és a nyugati budai dombok takarhatják a kilátást bizonyos irányokban. A
pesti oldal sík, ott nincs takarás.

### 10.2 A rádió: az RTL2832U megfelel-e?

**Igen, működik** – ez a szokásos DIY AIS-vevő, és az AIS mindkét csatornáját
(161,975 / 162,025 MHz) fogja. **De négy konkrét korlát van, és mindegyik
kezelhető:**

| Korlát | Részlet | Megoldás |
|---|---|---|
| **Frekvenciapontatlanság** | a generikus DVB-T dongle frekvenciája több tíz ppm-rel elcsúszhat; **±3 ppm már rontja a dekódolást**, és hőmérséklet-változással tovább driftel | `rtl_test -p` kalibráció + **TCXO-s dongle** (RTL-SDR Blog V3, 0,5 ppm) – a kalibrációt nem kell hetente ismételni |
| **Egycsatornás kényszer** | a szimpla, egy frekvenciára hangolt mód **csak egy AIS-csatornát** fogad | **széles sávsávos (wideband) mód**: a két csatorna 50 kHz-re van egymástól, tehát egy 2,048 MS/s mintában **mindkettő benne van**, és digitálisan szétválasztható |
| **Érzékenység** | az R820T/R820T2 tuner 162 MHz-en nem optimális; a hatótáv a számított horizontnál **rövidebb** lesz | aktív antenna (beépített LNA) vagy külső LNA + 162 MHz-es SAW szűrő (~20 EUR) |
| **Túlterhelés és LO-leakage** | erős közeli jel (pl. a parton álló hajó, egy közeli bázisállomás) leterítheti a dongle-t; a helyi oszcillátor szivárgása fantomcélokat okozhat | a dongle **távol az antennától**, kábel-szűrő a bemeneten, és **a gain ne legyen automatikus maximumon** |

> **A fontos ajánlás:** a **kiértékeléshez ez a konfiguráció megfelel** (a
> pipeline-t, a parsert, az adatbázist ezzel validáljuk). **Az éles vevőbe
> viszont valódi AIS-vevőt tennék**, nem az RTL donglet – lásd 10.4.

### 10.3 A Raspberry Pi

A `bud01` **Pi 4**-en fut: a két USB 3.0 port külön buszon van, és a processzor is
gyorsabb, mint a 3B+-on. Három dologra figyelni kell:

| Téma | Megjegyzés |
|---|---|
| **SD-kártya kopás** | a folyamatos írás megasztja. A nyers adat ma a helyi SQLite-ba megy (`/var/lib/ais/ais.db`), a heti másolat a NAS-ra |
| **Tápellátás** | Pi 4 + USB-dongle + Wi-Fi: **5 V / 3 A** tápegység kell, különben brownout |
| **Hő** | a dongle és a Pi is melegszik egy zárt szekrényben – szellőzés kell (a dongle túlmelegedhet) |

### 10.4 Az éles vevő ajánlott összeállítása

| Elem | Ajánlott | Ár (EUR) |
|---|---|---|
| **Vevő** | **Valódi AIS-vevő NMEA-kimenettel** – u-blox AIS modul (Class B transzponderből) vagy ethernetes/USB-s AIS-vevő | 70–150 |
| Antenna | AIS-re hangolt 3/4 hullámos, ~1,2 m, tetőn 3–5 m-es oszlopon | 40–90 |
| Szűrő | 162 MHz SAW sávszűrő (az LO-leakage és a túlterhelés ellen) | 15–25 |
| Koax | RG-58/U (rövid), RG-213 (hosszabb) – minden dB kábelveszteség a hatótávból jön | 20–50 |
| Számítógép | Pi 4 (megfelel) vagy Pi 5, ha helyben is fut valami | – |
| Hálózat | Ethernet ha lehet, különben 4G; WireGuard a központba | 15–40/hó |

**Miért érdemes cserélni a donglet?**
- **két csatorna** egyidejűleg, gondolkodás nélkül
- **jóval nagyobb érzékenység** 162 MHz-en → a valós hatótáv közel a számított horizont
- **nincs kalibráció**, nincs ppm-drift, nincs fájdalmas hangolás
- **tiszta NMEA 0183 kimenet** → a szerveroldali parser nem függ az SDR-szoftvertől
- a **megbízhatóság** üzleti kritérium: egy kieső éjszaka adatlyuk

> **Kompromisszum:** a u-blox AIS modulok NMEA-t adnak ki, de **nem minden doboz
> adja ki a nyers belső (FI 10) üzeneteket** – ezt **vásárlás előtt ellenőrizni
> kell**: a vevőnek a teljes NMEA/AIVDM folyamot ki kell adnia, mert az ENI a
> belvízi FI 10 üzenetben van. A kérdés, amit a beszállítónak fel kell tenni:
> *„a kimenet tartalmazza-e az Inland AIS FI 10 (üzenet 8, FI=10) bináris
> üzeneteket?"*

### 10.5 Szoftver

| Szoftver | Értékelés |
|---|---|
| **AIS-catcher** | **Ajánlott és használatban.** Statisztikai felület (üzenet/óra, PPM-grafikon), JSON kimenet, **belvízi (FI 10) dekódolás**, webes felület a készüléken |
| rtl_ais | működik, de nincs belvízi FI 10 dekódolás és nincs ilyen diagnosztika |
| gpsd | a szerveroldali NMEA-fogadáshoz jó választás |

**Kalibrálási folyamat (kötelező lépés a dongles telepítésnél):**
1. `rtl_test -p` – 10 perc, a ppm-eltérés meghatározása
2. `rtl_test` – a jel erősségének ellenőrzése a 162 MHz-en
3. AIS-catcherben a `-p` érték beállítása, majd **a PPM-grafikon ellenőrzése 24
   órán át** (a hőmérséklet-változás miatt)
4. A gain manuális beállítása, túlterhelés ellenőrzése

### 10.6 Amit egyetlen vevő jelent

**Őszinte értékelés:** egy budapesti vevő a **budapesti szakaszt** fedi le
(~25–35 km folyó). Ez **a legforgalmasabb szakasz**, de a teljes magyar
Duna-flottának csak egy részét.

| Lehetőség | Értékelés |
|---|---|
| **A. Egy saját vevő + S-AIS feed a többi szakaszra** | **Ajánlott.** A saját vevő adja a jó minőségű budapesti adatot + a **referenciát** (ground truth), amivel a feed ellenőrizhető. A feed a hiányzó szakaszokat hozza, ahol az S-AIS elég |
| B. Egy saját vevő + később 2–3 további site | A végállapot, de a ~2 500–5 000 EUR beruházás egy későbbi döntés |
| C. Csak egy saját vevő, nincs feed | A katalógus a **budapesti szakaszra** korlátozódik – ez egy **regionális szolgáltatás**, nem „a Dunáról szóló katalógus". Őszintén ezt kell kommunikálni, nem úgy mutatni, mintha az egész folyó lefedett |

**A lényeg, amit a vevőépítés hoz:** a saját vevő nem csak adat, hanem
**mérőműszer**. Ha a budapesti vevő működik, onnantól **minden további site egy
másolás**, és a S-AIS feed minőségét is tudjuk validálni.

### 10.7 Működési rend a gyakorlatban

```
[antenna] → [162 MHz szűrő – nincs telepítve] → [koax] → [RTL2832U dongle]
    → [Pi: AIS-catcher] → [helyi SQLite]
    → [napi CSV + heti nyers SQLite] → [SSH] → [NAS fogadó] → [PostgreSQL]
```

| Elem | Felelősség |
|---|---|
| Antenna + szűrő | a ház tulajdonosa (tető) |
| Vevő + Pi | a projekt |
| Hálózat (Wi-Fi/Ethernet) | a projekt |
| NAS (fogadás + PostgreSQL) | a projekt |

**A vevő kiesése automatikusan észlelhető:** a `bud01` telephely
`ais_receiver_site.last_seen_at` mezőjét a napi betöltő a CSV legfrissebb
`received_at`-jéből írja; ha a Pi kiesik és a CSV elavul, a mező nem frissül, és
a watchdog A3 `STALE_RECEIVER_INTERVAL` (30 óra) mellett riaszt (a
[fejlesztési irányok](fejlesztesi-iranyok.md) 17. pontja).

---

## 11. Forráshivatkozások

- MarineTraffic – AIS vevőállomás telepítése (antenna magasság, hatótáv, „csak állandó áram és stabil internet kell") – [MT támogatás](https://support.marinetraffic.com/en/articles/9552957-how-to-install-an-ais-station)
- MarineTraffic – AIS vevőállomások: a vevő nem sugároz, bárki üzemeltetheti – [MT támogatás](https://support.marinetraffic.com/en/articles/9552994-ais-receiving-stations)
- CESNI/UNECE/CCNR – Inland AIS telepítési irányelvek (antenna, interferencia, műszaki teszt) – [CESNI](https://www.cesni.eu/wp-content/uploads/2022/11/L_dir_syst_auto_ident_en_1.pdf)
- Az AIS VHF-jel hatótávja (antennamagasság-függés, 20 m → ~25 nemzetközi tengeri mérföld) – [svb24](https://www.svb24.com/de/ratgeber/alles-was-sie-ueber-ais-wissen-sollten.html)
- Directive 2002/59/EK + 2014/100/EU – hajófelügyeleti rendszer (VTMIS) és az adatok hozzáférhetősége – [EUR-Lex](http://www.eur-lex.europa.eu/legal-content/EN/TXT/?uri=celex:32014L0100)
- Bizottsági javaslat a River Information Services-irányelvhez (2004) – a RIS-alkalmazások áttekintése, **DoRIS** (osztrák Duna-risz), a forgalmi adatok központi tárolása és az XML-interfész külső logisztikai szerverekhez – [EUR-Lex](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=celex:52004PC0392)
- Commission Regulation (EC) No 415/2007 – belvízi AIS, a belső FI 10 üzenet tartalma – [EUR-Lex](https://www.legislation.gov.uk/eur/2007/415/adopted/data.xht)
- MarineTraffic – DVB-T stick használata AIS-vevőként: **egyszerre csak egy AIS-csatorna** a hangolt módban, frekvenciakorrekció szükséges, az antenna csatlakozója számít – [MT támogatás](https://support.marinetraffic.com/en/articles/9552960-how-to-build-an-ais-station-with-sdr-dvb-t)
- AIS-catcher – a PPM-eltérés mérésének és finomhangolásának gyakorlata, a ppm-drift hőmérsékletfüggése – [AIS-catcher](https://github.com/jvde-github/AIS-catcher/discussions/75)
- RTL-SDR Blog V3 – TCXO-s, 0,5 ppm stabilitású vevő (a frekvenciakorrekció elhagyható) – [rtl-sdr.com](https://www.rtl-sdr.com/rtl-sdr-v3/)
- **MarineTraffic – az AIS protokoll és az üzenetek tartalma** (a dinamikus adat 2–10 mp / a Class B-nél 30 mp minimum; a statikus adat **6 perc**; a Class B **nem küld** IMO-számot, merülést, célállomást, ETA-t, navigációs állapotot) – [MT támogatás](https://support.marinetraffic.com/en/articles/9552860-what-kind-of-information-is-ais-transmitted)
- **MarineTraffic – az AIS navigációs állapot 16 értéke** (0–15, a `nav_status` értékeinek jelentése) – [MT támogatás](https://support.marinetraffic.com/en/articles/9552867-what-do-ais-navigational-status-values-mean)
- **MarineTraffic – az AIS-hamisítás (spoofing) és a felismerése** (a pozícióugrás, a természetellenes sebesség, a duplikált MMSI/név, a hosszú kikötő nélküli állás) – [MT támogatás](https://support.marinetraffic.com/en/articles/11588240-understanding-ais-gnss-spoofing)
- **CESNI – az Inland AIS telepítési irányelvek** (a **kitöltő ENI `00000000`**, ha a kényelmes hajónak nincs ENI-je) – [CESNI](https://www.cesni.eu/wp-content/uploads/2022/11/L_dir_syst_auto_ident_en_1.pdf)
