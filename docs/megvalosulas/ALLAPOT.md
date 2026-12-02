# Állapot – Vessel Tracker (Duna és Balaton)

**Összefoglaló frissítése:** 2026-11-30
**Repo:** https://github.com/VorosEgyes/vessel-tracker
**Aktuális fókusz:** R1 katalógus, szerkesztői folyamat, hiteles adatok
és kiadási feltételek. Az R1 nem kész; a tényleges állapotot a kóddal,
migrációkkal, generált API-szerződéssel és aktuális tesztekkel együtt kell
vizsgálni.

> A dokumentum részletes korlátokat és történeti munkanaplót is tartalmaz.
> A korábbi commit-, tesztszám-, coverage- és CI-említések az adott
> időpontra vonatkoznak, nem igazolják a jelenlegi commitot vagy telepítést.
> A rövid belépési útmutató: [fejlesztési index](README.md).
> A történeti teendők és javasolt sorrendek nem automatikus feladatlisták.

**NAS-PRÓBA, 2026-12-02 (a hálózati tesztkörnyezet):** a Synology
DS920+-on (a Docker, a compose v2, a PostgreSQL kliens, a mérési adat
(`/volume1/docker/hermes/data/martin/work/ais-data/`) rendelkezésre áll)
→ **a staging compose a valós image-ekkel, a valós `pg_cron`+PostGIS
custom image-mel, a valós mérési adattal (157 hajó, 1 488 884 pozíció)
telepítve** → **a deploy, a migráció, a LOGIN szerepek, a crontab és a
smoke teszt zöld** → **a szerkesztői lánc (a bejelentkezés, a CSRF, a
jelszócsere, a CSV-import) igazolt**.

**A PRÓBA NYOLC VALÓDI HIBAST TALÁLT** (mindegyik a produkciós úton is
bukott volna, és mindegyikre regressziós teszt van): a `restore_command`
a compose-ban `-c` nélkül (a postgres el sem indult); a deploy nem várt
a DB egészségére a migráció előtt (a friss telepítés mindig bukott); az
API image-ből hiányzott a `psql` (a konténerben a migráció mindig
bukott); a `cron.database_name` nem volt beállítva (a retenciós jobok
soha nem lettek ütemezve); a `pg_cron` PUBLIC grantei miatt a kesz
session-szerep-migráció elbukott; a health check a socketen át az
inicializálás alatt is sikeres (a deploy túl korán indult); a crontab
nem adta át a környezetet (a watchdog a production compose-t célozta); a
`pg_basebackup` replikációja nem volt a `pg_hba`-ban (a heti mentés
bukott). A watchdoghoz még két javítás kellett (a superuser DB-kapcsolat
a `cron.job`/`job_run` olvasásához; a `text::interval` cast az asyncpg
strict típusa miatt).

**Helyi ellenőrzés, 2026-11-30:** a `just check` minden lépése zöld (a lint, a
típusellenőrzés, a 788 teszt 87,26% lefedettséggel, a DDL-validáció, a
séma-drift, a modell-ellenőrzés, az OpenAPI és a generált kliens); a
`just test-e2e` 140 teszt zöld; a migráció-visszafordítás 74 → 74 tábla
(a `0030` migráció után igazolt, a jogosultságok before/after ellenőrzéssel);
a `just test-regression` zöld. **A GitHub CI zöld** a `c066ea3`-on (a lint, a
teszt, a PostGIS-jogosultságok, a frontend build, az E2E, a build) és a
kézi indítású `performance` jobban is (a böngészős kereső p95 123 ms a
200 ms korlát alatt). A helyi gépen a teljesítménykapu rezgő a 200 ms-os
keresőoldal-korlát körül → **a gép terhelése**, a CI-runneren a kapu zöld.
Az ideiglenes PostgreSQL nem igazolja az éles PostGIS- és `pg_cron`-környezetet;
a release- és deployment-kapuk továbbra is nyitottak.

A GitHub CI eldobható PostGIS-adatbázisait külön sémában készíti elő, és
visszavonja a PostGIS-metaadattáblák alapértelmezett `PUBLIC` jogait:
ezeket a szűk szerepköröket ellenőrző migrációk különben elutasítják. Az
előállítás nem éles telepítési eljárás: tényleges környezetben a meglévő
adatok, függőségek és szerepkörök alapján kell jogosultságokat tervezni,
és az extensiont nem szabad vakon törölni vagy a CI-scriptet futtatni.
A CI külön, eldobható PostGIS-service-en ellenőrzi, hogy az alapértelmezett
`PUBLIC SELECT` mellett a `0005` migráció elutasít; az előkészített
adatbázison a migráció sikerét, a metaadatok védelmét és egy geometriai
függvény működését is ellenőrzi.
A hiányzó, explicit tesztkönyvtárat a pytest-wrapper kihagyja: például a
nem létező komponens-tesztkönyvtár nem indítja el a teljes tesztkészletet.
A létező fájlra mutató pytest node ID-t a wrapper változatlanul továbbadja,
így a célzott és paraméterezett tesztek futnak, az ismeretlen teszt hibázik.
A területsemleges nyilvános tartalomoldalak fejlécében is elérhető a
hajókereső: a vízterületet külön ki kell választani. A keresési találatok
megjelenítéséhez továbbra is JavaScript és élő API szükséges. A találatból
nyitott hajóadatlap visszalinkje megőrzi a keresőkifejezést és a területet.
A katalógus nyelvváltáskor megtartja a szűrőket és oldalszámot; a szűrők
az aktuális vízterületen egyszerre törölhetők.
A sikertelenül nem, csak ténylegesen nulla találat esetén megjelenő keresési
javaslatok helyesírást, részletet vagy azonosítót ajánlanak, és a másik
vízterületen is megőrzik a keresett kifejezést.
A hajókeresés, a katalógus, a kikötőlista, valamint a cikklista és a
cikkrészlet átmeneti lekérési hibája az URL megőrzésével újrapróbálható.
Hibás szűrőt vagy oldalszámot javítani kell; a nem létező cikk nem
újrapróbálási hiba.

**Replay-előkészítés:** a mérési pozícióbetöltő az SQLite-eredményt
soronként másolja stagingbe, nem tölti teljes egészében a memóriába.
Izolált PostgreSQL-teszt ellenőrzi a partíciókat, a deduplikációt és
a visszagörgetést. Szintetikus SQLite-on a teljes jelenlegi importút is
tesztelt a valódi statikus dekóderrel: a forrás, a hibás frame eseménye,
a pozíciók és az ismételt betöltés utáni adatbázisállapot ellenőrzött.
A statikus írás és a pozícióírás külön tranzakció: pozícióhiba után az
előbbi megmaradhat, míg a sikertelen pozíciótranzakció visszagördül.
Ez nem a teljes üzenetfolyam replaye: a 30 napos
hiteles mérési adat hiányában a mérési adat regressziója továbbra sincs
igazolva → **a `just test-regression` kapu a jelenlegi készletet fogja
baseline-nak** (a referenciaadatot: a migrációban beépült seedet) → **a
seed vagy a migráció véletlen elcsúszása, illetve a kézi
referenciaadat-módosítás elbukik**, de a mérési pozíciók regresszióját
nem fedi.
Az azonos nevű, eltérő MMSI-jű hajók betöltése már nem használhatja
egymás slugját: az új ütköző slug MMSI-utótagot kap, meglévő MMSI-nél
pedig megmarad az eredeti azonosító és slug. Ha az aktív MMSI-azonosító
másik hajóhoz vagy nem elsődleges azonosítóként tartozik, az import
hibával visszagördül, nem rendel hozzá másik hajót.
A `0019` migráció engedi az ismeretlen zászlóországot; a mérési betöltő
új hajónál nem választ tetszőleges országot. Az új azonosítók forrását
csak az opcionálisan megadott, az ellenőrzéskor aktív `--source-code` alapján kapcsolja;
ennek hiányában a forrás ismeretlen. Az ismeretlen vagy inaktív kód
hibát okoz. A kód helyességét a fájl tényleges eredetéhez az üzemeltetőnek
kell ellenőriznie; a forrás későbbi letiltása nem vonja vissza a korábbi
hozzárendeléseket. Korábban betöltött zászlók és források nem javulnak
automatikusan: ezeket külön, hiteles adatokkal kell felülvizsgálni.
Az ismételt statikus import másik vagy hiányzó `source_id` mellett sem
írja felül a már tárolt MMSI-/hívójel-azonosító forrását; a korábban NULL
forrás sem pótlódik automatikusan. Ezt célzott PostgreSQL-teszt védi.
A hívójel-ütközés meglévő `ON CONFLICT DO NOTHING` működése változatlan:
egy másik hajó aktív hívójelével ütköző új sor kimaradhat, nem rendelődik
át és nem válik automatikusan importhibává. Ez továbbra is korlát,
nem teljes azonosítókonfliktus-kezelés.
A migráció visszavonása addig nem engedett, amíg bármely hajó zászlója
ismeretlen; nem helyettesíti a hiányokat kitalált országgal.
A downgrade előtti NULL zászlópótlás `vessel UPDATE` művelete is elsütheti
a korábbi azonosítószinkron-triggert, és törölheti a pár nélküli törzsbeli
ENI/IMO/MMSI értékeket. Ilyen korrekció csak hiteles adatokkal, előzetes
adatmegőrzési ellenőrzéssel és igazolt eljárással végezhető; automatikus
kanonizálás nem javasolt. A trigger javítása ettől külön feladat.
A meglévő azonosítószinkron nem kezeli az azonosító más hajóhoz rendelését
vagy típusának önálló módosítását. A hajó bármely módosításakor a jelenlegi
trigger a csak törzsben szereplő ENI/MMSI/IMO értéket is törölheti.
A mérési import ezért zárolja a hajót, és az írás előtt hibával leáll,
ha egy nem üres törzsbeli ENI/IMO eltér a lezáratlan elsődleges
azonosítótól, vagy egy elsődleges MMSI eltér a feldolgozott MMSI-től.
Ez csak az import védelme, nem közös zárolási protokoll valamennyi íróhoz.
Az import idejére minden más hajó- és azonosítóírót le kell állítani;
egyidejű írókkal az adatmegőrzés nem igazolt.
A biztonságos javításhoz a független törzsértékek jelentését és
megőrzését, az ütközéskezelést és az összes író közös zárolási protokollját
is rendezni kell; a korábbi eltéréseket nem szabad automatikusan felülírni.
A részleges adatminőségi riport külön jelzi a pár nélküli törzsazonosítót
és az elsődleges azonosító melletti hiányzó törzsmezőt.
A hajóazonosítók és mezőeredetek API-ja a kapcsolt forrás nyilvános
nevét és kódját adja vissza; az adatlap mindkettőt megjeleníti. A belső
licenchivatkozás nem része a válasznak.
A statikus SQLite-üzeneteket kurzorból olvassa, a hajókat tranzakcióban
írja, a minőségi eseményeket csomagokban menti. Az MMSI-deduplikáció
memóriaigénye a különböző hajók számával nő; a teljes mérésen mért
memóriahasználat továbbra sem igazolt.

**Migrációs visszafordítás:** a `just test-reversible` eldobja és
újraépíti a megadott adatbázis sémáját. Csak eldobható `DATABASE_URL`
és külön megadott `VT_ALLOW_DESTRUCTIVE_MIGRATION_TEST=1` mellett indul;
hiányzó beállítás esetén hibával leáll. A CI ezt az opt-int a saját,
eldobható PostgreSQL service-ére adja meg.
Az ORM-modellkapu `DATABASE_URL` nélkül saját, migrált ideiglenes
PostgreSQL-en fut; adatbázis vagy migráció hibája nem sikeres kihagyás.

**Szerkesztői belépés alapjai:** az első helyi admin kötelező
jelszócsere-jelölést kap; ilyen sessionnel a szerkesztői műveletek
tiltottak. A `POST /api/admin/v1/password-change` végpont ezt feloldja.
Az első admin létrehozása tranzakciós auditbejegyzést ír a PostgreSQL
session-szereppel, de közös DB-szerep esetén ez nem azonosítja az operátort.
A külön bekapcsolható login ellenőrzi a korábban együtt kiolvasott
jelszóhash és hitelesítési revízió változatlanságát, audit-hibánál visszagördül,
és hibás SQL-naplózási beállításokkal nem működik. Sikeres ellenőrzés
és auditált commit után biztonságos sessioncookie-t ad ki.
A `POST /api/admin/v1/login` alapértelmezésben kikapcsolt. Bekapcsolásához
`LOGIN_ENABLED=true`, külön `LOGIN_SESSION_DATABASE_URL` és
`LOGIN_LIMITER_DATABASE_URL`, legalább 32 bájtos `LOGIN_LIMITER_SECRET`,
explicit `LOGIN_TRUSTED_PROXY_CIDRS` (proxy nélkül üres karakterlánc),
HTTPS originkat tartalmazó `LOGIN_ORIGINS` és külön `ADMIN_DATABASE_URL` kell.
A belépési kapcsolat ellenőrzése a `log_error_verbosity` értékét is kiköti
(`terse`): a PostgreSQL alapértelmezettje `default`, ezért a szűk LOGIN
szerepeken a `infra/create-login-roles.sh` szerepszinten beállítja — enélkül
a bejelentkezés 503 lenne.
A próbálkozáskorlátozás közös PostgreSQL-alapú, a jelszóellenőrzés
workerenként egyidejűleg egy Argon2-feladatot enged. A tényleges socket-peer
miatt az Uvicorn `--no-proxy-headers` beállítással induljon; a proxyk,
drivernaplók, DB-jogok és a hosztonkénti workermemória telepítési ellenőrzése
elengedhetetlen. Ez nem igazolja az éles üzem biztonságát.
A sessionellenőrző kapcsolat elrejti az SQLAlchemy-paramétereket, és
nem biztonságos SQL-echo vagy DEBUG beállítással a lekérdezés előtt
hibával leáll. A PostgreSQL, a proxy és a driver naplóinak, valamint a
driverhiba-üzeneteknek a titokvédelme továbbra is üzemeltetési feladat.
**A jelszócsere:** a `POST /api/admin/v1/password-change` opt-in végpont
előbb a sessiont és a sessionhöz kötött CSRF-tokent ellenőrzi, majd a
jelenlegi jelszót a tárolt Argon2id hashhez; a sikeres csere a külön
`vt_password_change` szereppel, egy tranzakcióban cseréli a hash-t, törli a
kötelező csere jelölését, visszavonja a sessiont, és ugyanabban a
tranzakcióban titokmentes auditot ír. A végpont a `password_change_required`
jelöléssel is használható, így a kötelező első jelszócsere nem zárja ki a
fiókot a szerkesztői munkából; a sikeres csere után új bejelentkezés kell,
mert a session érvénytelen lesz. A jelszó szabálya: legalább 12 karakter és
legfeljebb 1024 UTF-8 bájt; a nem egyező jelenlegi jelszó 401, a nem
megfelelő új jelszó 422, a hiányzó vagy hibás CSRF-token 403. Bekapcsolásához
külön `PASSWORD_CHANGE_DATABASE_URL` kell, amelynek DB-loginje a
`vt_password_change` szerep tagja, és a login-, limiter- és
sessionolvasó-kapcsolatoktól külön identitás; konfiguráció nélkül a végpont
503-at ad. A jelszócsere a loginnal közös, workerenkénti Argon2-helyet
használja, így egy workeren egyszerre egy natív Argon2-feladat fut; ez a
hosztonkénti közös korlátot nem helyettesíti. A végpont nem igazolja az éles
telepítés biztonságát.
**A szerkesztői bejelentkező felület:** a `/szerkeszto/bejelentkezes/`
(noindex) oldal a `POST /api/admin/v1/login` végpontot hívja; siker esetén a
sessionhöz kötött CSRF-token lekérése után a szerkesztői felületre irányít,
és a kötelező jelszócserével jelölt fiókot a `/szerkeszto/jelszocsere/`
oldalra. A jelszócsere sikeresen visszavonja a sessiont, ezért a felület
visszatér a bejelentkező oldalra. A CSRF-válasz a
`password_change_required` jelölést is közli, így a felület nem a
szerkesztői végpontok 403-ából találgat. A hibajelzések (401, 403, 422, 429,
503) magyarul, külön állapotjelzéssel jelennek meg; a böngészős teszt a
munkamenet nélküli, a hibás jelszavas és a hibás CSRF-es eseteket is ellenőrzi.
A felület a bejelentkezési eredménytől függetlenül nem tartalmaz hitelesítő
adatot, és `noindex`.

**A hajóadat-javítás:** a `PATCH /api/admin/v1/vessels/{id}` opt-in
végpont a külön `vt_vessel_editor` szerepen, egy tranzakcióban írja a
szerkeszthető mezőket (a méret-, a műszaki- és a szövegesmezők), a
`vessel_data_origin` `editorial` sorát (a bizalmi szint 1,00 → a javítás
az AIS érték elé kerül, de az AIS sor megmarad) és a titokmentes auditot.
A `0022` migráció hozza létre a szűk szerepet; a `vessel` BEFORE UPDATE
trigger miatt a szerep a kanonikus `vessel_identifier` olvasására és az
azonosító oszlopok írására is jogot kap, de az értéket a trigger írja
felül. A `PATCH /api/admin/v1/vessels/{id}/i18n` végpont egy nyelven a
`name` és a `description` mezőket írja a `name.<lang>` és
`description.<lang>` eredetsorokkal; a magyar név a `sort_name` rendezési
kulcsot is frissíti. A `GET /api/admin/v1/vessels/{id}` szerkesztői nézet a
szerkeszthető mezőket, a nyelvenkénti neveket és leírásokat, a
hajóengedélyeket és a mezőnkénti eredetet adja (az olvasás nem igényel
CSRF-tokent). A `POST`/`DELETE .../certificates` végpontok az engedélyeket
kezelik (a törlés a `vessel_id`-vel is szűkít). A válaszok: 204, 401, 403,
404, 422, 503. Az előnézet még nincs bekötve.

