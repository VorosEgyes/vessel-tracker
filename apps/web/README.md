# Hajókatalógus frontend

Astro statikus katalógus magyar, angol és német nyelven, külön Duna- és
Balaton-oldalakkal. A kezdő lista buildkor az API-ból készül; a keresés,
a rendezés és a lapozás a böngészőből az élő API-t használja.
A katalógus és az adatlap fejlécében külön globális kereső működik névre vagy
pontos azonosítóra, az aktuális vízterületre korlátozva. A találati oldalon
terület és nyelv váltható a keresés megtartásával. Legfeljebb 100 találat
jelenik meg; ha továbbiak vannak, a felület pontosabb keresést kér. A
keresőoldal nem indexelendő, és JavaScriptet igényel.
A katalógus állapot és tárolt bizonyosság szerint is szűrhető; a kiválasztott
szűrők az URL-ben maradnak lapozás és visszalépés közben. A bizonyossági
szűrő a tárolt szintre vonatkozik, amely eltérhet a listában látható
számított értéktől.
JavaScript mellett a hajóadatlap visszalinkje megőrzi a katalógus
területét, szűrőit, rendezését és oldalszámát, az adatlap nyelvváltásakor
is. Közvetlen megnyitásnál vagy JavaScript nélkül a hajó területének
alapértelmezett katalógusára vezet.
A hajótípus- és üzemeltetőszűrő a buildkor az API-ból betöltött, lapozott
referencialistákból választható. A listák a következő buildig nem frissülnek;
az opció jelzi a más nyelven elérhető nevet és annak nyelvét, illetve a
fordítás hiányát. Utóbbi esetben a típuskód vagy az üzemeltető hivatalos neve
marad látható; a szűrő értéke változatlan.
Az URL-ben szereplő, a buildkori választékból hiányzó értéket a felület külön
jeleníti meg és megtartja. A referencia-API hibája megszakítja a buildet.

```sh
pnpm install --frozen-lockfile
API_BASE_URL=http://localhost:8000 pnpm --filter @vessel-tracker/web dev
SITE_URL=http://localhost:4321 API_BASE_URL=http://localhost:8000 pnpm --filter @vessel-tracker/web build
pnpm --filter @vessel-tracker/web preview
```

Az `API_BASE_URL` a build/dev szerver számára elérhető API-cím, megadása
kötelező. A böngésző alapértelmezésben ugyanazon eredeten a `/api/v1`
útvonalat hívja: éles környezetben a reverse proxy irányítsa ezt az API-ra.
Eltérő eredet esetén a buildkor beállított `PUBLIC_API_BASE_URL` szükséges;
az API CORS-beállításában a webes originnek szerepelnie kell. Az API hibája
a buildet megszakítja, a böngészőben pedig hibaüzenetet jelenít meg.
Éles statikus buildnél a `SITE_URL`-t is be kell állítani az oldal
HTTPS-originjére (például `https://vessel-tracker.example`, útvonal nélkül).
Az Astro ellenőrzi az origin alakját, és hibával leáll, ha production
buildből hiányzik. A katalógus canonical és `hreflang` linkeket kap; az
adatlap canonical URL-t, csak ténylegesen létező nyelvi változatokra mutató
`hreflang` linkeket és `Vehicle` JSON-LD leírást kap. A sitemap-index és a
45 000 URL-enként darabolt sitemap ugyanazt a nyelvhalmazt használja; a
`robots.txt` a sitemap-indexre mutat.

A katalógusból statikus hajóadatlap nyílik: az alapadatok, azonosítók,
utolsó ismert hely, méretek, történeti nevek, üzemeltetői időszakok és
mezőeredetek az API buildkori adataiból készülnek. Ez az adatlap első
változata, nem a teljes tervezett funkciókészlet. Az összes katalógusoldalt
beolvassa mindkét területről, majd az adatlapokat numerikus API-azonosítóval,
a publikus oldalakat slug alapján generálja.