**A mezőeredet rögzítése és a kapcsolatok javítása:** a `PATCH
/api/admin/v1/vessels/{id}` a kapcsolatmezőket (`operator_id`,
`home_port_id`, `destination_port_id`) is írja → **a F-ADM-01 az üzemeltető
javítását is közvetlenül felvonja**. A `GET
/api/admin/v1/vessels/{id}/origins` a mezőnkénti eredeteket, a
konfliktusokat és a jelölhető forrásokat adja (a forrás a `data_source`
**kódjával** jön, hogy a szerkesztő a nevet lássa), a `POST
/api/admin/v1/vessels/{id}/origins` egy mező eredetét rögzíti a mező
**aktuális értékével** (az eredet mindig az érvényben lévő értékre
vonatkozik). A `0030` migráció a `vessel_data_origin.source_id` írási jogát
és a `data_source` olvasási jogát adja a `vt_vessel_editor` szerepnek — **a
kapcsolatmezők írási joga a `0026` migrációból jön**, ezt a `0030` nem
ismétli meg, mert a visszavonása a `0026` jogát venné el.

**Az előnézet a szerkesztői panelben (a F-ADM-06):** a hajószerkesztő
panel a mentés előtti változásokat felsorolja (a mező, a tárolt érték és az
új érték) → **a nyilvános oldal érintetlen marad, és a `web` statikus
buildje miatt nincs szükség szerveroldali előnézet-állapotra**.

**A szerkesztői hajólista és a hajószerkesztő képernyő:** a
`/szerkeszto/hajok/` oldal a nyilvános katalógust böngészi (a vízterület,
a kereső és a lapozás szűrői), és a kiválasztott hajó szerkesztő panelje
ugyanazon az oldalon nyílik: a mezők, a nyelvenkénti nevek, az engedélyek
és a mezőnkénti eredet. A panel a szerkesztői végpontokkal ment (a
`PATCH` a mezőkre, a `PATCH .../i18n` a névre, a `POST`/`DELETE
.../certificates` az engedélyekre). A terv `/szerkeszto/hajok/{id}`
útvonalát a statikus build miatt a panel helyettesíti.

**A tömeges import (a F-ADM-07):** a `POST /api/admin/v1/imports` a
feltöltött CSV-t **egy lépésben** feldolgozza → **a hibátlan sorok
azonnal bekerülnek** (a név a `'hu'` sorba, a `sort_name` a normalizált
alakba, az ENI a `vessel_identifier`-be, az eredet `operator_claimed`), a
hibás sorok kimaradnak, és a válasz felsorolja őket és az okukat → **az
üres mező nem módosít semmit**, az ismeretlen üzemeltető vagy hajtípus
kihagyja a sort → **nincs staging és nincs külön jóváhagyás**. A szabályrendszer
a `duna.domain.csv_vessels` modulban van → **az offline elővalidátor és az
import ugyanazt használja**. A CSV oszlopai: `eni`, `name`, `area`,
`hajotipus_code`, `operator_legal_name`, `length_m`, `beam_m`,
`draught_max_m`. A külön `vt_vessel_import` szerep a hajokat, az
azonosítókat, az eredeteket és az auditot írhatja, a referenciákat
(hajtípus, üzemeltető) csak olvashatja. A `/szerkeszto/import/` oldal a
feltöltést és az eredményt mutatja.

**A kérelmek mezőértékekkel érkeznek:** a hajóoldali észrevétel űrlap
mellett a hossz, a szélesség, a merülés és az utaskapacitás mezői is
kitölthetők → **a csak a megváltozott értékek a `feedback.claimed_values`
jsonb oszlopba kerülnek** → **a kérelmek képernyőn az értékek látszanak és a
jóváhagyási űrlap előtölti őket** → **a jóváhagyás a kérelem értékeit is
alkalmazhatja, ha a kérés nem ad meg másikat**.

**Az üzemeltetői önbevallás (a F-ADM-08):** a kérelem a `feedback`
táblában van (`category='data_correction'`, `status='new'` — a
`feedback_claims_idx` index ezt fedi). A `GET /api/admin/v1/claims` a
nyitott kérelmeket listázza, a `GET /api/admin/v1/claims/{id}` a hajó
aktuális értékeivel és az eredetekkel együtt adja a kérelmet (az „egyeztetés
az AIS-rekorddal"). A `POST /api/admin/v1/claims/{id}/approve` a
kérelemben megadott mezőket írja a hajóra, az `operator_claimed`
eredetsorral rögzíti (az AIS érték megmarad → a konfliktus látható), a
kérelmet elfogadottra zárja és auditálja; a `POST
/api/admin/v1/claims/{id}/reject` indoklással zárja le. Az indoklás
kötelező, a jóváhagyandó mezők a szerkeszthető mezők. A
`/szerkeszto/keresek/` oldal a listát, a részletet és a jóváhagyási űrlapot
mutatja.

**A konfliktuskezelés (a F-ADM-09):** a `GET /api/admin/v1/conflicts` a
mezőnkénti eredetből a konfliktusos mezőket listázza a forrás értékével
együtt, a `POST /api/admin/v1/conflicts/{vessel_id}/{field}` a szerkesztő
döntését rögzíti (az AIS értéke / az üzemeltetői állítás / mindkettő). Az
üzemeltetői állítás győzelmekor a `vessel` oszlop az üzemeltetői értéket kapja;
a `value_snapshot` megmarad, a döntés auditált. A
`/szerkeszto/konfliktusok/` oldal a listát és a döntési gombokat mutatja.

**A fordítások szerkesztése:** a `GET/PATCH
/api/admin/v1/translations/{key}/{lang}` és a `POST
/api/admin/v1/translations/{key}/{lang}/review` végpontok külön, szűk
`vt_translation_editor` szerepen írnak (a hiánylista-olvasó szándékosan
nem látja a szöveget). A `PATCH` a szöveget és a `draft`/`review` státuszt
írja, a publikálás külön végpont (`published`) jóváhagyóval; minden írás
auditált, az összetett kulcs miatt az `audit_log.entity_id` NULL (a kulcs
és a nyelv az `after` mezőben van). A hiánylista felületén a sorok
szerkeszthetők és publikálhatók.

**A fiókletiltás:** a `POST /api/admin/v1/users/{user_id}/disable` opt-in
végpont csak `admin` szerepkörrel és CSRF-tokennel hívható. A külön
`vt_user_admin` szerep egy tranzakcióban állítja a fiókot `disabled`
állapotba, ír titokmentes auditot, és a `0012` migráció triggerje
visszavonja a fiók sessionjét; a hitelesítési revízió érvénytelenül. A
saját fiók, a már letiltott fiók és a `system` fiók letiltása 409-et ad,
az ismeretlen fiók 404-et. A `0021` migráció hozza létre a szűk szerepet;
a visszafordítás csak a jogosultságokat vonja vissza, a szerep tagságát az
üzemeltetőnek kell visszavonnia. Az újraengedélyezés nincs bekötve: ezt az
üzemeltető a DB-ben végzi. A végpont nem igazolja az éles telepítést.

A szerkesztői feedback-lista és -részlet aktív sessionnel és külön,
csak olvasó adatbázis-szereppel használható. A noindex szerkesztői
visszajelzésoldal listát, szűrést, lapozást, részletet és az új
visszajelzések elfogadását/elutasítását adja; a szöveget
nem HTML-ként jeleníti meg. Az API a számos azonosítók mellett pontos
szöveges értékeket is ad, amelyeket a nézet a pozitív bigint-tartomány
veszteségmentes megjelenítésére és lekérésére használ; az API és frontend
ezen változatait együtt kell telepíteni.
Éles beállítás és további íróvégpontok hiányában ez még nem teljes
szerkesztői munkafolyamat. A lista és részlet
hibáira is `no-store` érvényes. A session és az olvasás külön kapcsolaton
fut, így a közben letiltott session már indult olvasása befejeződhet.
Az elfogadás/elutasítás külön tranzakciós alapja a session és az észrevétel
zárolásával, újbóli lejáratellenőrzéssel és minimális audittal elkészült;
az első döntést nem írja felül. A 0017 migráció külön NOLOGIN owner/caller
szereppel és SECURITY DEFINER függvénnyel védi a tranzakciót; a bekötéshez
külön korlátozott DB-login, szerveroldali sessionhash-képzés, CSRF-védelem
és biztonságos naplózás szükséges. A döntéshez külön, explicit
`FEEDBACK_REVIEW_DATABASE_URL`-lel bekapcsolható PATCH-végpont van, a
session és CSRF ellenőrzése után DB-s újrahitelesítéssel, külön szűk login-
és szerepjog-ellenőrzéssel; 204/401/403/404/409/422/503 választ ad.
Bizonytalan írási hiba után új döntéshez friss hitelesített lekérés kell;
az írást a felület nem ismétli automatikusan. A lekérés nem igazolja az
elveszett válaszú szerveroldali tranzakció lezárását; az első döntés DB-s
védelme miatt a következő próbálkozás 409-et kaphat, majd újraolvasás történik.
PostgreSQL-, proxy- és drivernaplók
paramétervédelme és a tényleges biztonságos telepítés release-kapu.
Az opt-in feedback-limiter, feedback-döntés és fordítási olvasó a PostgreSQL
kezdeti `pg_init_privs` ACL-je szerint eredetileg nem publikus `pg_catalog`
függvényekre utólag adott effektív EXECUTE jogot is elutasítja, beleértve a
PUBLIC grantot. Ez nem helyettesíti a teljes klaszter, a bővítmények és a
későbbi jogosultságváltozások üzemeltetői felülvizsgálatát.
Az új `0016` migráció visszavonása előtt az üzemeltetőnek vissza kell
vonnia a feedbackolvasó szerep tagságait, újraalkalmazás után pedig
újra ki kell adnia a szükséges tagságot.
A jelszócsere
sessiont visszavonó tranzakciós alapja külön tesztelt, és a jelszócsere-
végpontba be van kötve; az auditált admin-letiltás még hiányzik.
Adatbázis-trigger törli a letiltott fiók sessionjét, így
az újraengedélyezés nem éleszti fel; a 0012 migráció egyszeri alkalmazása
minden meglévő sessiont megszüntet.
Az utolsó teljes alkalmazástesztben 455 teszt sikerült, 5 a helyi
`pg_cron` hiánya miatt kimaradt, a lefedettség 94,74%; az izolált migráció-visszafordítás
73 → 1 → 73 táblával lefutott.

**Keresés üres állapota:** a keresett szöveg és az aktuális nyelvű,
vízterületű katalógus linkje megjelenik, a másik területre vonatkozó
találati jelzés megmarad. A kikötők és vízi létesítmények részleges,
lapozott listája elérhető a keresésből; a kiválasztott vízúthoz közvetlenül
rendelt összes típust és az inaktív helyeket is megkülönbözteti. Az adatok
hiányosak, a mellékágak nem szerepelnek. Az üres találati oldalon
hajóhoz nem kötött korrekció is küldhető; a felhasználó adja meg a
szövegben az azonosításhoz szükséges adatokat, a keresőkifejezés nem kerül
automatikusan a visszajelzésbe vagy annak Referer fejlécébe. Maga a keresés
továbbra is elküldi a keresőkifejezést az API-nak. A beküldés a meglévő közös
folyamatonkénti kvótát használja. Az izolált böngészős teszt valódi
API-n és PostgreSQL-en is ellenőrzi a hajó nélküli észrevétel mentését
és a hajóhoz kötött észrevételekkel közös kvótát. A legutóbbi böngészős
tesztfuttatásban 54 teszt sikerült, köztük a szerkesztői nézet mockolt
API-s esetei.
A több worker közös, gördülő órás kvótája opcionálisan a HTTP-folyamatban is
használható; alapértelmezésben a korábbi folyamatonkénti limiter marad.
Az opt-in beállítások: `FEEDBACK_LIMITER_MODE=shared`, külön korlátozott
`FEEDBACK_LIMITER_DATABASE_URL`, legalább 32 UTF-8 bájtos, titokként kezelt
`FEEDBACK_LIMITER_SECRET`, és `FEEDBACK_LIMITER_TRUSTED_PROXY_CIDRS`
(vesszővel elválasztott CIDR-ek; üres érték: nincs megbízható proxy).
A login legyen külön `LOGIN NOINHERIT` szerep, kizárólag a
`vt_feedback_limiter` tagsággal, emelt és más táblajogok nélkül. Hibás vagy
hiányos konfiguráció, hibás proxyadat, DB-, zárolási vagy kapacitáshiba 503,
nincs helyi visszaesés. A foglalás a feedback validálása és írása előtt
commitálódik; a tároló nyers IP helyett HMAC-kulcsot használ.
Éles használat előtt igazolni kell a valódi socket peer használatát
(uvicorn `--no-proxy-headers`), a proxyk helyes és nem hamisítható XFF
kezelését, az összes worker/host azonos DB- és titokbeállítását, összehangolt
kulcsrotációt, hibatűrést és reprezentatív terhelésvizsgálatot. Ez nem
éles üzem igazolása. A `0015` migráció
visszavonása törli a limiter tárolt próbálkozásait; előtte az üzemeltetőnek
vissza kell vonnia a limiter szerep minden kiosztott tagságát, különben a
downgrade leáll. Újraalkalmazás után a szükséges tagságot újra ki kell adni.

**Részleges adatminőségi riport:** a `DATABASE_URL` beállítása után a
`just vessel-quality-report` csak olvasó, konzisztens PostgreSQL-pillanatképből
JSON-t készít. Terület és státusz szerint számolja és hajóazonosítókkal
felsorolja a név, típuskód, azonosító, üzemeltetőkapcsolat és hossz hiányát.
Az azonosító itt ENI, IMO, MMSI vagy aktív nemzeti lajstromszám; a lezárt
azonosító, hívójel és belső kód nem számít. A nem üres típuskód nem
bizonyítja, hogy a típus ismert. A `missing_flag` és `missing_flag_ids`
a NULL zászlóországokat, az `unknown_type` és `unknown_type_ids` kizárólag
a seedben kifejezetten ismeretlen típust jelentő `UNKNOWN` és `ERI_8000`
kódokat jelzi csoportonként; az ID-k növekvők. Ezek jelenléti jelzések:
a megadott zászló és típuskód sem igazolja az adat hitelességét, és más
esetleges ismeretlen típuskódot a számláló nem következtet ki.
Külön jelzi, ha törzsmezőben lévő
ENI/IMO/MMSI-hez nem tartozik egyező aktív elsődleges azonosító; ez közvetlen
adatbevitelből is származhat, ezért nem automatikusan hiba. Külön jelzi a
nem üres aktív elsődleges ENI/IMO/MMSI melletti hiányzó törzsmezőt is.
Az `with_eni` és `with_national_reg_no_or_imo` a csoporton belül számolja
a megfelelő nem üres törzsmezőt vagy aktív azonosítót tartalmazó hajókat;
egy hajót akkor is csak egyszer számol, ha több ilyen értéke van.
Az `invalid_eni` a nem üres törzsmezőben és le nem zárt ENI-azonosítóban
jelzi a CSV-előellenőrzéssel összhangban a nyolc ASCII számjegytől eltérő
értékeket és a `00000000` helyőrzőt. Csak hajó- és azonosítósor-ID-t,
valamint hibakódot ad ki; a törzsmező és az azonosítósor külön szerepelhet.
Az alakilag elfogadott érték hitelességét nem igazolja.
Az `identifier_missing_source` és `identifier_missing_source_ids` azokat a
hajókat jelzi, amelyek legalább egy nem üres, lezáratlan azonosítójához
nem tartozik `source_id`; minden azonosítótípus számít, egy hajó csoportonként
egyszer szerepel. A jövőben kezdődő, le nem zárt sorok is számítanak.
Ez a jelzés nem vizsgálja a forrás érvényességét vagy hitelességét, a lezárt
sorokat, az önálló törzsmezőket és a külön mezőeredet-bejegyzéseket sem.
A külön `dimension_origin_gaps` blokk a nem NULL `length_m`, `beam_m`,
`draught_max_m` mezők aktuális eredetkapcsolatát vizsgálja. Aktuális
eredetsor hiányában `missing_current_origin`, egy aktuális sor NULL
`source_id` értékénél `current_origin_missing_source` jelzést ad; több
forráshiányos aktuális sor külön szerepel akkor is, ha van másik, forráshoz
kötött sor. A kimenet kizárólag `vessel_id`, `field`, nullable `origin_id`,
`issue`, hajó/mező/eredet-ID szerint rendezve. Nulla méret is kitöltött;
NULL méretet és lezárt eredetsort nem minősít. Mindkét terület és minden
hajóstátusz számít. A blokk méretet és `value_snapshot`-ot nem ad ki;
a `technical_origin_gaps` ugyanezt vizsgálja a többi műszaki számra és
szolgáltatásjelzésre, ahol a nulla és a `false` is kitöltött érték.
A `core_origin_gaps` a terület, típuskód, státusz, személyhajó-engedély,
zászló, üzemeltető- és kikötőkapcsolat, célállomás, ETA és merülési
referencia eredetét ellenőrzi. Az üres szöveget, NULL kapcsolatot és
`unknown` merülési referenciát nem tekinti kitöltött értéknek.
A `possible_origin_conflicts` az azonos mezőhöz tartozó különböző, nem üres
aktuális forráspillanatképek számát jelzi szövegük kiadása nélkül. Külső
whitespace-et levágva, egyébként szó szerint hasonlít; eltérő formátum
nem feltétlenül tényleges adatkonfliktus, és nem dönt a helyes értékről.
Az `inactive_sources` a jelenleg inaktív forráshoz kötött, lezáratlan
azonosítókat és aktuális eredetsorokat listázza ID-k alapján, értékek nélkül.
A forrás letiltása önmagában nem érvényteleníti a korábban kapott adatot.
A régi riportblokkok változatlanok, és továbbra is tartalmazhatnak
neveket/azonosítóértékeket. Ez nem ellenőrzi a forrás hitelességét,
a snapshot és a törzsérték egyezését, frissességet vagy konfliktusfeloldást;
csak három méretmező kapcsolati hiánylistája, nem teljes F-DET-15/R1-igazolás.
Ezek jelenléti számok, nem ellenőrzik az azonosítók formátumát vagy
hitelességét, és nem döntenek az R1-küszöbök teljesüléséről.
Az azonos területen kisbetűsítve azonos
nevek csak lehetséges duplikátumok: különböző hajók is viselhetik őket,
és az eltérő írásmódú egyezések kimaradhatnak. A riport nem igazolja az
azonosítók vagy források hitelességét, a fantomszűrést, illetve az R1
adatminőségi küszöbeit.

A `possible_duplicate_identifiers` azonos típuson belül, vízterülettől
függetlenül jelzi a legalább két hajóhoz tartozó, lezáratlan azonosítókat,
ha a külső whitespace levágása és kisbetűsítés után azonosak. Egy hajó több
sora nem önmagában ütközés; a lezárt sorok és az üres értékek kimaradnak.
Ez felülvizsgálandó jelzés, nem automatikus összevonás vagy hitelességi
igazolás. A jövőben kezdődő, de le nem zárt sorok is szerepelnek; önálló
törzsmezőket és más eltérő írásmódokat a lista nem vizsgál.

A kikötőlista és -adatlap API-ja a ténylegesen létező háromnyelvű
névfordításokat is jelzi, a fallbacktől külön. Az adatlapok a buildkor
rendelkezésre álló törzsadatokkal és csak valódi névfordításokra készülnek;
az élő listában újonnan felvett kikötőhöz és fordításhoz a következő buildig
nincs adatlaplink. A kikötőlista név/kód, típus és kétbetűs országkód
szerint szűrhető; a lapozás és a nyelvváltás megtartja a szűrőket.
Az adatlapról visszalépve a listanyelv, vízterület, szűrők és oldalszám
megmaradnak. Az adatlap az adott kikötőt hazai vagy célkikötőként
megjelölő hajók üzemeltetőit lapozva mutatja; ez nem valós forgalom.
Az ismeretlen üzemeltetőjű hajók közös jelölése nem állítja, hogy azonos
üzemeltetőjük van. A kapcsolódó hajók tételes, lapozott listája is látható:
csak az azonos ID-jú, slugú, vízterületű és névnyelvű, buildkori manifestben
szereplő hajó kap adatlaplinket. Manifesthiba esetén a lista link nélkül,
figyelmeztetéssel és újrapróbálási lehetőséggel marad látható.
A hajó- és üzemeltetőkapcsolatok oldalszáma külön URL-paraméterben,
előzményekben és nyelvváltáskor megmarad; hibás oldalszám külön jelzett
és a másik lista módosítása nélkül visszaállítható.
A hajóadatlap honos és célkikötője a megfelelő, valóban generált nyelvi oldalra
linkel. A szabad szöveges célállomás külön mező marad. A kikötői és dunai
hajóadatlap a kapcsolódó kikötő zsilipeire is linkel; ez nem állítja,
hogy a hajó áthalad rajtuk. A zsilipoldal csak tényleges névfordításra
készül, és nem mutat aktuális állapotot.

A dunai folyószakaszok buildkori adatlapon jelennek meg; csak nem üres,
tényleges névfordításra készül indexelhető oldal. A három nyelvű listák
azonosságát és a megjelenített törzsadatokat a build összeveti. A lap a
hazai szakasz szerint szűrt katalógusra linkel, nem aktuális hajózási
tájékoztatást ad. A szűréshez JavaScript szükséges; a build alatt változó
törzsadatok nem alkotnak tranzakciós pillanatképet.
A frontend build- és egységtesztje 27, az izolált böngészős teszt 37
sikeres esetet tartalmaz, utóbbi a szakaszoldalak mobilos akadálymentességét
és a katalógusszűrést is ellenőrzi.

A hajótípusok statikus adatlapjai a pontos típuskódból képzett SHA-256
útvonalat használnak; ütközésnél a build leáll. Csak valódi, nem üres
névfordításra készül indexelhető oldal és sitemap-bejegyzés. A katalógus
a nem üres kódot változtatás nélkül szűri, a Duna és Balaton külön
választható; JavaScript szükséges. Az üres típuskódra nem lehet szűrni,
ezért a típuslap ezt jelzi és nem kínál félrevezető linket, a
szűrőválasztékból pedig kihagyja az üres kódot. A hajóadatlap API-ja a
pontos típuskódot is visszaadja, és az adatlap az adott nyelvű,
ténylegesen generált típusoldalra linkel, ha a név egyezik.
A seed magyar nevei nem igazolják az angol és német fordítások meglétét;
a build alatti több API-lekérés nem tranzakciós pillanatkép.

Az explicit fejlécbeli vagy kezdőoldali nyelvválasztást egyéves,
`SameSite=Lax` első féltől származó `site_lang` süti őrzi meg; HTTPS-en
`Secure` jelölést kap. A kezdőoldal ezt, hiányában a böngésző támogatott
nyelvét ajánlja, de nem irányít át és nem módosít egy explicit nyelvi URL-t.
JavaScript nélkül a nyelvi linkek használhatók, a mentés és ajánlás nem fut.

Az üzemeltetők háromnyelvű, buildkori választóoldaláról a Duna vagy
Balaton katalógusa az üzemeltető azonosítójára szűrhető. A lap nem állít
flottaméretet vagy területi jelenlétet; a szűréshez JavaScript szükséges,
és egy területen lehet nulla találat. Hiányos vagy üres fordításnál a
hivatalos név és a hiány jelzése látható; az oldal `noindex`.
A választó az üzemeltető statikus flottaoldalára is vezet. Ez vízterületenként
külön, minden nyilvántartott hajóstátuszt felölelve kérdez és lapoz; hiba
esetén újrapróbálható. JavaScript nélkül a buildkori első oldal és annak
korlátja látszik; az üzemeltetőlista változásához új build szükséges.
Az oldal nem bizonyít teljes flottát vagy tényleges jelenlétet.
A két flottaoldal oldalszáma egymástól függetlenül megmarad az URL-ben,
az előzményekben és nyelvváltáskor; hibás oldalszám külön jelzett és
visszaállítható.
A hajóadatlap az ismert, névvel rendelkező üzemeltetőre is szűrhető
katalóguslinket ad; az API ehhez visszaadja a tényleges üzemeltetőazonosítót.

A katalógus `q` szűrője a névrészlet mellett aktív hajóazonosítóra és
a törzsadatbeli ENI-, MMSI- és IMO-értékre pontosan keres, más szűrőkkel
együtt. A névkeresésben a `%` és `_` nem helyettesítő karakter. A hozzárendelt
célkikötő pontos, öt karakteres UN/LOCODE-ja kis- és nagybetűtől függetlenül
kereshető; a tárolt cél nem feltétlenül aktuális.
Az ilyen szó szerinti katalóguskeresés a megjelenített és az eredeti magyar
nevet ellenőrzi; `sort_name` csak hiányzó név helyettesítőjeként egyezhet.
Az ellenőrzés a lapozás előtt, szükség esetén több adatbázis-adagban történik.
A névfordítás nélküli hajó a statikus és élő katalógusban link nélküli
névvel és magyarázattal jelenik meg; nem akadályozza a többi találatot,
és nem kerül a sitemapbe. Az élő katalógus és a kereső csak az ID, slug, vízterület és
választott nyelv szerint a build manifestjében szereplő hajóadatlapra linkel;
az új vagy megváltozott rekordok link nélkül, jelzéssel jelennek meg.
Manifesthiba esetén a lista link nélkül, hibaüzenettel és újrapróbálással
látható. Az üzemeltetői flottaoldal linkjeit ez az ellenőrzés nem érinti.
A katalógus és a globális kereső adatlaplinkje támogatott névnyelveknél
a kért → angol → magyar sorrendet követi; ha csak német érhető el, azt
használja. Az API a ténylegesen kiválasztott név nyelvét is visszaadja;
a statikus és élő katalógus, valamint a kereső az eltérő, akár nem
támogatott nyelvű nevet és az ismeretlen nyelvet is jelzi. A csak
`sort_name`-ből származó név nyelve ismeretlen marad. A névnyelv és a
generált adatlap nyelve különbözhet; nem támogatott nyelvű névből nem
készül adatlap. Az új API- és frontendverziót együtt kell telepíteni.
Az új névnyelv-mezővel a helyi böngészős teljesítménykapu négy futásban nem
teljesült: az egyik futásban az adatlap p95 483 ms volt a 400 ms-os
korlát mellett, a másikban a keresés p95 307 ms a 200 ms-os korlát
mellett. A harmadikban a keresés p95 450,7 ms, egy negyedikben 480,7 ms
volt. A megosztott gép terhelése változó; a lassulás teljes oka nem igazolt.
A diagnosztikai futások az eredmény megjelenése és a Playwright-ellenőrzés
észlelése között is mértek késést; a DOM-készültség külön mért értéke
becslés, nem helyettesíti a kaput. A keresési teszt most képkockánként vár
pontosan egy sorra és a helyes linkre, majd azt továbbra is ellenőrzi;
a 30 mintás p95-korlát változatlan. Az új várakozással diagnosztikai
futásban a keresés p95 216,1 ms volt, a diagnosztika nélküli futásban
133,8 ms; az utóbbiban a katalógus 141,4 ms, az adatlap 95,8 ms volt,
és az összes API-teljesítményellenőrzés teljesült. A helyi szintetikus,
bővítményeket helyettesítő mérés nem igazolja az éles teljesítményt.

A balatoni szezonális szűrő továbbra is nyitott: a hiányos vagy átfedő
szezonadatokra, az évhatárra, határnapokra és üzleti időzónára nincs
rögzített feloldási szabály. Ismeretlen adatból nem következtetünk
szezonon kívüli állapotra.
Az ismert balatoni utaskapacitás befoglaló minimum és maximum alapján
szűrhető; ismeretlen érték szűréskor nem találat. A zárt fedélzet, a WC és a
fedélzeti étterem
ismert meglétére vagy hiányára is lehet szűrni; ismeretlen érték egyiknek
sem számít. Az adatlap az értékeket és forrásukat is megjeleníti.
A `0013` migráció üresen vezeti be a két mezőt; a forrásadatok feltöltése
és a szerkesztői felület hátravan. A `0014` migráció az étterem mezőjét
vezeti be, szintén ismeretlen értékkel. A `0018` a jelzett akadálymentesség
nullable mezőjét, balatoni szűrését és forrásos adatlapját adja hozzá.
Ez kizárólag forrás által közölt általános állítás: nem igazol konkrét
fogyatékossági típusnak való megfelelést vagy aktuális elérhetőséget.
Az ismeretlen sem igenre, sem nemre nem találat. Downgrade törli az érintett
mezőkben tárolt adatot, a `0018` visszavonása az akadálymentességi értékeket.
Az adatlapon az utolsó ismert folyókilométer az API által egészre kerekített
értéket nyelvhelyes számformátumban jeleníti meg; hiányzó értéket nem pótol.
A kitöltött kapcsolati és egyes törzsadatok aktuális eredethiányát az adatlap
külön jelzi; hiányzó kapcsolathoz nem feltételez hiányzó eredetet.
Ha egy mezőhöz több, szöveg szerint eltérő aktuális forrásérték tartozik,
az adatlap figyelmeztet az esetleges írásmódbeli eltérésre is.
A lezárt történeti nevek típusa és dátuma is látható; ismeretlen típus
esetén az eredeti kód jelenik meg.
A dunai folyószakasz-lista és -adatlap fejléce a helyes nyelvű, dunai
hajókeresőt is tartalmazza.
Az önálló `/{lang}/zsilipek/` zsiliplista HU/EN/DE nyelven, JavaScript
nélkül böngészhető; saját vagy jelzett fallback nyelvű, ténylegesen generált
adatlapokra linkel. Fordítás nélküli rekord kóddal és adathiánnyal, link
nélkül jelenik meg; üres lista külön jelzett. A katalógusból megnyitható,
az adatlapról vissza lehet térni a listára. A lista `noindex`, nem kerül a
sitemapbe; buildkori törzsadat, nem aktuális zsilipállapot vagy áthaladási
igazolás.
A lapozva gyűjtött buildlista továbbra sem tranzakciós DB-pillanatkép.
A kikötőadatlap keresője a kikötő tényleges
vízterületét használja. A zsilipadatlapon a kapcsolódó kikötő ismert
vízterületével jelenik meg kereső; ismeretlen területnél nem találgat.
A katalógus és a globális kereső típusszövege jelzi a tényleges nyelvet és
az eltérő vagy hiányzó fordítást. Az üres típusfordítás nem használható;
ha nincs megfelelő fordítás, a típuskód jelenik meg nyelvjelölés nélkül.
A listák az üzemeltetőnév nyelvét és fordítási állapotát is jelzik;
megkülönböztetik a hiányzó fordítást a hiányzó üzemeltetőkapcsolattól.
A globális kereső a `%` és `_` jeleket szó szerint kezeli; az ilyen
keresések előszűrt jelöltjeit a kiválasztott név vagy hívójel alapján,
az eredeti írásjeleket megőrizve ellenőrzi. Sok jelölt esetén ez több
adatbázis-adagot igényelhet; éles méretű teljesítményigazolás még nincs.
A globális kereső ékezetfüggetlensége a kiválasztott idegen nyelvű névnél
még hiányos: az ékezetmentes keresőkifejezés nem feltétlenül találja meg
az ékezetes fordítást. Javításához a helyes normalizálás mellett az indexelést
és a teljesítménykaput is meg kell vizsgálni.

A nyilvános tartalomkulcs-API a csak whitespace-ből álló publikált szöveget
nem tekinti használható fordításnak: továbblép a fallback-láncon, vagy
használható szöveg hiányában 404-et ad. A fordítási hiánylista ezeket a
szövegek kiadása nélkül `is_empty` jelzéssel is felsorolja; hiányzó sornál
az érték `null`. A riport azokat a sorokat is felveszi, amelyeknél a
forrásnyelv tárolt `updated_at` értéke újabb (`source_newer`); a hiányzó
forrásnál vagy célfordításnál és a forrásnyelvnél ez `null`. Az összevetés
a forrás publikálási státuszától független; azonos időpontnál nem jelez.
Az időbélyeget a séma nem tartja automatikusan karban, és státuszváltás is
módosíthatja, ezért ez nem bizonyít tényleges tartalmi elavulást. Az
ellenőrzés nem igazolja a fordítások tartalmi minőségét.

A `0020` migráció önálló, csak metaadatot adó fordításihiány-nézetet és külön
NOLOGIN owner/reader szerepet létesít; a sessionolvasó jogai nem változnak.
Az opt-in `GET /api/admin/v1/translation-gaps` aktív, jelszócserére nem
kötelezett szerkesztőnek külön `TRANSLATION_READER_DATABASE_URL` kapcsolaton,
kérésenkénti login- és szerepjog-ellenőrzés után lapozott metaadatot ad;
hiányzó vagy hibás konfiguráció és adatbázishiba 503. A válasz és a hibák
`no-store` jelölésűek. A magyar, noindex `/szerkeszto/forditasok/` oldal
lapozott metaadatlistát ad, szövegek nélkül, explicit hozzáférési és
elérhetőségi hibákkal. A kulcsokat is kizárólag szövegként jeleníti meg;
régi válasz nem írhatja felül az új nézetet, oldalelhagyáskor a lista törlődik.
Ez csak a `content_key`/`content_text` terület hiánylistája, nem a
referencia-fordítások teljes szerkesztése. Login továbbra sincs.
Az owner a számításhoz
a szöveget is olvashatja, ezért tagságot nem kaphat alkalmazáslogin.
A nézet a `language` tábla minden nyelvét használja, a CLI-vel egyezően;
HU/DE/EN a jelenlegi seedben szerepel. A nézet, a szerepek, az alaptáblák
és a grantok kezelése megbízható DB-admin feladata; a más adatbázisokban
meglévő jogokat és a PostgreSQL/proxy/driver naplózást külön ellenőrizni kell.
Login és éles DB/proxy beállítás továbbra is nyitott.

Az F-ADM-07 önálló `python scripts/validate_vessel_csv.py hajok.csv`
elővalidátora strukturális és értékhibákat ad rendezett, cellaszöveg nélküli
JSON-ban; nem kapcsolódik DB-hez, nem ír `job_run`-t/auditot, és nem dry-run
vagy import. A hét dokumentált oszlopot, ENI-formátumot és fájlon belüli
duplikációkat, valamint a tárolási precision/scale szerinti méreteket
ellenőrzi. Korlátai 10 000 logikai adatrekord, 20 000 000 bájt és cellánként
4096 dekódolt karakter; a korábbi 10k/50k tervellentmondásból a szigorúbb
határt követi. Üres input és hibás bemenet elutasított; nincs csonkolt siker.
Az exit code 0 csak elővalidációs siker, 1 elutasítás, 2 fájl-/használati hiba.
DB-állapot, azonosító-konfliktus, eredet/névnyelv, operátor, audit,
engedélyezés és jóváhagyás továbbra is hiányzik; a CSV nem minősül
megbízhatónak vagy importálhatónak.

Az önálló `just reference-translation-report` a hajók, hajótípusok,
üzemeltetők, kikötők, zsilipek, víziutak, folyószakaszok, medencék és
**rakománytípusok** HU/DE/EN hiányzó, NULL vagy kizárólag
whitespace-ből álló névfordításait sorolja fel (`kind`, `code`, `lang`,
`issue`); az
üzemeltető és a hajó `code` mezője az ID szöveges alakja. A hajó hivatalos
neve nem feltétlenül fordítandó: a jelzés csak a nyelvi sor hiányát mutatja.
Az inaktív kikötőket is
tartalmazza. A riport nem ad ki szöveget, és a hiánylistát
konzisztens, csak olvasó PostgreSQL-pillanatképből számítja. Csak a nevek
jelenlétét vizsgálja: a leírások, más adattípusok, tartalmi helyesség,
elavulás és szakértői lektorálás nem igazolt.

**Az angol referencia-nevek a `0031` migrációban megvannak** (93
hajótípus, 10 folyószakasz, 4 üzemeltető, 7 rakománytípus) → **a forrása
a `02` §5.1 által megadott nemzetközi lista** (a CESNI angol hajótípus-
lista a belvízi ERI-kódokhoz, az UN-IMO hajótípus-megfeleltetés a SOLAS-
kódokhoz) → **a német a `07` §10 szerint a tartalomcsapat feladata** (113
elem).

**A magyar SOLAS-címkék hatnak ellent a nemzetközi jelentésnek** → **a
tartalomcsapatnak javítania kell** (a `0031` az angol nevet a
nemzetközi jelentés szerint adja, magyar oldalon a címke még a seed
szerint szól):

| A kód | A magyar seed név | A nemzetközi jelentés |
|---|---|---|
| `SOLAS_31` | halászhajó (túzhalog) | towing (vontatás) |
| `SOLAS_33` | sócsaró | dredging or underwater ops (kotrás) |
| `SOLAS_40` | nagyhajó | high speed craft (nagy sebességű hajó) |
| `SOLAS_52` | hulladékszállító | tug (vontató) |
| `SOLAS_53` | kórházhajó | port tender (kikötői szolgálati hajó) |
| `SOLAS_58` | személyszállító hajó | medical transport (egészségügyi szállító) |

**A magyar helységnevek accentusa a seedben elveszett** (a
`Dunafoldvar` helyesen `Dunaföldvár`) → **a nyilvános magyar oldalon
személynevként jött ki** → **a `0031` javította** (6 név).

**Cikk-API:** a publikált cikkek lapozott listája és slug szerinti
részlete elkészült. A cím és törzs nélküli fordítások nem nyilvánosak;
a kiválasztott fordítás egyben marad, és a fallback látható. A séma
nem támogat külön fordítási piszkozatot egy publikált cikken belül.
A háromnyelvű cikksablon élő, `no-store` API-válaszból jelenít meg
tisztított Markdown-tartalmat. A kategóriát a publikált fordításával,
nyelvjelöléssel és fallbackjelzéssel mutatja; ennek hiányában a kód és
a fordításhiány látható, piszkozat nem jelenik meg.
A kategória linkjével a lista a pontos kategóriakódra szűrhető; a lapozás,
a cikkből visszalépés és a nyelvváltás megőrzi a szűrőt. A külön lapozható
kategóriaválaszték csak a kiválasztott nyelven vagy annak fallbackjén
olvasható, publikált cikkek kategóriáit mutatja.
A közzététel dátuma UTC-ben, a választott nyelv dátumformátumával jelenik meg;
hiányzó időpontnál a dátum nem látszik.
A visszavont cikk a következő lekérésnél
eltűnik, de a már nyitott oldal nem figyeli a változást. A sablon JavaScriptet
igényel és `noindex`; az indexelhető cikkoldalak és biztonságos statikus
publikálás-visszavonási folyamat még hiányzik.

**Adatlap adatminősége:** az API visszaadja a tárolt merülési referenciát
és kiegészítő szöveget; az adatlap az ismeretlen referenciát nem jelöli
RNW-ként, az AIS méretforrásainál pedig figyelmeztet a lehetséges
konvojméretre. A műszaki számok és dátumok három nyelven formázottak,
a decimális értékek számjegyeinek elvesztése nélkül. Az üzemeltető országa
és a lobogó külön API-mező: az adatlap mindkettőt országkódból lokalizálja,
régebbi API-válasznál pedig a korábbi lobogónevet használja. A hiányzó
forrásadatok pótlása továbbra is szükséges.
Az üzemeltetői történet minden időszakánál külön látható a név fordítási
fallbackje vagy hiánya; az üres fordítás nem számít rendelkezésre állónak.
Az adatlap az üzemeltetőkapcsolat (`operator_id`) forrásait a kapcsolatnál,
a név eredetétől külön jelöli, a források megfigyelési idejével.
A kitöltött hossz, szélesség és merülés mellett aktuális eredetsor hiányában
külön jelzés látható, nullás értéknél is. Ugyanez vonatkozik a többi
megjelenített műszaki számra és a balatoni szolgáltatásjelzésekre; a NULL
adatnál nem állítja, hogy kitöltött értékhez hiányzik eredet.
A megjelenített eredetsorban a
pontos forrás hiánya is jelzett; a forrástípus önmagában nem forrásnév.
Ez nem terjed ki minden mező hiányzó eredetsorára és nem igazolja az eredet
hitelességét vagy a forrásérték egyezését.
A várható érkezés forrásai és megfigyelési idejük az ETA-mező mellett láthatók.
Az adatlap a vízterület, állapot, utasszállítási engedély, lobogó és a
látható merülési referencia forrásait is a megfelelő adatnál mutatja.
A típus- és kikötőkapcsolatok forrását külön címke választja el a
fordított név eredetétől. A nem látható mezőkhöz tartozó eredet a további
források között marad.
Az utolsó ismert hely vízút-, szakasz- és medenceneve külön nyelvjelölést
és fordítási állapotot kap; hiányzó helykapcsolatból nem készül név.

**Mozgásszűrő-diagnosztika:** a külön `just test-perf-moving` szintetikus
300 dunai hajón a mozgó és nem mozgó listát is méri; a legutóbbi helyi
p95 13,9, illetve 14,9 ms volt, hiba nélkül. Ez nem valós adatokon vagy
éles infrastruktúrán végzett teljesítményigazolás.

---

## 0. Az R1 kiadási készenléte

**Az R1 nem kész.** Az alábbi táblázat a
[release-terv 3.5](release-terv.md) kilépési feltételeit veti össze a
kóddal. A „nyitott" sorok a fejlesztői fókuszt és a blokkoló okot jelzik;
a blokkoló okot nem lehet kitalálni.

| A kilépési feltétel | Az állapot |
|---|---|
| Minden bejegyzett hajónak van neve, típusa, azonosítója és bizonyossági szintje | **adatfüggő** — a `just vessel-quality-report` a hiányt kimutatja, a hiányzó értékek hiteles adattal pótolhatók |
| A Duna-katalógusban ≥ 60% ENI-vel azonosítható | **adatfüggő** — a mérési adat és a hiteles forrás kell hozzá |
| A Balaton-katalógusban ≥ 90% hajószámmal vagy IMO-val azonosítható | **adatfüggő** — a Balaton-listát kézzel kell összeállítani |
| Nincs fantom hajó a katalógusban | **adatfüggő** — a pozícióalapú szűrő a mérési adatútban fut |
| Minden hajóoldalon látható a forrás, a frissítés dátuma és a mezőnkénti eredet | **kész** — a hajóadatlap és a `vessel_data_origin` nézet |
| Az üzemeltetői önbevallás működik, a konfliktusok láthatók | **kész** — a `GET`/`POST /api/admin/v1/claims…` és a `GET`/`POST /api/admin/v1/conflicts…` végpontok, a `/szerkeszto/keresek/` és a `/szerkeszto/konfliktusok/` képernyő |
| Minden hajótípus lefordítva három nyelvre | **részben kész** — **az angol nevek a `0031` migrációban megvannak** (93 hajótípus, 11 folyószakasz, 5 üzemeltető, 7 rakománytípus) → **a német még hiányzik** (113 elem) → **a `07` §10 szerint a német a tartalomcsapat feladata** → a `just reference-translation-report` felsorolja |
| Minden kikötő és zsilip lefordítva három nyelvre | **részben kész** — **az angol nevek megvannak** (a `0031` migráció) → **a német hiányzik** → ugyanígy |
| A katalógus szűrhető és rendezhető, a szűrés URL-ben megőrződik | **kész** |
| A kereső pontos egyezéssel azonosítóra és szubsztringre névre működik | **kész** — az akcentusfüggetlenség a választott idegen nyelvű névnél még hiányos |
| A Duna- és Balaton-keresés nem szivárog át a másik területre | **kész** |
| Minden nyilvános oldal három nyelven érhető el, a `hreflang` és a kanonikus URL helyes | **kész** |
| Hiányzó fordításnál jelölés jelenik meg, üres mező nincs | **kész** |
| A séma migrációként, visszafordíthatóan telepíthető | **kész** — a `0030` migráció után a ciklus 74 → 74 tábla, azonos |
| A katalógus API verziózott, a dokumentáció mellette van | **kész** — a generált OpenAPI és a generált kliens együtt |
| A teljes katalógus importálható CSV-ből a szerkesztői felületen | **kész (egy lépéses)** — a `POST /api/admin/v1/imports` a hibátlan sorokat azonnal írja, a kihagyott sorokat és az okukat jelenti; a `/szerkeszto/import/` képernyő a feltöltést és az eredményt mutatja; a szezonális szűrés szabályai és a tényleges publikálási infrastruktúra nyitott, ezeket nem szabad kitalálni |
| Alap SEO-ellenőrzés: sitemap, robots, strukturált adat valid | **kész** |
| Automatizált teszt: ENI/egyértelműség, terület-szivárgás, nyelvi hiánylista | **kész** |
| Napi mentés és visszaállítás kipróbálva | **üzemeltetői feladat** — a `09` terv megvan, a próba nincs igazolva |
| Az adatminőségi riport működik | **kész** — a `just vessel-quality-report` |
| A hibajegyzet a szerkesztői felületen bekötve | **kész** — a visszajelzés-lista, -részlet és a döntés |

**A kiadási kapuk** (a `just check-release` lépései):

| A kapu | A legutóbbi eredmény |
|---|---|
| `just check` (lint, typecheck, unit, property, integráció, DDL, modellek, OpenAPI, kliens) | **zöld** |
| `just test-app` (a teljes `duna` 85%-os lefedettségi küszöbe) | **zöld** — 788 teszt, 87,26% |
| `just test-e2e` (a böngészős tesztek) | **zöld** — 140 teszt |
| `just test-perf` (a böngészős és az API teljesítménykapu) | **zöld a CI-runneren** (a heti `performance` job, a `4abe430`-on kézi indítással igazolt): a böngészős p95 katalógus 90 ms / 800 ms, adatlap 57 ms / 400 ms, **kereső 123 ms / 200 ms**; az API p95 a legrosszabb a `search_literal` 43 ms / 200 ms. **A helyi gépen a kapu rezgő** (a keresőoldal 196–377 ms / 200 ms) → **a gép terhelése, nem a kód regressziója** (a `77c60e8`-on is ugyanez) → **a F-NF-01/02/03 korlátját nem lazítottuk** |
| `just test-regression` (a regresszió) | **zöld** — a baseline a **jelenlegi készlet** (a referenciaadat, a repóban: `apps/api/tests/regression/baseline.json`); **a checksum a tartalmat őrzi, nem a fizikai sort** (a szülő kulcs helyett a szülő kódja) és **bájt szerint rendez** (`COLLATE "C"`) → **a kapu környezetfüggetlen**; a mérési pozíciók regressziója a 30 napos hiteles mérési adattal még nem igazolt |
| `just test-reversible` (a migráció visszafordítása) | **zöld** — 74 → 74 tábla; a helyi gépen nincs `just`, az `alembic` ciklussal igazolt |
| **a deployment** (a staging → production lépcső) | **nyitott** — **a telepítési infrastruktúra a repóban van** (a `Dockerfile`-ok, a `infra/compose/*.yml`, a `deploy`/`smoke`/`backup`/`restore-drill` scriptek, a watchdog, a `.env.example`) **és a `build.yml` workflow igazolja**: a postgres, az API és a web image is **buildel és pushol** a GHCR-be (a `af326940` sha-taggel és a `:latest`-tel) → **de a staging VPS, a titkok és a `DEPLOY_SSH_KEY` hiányzik** → **a CI-ben a deploy lefut, de kihagyja magát** |
| **a helyi ellenőrzés** (a saját gépen, Docker nélkül) | **igazolt** — a `scripts/dev/preview.py` a teljes láncot felállítja (a pgserver → a migráció → az API → a statikus build → a kiszolgálás) → **a health `ok`, a statikus oldal 200, a 255 oldal beépül** → **a katalógus üres, mert a mérési adat (`/opt/data/martin/work/ais-data`) itt nincs** → **a szerkesztői lánc a DB-szerepekkel külön próbálandó** |

**A kódoldali további R1-hiányok:** a három nyitott szelet mind elkészült
a döntések szerint:

| A hiány | A döntés | Az állapot |
|---|---|---|
| **A tömeges import** (a F-ADM-07) | **minden hajó betölt, a szezon később** → a szezonos szűrés nem akadály | **elkészült (egy lépéses):** a `POST /api/admin/v1/imports` a hibátlan sorokat rögtön írja (`operator_claimed` eredettel), a kihagyott sorokat és az okukat jelenti; az üres mező nem módosít semmit; az ismeretlen üzemeltető vagy hajtípus kihagyja a sort |
| **A kérelmek nyilvános űrlapja** (a F-ADM-08) | **mezőértékekkel érkező űrlap** → a kérellem a kitöltött mezőket hozza | **elkészült:** a `feedback.claimed_values` jsonb oszlop, a hajóoldali mezőűrlap és a kérelmek képernyőn az előtöltött értékek |
| **Az előnézet** (a F-ADM-06) | **a szerkesztői panelben** → a nyilvános oldal érintetlen marad | **elkészült:** a panel mentés előtt felsorolja a változásokat (a mező, a tárolt érték, az új érték) → a statikus build miatt nincs szerveroldali előnézet-állapot |

Ezek a `06` terv szerinti végpontok, nem találgatás; a jelenlegi kód a
session-, a login-, a jelszócsere-, a fiókletiltás-, a visszajelzés-, a
fordításhiány-, a hajóadat-javítás-, a hajóengedély-, a mezőeredet-, a
kérelem-, a konfliktus- és az import-részt fedi le.

---

## 1. A projekt egy mondatban

**Hajókövető a Dunán és a Balatonon** — az R1 release egy **statikus
hajókatalógus** (térkép és élő adat nélkül), három nyelven (hu/de/en).

**A mérési fázis korábban elindult** (a `bud01` AIS-vevő, 2026-11-22) —
**és párhuzamosan az alkalmazás rétegei készülnek** (a `03`
alapján): a séma, a migráció, a hajós és referenciakatalógus-API,
a generált TypeScript-kliens és a statikus katalógus első változata
valós kód. A mérés jelenlegi üzemállapotát ebben a körben nem ellenőriztük.

**A két munkaág összefüggése:** a mérés **a fixture-öket adja**
(a `04` – parser-terv) → **a mérésből jönnek az AIS-tesztadatok**,
amikre a parser épül; **az alkalmazás rétegeire a mérés nem
vár** → **ezért lehetett párhuzamosan dolgozni.**

---

## 2. Mi a kész

### 2.1 A tervezési dokumentáció (a repóban, 17 fájl)

| Dokumentum | Tartalom | Státusz |
|---|---|---|
| `README.md` | az adatbázis-terv v1.3 — a séma, a jogszabályi háttér, a forrásmátrix | kész |
| `docs/funkcio-leiras.md` | a funkcióleírás (a F-xxx követelmények) | kész |
| `docs/release-terv.md` | a release-terv (R1–R5) | kész |
| `docs/r1-adat-terv.md` | az R1 adat-terv (a forrásmátrix, a validációs szabályok) | kész |
| `docs/ais-vevo-terv.md` | a saját AIS-vevőhálózat terve (a lefedettség, a hardver, a mérési protokoll) | kész |
| `docs/ingest-terv.md` | az adatút (a Pi → MQTT → ingest → Postgres) | kész |
| `docs/pi-eloallitas.md` | **a Pi előállítása lépésről lépésre** (28 lépés) | kész |
| `docs/measurement_2026-11-22.md` | **a bud01 vevő első mérési órája** (44 000 üzenet, 199 hajó, 106 lámpa, a go/no-go 69,8%) | kész |
| `docs/sema-core.mmd`, `docs/sema-irodalom.mmd` | a Mermaid séma-ábrák | kész |

### 2.2 Az implementációs terv-sorozat (`docs/megvalosulas/`)

| # | Terv | Státusz |
|---|---|---|
| 01 | technológiai stack és projektstruktúra | **v1.4** — 2 körű swarm review |
| 02 | adatbázis-séma (DDL v1.1) | **v1.12** — korábbi PostgreSQL-validáció és review |
| 03 | API-specifikáció | **v0.7** — review és implementációs pontosítások |
| 04 | AIS-parser specifikáció | **v1.0** — 64 finding, **mind javítva** (a mérés alapján) |
| 05 | frontend-arkitektúra | **v0.3** — review után, részleges megvalósítással |
| 06 | szerkesztői felület | **v0.2** — review után, megvalósítás előtt |
| 07 | CI/CD és környezetek | **v0.4** — review után |
| 08 | teszt-stratégia | **v0.3** — review után |
| 09 | üzemeltetés és observability | **v0.3** — review után |

**A tervsorozat teljes (01–09)**, de a tervek megléte és review-ja nem
jelenti az összes funkció megvalósítását.

### 2.3 A 02-es DDL — a legjobban validált rész

**A séma futtatva van valódi PostgreSQL 17-en:**

| Objektum | Darabszám |
|---|---|
| Tábla | 71 |
| Index | **157** |
| FK constraint | **124** |
| CHECK constraint | **372** |
| Particionált tábla | 3 (`ais_message_raw`, `water_level`, `position`) |
| Trigger-definíció | 28 |
| **A referenciaadat-seed** | **89 hajótípus** (a magyar nevekkel), 3 nyelv, 24 ország, 11 folyószakasz, 4 medence, 8 teherfajta, 5 üzemeltető |

**17 funkcionális teszt, mind zöld** — a `db/tools/validate_ddl.py`
a terv markdown-ból kicsomagolja a DDL-t, lefuttatja egy élő
PostgreSQL-en, majd füstöt hajt végre.

**A validáló maga indítja el a postgres-t** (a `pgserver`) és a
**`--plan` kapcsolóval bármely tervet validál** (a live helyett a
benyújtott fájlt olvassa). Minden futáshoz új ideiglenes
adatkönyvtárat használ; a `--keep` ezt megtartja, és az útvonalát kiírja.
Az észlelt füstteszt-hibák hibás kilépést okoznak; a parancs továbbra
sem igazolja a hiányzó production-bővítmények működését.


---

## 2b. A kódoldali állapot (2026-11-26)

**Ez a fejezet a „melyik kódrész kész" rögzítése.** A fenti 2.1–2.2
a **tervezési** oldal; **ez az implementációs**.

### 2b.1 A repó szerkezete (a `01` §4.2 szerint)

```
apps/api/src/duna/
├── config.py              ← a pydantic-settings (a DATABASE_URL)
├── main.py                ← a FastAPI app + a CORS + a /health + a lifespan
├── db/
│   ├── models.py          ← 20 ORM modell (a 02 DDL ORM-reprezentációja)
│   ├── session.py         ← az async engine (a lifespanben!) + a session-gyár
│   └── views.py           ← a DB-nézetek (vessel_verification, vessel_last_position)
├── api/v1/
│   ├── vessel.py          ← GET /vessels, /vessels/{id} + 5 al-végpont
│   ├── search.py          ← GET /search
│   ├── content.py         ← GET /content/{key}
│   └── reference.py       ← referencialisták + kikötő/zsilip adatlap
├── api/export_openapi.py  ← OpenAPI export
├── schemas/               ← a Page[T]/Data[T], a VesselListItem, a VesselDetail
├── repositories/          ← a lekérdezések, köztük a referenciák
├── services/              ← a service réteg
├── domain/                ← a tiszta üzleti logika (verification, text, slug)
└── ingest/
    ├── decoder.py         ← a 6 bites dekódolás (a fizikai + a standard forma)
    ├── frames.py          ← az NMEA frame-validáció (a 04 §3)
    ├── models.py          ← a normalizált rekord (a 04 §5)
    └── partitions.py      ← a havi partíciók létrehozása (a 02 §8.1)
```

**A rétegsorrend (a `03` §5.1):** `router → service → repository → DB`.
Az Astro alkalmazás az `apps/web/`, a generált kliens a
`packages/api-client/`, a generált séma a `docs/api/v1/openapi.json` alatt van.

**A `scripts/` (a repó gyökerében):**

```
scripts/
├── ci/                   ← a CI-eszközök
│   ├── pytest_or_skip.py ← a "nem gyűjtött teszt" eset elnyelése
│   ├── check_models.py   ← a modell–séma drift-ellenőrzés
│   ├── check_reversible.py ← a migráció-visszafordítás
│   ├── run_integration.py ← a pgserver a DB nélküli fejlesztői kapuhoz
│   └── build_frontend.py ← a pgserver + az API a statikus buildhez
├── dev/                  ← a helyi fejlesztői eszközök
│   ├── load_measurement.py ← a mérési SQLite → a PostgreSQL
│   └── preview.py        ← az egész előnézet egy parancsban
└── ais-receiver/         ← a Pi oldali scriptek
```

### 2b.2 A megvalósított API-végpontok

Összesen **21 végpont**: az alábbi 10 (a `/health`-szel együtt), 9
referencialista és 2 referencia-adatlap; a FastAPI dokumentációs útvonalai
nem számítanak bele.

| A végpont | A funkció | A státusz |
|---|---|---|
| `GET /health` | a DB elérhetősége (a 09 §4.1) | ✅ |
| `GET /api/v1/vessels` | a katalóguslista (a F-CAT-02) | ✅ |
| `GET /api/v1/vessels/{id}` | a hajóadatlap (a F-DET-01…16) | ✅ |
| `GET /api/v1/vessels/{id}/aliases` | a történeti nevek (a F-DET-05) | ✅ |
| `GET /api/v1/vessels/{id}/ownership` | a tulajdonosváltások (a F-DET-05) | ✅ |
| `GET /api/v1/vessels/{id}/certificates` | az engedélyek (a F-DET-02) | ✅ |
| `GET /api/v1/vessels/{id}/identifiers` | az azonosítók (a F-DET-02, -15) | ✅ |
| `GET /api/v1/vessels/{id}/data-origin` | a mezőnkénti eredet (a F-DET-15) | ✅ |
| `GET /api/v1/search` | a globális kereső (a F-SRCH-01…07) | ✅ |
| `GET /api/v1/content/{key}` | a fordítás-fallback-lánc (a F-NF-01…15) | ✅ |

**Korlátok:** a katalógus tervezett `season` szűrője
még nem készült el; erre az API 422-es választ ad. A `moving` az aktív
állapotot, a 24 órán belüli pozícióidőt és a legutolsó pozitív sebességet
együtt veszi figyelembe. A
`section`/`home_section` és `basin`/`home_basin` a hajó tárolt hazai
szakaszára, illetve medencéjére szűr. A hajóadatlap és a listák a hiányzó
nyelv esetén visszaeső nevet használnak. A hajóadatlap metaadata a
hajótípus, üzemeltető és honos kikötő nevénél már jelzi a használt
nyelvet és a hiányzó fordítást; más adatlapmezőknél és listákban a
mezőnkénti `translation_fallback` még nem teljes.

**A `GET /api/v1/search/suggest`** (a F-SRCH-08) ⏳ **R3** — nem R1.

**Referenciakatalógus (11 végpont):**

| A végpont | A leírás |
|---|---|
| `GET /api/v1/ports` | a kikötők listája (a `waterway_id`, a `port_type`, a `country_code`, a `q` szűrés) |
| `GET /api/v1/ports/{id}` | egy kikötő (a `berth`, a `terminal`, a `lock` együtt) |
| `GET /api/v1/locks` | a zsilipek listája |
| `GET /api/v1/locks/{id}` | egy zsilip (a `lock_status` idősorral) |
| `GET /api/v1/waterways` | a vízutak |
| `GET /api/v1/river-sections` | a folyószakaszok |
| `GET /api/v1/basins` | a balatoni medencék |
| `GET /api/v1/vessel-types` | a hajótípusok (fordítással) |
| `GET /api/v1/operators` | az üzemeltetők |
| `GET /api/v1/routes` | az útvonalak (a `route_stop`-okkal) |
| `GET /api/v1/cargo-types` | a rakománytípusok |

A listák lapozhatók; a kikötőlista vízút-, típus-, ország- és
szövegszűrést is támogat. A fordított nevekhez `name_language` és
`name_fallback` jelzés tartozik; a kért nyelv után angol, majd magyar
szöveg következik. A nem támogatott szűrőparaméter **422-es
választ** ad (nem csendben figyelmen kívül hagyja).

### 2b.3 Fejlesztői infrastruktúra

| A rész | A státusz |
|---|---|
| **a `justfile`** | Fejlesztői és release-ellenőrzések belépési pontja |
| **az Alembic-migrációk** (`db/migrations/`) | A `0001` az alap-DDL-t alkalmazza; a későbbi migrációk módosítják a sémát |
| **a `db/ddl/schema-v1.1.sql`** | ✅ **GENERÁLT** a `02` tervből (a `just ddl-generate`) — **a `just ddl-diff` ellenőrzi a driftet** |
| **a CI** (a `.github/workflows/ci.yml`) | Az aktuális eredmény a megfelelő commit GitHub Actions-futásában ellenőrzendő |
| **a Build** (a `build.yml`) | a PostgreSQL image épül; az API és a web Dockerfile hiányzik, image-buildjük kimarad |
| **a deploy workflow-k** | léteznek, de a környezetek és a telepítés működését most nem ellenőriztük |
| **a `scripts/ci/pytest_or_skip.py`** | ✅ **nem maszkolja a hibákat** (csak a „nincs gyűjtött teszt" esetet nyeli el) |
| **a `scripts/ci/check_models.py`** (a `just models-check`) | ✅ **kétirányú modell–séma drift-ellenőrzés** |
| **a `scripts/ci/check_reversible.py`** | ✅ **a valódi migráció-visszafordítás teszt** |

### 2b.4 Történeti teszteredmények

Az alábbi 2026-11-27-i pillanatkép nem a jelenlegi commit eredménye. Az
aktuális parancsokat a `justfile`, az utolsó futás eredményét a futtatás
kimenete és az adott commit CI-ja adja meg.

| Ellenőrzés | A legutóbbi helyi eredmény (2026-11-27) |
|---|---|
| **a `just check`** | ✅ **EXIT 0** — **a teljes minőségi kapu egy parancsban** |
| **a Python `pytest`** | ✅ **122 unit + 5 property** (a `frames.py`, a `partitions.py` és a `models.py` tesztjei) |
| **az integrációs tesztek** | ✅ **51 sikeres** valódi PostgreSQL-lel (a `pgserver`) |
| **a coverage-kapuk** | ✅ a domain **100%** · az ingest **92,00%** · az alkalmazásréteg **88,92%** |
| **a `models-check`** | ✅ a modellek megfelelnek a sémának (20 tábla, 152 oszlop) |
| **a `ddl-validate` / a `ddl-diff`** | ✅ a séma lefut, a generált fájl egyezik a `02` tervvel |
| **a `test-reversible`** | ✅ a migráció visszafordítható (72 tábla → 1 → 72) |
| **a frontend** | ✅ **a `just build-frontend` 7 statikus oldalt generál** (a valódi API-ból) |
| **az API-kliens** | ✅ 2 Vitest-teszt; a generált séma drift-ellenőrzés sikeres |
| **a statikus ellenőrzés** | ✅ a Python Ruff + mypy, az Astro/TypeScript típusellenőrzés és a Prettier |

**A helyi PostgreSQL-példányban nincs PostGIS, `unaccent` és
`pg_cron`** → **az első migráció ezek nélküli fejlesztői változata
futott** → **a `pg_cron`-os retention jobok (a `0003` migráció) a
CI-ben sem futnak** (a stock PostGIS image-ben nincs `pg_cron`) →
**a custom image-ben futnak** (a `07` §3.2).

### 2b.4a Az új frontend és kliens

- **API-kliens:** `packages/api-client/`; az OpenAPI-export és a generált
  típusok együtt frissülnek (`pnpm api:generate`), eltérésük ellenőrizhető
  (`pnpm api:check`).
- **Katalógus:** `apps/web/`; hat statikus oldal (`hu`/`en`/`de` ×
  Duna/Balaton), buildkori API-adatokkal és élő API-s kereséssel,
  rendezéssel, lapozással, valamint típus-, üzemeltető-, állapot- és tárolt
  bizonyossági szűrővel. A típusok és üzemeltetők lapozott listája buildkori;
  a választék jelzi a más nyelvű nevet és annak nyelvét, illetve a hiányzó
  fordítást, a szűrőérték megváltoztatása nélkül.
  A bizonyossági szűrő tárolt értéke eltérhet a megjelenített
  számított szinttől; ezt a felület jelzi. A build hibával leáll, ha az API
  nem érhető el.
- **Navigáció:** az adatlapról a katalógushoz visszatérve, illetve az
  adatlap nyelvváltásán át a katalógus szűrői, rendezése és oldalszáma
  JavaScript mellett megmarad; közvetlen linknél az alapértelmezett
  katalógus nyílik meg.
- **Hajóadatlap:** első statikus változat mindhárom nyelven, az összes
  katalógusoldalból generált slug-URL-lel és numerikus API-azonosítóval.
  Alapadatokat, azonosítókat, helyet, méreteket, történeti neveket,
  üzemeltetői időszakokat és mezőeredeteket mutat. A tárolt teljesítmény
  és a hajó törzsadat-rekordjának módosítási ideje is megjelenik; az utóbbi
  nem a teljes adatlap frissességét jelzi. Az önjáró besorolás és a
  személyhajó-tanúsítás is látható; ez még nem teljes hajóosztály-besorolás.
  Az adatlap böngészőből nyomtatható/PDF-be menthető, navigáció nélküli
  nyomtatási nézettel.
- **Javító észrevétel:** a statikus adatlapról a felhasználó a
  `POST /api/v1/feedback` végponton küldhet legfeljebb 2000 karakteres
  visszajelzést; az API hajónkénti FK-val tárol és IP-nként 5/óra
  korlátozást alkalmaz. Ehhez külön `ANON_DATABASE_URL` kell egy `NOINHERIT`
  login szerepkörrel, amely tranzakciónként `SET ROLE anon`-t használ;
  a publikus API olvasási kapcsolata nem írhat a táblába.
  A jelenlegi memóriaalapú kvóta worker-folyamatonként működik.
  A részletes azonosítók
  forrásaikkal és időszakaikkal, illetve az engedélyek dátumai és
  dokumentumhivatkozásai is megjelennek; az oldal nem következtet hiányzó
  dátumokból az érvényességre. A pontosan megfeleltethető mezők mellett a
  forrásérték, megfigyelési idő és ismert megbízhatóság is látható; az
  eltérő forrásértékek nem vesznek el. A többi mező külön listában marad.
  Az API csak az aktuális mezőeredeteket adja, nem a teljes történetet.
- **Korlátok:** az adatlap nem teljes F-DET-01…16 implementáció; nincs
  automatikus rebuild-hook vagy webes/API Dockerfile. A hajólista
  `available_languages` mezője a tényleges névfordításokat jelzi; csak ezekre
  készül adatlap és `hreflang`, a sitemap-index és a 45 000 URL-es darabolás
  elkészült.
  A típus, üzemeltető és honos kikötő esetében a más nyelvű vagy hiányzó
  fordítás megjelenik; a többi mezőre nem ismert a teljes fordítási állapot.
  Az adatlapok buildkoriak, az élő listában új hajók linkjei a következő
  buildig 404-re vezethetnek. JavaScript nélkül a buildkori lista látható.
  A build- és böngészős API-cím beállítását az
  [apps/web/README.md](../../apps/web/README.md) írja le.

### 2b.4b Ebben a munkamenetben javított hibák

Az AIS sebesség- és iránymértékegységei; az ismétlődő hajósorok;
a hiányzó és téves nyelvű fordítások; a keresési lapozás és a másik
terület azonosítós jelzése; a nem támogatott szűrők csendes figyelmen
kívül hagyása; valamint az adatlap szöveges pozíciója. A hibákhoz
regressziós tesztek kerültek; a PostgreSQL-specifikus igazolás még nyitott.

### 2b.4c Adatmodell-felülvizsgálat (2026-11-27)

**Keret:** a jelenlegi API és a későbbi funkciók megtartása a cél; a
felhasználó szerint nincs megőrzendő éles adatbázis. A vizsgálat a
sémára, az R1-adatigényre és az alkalmazás jelenlegi adatfelhasználására
épült, nem egy feltöltött adatbázis mérésére. A táblák kihasználtsága,
az adatok kitöltöttsége és az indexek valódi költsége ezért nem mért.

| Adatkör | Célszerűség és státusz |
|---|---|
| Hajó, azonosító, név, típus, terület, státusz | a kereshető R1-katalógus alapja; az ismeretlen típus külön kódot kap, a zászlóország ismeretlen maradhat; az adatok hitelessége külön igazolandó |
| Üzemeltető, méretek, kapacitás, építési év, forrás és megfigyelési idő | hasznos katalógusadatok, de nem garantált az AIS-ból való kitöltésük; az ismeretlen érték nem azonos a nullával vagy a hamissal |
| Fordítások, korábbi nevek, forrástörténet | a többnyelvűséghez, hajótörténethez és ellenőrizhetőséghez indokolt; a név több helyen való tárolásának következetességét biztosítani kell |
| Kikötők, zsilipek, vízterületek, útvonalak, rakománytípusok | a jelenlegi referencia-API használja őket; nem tekinthetők egyszerűen törölhető, kihasználatlan tábláknak |
| Pozíció, nyers AIS és vízállás idősor | R1-ben a részletes, tartós mozgástörténet nem alapkövetelmény, későbbi funkciókhoz hasznos lehet; a tényleges gyűjtés előtt megőrzési időt, tárolási költséget és adatminimalizálást kell eldönteni |
| Menetrend, esemény, vízállás, pénznem és árfolyam | többnyire későbbi igényeket szolgálnak; a jelenlegi Python-kódban nincs teljes feldolgozási folyamatuk. Megőrzésük tudatos kompatibilitási döntés, nem bizonyíték arra, hogy most adatot is kell gyűjteni |
| Szerkesztő, audit, visszajelzés, üzemeltetés | a tervezett szerkesztési és üzemi működéshez tartoznak; a teljes munkafolyamat még nem készült el |

**Prioritásos megállapítások és további javaslatok:**

1. **Megőrzési hiba javítva, helyi PostgreSQL-teszttel:** a régi
   `drop_expired_partitions` a partíció
   nevét napi tartománynak feltételezi, miközben a `position_p20261101`
   havi partíció. Emiatt egy havi partíció a teljes időtartama lejárta
   előtt törölhető. A default partíciókat a függvény nem törli, és a
   sémában látható `position_default`-törlés csak a séma létrehozásakor
   fut. A nyers AIS és vízállás default partíciójára sincs itt ütemezett
   sortörlés. A `20261127_0002` migráció a tényleges partícióhatár alapján
   töröl, a default partíciót takarítja, és a hibát nem nyeli el.
   A részben lejárt partícióban az adatok a teljes partíció lejártáig
   megmaradnak; nagy default partíció takarítása blokkolhatja az írásokat.
2. **Azonosítók két helyen:** a kanonikus `vessel_identifier` mellett a
   `vessel.mmsi`, `eni`, `imo` oszlopokat triggerek szinkronizálják.
   Ez egyszerűbb olvasást ad, de plusz inkonzisztencia- és migrációs
   kockázat; a `vessel` bármely UPDATE-je újraolvassa az aktív primer
   azonosítókat. Egységes forrásra váltás előtt a detail API-t, indexeket,
   importot és történeti adatokat együtt kell átállítani.
3. **Bizonyossági szint kétféleképp:** a szűrő a tárolt, a megjelenítés
   a számított értéket használja, ezért eltéréskor egy elem nem a látható
   badge szerint szűrődik. Ezt a jelenlegi szerződés és teszt szándékosan
   rögzíti; egységesítéséhez API-viselkedési döntés és regressziós teszt
   szükséges, nem pusztán egy oszlop eltávolítása.
4. **Források és történet:** a `vessel_data_origin` aktív egyedisége
   eredettípusra, nem `source_id`-ra vonatkozik, így ugyanazon típus
   több egyidejű forrása nem tárolható. A konfliktusnézet több eredetet
   számol, nem feltétlenül eltérő értékeket. A `vessel_ownership`
   üzemeltetőre hivatkozik, ami nem bizonyít tulajdonjogot.
5. **Migrációs reprodukálhatóság:** a `0001` korábban a változtatható
   generált DDL-t olvasta. Most a revízióhoz tartozó rögzített SQL-másolatot
   és saját, rögzített transzformációkat használ; a hash-t teszt védi.
   A terv–generált DDL ellenőrzés nem igazolja az Alembic `head` sémáját,
   és a terv megváltoztatása nem migrálja a meglévő adatbázist. A `0001`
   külön `psql` folyamatot használ, így hibánál részleges séma maradhat;
   az extensionök elérhetősége is befolyásolja az eredményt. A helyi
   ellenőrzéskor felfedezett socketes
   kapcsolathiba és `PGPGBIN`-útvonalkezelés javítva: a `psql` a
   `DATABASE_URL` szerinti adatbázist használja.
6. **Adatforrás-ellentmondás:** a parserterv korábban ugyanazon oldalon
   állította, hogy az AIS Msg 5 tartalmaz és nem tartalmaz nevet.
   A bitmezők és a dekóder alapján az állítást javítottuk; az
   [R1 adatterv](../r1-adat-terv.md) FI 10-hez rendelt egyéb mezőit
   forrásonként külön ellenőrizni kell az ingest megépítése előtt.

A kódban a katalógus és a keresés közös sorkonverziót, a hajó és a
történeti üzemeltető pedig közös nyelvi sorrendet használ. A felülvizsgálat
nem törölt táblát, mezőt vagy API-t. A nagyobb sémaegyszerűsítés továbbra is
összehangolt migrációt és integrációs ellenőrzést igényel.
Az integrációs tesztek újrafuttatása azonos tesztadatbázison jelenleg
nem megbízható: a hajóteszt fixture egyes forrásrekordokat nem takarít
és újból beszúr. A fenti teljes futás ezért friss tesztadatbázison történt.

**Megőrzési ütemezés:** a `0001` a `pg_cron`-hívásokat továbbra is
eltávolítja, ezért a `0003` migráció állítja be a három heti feladatot.
A nyers AIS 14, a vízállás és a pozíció 90 napos megőrzését a felhasználó
jóváhagyta. A migráció pg_cron nélküli környezetben figyelmeztet, elérhető,
de az adatbázisba nem telepített kiterjesztésnél hibázik. Utólagos
telepítéskor az SQL külön futtatandó; a konfigurációt, a futtató
szerepkört és a tényleges futások ellenőrzését a
[migrációk leírása](../../db/migrations/README) részletezi.

Helyi PostgreSQL 16.2 és pg_cron 1.6 környezetben a migrációt, az
idempotenciát, az ütközéskezelést, a visszaléptetést és egy ténylegesen
futó, tesztadatot törlő cron-jobot is ellenőriztük: a teljes Python-suite
150 sikeres és 1 kihagyott teszttel zárult. PostGIS ebben a környezetben
nem volt; a pg_cron nélküli teljes futás 146 sikeres és 2 kihagyott
tesztet adott a cron-specifikus tesztek további bővítése előtt.

A `90013f7` commit CI- és Build-workflow-ja sikeres volt, de az utána
induló staging workflow a hiányzó `pnpm` miatt elbukott. A staging és
production workflow ezért a CI-hez hasonlóan telepíti a csomagkezelőt;
a staging új futásának eredményét a GitHub Actions mutatja.

### 2b.4d A szünet utáni javítások (2026-11-27)

**A `just check` a DB nélkül is zöld kell legyen** (a 07 §3.1: a
fejlesztői kapu) → **a DB-függő lépések a `pgserver`-t indítják.**

| A javítás | A részletek |
|---|---|
| **a `pnpm` a NAS konténerben** | a Node 26-ból eltűnt a `corepack` → **`npm install -g --prefix ~/.local pnpm@10.33.0`** → **a `/opt/data/bin/pnpm` symlinkkel** → **a PATH-on** (a `just` is ott van) → **a 414 függőség telepítve** |
| **a `scripts/ci/run_integration.py`** | **a `pgserver` + a migráció** (`alembic upgrade head`) → **a `just test-integration` DB nélkül is fut** → **a 70%-os alkalmazásréteg-kapu (a 08 §8.1) MINDIG mérhető** (előtte DB nélkül 69,25% volt → **a `just check` elbukott**) |
| **a `scripts/ci/build_frontend.py`** | **a `pgserver` + a migráció + az `uvicorn duna.main:app`** egy szabad porton → **a `getStaticPaths` a valódi API-t hívja** (a 05 §5.2) → **a `just build-frontend` a valódi katalógust generálja** (7 statikus oldal) |
| **a `just db-seed` és a `just db-reset`** | **a nem létező `duna.db.seed` modult hívták** → **a referenciaadat a MIGRÁCIÓBAN van** (a 02 §12) → **a receptek no-op-ok** |
| **a `gen_ddl.py`** | **a `0001` migrációs SQL-pillanatképet is generálta** → **az a FAGYASZTOTT pillanatkép** (a `test_migration_config.py` egy hardcoded SHA-256 digesttel őrzi) → **a generátor most csak a `db/ddl/schema-v1.1.sql`-t írja** → **a `02` terv a legfrissebb állapotot mutatja**, a `0001` a pillanatkép, a `0002` a delta |
| **a `duna/ingest/frames.py`** | **az NMEA frame-validáció** (a 04 §3) — **a checksum (XOR), a mezőszám, az `n`/`r`, a `fill_bits` (0–5), a payload ≤ 82 karakter, a számozott sorok összefűzése** → **11 unit teszt a `bud01` vevő VALÓS mérési soraira** |

**A `frames.py` közben 3 valódi hibát kapott el:**
1. **a `frame_is_first` a PREFIXET nézte** a sorszám helyett → **a `!AIVDM,2,1,...` (az `n=2`, `r=1`) nem az első sor volt** → **a többsoros üzenetek (a type 5, 17 442 db a mérésben) nem fűződtek össze**;
2. **a várt sorszám a gyűjtőreset után `1` volt** `2` helyett → **a második sor mindig hibásnak számított**;
3. **a `parse_sentence` máshol bontotta a mezőket**, mint a `frame_count`/`frame_number` → **egy közös `_sentence_fields` helper** (egy helyen a mezőfelbontás).

### 2b.4e A fejlesztői előnézet (2026-11-27)

**A frontend a valós mérési adatokkal** — **a `bud01` vevő 244 hajója**
(a `ais-20261127-0905.db`).

**A `scripts/dev/load_measurement.py`** a mérési SQLite-ból a
`decoder.py`-vel dekódolja a neveket (a fizikai 6 bites formából) →
**a `vessel` + a `vessel_i18n` + a `vessel_identifier` táblákba.**

**A `scripts/dev/preview.py`** egy parancs az egész előnézethez:
a `pgserver` → a migráció → a betöltés → az API → a frontend build
(a NAS-IP-vel) → a statikus kiszolgálás.

| A címek | |
|---|---|
| **a frontend** (a NAS-on) | `http://192.168.0.207:8931/hu/duna/hajok` |
| **az API** (a NAS-on) | `http://192.168.0.207:8000/api/v1/vessels?area=duna` |
| **a Macen** (SMB mount) | `/Volumes/Media/Shared/outbox/previews/Martin_duna_web_preview/` |

> **A portok:** a **8080 a Zigbee2MQTT**, a **8090 a Pi-hole** (a
> NAS-on) → **a `preview.py` a 8931-et használja** → **a port
> ütközésével egy világos hibát ad** (a 07 §3.1: ne maszkoljunk).

> **A Macen (a hálózaton kívül):** a `Shared` mappába másolt statikus
> build → **a `file://` URL-en a buildkori lista (50 hajó a
> neveivel) LÁTSZIK** → **a keresés/lapozás nem (az API a NAS-on
> van)** → **a `README.md` a mappában mindent elmond.**

### 2b.5 A mérési oldal (a 2026-11-24-i állapot)

| A mérés | Az eredmény |
|---|---|
| **a mérés időtartama** | **40 óra** (2026-11-22 → 11-24) |
| **az üzenetek száma** | **482 036** |
| **a hajók száma** | **263** |
| **a statikus ütem mediánja** | **361 mp** |
| **a lefedettség** | **64,59%** (a 37 órás mérésben) |
| **a névlefedettség** | **82,6%** |
| **az ENI-arány** | **0,4%** (a városi helyen — a szűvízben mérni kell) |

> A korabeli feljegyzés szerint a 30 napos mérés 2026-12-22-ig tartott
> volna, heti Pi → NAS lehúzással; aktuális állapota nem ellenőrzött.

### 2b.6 Korábbi, commitolt munka

Az alábbiak korábbi commitok; a dokumentált új fejlesztések alapja
`7fb5c26`.

| A lépés | A commit |
|---|---|
| az Alembic-migráció (a séma a forrás) | `5d1c9e4c3e` |
| a TCP-csatlakozás javítása (a CI-hiba) | `6eb0af64ce` |
| az extensionök telepítése (a CI-hiba) | `dd0fb35823` |
| a trigram-index javítása (a CI-hiba) | `7b5934b4e7` |
| **az `api/` réteg** (a katalóguslista) | `0f5ecf29db` |
| **a hajóadatlap + 5 al-végpont** | `bb9cc0cc2e` |
| **a globális kereső** | `57912356e6` |
| **a service réteg + a content végpont** | `0062220fcd` |

**A talált és javított valódi hibák (mind a tesztek és a `mypy` kapták el):**

| # | A hiba | A javítás |
|---|---|---|
| 1 | a `psql` a socketet kereste (a CI service TCP-n fut) | a `PGHOST`/`PGPORT`/`PGPASSWORD` a teljes URL-ből |
| 2 | `unaccent(text) does not exist` | a migráció telepíti a szükséges extensionöket |
| 3 | „index expression must be marked IMMUTABLE" (az `unaccent` nem IMMUTABLE) | a `02` v1.10: az index-kifejezés `lower(x)` |
| 4 | a globális `lru_cache`-elt engine → „Event loop is closed" | az engine a FastAPI lifespanben (architekturális hiba) |
| 5 | a `verification_level` label-ütközés (a tárolt érték jött) | egyedi label → a SZÁMÍTOTT érték |
| 6 | 4 hibás ORM modell (`country.name`, `operator.legal_name`, a `port` neve, a `waterway`) | javítva + **a `just models-check` elkapja a driftet** |
| 7 | a trigger felülírta az alkalmazás normalizált `sort_name`-jét | a `02` v1.12: csak az üres `sort_name`-t állítja |
| 8 | a `pgserver` egyetlen extensiont sem tartalmaz | a kereső a `sort_name` mellett a `vessel_i18n.name`-re is keres |
| 9 | a router közvetlenül a repository-t hívta (a `03` §5.1 eltérés) | a service réteg (4 modul) |
| 10 | az `UPDATE` `rowcount`-ja nem megbízható | a `RETURNING`-es upsert |
| 11 | a `vessel_identifier.source_id` hiányzott a `models.py`-ből | javítva (a `mypy` kapta el) |

## 3. Korábban jelentett üzemállapot

Az alábbi Pi/NAS-állapot történeti feljegyzés; most nem történt élő ellenőrzés.

| Mi | Hol | Állapot |
|---|---|---|
| **A bud01 AIS-vevő** | a Pi-n (`ais-receiver.service`) | ✅ **fut** 2026-11-22 19:19 óta — 38 000+ üzenet/óra, 199 hajó |
| **A heti lehúzás** | a Pi bootja után (`ExecStartPost`) → a NAS (`/opt/data/martin/work/ais-data/`) | ✅ **működik** (a legutóbbi: `ais-20261124-1155.db`, **125 MB**, **482 036 üzenet**, 263 hajó) (a `command=` korlátozással) — hétfő 04:17-kor |
| **A mérési elemző** | a NAS-on (`analyze_measurement.py`) | ✅ fut — a read-only (`immutable=1`) nyitás nem hagy `-wal`/`-shm` fájlokat |
| **A 30 napos mérés** | a `bud01` telephelyen | **2026-12-22-ig** — a go/no-go küszöbön (69,8% ≥ 50%) |

**A mérés első órája:** 44 000 üzenet, 199 hajó (78 neves), 106
navigációs lámpa, 767 FI 10 (ENI) üzenet, **69,8% földrajzi lefedettség**
→ **a go/no-go küszöbön** (a `docs/measurement_2026-11-22.md`).

**A 40 órás mérés (2026-11-24):** **482 036 üzenet**, **263 hajó**,
**a statikus ütem mediánja 361 mp** — a részletek a
`docs/measurement_2026-11-22.md`-ben.

### 3.1 A kódoldal (2026-11-26)

| Mi | Hol | Állapot |
|---|---|---|
| **a FastAPI app** | `apps/api/src/duna/` | hajós és referencia-végpontok; az új PostgreSQL-tesztek még nem futottak helyben |
| **a séma + a migráció** | `db/migrations/` + `db/ddl/` | korábban ellenőrzött; a jelenlegi munkafával nem futott újra |
| **a CI és Build** | `.github/workflows/` | a helyi módosítások GitHubon még nem futottak; API/web image nincs |
| **a minőségi kapu** | `just check` | a jelenlegi munkafán nem futott teljes egészében |
| **a fejlesztések alapcommitja** | Git | `7fb5c26` |

**A részletek:** a [2b. fejezet](#2b-a-kódoldali-állapot-2026-11-26).

> **A 03-as és a 04-es swarm review lezárult** — a findingek mind
> be vannak írva (a 03 → v0.3, a 04 → v1.0).

---

## 4. Korábbi munkaterület: a Pi + rádió

### 4.1 Mi a cél

**A Budapesti AIS-vevő** (R1-0, a mérési fázis első lépése) — a
`docs/ais-vevo-terv.md` 10. fejezete és a `docs/pi-eloallitas.md`
alapján.

**A cél:** egy működő AIS-vevő, ami a NMEA üzeneteket a szerverre
küldi — és **30 napig mér** (a `ais-vevo-terv.md` 5. fejezete:
a go/no-go).

### 4.2 A hardver

| Elem | Specifikáció | Ár (EUR) | Állapot |
|---|---|---|---|
| **Raspberry Pi 4** | a gyorsabb processzor, a 2× USB 3.0 és az 5 GHz-es Wi-Fi miatt | ~50 | ✅ **van** |
| **SD-kártya** | 32 GB, A2 osztály (a wear levelling miatt) | ~10 | ✅ **van** (a DB 4,1 GB / 29 GB = 15%) |
| **AIS USB dongle** | RTL2832U (a mérésben **PPM 7–8** — TCXO nélkül) | ~25–35 | ✅ **van** — a **TCXO-s (0,5 ppm) verzió a következő méréshez** |
| **162 MHz antenna** | AIS-re hangolt, fix, függőleges polarizáció, ~3 dB | 80–250 | ✅ **van** |
| **162 MHz SAW szűrő** | a túlterhelés és a LO-szivárgás csökkentésére | ~20 | ⬜ **később** — a mérés szűrő nélkül is indulhat |
| **Koax** | RG-58/U, **max. ~10 m** (a hosszú kábel tönkreteszi a jelet) | 20–60 | ✅ **van** (a kék USB 3.0 portban működik) |
| **Táp** | a Pi 4 hivatalos 5V/3A | 30–60 | ✅ **van** |
| **UPS** (power bank) | a tápkiesés = adatlyuk | 30–60 | ⬜ **beszerzendő** |
| **Hűtés** | a Pi és a dongle is melegszik (a PPM driftel) | ~10 | ⬜ **beszerzendő** |

**A telephely:** Budapest, 3. emelet, a parttól ~2 km-re (a
`ais-vevo-terv.md` 10.1: a rádióhorizont ~14,3 km, a **hasznos
folyólefedettség ~15–20 km**).

**A legfontosabb elhelyezési kérdés:** a **tető fölé 3–5 m-rel** kerül
az antenna → a horizont 14,3 km-ről ~17 km-re nő (**+2–3 km mindkét
irányban**).

### 4.1a A megépítés állapota (2026-11-22)

| A hardver | Állapot |
|---|---|
| **Raspberry Pi 4** | ✅ van (a 3B+ helyett — a gyorsabb processzor, a 2× USB 3.0 és az **5 GHz-es Wi-Fi** miatt) |
| SD-kártya (32 GB) | ✅ van |
| RTL2832U USB dongle | ✅ van |
| Antenna | ✅ van |
| **162 MHz SAW szűrő** | ⬜ **később** — a mérés szűrő nélkül is indulhat |
| **5V/3A táp** | ✅ van (a Pi 4 hivatalos tápegysége) |

**Az OS telepítve** (2026-11-22): a Raspberry Pi OS Lite (64-bit),
Debian trixie, a **2026-10-06** build. A kártyára a `cloud-init` írta be
a beállításokat:
- a hostname: **`bud01`**
- a felhasználó: **`miklos`** (a `sudo` csoportban, jelszó nélkül)
- az **SSH-kulcs** (a Mac kulcsa) → ssh-val belépek
- a **Wi-Fi**: `Pres-iot` (a hálózat a `network-config`-ban)
- a tűzfal: a 22 (SSH), a 8080 (a helyi web-térkép) és a 8100 (a helyi
  NMEA) nyitva a LAN-on

**A telepítő scriptek** a repóban (`scripts/ais-receiver/`):
`install_pi_os.sh` (az OS-telepítés), `make_cloudinit.sh` (a
cloud-init fájlok), `install_ais_receiver.sh` (az SDR), a mérés- és
elemzőscriptek.

**A tanulságok a telepítésből (a teljes lista a
`scripts/ais-receiver/PI-TELEPITES.md`-ben):**
- a hivatalos `.sha256` a **tömörített** képre vonatkozik (a `.img.xz`),
  nem a kitömörített `.img`-re
- a `sudo` a Macen **megoldja a macOS „removable volumes"
  engedélykérdését** is (az Imager CLI `sudo` alatt közvetlenül nyitja
  a lemezt)
- a cloud-init `network-config`-nek a **`network:`** gyökéren kell lennie,
  `renderer: NetworkManager`-rel és `regulatory-domain`-nel
- az **`ssh` fájl a boot partíción** kötelező (különben az `sshd` nem
  indul el)
- az SSH-kulcs a felhasználó **`users:` blokkjában** kell (nem top-level)
- a dongle a **kék USB 3.0 portban** (a fekete 2.0-ban `error -71`)
- az AIS-catcher v0.71-ben a `-D` paraméterei megváltoztak:
  `V ON MSGS ON` → **`state ON position ON static ON nmea ON`**,
  és a DB-sémát a **`create_sqlite.sql`** betöltéssel kell létrehozni

### 4.1b A mérés állapota (2026-11-22 21:35)

**A 30 napos mérés ELINDULT** a `bud01` telephelyen:

| | |
|---|---|
| A vevő | `ais-receiver.service` — **active**, boot után auto-indul |
| A nyers adat | `/var/lib/ais/ais.db` (SQLite), `RETENTION 35` nap |
| Az üzenetek | ~300 az első percekben (Msg 1/2/5/20/23) |
| A hajók | 91 különböző MMSI az első 10 percben |
| A PPM | **8** (a kalibráció 25 percet futott; a 13–15 az átmeneti szakasz volt) |
| A heti lehúzás | **a Pi bootja után** (`ExecStartPost`) + a biztonsági cron hétfő 04:17-kor → **a NAS közvetlenül** (`/opt/data/martin/work/ais-data/`) — **a Mac kimarad a láncból** (nem mindig van bekapcsolva; a NAS a Pi-ról 4,5 ms alatt elérhető) |
| A web-térkép | `http://192.168.0.2:8080` |

**A döntő teszt még hátra van:** a **belvízi FI 10** üzenetek (ezen múlik az
ENI, azaz a katalógus) — a lakástól 2 km-re nem várható. **A tetőn vagy a
Duna-parton kell megmérni** (a `ais-vevo-terv.md` 10.1: a tető 3–5 m-rel
magasabban +2–3 km rádióhorizont).

**A szűrő nélkül a mérés használható**, de a jel/zaj arány gyengébb —
a szűrő megvásárlása a mérés után dönthető el (a `docs/ais-vevo-terv.md`
szerint a szűrő a túlterhelést és a LO-szivárgást csökkenti).

### 4.1c Az első óra eredménye (2026-11-22 21:30)

**A vevő helye: 47,5755205 N, 19,046013 E** (a pesti felső városrész,
**a Dunától 2,88 km-re**).

| Metrika | Érték |
|---|---|
| Az üzenetek | **37 457** (egy óra alatt) |
| A csatornák | A: 12 031 + B: 7 862 — **mindkettő működik** |
| A PPM | −6,1 átlag |
| A jelerősség (stdout JSON) | −1,5 … −14,8 dB — **kiváló** |
| A hajók | **199** |
| **A magyar hajók** | **63** (21 771 üzenet), 2,8–14,7 km |
| A nemzetközi hajók | 11 (3 343 üzenet), 2,9–13,0 km |
| A Duna navigációs lámpái | **108 „belső" AIS-állomás** (1592–1728 km) |
| **A FI 10 üzenetek** | **767** — **az ENI-k elérhetők!** |
| **A földrajzi lefedettség** | **69,8%** a Duna-korridorban |

**A go/no-go kritérium** (a `docs/ais-vevo-terv.md` 5.3): a lefedettség
≥ 50% → **a saját vevőhálózat (F1, 3 site) azonnal építhető**. A mérés
**69,8%-ot** ad — **a küszöbön felül**.

**A látott hajók között:** `GONDOLA` (ENI 8601836 — az egyetlen, aminek
ENI-je van), `AQUINCUM`, `ATTILA`, `BAKONY`, `BOGDANY`, `BUDAPEST`,
`CITADELLA`, `DUNA` (98×24 m), `ESZTERGOM`, `EUROPA`, `GROF SZECHENYI`,
`ISTER`, `LAGYMANYOS`, `MILLENNIUM 2`, `PRIMUS`, `RAKOCZI`, `SIRONA`,
`VISEGRAD`, `WIKING`, `ZIN URU` — és a nemzetközi forgalom:
`DOUCE FRANCE` (francia), `KEPLER` + `RUBIKON23` (tankhajók),
`STADT WIEN` (osztrák), `VIKING AEGIR`/`VIKING BRAGI`/
`TRAVELMARVEL VEGA` (horvát-osztrák), `SLUIZER` (holland),
`HORISHNI PLAVNI` (ukrán), `RIVER DIVA` (luxemburgi).

**A tudatos döntés (2026-11-22): a jelerősség kimarad a DB-ből.**
A v0.71-es AIS-catcher a `-M TD` flaggal számolja a jelerősséget (a
stdout JSON-ban megvan), **de a DB-be nem írja** — a `DatabaseOutput`
a `TAG.level`-t a JSON-stream útvonalon nem kapja meg. A mérés szempontjából
ez nem kritikus: a go/no-go a lefedettségen alapul, a szűrő kiválasztása
a `msg/hajó` arányból dönt. A részletek a
`scripts/ais-receiver/PI-TELEPITES.md`-ben.

**Az elkészült telepítő- és mérőscriptek** (`scripts/ais-receiver/`):

| A fájl | A szerepe |
|---|---|
| `install_ais_receiver.sh` | a telepítés: az `rtl-sdr`, a DVB-T driver blacklista, az AIS-catcher build (forrásból, ARM64), a systemd unit |
| `start_measurement.sh` | a mérési üzemmód: a helyi SQLite kimenet + a heti lehúzás a NAS-ra |
| `analyze_measurement.py` | a go/no-go metrikák (a mérés elemzése) |
| `inspect_schema.py` | a SQLite séma felismerése (az oszlopnevek pontosításához) |
| `PI-TELEPITES.md` | **a lépésről lépésre útmutató** — a döntő pontokkal |

**A 8 lépés (a `PI-TELEPITES.md` szerint):** OS+hálózat → `rtl-sdr` →
a driver blacklista → **a dongle felismerése** → **a PPM-kalibráció** →
**a helyi AIS-teszt** → a mérés indítása → **a belvízi FI 10 teszt**
(a tetőn/vízparton).

**A négy döntő pont:** a dongle látszik-e · a PPM kalibrálva ·
jön-e jel · **jön-e belvízi FI 10** (ezen múlik az ENI, azaz a
katalógus).

**A méréshez nem kell szerver** — a Pi a helyi SQLite-ba ír, és a
heti lehúzás után offline feldolgozzuk. A központi ingest (MQTT +
a `04` – parser terv) **a 30 nap után** indul.

> **Az AIS-catcher v0.71-ben a `-D` kimenet ÚJRAÍRÓDOTT** — a
> `ingest-terv.md` 3.2-es fejezetének flag-formátuma (`station_id 1
> position on static on nmea on unique on position_interval 60
> retention 14`) **elavult**. Az új forma: `-D sqlite:fájl STATION_ID 1
> V ON MSGS ON NMEA ON VP ON VS ON RETENTION 35`. **Az
> `ingest-terv.md`-t javítani kell** a mérés után.

**Az elhelyezés ellenőrzése helyszínen:** ha a lakás a **budai
oldalon** van, a **Gellért-hegy (210 m)** és a nyugati budai dombok
takarhatják a kilátást — ez az első dolog, amit telepítéskor nézni kell.

### 4.3 A 28 lépcs (a `docs/pi-eloallitas.md` 4. fejezete)

| # | Lépés | Hol |
|---|---|---|
| 1–5 | a Raspberry Pi OS Lite, a hostname, az SSH, a statikus IP, az NTP | §4.1 |
| 6–9 | a `rtl-sdr` telepítése, a **DVB-T driver letiltása** (`blacklist dvb_usb_rtl28xxu` → reboot), a dongle felismerése, a **ppm-kalibráció** (`rtl_test -p`, 10 perc) | §4.2 |
| 10–13 | az **AIS-catcher** telepítése (bináris, systemd unit), a konfiguráció (a ppm, a JSON kimenet, a stat port, a gnz), a **belvízi FI 10 ellenőrzése** (ezen múlik az ENI!), a heartbeat | §4.3 |
| 14–20 | az **ADS-B lánc** (a dump1090-fa, a fr24feed, a FR24) — **külön dongle**, külön antenna (a 1090 MHz szűrő kötelező!) | §4.4 |
| 21–28 | a chrony, a GPS+PPS (opcionális), a **UPS**, a hűtés, az **USB-SSD** (a kártya kopása a leggyakoribb hibaforrás), a `ufw` biztonság, a monitorozás | §4.5 |

**A 12. lépés a legfontosabb a projekt szempontjából:** ha a
dekóder nem adja az Inland AIS (FI 10) üzeneteket, **nincs ENI** —
és az ENI nélkül nincs katalógus (a README 3.3/B: az ENI a
Duna-katalógus elsődleges azonosítója).

### 4.4 A mérési protokoll (a `ais-vevo-terv.md` 5. fejezete)

**30 nap, 1 próbavevő, a legforgalmasabb szakaszon.** A go/no-go
metrikák:

| # | Metrika | Küszöb |
|---|---|---|
| 1 | az üzenetek száma | a README 5. fejezetének becslését igazolja-e? |
| 2 | az üzenettípusok megoszlása | a Msg 1/3/5/18/24 + FI 10 aránya |
| 3 | a hibás üzenetek aránya | **< 0,1%** (a parser megbízhatósága) |
| 4 | a dekódolható statikus adatok aránya | hány hajóból van ENI/név/méret |
| 5 | a pozíciók minősége | a `river_km` a folyó-korridoron belül van-e? |
| 6 | a ghost hajók aránya | a négy szűrőszabály után hány marad |

**A mérés kimenete:** az 50 reprezentatív üzenet → a
`db/fixtures/ais/` — ezek a parser **elfogadási tesztjei** (a 04-es
terv §8.3).

### 4.5 A mérés utáni teendők (a sorban)

| # | Teendő | A terv |
|---|---|---|
| 1 | a **fixture-ök** a repóba (50 üzenet) | 04 – AIS-parser |
| 2 | a **saját dekóder** megírása és a tesztelése (a `pyais`-szal és az `aiscat`-tel referencia-implementációként) | 04 – AIS-parser |
| 3 | a **Q8 futtatott összehasonlítás** (a `pyais` vs. `aiscat` vs. saját) | 01 – terv §5.3 |
| 4 | a **szerveroldali ingest** (az MQTT → a dekódolás → a Postgres) | 04 – terv |
| 5 | a **03-as API-terv** javításai a swarm review alapján | 03 – API |
| 6 | a **07–09** terv (a CI/CD, a teszt-stratégia, az üzemeltetés) | — |

---

## 5. Hol van minden (a munkaterületek)

| Hol | Mi | Hogyan érem el |
|---|---|---|
| **A fejlesztői munkakönyvtár** | `/opt/data/martin/work/vt-clone/` — **a kód és a tervek élő változata** | a NAS konténerben |
| **A tervek forrása** | `/opt/data/martin/work/duna-plan/` — a tervek master másolata | a `vt-clone/docs/megvalosulas/` ide szinkronizál |
| **A GitHub** | `VorosEgyes/vessel-tracker` — **a kanonikus forrás** | a `main` branch védett (a force-push tiltva) |
| **A push-segéd** | `/opt/data/martin/work/gh_commit.py` — **a GitHub API-val pushol** | a fine-grained PAT-tal (a `.git-credentials`-ből) |
| **A Pi vevő** | `bud01` (`192.168.1.172`) — a fizikai AIS-vevő | a NAS-ról a `mac_to_pi_ed25519` kulccsal |
| **A NAS fogadó** | `/opt/data/martin/work/ais-data/` — a heti AIS-adatbázisok | a fogadó script a `command=` korlátozással |
| **A DDL-validáló** | a `pgserver` (a `pgdata` mappában) — az élő PostgreSQL | a `just ddl-validate` |
| **A swarm board** | `/opt/data/kanban/boards/review-swarm/` — a review-k | a `hermes kanban` parancs |

### 5.1 Korábbi NAS-os kód → GitHub munkafolyamat

Ez a rész a korábbi NAS-os munkakörnyezetet írja le, nem a jelenlegi
Mac-munkafát. A jelenlegi checkout a `/Users/modmj/dev/vessel-tracker`;
a helyi változtatások a szokásos `git status` paranccsal láthatók.

**A Mac offline** (a `192.168.0.135` és a `192.168.1.172` nem
elérhető a NAS-ról) → **a teljes fejlesztés a NAS konténerben
folyik** → **a push a GitHub API-n keresztül** (a `gh_commit.py`),
**nem** a `git`-en keresztül.

```bash
# a NAS-on, a vt-clone-ból
cd /opt/data/martin/work/vt-clone
MSG=$(cat /opt/data/martin/work/_commit_msgNN.txt)
python3 /opt/data/martin/work/gh_commit.py "$MSG" --root /opt/data/martin/work/vt-clone \
  <fájl1> <fájl2> ...
```

**A `gh_commit.py` a GitHub API `git/trees` + `git/commits` +
`git/refs` végpontjait használja** → **a `base_tree` a távoli HEAD-ből
származik** → **a lokális git repo nincs szinkronban** → **a `git
status` itt nem a valós diffet mutatja!**

**A valós diff** (a távoli HEAD fa vs. a munkafa, a `.gitignore`-ot
betartva) → **a `gh_commit.py` előtt** → **ez a jóváhagyás alapja.**

**A PAT:** a fine-grained PAT a `VorosEgyes/*` repókra korlátozott
(code/contents/issues/pull_requests) → **a workflow YAML-ok push-a
NEM megy** → **azokat Alfred pusholja** (a klasszikus workflow PAT-tal).

> **A `git` a lokális repóban a formázás/teszt futtatáshoz kell**
> (a `ruff`, a `pytest`, a `just`) — **de a PUSH-hoz a
> `gh_commit.py` a kanonikus út.**

---

## 6. A döntési nyitott pontok

| # | Kérdés | Ki dönt | Hol |
|---|---|---|---|
| 1 | A GitHub-repo létrejött és a `main` védett | ✅ **lezárva** (2026-11-19) | — |
| 2 | A projekt neve `vessel-tracker` (magyarul: Hajókövető — Duna és Balaton) | ✅ **lezárva** | — |
| 2b | **A `slug` a hajónévből legyen vagy az MMSI-ből?** (a `02` §8.1a: az alkalmazás generálja) | ✅ **lezárva** — **a név az elsőbbség, az MMSI a tartalék** (a hajót átnevezik, a MMSI nem) | a `duna/domain/slug.py` |
| 2c | **A `sort_name`-t a DB trigger vagy az alkalmazás töltse be?** | ✅ **lezárva** — **az alkalmazás** (a `02` §8.1a: "a `sort_name`-t az ingest tölti be") → **a trigger csak az üres `sort_name`-t állítja** | a `02` v1.12 |
| 2d | **A `verification` szűrő a tárolt vagy a számított értékre épüljön?** | ✅ **lezárva** — **a szűrő a TÁROLT értékre** (indexelt), **a megjelenített érték a SZÁMÍTOTT** (a `verification_source` jelzi az eltérést) | a `03` §3.1 |
| 2e | **A `datamodel-code-generator` bevezetése** (a `03` §5.1a: a modellek generáltak) — **egyelőre kézzel vannak, a `just models-check` ellenőrzi a driftet** | **Miklós** (a generátor a `datamodel-code-generator` dev-függőség) | a `03` §5.1a |
| 3 | A `position` TTL 90 nap, de a README 5.4 „60 nap"-ot ír | **Miklós** | a 02-es terv §14 Q9 |
| 4 | A `water_level` TTL 90 nap (a README-ből nem vezethető le) | **Miklós** | a 02-es terv §14 Q10 |
| 5 | A `release-terv` 3.3 mondatának pontosítása (a `position` R1/R2 helye) | **Miklós** | a 01-es terv §12 |
| 6 | Az R1 sprint-szám (4 vagy 5) | **Miklós** | a `release-terv` 3.7 |
| 7 | A projekt saját licence (Q12, a GPL-kompatibilitás) | **Miklós** | a 01-es terv §5.3 |
| 8 | A **hardver-beszerzés** (a fenti táblázat) | **Miklós** | a mostani munkaterület |

---

## 7. A terv-sorozat és a megépítés kapcsolata

```
┌─ TERVEZÉS — a sorozat TELJES (01–09) ─────────────────────┐
│ 01 stack  →  02 séma (v1.12, VALIDÁLVA)  →  03 API (v0.7)  │
│                                       ↓                    │
│ 04 parser (v1.0)  05 frontend  06 szerkesztő  07 CI (v0.2) │
│ 08 teszt (v0.2)  09 üzemeltetés                              │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─ ALKALMAZÁS ───────────────────────────────────────────────┐
│ séma + migráció; CI-konfiguráció; service réteg             │
│ hajós és referencia API; generált TypeScript-kliens          │
│ részleges frontend; szerkesztő és deploy hátravan           │
│ PostgreSQL-tesztek és teljes kapu: újra futtatandó          │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─ A MÉRÉS (a másik munkaág, párhuzamosan) ──────────────────┐
│ korábbi mérés: 2026-11-22-től; jelenleg nem ellenőrzött     │
│                              ↓                               │
│              a saját parser → az ingest → a statikus adat    │
└─────────────────────────────────────────────────────────────┘
```

**A két munkaág FÜGGETLEN:** a Pi + rádió **nem vár** a sémától
vagy az API-tól; **az alkalmazás rétegei nem várnak** a mérésre
(kivéve az `ingest`-et, a `04` – parser-terv szerint).

**A mérésből jövő fixture-ök** (az AIS-tesztadatok) **az `ingest`
réteghez kell** → **a mérés lezárása után** (2026-12-22).

**A tervek rendelkezésre állnak**, de nem minden tervezett funkció
készült el; az aktuális implementációt a 2b. fejezet írja le.

### 7.1 Korábbi javasolt lépések (2026-11-27)

**Két párhuzamos munkaág:** **a mérés** (a hardver, határidő: 2026-12-22)
és **az alkalmazás rétegei** (a `03` alapján).

#### A) Az alkalmazás rétegei (a `03` szerint)

| # | A lépés | A méret | A függőség |
|---|---|---|---|
| A1 | **a referenciatáblák végpontjai** (a `03` §3.3): `/api/v1/ports`, `/locks`, `/waterways`, `/river-sections`, `/basins`, `/vessel-types`, `/operators`, `/routes`, `/cargo-types` | 9 lista + 2 adatlap | **elkészült** — a `reference.py` router |
| A2 | **a `vessel_service` write-oldala** (a `sort_name` csak a magyar névből készül; a stabil `slug`-ot a service tölti be) | kicsi | **elkészült és PostgreSQL-integrációs teszttel védett**; az admin endpoint/auth az A5 része |
| A3 | **az `ingest` réteg** (a `04`): **a frame-validáció KÉSZ** (a `frames.py`) → **a mérési SQLite → PostgreSQL backfill KÉSZ** (hajó, statikus adatok, pozíciók; a `COPY`-val 760 006 pozíció 93 mp alatt) → **a `vessel_last_position` nézet és a „hol van" szöveg KÉSZ** → **a parser/dekóder adatminőségi eseményei KÉSZ** (`data_quality_event`, deduplikációval) → ⏳ **az élő MQTT → PostgreSQL ingest worker** R2-re tervezett, még hátravan | közepes | **a mérési adat megvan** (történeti NAS-feljegyzés; most nem ellenőriztük) → **nem kell megvárni a mérés végét** |
| A4 | **a `apps/web`** (a `05`): az Astro frontend, a katalógusoldal | nagy | statikus katalógus és részleges hajóadatlap, élő API-s keresés, mozgás- és hazai vízterület-szűrés, rendezés/lapozás; canonical, nyelvhelyes hreflang, Vessel JSON-LD, darabolt sitemap-index és robots.txt kész; a rebuild-hook és az igazolt frontend-publikálás hátravan |
| A5 | **a szerkesztői felület** (a `06`): az `/api/admin/v1/` | nagy | session-ellenőrzés, CSRF, opt-in login, auditált első-admin-létrehozás, feedback-olvasás és -döntés kész; a kötelező első jelszócsere-végpont, a bejelentkező felület, az auditált fiókletiltás, a hajóadat-javítás, a hajónév-javítás, a hajóengedélyek, a szerkesztői nézet, a fordítások szerkesztése, az üzemeltetői önbevallás és a konfliktuskezelés is elkészült; az előnézet, a tömeges import és az éles telepítési ellenőrzés hátravan |
| A6 | **a `packages/api-client`** (a generált TS kliens az OpenAPI-ból) | kicsi | **elkészült** — generálás, típusellenőrzés és CI driftkapu |

**A3 előkészítés:** a nyers AIS-üzenetek időzóna-független SHA-256
deduplikációs kulcsa és az aktív adatforrást ellenőrző, tranzakcióhoz kötött
PostgreSQL-írás elkészült. Az élő MQTT worker és a tárolóba kötése továbbra
is hátravan; a mérési SQLite-backfill viselkedése nem változott.

**Akkori javasolt sorrend, nem aktuális végrehajtási utasítás:** **a `just check` teljes lefutása** (a
DB nélküli fejlesztői kapu, a 07 §3.1a) → **az A3 pipeline** (a
mérési SQLite → a PostgreSQL, a `04` §8.2) → **a frontend adatlapjának
bővítése és a build-hook** → **A2 és A5**.

**Ha két agent dolgozik:** lásd a [két-agent munkafolyamatot](ket-agent-munkafolyamat.md).
A közös munkafában egy kijelölt agent legyen az író; a másik agent read-only
feltárást vagy handoff utáni review-t végezzen.
Az A4 read-only feltárása szerint az SSH deploy workflow-k hiányzó
infrastruktúrafájlokra hivatkoznak, webes image és igazolt frontend-publikálás
nincs; a rebuild-hookot ezek nélkül nem szabad létezőként kezelni.
A CI külön frontend-build kapuja migrált PostgreSQL-en, teszthajóval
generálja és ellenőrzi az adatlapot és a sitemapet; ez nem telepítés.
A Playwright-kapu izolált PostgreSQL-lel és API-val a katalógusszűrést,
a német adatlapot, a nyelvi fallbacket és az ismétlődésmentes sitemapet, a
globális ENI- és névkeresést, a területváltást, a visszajelzés valódi
adatbázisba írását és korlátozását, valamint három oldal 360 px-es
axe-ellenőrzését futtatja;
ez nem igazolja a teljes WCAG-megfelelést. A `just test-perf` 300 dunai és
100 balatoni teszthajóval
és párhuzamos API-terheléssel böngészős p95-öt is mér; a lokális, szintetikus,
egyes PostgreSQL-bővítményeket helyettesítő mérés nem production-igazolás.
Egy korábbi sikeres futásban a böngészős p95: katalógus 93,9 ms, adatlap 158,5 ms, keresés
146,6 ms; az API-terhelés 2963 kéréssel és 0 hibával futott. A pontos
azonosítóval szűrt katalógus API p95 értéke 72,5 ms, a célkikötő-kóddal
szűrté 68,0 ms, a balatoni kapacitásszűrőé 75,3 ms volt. A szó szerinti
katalóguskeresés p95-je 75,3 ms, a globális keresésé 104,3 ms volt,
mindkettő 120 előszűrt jelölttel. Az adatlapteszt
egy helyszínnel rendelkező hajót mér.
Egy korábbi alkalmazástesztben 421 teszt sikerült, 5 a hiányzó `pg_cron` miatt
kimaradt; a lefedettség 94,71%. Egy korábbi frontendtesztben 30 teszt, az
izolált böngészős tesztben 48 eset sikerült.
A hiányzó mérési regressziós release-teszt hibát jelez kihagyás helyett.
Az új heti és kézzel indítható CI-teljesítményjob helyben konfigurált,
GitHub Actionsön még nem igazolt.
A frontend buildteszt is külön ideiglenes kimenetet használ, így nem írja
felül a meglévő `dist`-et.
A balatoni adatlapon a nyilvántartott lajstromszámok érvényességi idővel és
forrással kiemelten jelennek meg; több rekord esetén nincs találgatott
„aktuális” érték.
Külön worktree-s párhuzamos írás csak azonosított, egyező kiinduló állapotból
indulhat.

**Feedback-jogosultság:** külön migráció ad `USAGE` jogot az `anon`
szerepkörnek a `public` sémára. Ez a CI visszafordítási ciklusa után is
szükséges, amikor a sémát újra létrehozzák és a `PUBLIC` szerepkörnek
nincs automatikus hozzáférése; a feedback táblára továbbra is csak `INSERT`
jogot kap. A migráció és a korlátozott szerepkör tesztje helyben futott,
a GitHub CI még nem ellenőrizte.

**2026-11-28: frame-feldolgozás javítása.** Az egysoros AIS-üzeneteket
az összeállító korábban nem adta vissza; a többrészes üzeneteknél eltérő
azonosító, rádiócsatorna vagy fragmentszám mellett is összeilleszthetett
sorokat. Az összeállító ezeket ellenőrzi, és jelzi a hiányos vagy hibás
fragmentumokat; a mérési betöltő összesített figyelmeztetést ír, és a
hibás vagy hiányos frame-eket, valamint a statikus payload dekódolási hibáit
`data_quality_event` rekordként is rögzíti az érintett `ais_message` ID-jával.
A betöltés azonos, még nyitott eseményt nem duplikál; a nyers AIS-payload
nem kerül a részletmezőbe. A PostgreSQL-integrációs teszt igazolja a tartós
írást, a nyitott esemény deduplikálását és a lezárás utáni újranyitást.
Az ismétlődő type-5 rekordok közül a betöltő a legnagyobb SQLite-üzenet-ID-jú
sikeresen dekódolható rekordot használja, így a régi név nem írja felül az
újabb statikus hajóadatot.
Friss helyi PostgreSQL 16.2 adatbázissal a teljes Python-tesztkészlet
191 sikeres, 5 kihagyott teszttel futott le; az ezután bővített
ingest-tesztkészlet 144 teszttel 95,65%-os lefedettséget ért el.
A helyi adatbázisban nem volt PostGIS vagy pg_cron.

**2026-11-28: hajóoldali SEO és sitemap.** A hajólista API `available_languages`
mezőben adja vissza a ténylegesen létező névfordításokat; a statikus build csak
ezekhez készít adatlapot, nyelvváltót és kölcsönös `hreflang` linkeket. A
`sitemap.xml` sitemap-index, a sitemapek legfeljebb 45 000 URL-es darabokban
készülnek, ugyanazokkal a nyelvi változatokkal; a `robots.txt` az indexre mutat.

**2026-11-28: havi partíciók és időzóna.** Az ingest a hónapokat és
a mérési időbélyegeket UTC-ben kezeli. A partíciólétrehozás a szülőt
zárolja, ellenőrzi a meglévő objektum szülőjét és tényleges határait,
és nem hagy figyelmen kívül más sémában lévő azonos nevű objektum miatt
létrehozást. Ha az új tartományba már került adat a default partícióba,
a PostgreSQL hibát jelez; az adatok nem mozognak át automatikusan.

**Üzemeltetési korlát:** a `0001` eredeti `position_p20261101`
partíciója időzóna nélküli SQL-literálból jött létre, ezért a határa
a migrációt futtató PostgreSQL időzónájától függhetett. Ha nem UTC
határú, a betöltés az ellenőrzésnél vagy egy átfedő új partíciónál
hibával leáll. A meglévő partíció és adatai összehangolt, ellenőrzött
áthelyezést igényelnek; a kód nem törli vagy mozgatja őket automatikusan.
Friss helyi PostgreSQL 16.2 adatbázison 207 teszt sikeres és 5 kihagyott;
az ingest célzott lefedettsége 95,49%. PostGIS és pg_cron itt nem volt.

**Integrációs tesztkapu:** a `run_integration.py` korábban a helyi
PostgreSQL indításának hibájára is sikeres exit kódot adott, és a
migráció hibáját csak kiírta. Most mindkét hiba megállítja a futást,
a pytest kilépési kódját pedig közvetlenül továbbadja; a nem létező
tesztútvonal vagy az üres tesztgyűjtés sem eredményez sikeres kaput.
A megadott `DATABASE_URL`-hez továbbra is egy előre migrált adatbázis
szükséges; azt a futtató nem módosítja migrációval.
Az új futtatóval, friss helyi PostgreSQL 16.2-n a teljes Python-suite
217 sikeres és 5 kihagyott teszttel, az ingest-lefedettségi kapu pedig
169 sikeres teszttel és 95,49%-kal zárult. PostGIS és pg_cron nem volt.

> **A `just check` 2026-11-27-én EXIT 0** (a teljes kapu, a
> frontend-részekkel együtt) → **a fejlesztői kapu kész.**

#### B) A mérés és a hardver

| # | A lépés | A mikor |
|---|---|---|
| B1 | a mérés és a heti lehúzás aktuális állapotának ellenőrzése | nyitott |
| B2 | **a TCXO-s dongle** (a PPM ≤ 2) — a mérés lezárása után | a mérés után |
| B3 | **a 162 MHz SAW szűrő** — a döntés a mérés végén | a mérés után |
| B4 | **a 2. site a szűvízen** (az ENI-arány 0,4% → kell) | a mérés után |

#### C) A tervezési oldal (a háttérben)

| # | A lépés | A mikor |
|---|---|---|
| C1 | a tervek további összehangolása az implementációval | folyamatos |
| C2 | **a `release-terv` frissítése** (a kész R1-es végpontok listájával) | az A1 után |

#### D) A nyitott kérdések (Miklós döntése)

| A kérdés | A határ |
|---|---|
| a `position` TTL 90 nap, de a README 5.4 „60 nap"-ot ír | a 02-es terv §14 Q9 |
| a `water_level` TTL 90 nap | a 02-es terv §14 Q10 |
| a `release-terv` 3.3 mondatának pontosítása (a `position` R1/R2 helye) | a 01-es terv §12 |
| az R1 sprint-szám (4 vagy 5) | a `release-terv` 3.7 |
| a projekt saját licence (Q12) | a 01-es terv §5.3 |

### 7.2 A mérésből jövő döntések

| A döntés | A határ | A jelenlegi állapot |
|---|---|---|
| **a go/no-go** (a lefedettség) | ≥ 50% | **69,8%** ✅ |
| **a szűvíz helyszín** (az ENI-k) | a szűkvízi szakaszokon kell mérni | **a városi helyen az ENI-arány 0,5%** → **egy 2. site kell** |
| **a TCXO-s dongle** | a PPM ≤ 2 | **a mérésben PPM 7–8** (a TCXO nélküli dongle) |
| **a 162 MHz szűrő** | a túlterhelés csökkentésére | **a mérés szűrő nélkül is fut** → a döntés a mérés végén |

> **A Q7 (melyik telephelyen mérünk) a legfontosabb nyitott kérdés** —
> a `04` – parser-terv K-4 findingje és a `08` – teszt-stratégia Q5-e.

---

*Ez a dokumentum a `docs/megvalosulas/ALLAPOT.md` útvonalon van a repóban.*