Az adatlap a tárolt teljesítményt kW-ban és a hajó törzsadat-rekordjának
utolsó módosítását UTC-ben mutatja. Ez az időpont nem jelenti a kapcsolódó
adatok vagy a pozíció frissességét; a pozíció saját időbélyeget kap.
A hajótípus alapján az önjáró/nem önjáró besorolás, valamint a személyhajó-
tanúsítás igen/nem állapota is látható; ez nem helyettesíti a részletes
funkció- vagy hajóosztály-besorolást.
Az adatlap „Nyomtatás / mentés PDF-ként” gombja a böngésző nyomtatási
ablakát nyitja meg; a navigáció nem kerül a nyomtatott példányba.

Az adatlap javító észrevétele a `POST /api/v1/feedback` végpontra kerül.
Az API a hajó létezését az olvasási kapcsolattal ellenőrzi, de a visszajelzést
csak a különálló, minimális jogosultságú `anon` adatbázis-kapcsolaton írja.
Ehhez az API-n futáskor külön `ANON_DATABASE_URL` (az `anon` PostgreSQL
szerepkörbe `SET ROLE`-lal átlépni jogosult, külön `NOINHERIT` login
hitelesítő adataival) szükséges; hiányában az endpoint 503-at ad,
és a felület nem jelez hamis sikert. A beküldés IP-címenként óránként
legfeljebb öt kérésre korlátozott, a szöveg legfeljebb 2000 karakter.
Ez a memóriaalapú korlát egy API-workerre érvényes; több worker esetén
megosztott rate-limit tárolóra kell váltani.
Az adatbázis-adminnak egyszer kell létrehoznia a dedikált login szerepkört
(például `feedback_api`), és az `anon` csoport szerepkörbe kell felvennie
`NOINHERIT` beállítással. Az API ezt a külön kapcsolatot használja, majd
tranzakciónként `SET LOCAL ROLE anon`-t állít; a `public_api` jogai nem
bővülnek.

```sql
CREATE ROLE feedback_api LOGIN NOINHERIT;
GRANT anon TO feedback_api;
```

Állíts be hozzáférési titkot a környezet titokkezelőjében; jelszót ne tegyél
a repóba vagy a parancselőzményekbe.

Az azonosítók részletes listája a korábbi bejegyzéseket, eredetet, forrást
és dátumokat is mutatja; az üres záródátum „nincs lezárva”, nem bizonyítja,
hogy a bejegyzés már érvényes. Az engedélyeknél a kiállító, a kiállítás és a
lejárat dátuma, valamint a dokumentumhivatkozás látható, ha ismert. Az oldal
nem következtet a hiányzó adatokból az engedély aktuális érvényességére.
Ezek a listák és az alapadatlap is az API-ból, buildkor töltődnek; API-hiba
vagy az alvégpontok csonka válasza megszakítja a buildet.

A megjelenített, pontosan azonos nevű adatmezőkhöz tartozó források az
adott mező mellett láthatók, forrásonkénti értékkel, megfigyelési idővel és
az esetleges megbízhatósági értékkel. Több forrás eltérő értékei is
megmaradnak; az oldal nem választja ki, melyik a helyes. A többi mező
forrásai külön blokkba kerülnek. A jelenlegi API csak az aktuálisként
nyilvántartott mezőeredeteket adja vissza, nem a teljes forrástörténetet.

Az API fordítási fallbackje miatt csak azok a nyelvi adatlapok készülnek el,
amelyeken a hajónév ténylegesen létezik; a lista `available_languages`
mezője adja meg ezt a halmazt. Az adatlap a hajótípus, üzemeltető
és honos kikötő nevénél az API metaadata alapján jelzi, ha más nyelvet
használt, vagy nincs fordítás. Más mezőkhöz (például a helyszöveghez és a
hajótörténethez) még nincs ilyen részletes jelölés.
Automatikus rebuild-hook sincs: az adatlapok a következő buildig nem
frissülnek, és az élő listába újonnan bekerülő hajó linkje addig 404 lehet.
JavaScript nélkül a buildkori lista és az adatlapok láthatók, az interaktív
szűrés és lapozás nem működik.
