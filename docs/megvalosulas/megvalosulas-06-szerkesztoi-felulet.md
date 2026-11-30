# Implementációs terv – 06: szerkesztői felület

> A további architektúra és példák részben történeti javaslatok, nem
> automatikus feladatok vagy a jelenlegi üzem bizonyítékai. Az aktuális
> kódot, biztonsági korlátokat és [állapotot](ALLAPOT.md) együtt kell
> vizsgálni; a szükséges védelmet egyszerűsítés címén nem lehet elhagyni.

**Verzió:** 0.2 (a 05–09-es swarm review javításai: az `admin_api` DB-szerepkör, az egy-session korlát, az AIS-import, a célállomás mező, az import limit)
**Dátum:** 2026-11-19
**Kapcsolódó dokumentumok:**
[`../../README.md`](../../README.md) (adatbázis-terv v1.3) ·
[`megvalosulas-01-stack-es-struktura.md`](megvalosulas-01-stack-es-struktura.md) (stack + struktúra) ·
[`megvalosulas-02-adatbazis-ddl.md`](megvalosulas-02-adatbazis-ddl.md) (a séma) ·
[`megvalosulas-03-api-specifikacio.md`](megvalosulas-03-api-specifikacio.md) (a `/api/admin/v1/` határ) ·
[`megvalosulas-05-frontend-arkitektura.md`](megvalosulas-05-frontend-arkitektura.md) (a frontend alapok) ·
[`../../docs/funkcio-leiras.md`](../../docs/funkcio-leiras.md) (a F-ADM igények) ·
[`README.md`](README.md) (a terv-sorozat tagjai)

**Projekt:** `vessel-tracker` — a hajókövető a Dunán és a Balatonon.

> A dokumentum a repóban a `docs/megvalosulas/06-szerkesztoi-felulet.md`
> útvonalon van — a relatív linkek ehhez képest számolnak.

---

## 1. Mi a szerkesztői felület

**A szerkesztői felület a `web` alkalmazás egyik területe**, nem
külön alkalmazás. Az útvonal-prefix `/szerkeszto/` (a publikus
oldalak `/[lang]/` prefixszel járnak).

| | A publikus oldal | A szerkesztői felület |
|---|---|---|
| Az útvonal | `/[lang]/...` | `/szerkeszto/...` |
| A hitelesítés | nincs | **session cookie** (a `app_user`) |
| A nyelv | a URL prefix | **nem nyelvfüggő** — a szerkesztő a saját `locale` beállítását használja, de **egyszerre két nyelvet lát** (a forrás és a fordítás) |
| A renderelés | statikus Astro + böngészős JavaScript | statikus Astro + böngészős JavaScript a meglévő nézetekben |
| A közreműködő | `editor` | az `editor` és az `admin` |

**A `/api/admin/v1/` prefix** (a 03-as terv §3.6) — a megvalósított
sessionellenőrzés az API-ban történik. A tényleges proxyzás és elérés
telepítési konfigurációtól függ; a bejelentkezés opt-in.

**Az R1-ben a szerkesztői felület a legfontosabb felhasználói felület**
a publikus oldalak mellett — a katalógus minősége a szerkesztői
munka minőségétől függ.

---

## 2. A hitelesítés (a 03-as terv §3.2.2)

**Megvalósítási állapot:** az aktív, le nem járt `vt_session` cookie
ellenőrzésének alapja és a külön `ADMIN_DATABASE_URL` kapcsolat elkészült.
A kapcsolatot egy `NOINHERIT` loginhoz kell konfigurálni, amely kizárólag
a `vt_session_reader` szerepet veheti fel; konfiguráció hiányában az
ellenőrzés 503-at ad. A login és egyes szerkesztői végpontok bekötöttek,
a kötelező jelszócsere-végpont elkészült; az éles telepítés még hiányzik.
Az ellenőrzés csak olvasó `vt_session_reader` szerepe nem olvashatja a
jelszóhash-t és nem módosíthatja a sessionmezőket. A hitelesített
`GET /api/admin/v1/csrf` a sessionhöz kötött CSRF-tokent ad, `no-store`
cache-fejléccel; a `require_editor_csrf` dependency az `X-CSRF-Token`
fejlécet ellenőrzi, a feedback-döntés használja. A token alapja a titkos,
32 véletlen bájtos sessioncookie; a login külön origin-védelmet használ. Az
admin kapcsolat mellett wildcard CORS-konfiguráció nem engedélyezett.
Az `admin_api` továbbra is más
felhasználók sessionmezőit is módosíthatja: éles adminfunkció előtt ezt
a külön írási jogosultsági tervben kezelni kell.
A kapcsolat minden új tranzakció elején felveszi a `vt_session_reader` szerepet,
így commit és rollback után sem használja a login többletjogait.
A migráció elutasítja a már létező szerepet, ha emelt szerepattribútuma,
szereptagsága, közvetlen `public` séma-USAGE joga vagy meglévő felhasználói
tábla- vagy szekvenciajogosultsága van;
így a downgrade nem von el korábban kiosztott ilyen jogosultságokat.

**Bejelentkezés:** a `POST /api/admin/v1/login` opt-in, origin-védett,
megosztott IP- és fiókalapú limitert, Argon2id-ellenőrzést és auditált
sessionkiadást használ. Beállításait és kiadási korlátait az
[állapotdokumentum](ALLAPOT.md) írja le; a bejelentkező felület
elkészült (`/szerkeszto/bejelentkezes/`).

**A sessionkiadás tranzakciós alapja:** a bekötött
`issue_verified_session` kizárólag akkor ír új sessionhash-t, lejáratot és
loginidőt, ha a korábban ellenőrzött jelszóhash és vele együtt kiolvasott
auth-revízió továbbra is az aktív helyi fiókhoz tartozik. Az audit ugyanabban
a tranzakcióban készül, a nyers token csak sikeres commit után tér vissza.
Letiltáskor az adatbázis törli a sessiont; a letiltást végző jogosult,
auditált adminművelet elkészült. A jelszócsere session-visszavonása
külön tranzakciós alapban készült el, és a jelszócsere-végpont beköti.
A `0012` migráció visszavonása eltávolítja a session-visszavonó triggert,
de a törölt sessionöket nem állítja vissza. A migráció minden alkalmazásakor
az összes meglévő session megszűnik, mert a korábban letiltott, de már újra
aktív fiókok régi sessionjei állapotból nem különböztethetők meg.
Visszavonás alatt a
fiókállapot-változtatásokat és a sessionhasználatot le kell állítani,
vagy más módon kell garantálni a letiltott sessionök visszavonását.
A letiltás előtt már hitelesített, folyamatban lévő kérés még befejeződhet;
a későbbi érzékeny írásoknak a jogosultságot saját tranzakciójukban kell
ellenőrizniük.
A hívónak előbb ténylegesen ellenőriznie kell a jelszót. A külön
`vt_login_session` szerep csak a helyi credential kereséséhez és a
sessionkiadáshoz szükséges oszlopjogokat kapja. A `read_local_credential`
a bootstrapéval közös email-normalizálás után együtt olvassa ki a hash-t és
a revíziót, de jelszót nem ellenőriz. A login hiányzó fióknál dummy hash-t
ellenőriz.
A külön `set_editor_session_cookie` segéd kizárólag érvényes formátumú
tokent fogad, host-only, `Path=/`, `Secure`, `HttpOnly`, `SameSite=Lax`
sessioncookie-t állít és `Cache-Control: no-store` fejlécet ad. Böngészőoldali
lejáratot nem állít; a szerveroldali lejárat az irányadó. Csak a sikeres
sessiontranzakció után használható, és a loginvégpont használja.
A `create_login_session_engine` minden tranzakcióban felveszi ezt a
szerepet, a külön adatbázis-kapcsolat opt-in. A DB-login ne legyen
tulajdonos vagy superuser, és ne rendelkezzen
más, a kapcsolat által elérhető többletjoggal. A szerep minden fióksorra
vonatkozik, és önmagában nem kényszeríti ki sem a jelszóellenőrzést,
sem az auditot. A függvény csak kikapcsolt SQL-echo és rejtett
hibaparaméterek és kikapcsolt SQL DEBUG-naplózás mellett engedi a hívást;
az SQL DEBUG-ot futó credentialművelet alatt sem szabad bekapcsolni, mert
az eredménysorok jelszóhash-t tartalmazhatnak. Ez az alap önmagában nem
loginvégpont.
A migráció nem fogad el korábbi szereptagokat vagy más meglévő adatbázisjogot;
visszavonás és újraalkalmazás előtt az üzemeltetőnek a szereptagságokat is
vissza kell vonnia.
Az auth-revíziót a hitelesítési mezők változásakor trigger növeli; a
letiltás–újraengedélyezés is érvényteleníti a korábban kiolvasott revíziót.
A migráció visszavonása előtt a folyamatban lévő belépéseket le kell állítani,
mert újramigráláskor a revíziók újrakezdődnek. Az adatbázis tulajdonosa
triggerletiltással megkerülheti ezt a védelmet.

**Jelszócsere-tranzakciós alap:** a `change_verified_password` a sor zárolása
után ismét ellenőrzi a session lejáratát, a korábban ellenőrzött
credentialt és revíziót. Sikeres csere
visszavonja a sessiont, törli a kötelező csere jelölését, és ugyanabban a
tranzakcióban titokmentes auditot ír. A hívónak ellenőriznie kell a régi
jelszót, és a szerver jelszószabályával kell elkészítenie az új hash-t;
a függvény ezt önmagában nem igazolja. A külön `vt_password_change`
szerep és a tranzakciónként ezt felvevő engine elkészült, és a
jelszócsere-végpont használja.
Ez a szerep is minden fióksorra vonatkozik, és nem bizonyít sem
jelszóellenőrzést, sem auditot. A szerepek tagságát és kapcsolatait külön,
minimális jogú DB-loginoknak kell adni. A végpont a loginnal közös,
workerenkénti Argon2-helyet használja, így egy workeren egyszerre egy natív
Argon2-feladat fut; a hosztonkénti közös korlát továbbra is nyitott.

**Session előtti origin-védelem:** a `require_login_origin` kizárólag a
`LOGIN_ORIGINS` JSON-listában pontosan megadott HTTP(S) origint fogadja el,
egyetlen `Origin` fejléccel. Üres vagy érvénytelen konfiguráció 503-at,
hiányzó vagy eltérő fejléc 403-at ad. A listában a böngésző által küldött
origin szerepeljen útvonal és wildcard nélkül (például
`["https://editor.example.org"]`); a `CORS_ORIGINS` nem helyettesíti.
Az opt-in login használja, és nem helyettesíti a többi védelmet.

**A próbálkozáskorlátozás a loginhoz kötött.**
A PostgreSQL-ben közösen tárolt, 15 perces ablak fiókonként 10,
IP-címenként 60 próbálkozást enged, és legfeljebb 10 000 aktív számlálót
tart nyilván. A lefoglalás külön tranzakcióban, jelszóellenőrzés előtt
commitálódik; megtelt kapacitás vagy adatbázishiba nem kerülhető meg.
Az IP és a normalizált fiók helyett legalább 32 bájtos, titkos,
véletlenszerű kulccsal képzett HMAC kerül tárolásra. A `vt_login_limiter`
kizárólag a limitáló táblához kap jogot, nem olvashat jelszót.
A kulcs minden worker számára azonos, biztonságos beállítása és a megbízható
kliens-IP szükséges. A login egy Argon2-feladatot enged workerenként.
Az Argon2 korlátja csak akkor biztonságos, ha megszakított kérés vagy
DB-kapcsolatvesztés után sem szabadul fel hely, amíg a számítás valóban
fut. A PostgreSQL advisory lock vagy lejáró lease önmagában nem biztosít
ilyen memóriahatárt. Lehetséges megoldás egy hosztonként közös, védett
koordinátor fix számú számolófolyamattal és várakozósor nélkül; ehhez az
árva folyamatok leállítását és az újraindítás előtti bevárásukat az
üzemeltetési felügyeletnek is garantálnia kell. Több hosztnál külön
hosztbudget, gördülő deploy esetén átfedési tartalék szükséges. A megoldás
még nincs megvalósítva.

Alternatívaként helyi Linux-fájlrendszeren hosztonként közös, operátor által
védett, előre létrehozott `flock`-slotok használhatók, de csak közös inode-ok
és egységes slotkészlet mellett. A runtime nem cserélheti a fájlokat vagy a
könyvtárbejegyzéseket; a tulajdonost, jogokat, ACL-eket, szimbolikus és
hardlinkeket is ellenőrizni kell. Az eltérő mount vagy slotszám nem biztonságos;
átállításkor minden érintett worker és bootstrap leállítása és a futó
számítások bevárása szükséges. A szabad slotot nemblokkolóan, külön megnyitott
FD-vel kell foglalni, és csak a tényleges számítás végén szabad elengedni.
A workerenkénti beküldések is korlátozottak legyenek; megszakított kérés vagy
DB-hiba nem szabadíthatja fel korábban a slotot, és nem adhat ki sessiont.
Executorindítás után a fork nem engedhető, mert a zárolt FD örökölhető.
Minden Argon2-hívónak, a bootstrapet is beleértve, együtt kell működnie.
A slotkorlát önmagában nem RSS- vagy cgroup-memóriagarancia: a hosztbudgetet
valós terhelésméréssel és tartalékkal kell meghatározni. Ez csak terv, nem
megvalósított vagy üzemeltetésileg igazolt védelem.

Az önálló `login_client_ip` segítő csak konfigurált proxyhálózatból érkező
kapcsolatnál használja az egyetlen `X-Forwarded-For` fejlécet; a láncot
jobbról balra az első nem megbízható címig értelmezi. Hibás vagy hiányzó
proxyfejlécet elutasít. A login használja; előfeltétel, hogy az ASGI
alkalmazás a tényleges socket-peer címet kapja (az ASGI szerver automatikus
proxyfejléc-feldolgozását ki kell kapcsolni), valamint a megbízható proxyk
a bejövő láncot a valós kapcsolat alapján tisztítsák vagy bővítsék. A
proxyhálózatokba nem kerülhetnek klienscímek; különben az IP nem megbízható.

Az Argon2id jelszókezelési alap az RFC 9106 kis memóriaigényű profilját
használja; új jelszóhoz legalább 12 karaktert, legfeljebb 1024 UTF-8 bájtot
enged. A megadottnál nagyobb költségű vagy más algoritmusú hash hibát jelez.
Ez önmagában nem jelent működő bejelentkezést.

Az első helyi admin külön, operátori PostgreSQL-kapcsolattal és interaktív
terminálból hozható létre:

```sh
export VT_BOOTSTRAP_DATABASE_URL='postgresql+psycopg://...'
uv run python scripts/bootstrap_local_admin.py --email admin@example.org
```

A parancs kétszer, rejtve kéri be a jelszót, nem hoz létre sessiont, és
tranzakciós zárolással megakadályozza, hogy már létező emberi admin mellett
új első fiók készüljön. A kapcsolathoz operátori jogosultság kell; ne a runtime
API-szerepet használjuk. A létrehozással azonos tranzakcióban egy jelszó és
hash nélküli auditbejegyzés rögzíti az eseményt és a PostgreSQL `session_user`
szerepet; az alkalmazásbeli `actor_id` üres. Közösen használt DB-szerep
esetén ez nem azonosítja az egyes operátorokat. Audithiba esetén a
fióklétrehozás visszagördül. Az emailt ASCII kisbetűssé alakítja: a leendő
bejelentkezésnek ugyanezt a szabályt kell követnie. A séma tiltja a korábbi
tervben szereplő jelszó nélküli helyi seedet. Az új első admin
`password_change_required` jelölést kap; ilyen sessionnel a szerkesztői
műveletek 403-at adnak, a CSRF-token azonban lekérhető a későbbi
jelszócsere számára. A `require_authenticated_csrf` dependency az
ilyen sessiont is ellenőrzi, és változatlanul megköveteli a sessionhöz
kötött tokent; a jelszócsere-végpont erre épül.

**A jelszócsere-végpont:** a `POST /api/admin/v1/password-change` a
`require_authenticated_csrf` védelmet használja, így a
`password_change_required` jelöléssel rendelkező fiók is használhatja. A
kérést a `current_password` és a `new_password` mező alkotja; a jelenlegi
jelszót a tárolt Argon2id hashhez ellenőrzi, az újat a szerver
jelszószabályával készíti el (legalább 12 karakter, legfeljebb 1024 UTF-8
bájt). A sikeres csere a `vt_password_change` szerepen, egy tranzakcióban
cseréli a hash-t, törli a kötelező csere jelölését, visszavonja a sessiont
és titokmentes auditot ír; a válasz törli a sessioncookie-t. A sikeres
csere után új bejelentkezés kell. A válaszok: 401 érvénytelen sessionnel
vagy nem egyező jelenlegi jelszóval, 403 érvénytelen CSRF-tokennel, 422 a
nem megfelelő új jelszóra, 503 konfiguráció vagy adatbázis-hiba esetén.
Bekapcsolásához külön `PASSWORD_CHANGE_DATABASE_URL` kell, amelynek
DB-loginje a `vt_password_change` szerep tagja, és a többi kapcsolattól
külön identitás; konfiguráció nélkül a végpont 503-at ad. A végpont nem
bizonyítja a hosztonkénti közös Argon2-korlátot és nem igazolja az éles
telepítést.

**A fiókletiltás:** a `POST /api/admin/v1/users/{user_id}/disable` végpont
csak az `admin` szerepkörrel és CSRF-tokennel hívható. A külön
`vt_user_admin` szerep egy tranzakcióban állítja a fiókot `disabled`
állapotba és ír titokmentes auditot; a `0012` migráció triggerje törli a
sessiont, a hitelesítési revízió érvénytelenül. A válaszok: 204 a
letiltáskor, 401 érvénytelen sessionnel, 403 nem admin szerepkörrel vagy
érvénytelen CSRF-tokennel, 404 ismeretlen fióknál, 409 már letiltott fióknál,
saját fiók letiltásánál vagy `system` fióknál, 503 konfiguráció vagy
adatbázis-hiba esetén. Az újraengedélyezés nincs bekötve: ezt az üzemeltető
a DB-ben végzi. A végpont nem igazolja az éles telepítést.

### 2.1 A session

**A session a `app_user` táblában** (a 02-es terv §4.1a):

| Oszlop | A szerepe |
|---|---|
| `session_token_hash` | a cookieban lévő token **SHA-256 hex hash-e** (a nyers token nem tárolódik a DB-ben) |
| `session_expires_at` | a lejárati idő |
| `role` | `editor` vagy `admin` — a `guard_role_change` trigger védi (a V-N-7 finding) |
| `locale` | a szerkesztő preferált nyelve |
| `password_change_required` | kötelező jelszócsere esetén a szerkesztői műveletek tiltása |

**A belépés:** email + jelszó → az `Argon2id` hash ellenőrzése →
egy **32 bájtos véletlen token** → a token SHA-256-ja a DB-be →
a token a `HttpOnly`, `Secure`, `SameSite=Lax` sütiben.

```python
# apps/api/services/auth_service.py
def create_session(user_id: int) -> str:
    raw = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw.encode()).hexdigest()
    expires = datetime.now(UTC) + timedelta(days=7)
    db.execute(
        "UPDATE app_user SET session_token_hash = :h, "
        "session_expires_at = :e WHERE id = :u",
        {"h": token_hash, "e": expires, "u": user_id},
    )
    return raw
```

**A session ellenőrzése** minden `/api/admin/v1/` kérésnél:

```python
def current_user(request) -> AppUser | None:
    token = request.cookies.get("vt_session")
    if not token:
        return None
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    row = db.fetchone(
        "SELECT id, email, role, locale, unit_system FROM app_user "
        "WHERE session_token_hash = :h AND session_expires_at > now() "
        "AND status = 'active'",
        {"h": token_hash},
    )
    return AppUser(**row) if row else None
```

### 2.1a A DB-szerepkör (a `prof` reviewer C-4 findingje)

**A `02` – DDL-terv §9 szerint** a `session_token_hash` **nem** a
`public_api` GRANT listáján — *„az `app_user` password_hash-e és
session-hash-e … így nem publikus"*.

→ **a `current_user` a `public_api` kapcsolattal NEM futhat.**

**A megoldás: külön `vt_session_reader` szerepkör** — a 0005 migráció
`NOLOGIN NOINHERIT` szerepkört hoz létre, amely csak az ellenőrzéshez
szükséges mezőket olvashatja:

```sql
CREATE ROLE vt_session_reader NOLOGIN NOINHERIT;
GRANT USAGE ON SCHEMA public TO vt_session_reader;
GRANT SELECT (id, role, locale, status, session_token_hash, session_expires_at,
              password_change_required)
    ON app_user TO vt_session_reader;
```

**A `public_api` változatlan marad**: az `app_user` továbbra sem
olvasható a publikus kapcsolatból.

**A sessionellenőrzés a külön kapcsolaton fut**, amely minden tranzakció
elején felveszi a `vt_session_reader` szerepet:

```sql
SELECT id, role, locale, password_change_required FROM app_user
WHERE session_token_hash = :h AND session_expires_at > now()
  AND status = 'active' AND role IN ('editor', 'admin');
```

A sessionellenőrző SQLAlchemy-engine elrejti a paramétereket a saját
SQL-naplójában és kivételeiben. A függőség a lekérdezés előtt elutasítja
a nem rejtett paramétereket, az SQL-echo-t és az SQL DEBUG-naplózást;
konfigurációs hiba esetén 503-as választ ad. Futó művelet alatt se
kapcsolják be a DEBUG-naplózást. Ez nem védi a PostgreSQL-, proxy- vagy
driveroldali naplókat és hibaüzeneteket: ezek titokvédelme külön
üzemeltetési követelmény.

> A sessionkiadáshoz és a szerkesztéshez külön, átgondolt írási
> jogosultság szükséges; a meglévő `admin_api` erre még nem tekinthető
> élesítésre kész megoldásnak.

### 2.1b Az egy-session korlát (a `prof` reviewer H-3 findingje)

**A `02` v1.5 sémája egyetlen `session_token_hash` oszlopot tartalmaz**
→ **egy felhasználónak egyszerre csak egy sessione van** →
**a második belépés az elsőt kiléptezi**.

**Ez R1-ben elfogadható**, de **a szerkesztő ezt ne lássa meglepetésként**:

| A helyzet | A viselkedés |
|---|---|
| a szerkesztő a számítógépen dolgozik, majd **a telefonján** is bejelentkezik | **a számítógép sessionje kilép** |
| **egy másik szerkesztő** bejelentkezik | **érintetlen** (a `session` a felhasználónként van) |

**A több eszközös munka** a `session_token_hash` → **többsoros
`app_user_session` tábla** átalakítást igényelne (a `02` v1.7) →
**R1-ben nem** → **de a `06` §4.1 (a belépés) figyelmeztet**, ha a
session az elején már volt:

```
Már voltál bejelentve egy másik eszközön. Az új bejelentés
kiléptezi azt a sessiont. Folytatod?  [Igen] [Nem]
```

> **A `prof` reviewer H-11 findingje:** a `06` §8 (a nyitott
> kérdések) **ne tartalmazza** a DB-szerepkör-problémát → **a
> §2.1a lezárja** → **a nyitott kérdések listája a §2.1a-ra hivatkozik**.

### 2.2 A szerepek

| Szerep | A `role` | Amit tehet |
|---|---|---|
| **Szerkesztő** | `editor` | a hajóadatok, a fordítások, a referenciatáblák szerkesztése; a visszajelzések feldolgozása; az import |
| **Admin** | `admin` | minden, **plusz**: a felhasználók kezelése, a szerepváltás, az import jóváhagyása |

**A szerepváltás** a `guard_role_change` triggerrel védett (a
szerkesztő nem emelheti magát adminná).

**A `SET LOCAL app.user_role`** a tranzakció elején — a
`guard_role_change` trigger ezt olvassa.

**A `SET LOCAL app.user_id`** — az **audit** trigger ezt olvassa
(a `audit_log.actor_id`).

```python
@contextmanager
def as_user(user: AppUser):
    with db.transaction():
        db.execute("SET LOCAL app.user_id = :u", {"u": user.id})
        db.execute("SET LOCAL app.user_role = :r", {"r": user.role})
        yield
```

### 2.3 Az audit (a F-ADM-03)

**Minden kézzel módosított adat** az `audit_log`-ba kerül — a
`audit_row_change` triggerrel (a 02-es terv §8.2), **automatikusan**.

**A trigger** a `before`/`after` JSON-t rögzíti, az `actor_id`-t a
sessionből. **A szerkesztői felületnek nem kell külön auditot írnia** —
csak **a sessiont kell beállítania**.

**Amit a felület mutat** (a „ki, mikor, honnan"):

| A `before`/`after` különbsége | A megjelenítés |
|---|---|
| egy mező értéke változott | „Hossz: 110,0 m → 112,5 m" |
| új rekord | „Létrehozva" |
| törölt rekord | „Törölve" (a `before` tartalma) |

**Az `origin` mező** — a szerkesztői módosítás `origin='editorial'`
(F-DET-15).

---

## 3. A szerkesztői végpontok (a `/api/admin/v1/`)

### 3.1 A hajók

| Method | Path | Leírás |
|---|---|---|
| GET | `/api/admin/v1/vessels` | a hajók listája (a szűrők + a lapozás) |
| GET | `/api/admin/v1/vessels/{id}` | egy hajó **szerkesztési** nézete (minden mező, minden nyelven, az eredettel) |
| PATCH | `/api/admin/v1/vessels/{id}` | a hajó mezőinek módosítása |
| PATCH | `/api/admin/v1/vessels/{id}/i18n` | a fordítható mezők módosítása (nyelvenként) |
| POST | `/api/admin/v1/vessels/{id}/certificates` | egy engedély hozzáadása |
| DELETE | `/api/admin/v1/vessels/{id}/certificates/{cert_id}` | egy engedély törlése |
| GET | `/api/admin/v1/vessels/{id}/origins` | a mezőnkénti eredet + a konfliktusok |
| POST | `/api/admin/v1/vessels/{id}/origins` | egy új eredet rögzítése (kézi adat) |

**A `PATCH` részleges módosítás** (a JSON Merge Patch szemantika) —
csak a megadott mezők változnak.

**A `PATCH` a `vessel_data_origin`-t is írja** — a `origin='editorial'`
sor az új értékkel, az `is_current=true`.

**A megvalósítási állapot:** a `PATCH /api/admin/v1/vessels/{id}` végpont
elkészült. A külön `vt_vessel_editor` szerepen, egy tranzakcióban írja a
szerkeszthető mezőket, a `vessel_data_origin` `editorial` sorát (a
bizalmi szint 1,00 → a szerkesztői javítás az AIS érték elé kerül, de az
AIS sor megmarad) és a titokmentes auditot. A szerkeszthető mezők: a
méretmezők, a műszaki mezők, a szöveges mezők és a **kapcsolatok**
(`operator_id`, `home_port_id`, `destination_port_id`) — a kapcsolatok
is ugyanazok a csoportok közül valók, amiket a
`just vessel-quality-report` vizsgál. Az azonosítók
(`mmsi`/`eni`/`imo`) nem szerkeszthetők: ezeket a kanonikus
`vessel_identifier` tábla tartja, és a `vessel` BEFORE UPDATE trigger
minden esetben felülírja őket. A válaszok: 204 a javításkor, 401 érvénytelen
sessionnel, 403 érvénytelen CSRF-tokennel vagy függőben lévő jelszócserével,
404 ismeretlen hajónál, 422 üres vagy érvénytelen mezőnél, 503 konfiguráció
vagy adatbázis-hiba esetén. A `PATCH /api/admin/v1/vessels/{id}/i18n` végpont is elkészült: egy
nyelven (`lang`) a `name` és a `description` mezőket írja, a `name.<lang>`
és `description.<lang>` eredetsorokkal (a nyelv a mezőnévben van, mert az
eredet tábla mezőnként egy sor). A `name` nem törölhető (a `NOT NULL`
miatt), a `description` igen; a magyar név a katalógus rendezési kulcsát
(`sort_name`) is frissíti. Az ismeretlen nyelv 422, az új nyelv név nélkül
422. A `GET /api/admin/v1/vessels/{id}` szerkesztői nézet is elkészült: a
szerkeszthető mezők aktuális értékei (a `fields` térkép a `PATCH` mezőneveit
használja, így nincs elveszett adat), a nyelvenkénti hivatalos nevek és
leírások, a hajóengedélyek, valamint a mezőnkénti eredet. Az olvasás nem
igényel CSRF-tokent, az írás igen. Az engedélyek írása is elkészült: a
`POST /api/admin/v1/vessels/{id}/certificates` engedélyt ad hozzá, a
`DELETE /api/admin/v1/vessels/{id}/certificates/{cert_id}` töröl egyet (a
törlés a `vessel_id`-vel is szűkít, mert a PostgreSQL-nek nincs
oszlopszintű DELETE joga). Az előnézet még nincs bekötve.

**Az eredet-rögzítés is elkészült:** a
`GET /api/admin/v1/vessels/{id}/origins` a hajó mezőnkénti eredeteit, a
konfliktusait (a `vessel_data_origin_conflicts` nézet) és a **jelölhető
forrásokat** adja vissza — a forrás a `data_source` **kódjával** jön
(`code`), hogy a szerkesztő a nevet lássa, ne az azonosítót. A
`POST /api/admin/v1/vessels/{id}/origins` egy mező eredetét rögzíti
(`field_name`, `origin`, `source_code`, `confidence`): a tárolt érték a
mező **aktuális értéke**, tehát az eredet mindig az érvényben lévő
értékre vonatkozik; az ismételt rögzítés ugyanabba a sorba ír (a
`(vessel_id, field_name, origin)` egyedi kulcs miatt). A válaszok: 204 a
rögzítéskor, 401/403/404/422/503 a többi végponthoz igazodva. Az
ismeretlen mező, az ismeretlen eredet és az ismeretlen forráskód 422.

### 3.2 A fordítások

| Method | Path | Leírás |
|---|---|---|
| GET | `/api/admin/v1/translations` | a **fordítási hiánylista** (a F-ADM-05) |
| GET | `/api/admin/v1/translations/{key}` | egy kulcs minden nyelven |
| PATCH | `/api/admin/v1/translations/{key}/{lang}` | egy fordítás módosítása (a `status` váltással) |
| POST | `/api/admin/v1/translations/{key}/{lang}/review` | a fordítás jóváhagyása (`status='published'`) |

**A megvalósítási állapot:** a hiánylista (`GET
/api/admin/v1/translation-gaps`) elkészült és szándékosan szöveg nélkül
ad metaadatot. A fordítások írása külön, szűk `vt_translation_editor`
szereppel készült el (a hiánylista-olvasó szándékosan nem látja a
szöveget): a `GET /api/admin/v1/translations/{key}/{lang}` egy fordítást
ad a státuszával, a `PATCH /api/admin/v1/translations/{key}/{lang}` a
szöveget és a `draft`/`review` státuszt írja (a `published` státusz
kizárólag a jóváhagyással érhető el), a
`POST /api/admin/v1/translations/{key}/{lang}/review` publikálja és
beírja a lektorálót. Minden írás auditált; az összetett elsődleges kulcs
miatt az `audit_log.entity_id` NULL, a kulcs és a nyelv az `after`
mezőben van. A hiánylista felületén a sorok szerkeszthetők: a
szerkesztő megnyitja a fordítást, elmenti vagy publikálja.

**A hiánylista lekérdezése** — a `content_key` × `language` mátrix
hiányzó cellái:

```sql
SELECT ck.key, ck.domain,
       array_agg(l.code ORDER BY l.code) FILTER (WHERE ct.content_key IS NULL)
           AS missing_langs
FROM content_key ck
CROSS JOIN language l
LEFT JOIN content_text ct
       ON ct.content_key = ck.key AND ct.lang = l.code
WHERE ct.content_key IS NULL OR ct.status <> 'published'
GROUP BY ck.key, ck.domain;
```

**A `status`** a publikálási munkafolyamat: `draft` → `review` →
`published`.

### 3.3 A visszajelzések (a F-ADM-04)

| Method | Path | Leírás |
|---|---|---|
| GET | `/api/admin/v1/feedback` | a visszajelzések listája (a `status` szűrővel) |
| GET | `/api/admin/v1/feedback/{id}` | egy visszajelzés (a kapcsolódó hajóval) |
| PATCH | `/api/admin/v1/feedback/{id}` | a státusz váltása (`accepted`/`rejected`) + a kezelő |

A két `GET` megvalósult: aktív, jelszócserére nem kötelezett editor-
vagy admin-session kell hozzájuk. A lista opcionális `status` szűrővel
és legfeljebb 100 elemes, csökkenő ID szerinti lapokkal kérhető;
`meta.total` nincs kiszámítva. A lapok között a beszúrás vagy státuszváltás
eltolhatja a találatokat; a külön lekérések nem alkotnak pillanatképet.
Az offset PostgreSQL `bigint`-határát meghaladó kérés 422-es választ kap.
A külön `FEEDBACK_READER_DATABASE_URL`
kapcsolat csak a `vt_feedback_reader` szereppel olvassa a szükséges
feedback-oszlopokat; hiányzó konfigurációnál 503 a válasz. A teljes
adminútvonal a hibákkal együtt `Cache-Control: no-store` fejlécet kap.
A törölt és eleve meg nem adott hajókapcsolat egyaránt `null`, az
észrevétel szövegét kizárólag szövegként szabad megjeleníteni.
A session ellenőrzése és a feedback olvasása külön
kapcsolaton történik, ezért a közben letiltott session már megkezdett
olvasása befejeződhet. A megfelelő TLS, proxy, CORS és adatvédelmi
naplózás üzemeltetési követelmény.

A `/szerkeszto/visszajelzesek/` oldalon lista, státuszszűrő,
lapozás és részlet érhető el; az új észrevételek részletén elfogadás és
elutasítás is indítható. Az oldal `noindex`, a kérések sessioncookie-t
használnak, nem gyorsítótárazhatók és nem küldenek Referert; az észrevétel
szövegként jelenik meg. A tervben szereplő React-sziget helyett a meglévő
projektmintát követő Astro és natív TypeScript valósítja meg a nézetet.
Az API a meglévő számos `id` és `vessel_id` mellett pontos szöveges
`id_text` és `vessel_id_text` mezőt is ad. A felület ezekkel dolgozik,
így a PostgreSQL pozitív bigint-tartományában a JavaScript kerekítése
nem módosítja az azonosítót. A részlet útvonalparamétere a generált
kliensben egész szám vagy szöveg lehet, a HTTP-útvonal továbbra is
decimális azonosítót vár; az érvénytelen és tartományon kívüli érték 422.
Az OpenAPI a szöveges ágon a felső bigint-határt leírásban adja meg;
azt a szerver külön ellenőrzi, nem a séma mintája.
Az API és a frontend ezen verzióit együtt kell telepíteni.
A bejelentkezés továbbra sem készült el. A
`PATCH` tölti ki a `handled_by` és `handled_at` mezőket; a jelenlegi
adatbázis-ellenőrzés a státusz és a `handled_at` összhangját követeli meg.

**A státuszkezelés:** a
`review_feedback` csak aktív, le nem járt, jelszócserére nem kötelezett
editor- vagy admin-sessionnel, `new` állapotból enged `accepted` vagy
`rejected` átmenetet. A felhasználósor és az észrevétel zárolása után újra
ellenőrzi a sessiont; a kezelőt, az időt és a kizárólag státuszt tartalmazó
auditot ugyanabban a tranzakcióban írja. Versengő döntés nem írja felül az
elsőt; audit- vagy commit-hibánál a státuszváltozás is visszagördül. A
tranzakció a `vt_feedback_private.review_feedback` SECURITY DEFINER
függvényben fut: külön NOLOGIN tulajdonosa a szükséges oszlopjogokat, külön
NOLOGIN hívója kizárólag a függvény végrehajtási jogát kapja. Az alkalmazás
a `create_feedback_review_engine` kapcsolaton tranzakciónként a hívó szerepet
veszi fel, és az eredményt csak commit után adja vissza. A DB-login nem lehet
superuser, táblatulajdonos vagy a függvény tulajdonosának tagja; nem lehet
más közvetlen vagy felvehető jogosultsága sem, amely ezt a határt megkerüli.
A széles meglévő `editor` és `admin` DB-szerep nem ilyen login.

A `PATCH` alapértelmezésben kikapcsolt; a `FEEDBACK_REVIEW_DATABASE_URL`
explicit beállítása kapcsolja be. Az URL `postgresql+asyncpg` legyen,
az összes többi alkalmazáskapcsolattól eltérő, kizárólag
`vt_feedback_review_caller` tagságú `LOGIN NOINHERIT` felhasználóval,
ADMIN OPTION nélkül. A rendszer a login és a felvett szerep tényleges
tábla-, oszlop-, szekvencia-, séma- és adatbázisjogait, tagságait, valamint
más elérhető SECURITY DEFINER függvényeket is ellenőrzi a tranzakcióban;
hibás konfiguráció, túlzott jog, SQL-naplózási vagy adatbázishiba esetén
503. Az ellenőrzés PostgreSQL 16 vagy újabb tagsági szemantikát igényel.
A séma, függvény és szerepek változtatását kizárólag megbízható DB-admin
végezheti, beleértve a más adatbázisokbeli jogosultságok ellenőrzését.

A kérés `{"decision":"accepted"}` vagy `{"decision":"rejected"}` és a
sessionhöz kötött `X-CSRF-Token` fejléc; sikere 204 üres válasszal.
Hiányzó, lejárt vagy visszavont session 401, hibás CSRF vagy kötelező
jelszócsere 403, nem létező feedback 404, korábban kezelt feedback 409,
hibás döntés vagy azonosító 422. Az azonosító pozitív PostgreSQL bigint.
A cookie hashét kizárólag a szerver számolja, és a DB-függvény újra
ellenőrzi; audit vagy commit hibájánál nincs sikeres válasz.

A felület minden döntés előtt friss, sessionhöz kötött CSRF-tokent kér;
a döntés közben mindkét gomb tiltott. A 204 és 409 választ követően a
részletet újra lekéri, és csak az ellenőrzött státuszt jeleníti meg.
Hálózati vagy egyéb bizonytalan hibánál az írást nem ismétli automatikusan:
új döntés csak sikeres, hitelesített részletlekérés után lehetséges, mert a
szerver már commitálhatott. Ez a lekérés önmagában nem bizonyítja, hogy az
elveszett válaszú írás a szerveren már befejeződött: az még a lekérés után is
commitálhat. Az első döntést a DB-tranzakció védi; egy későbbi döntés ezért
409-et is kaphat, amely után az oldal ismét lekéri az aktuális állapotot.
A későbbi nézetet nem módosíthatja régi válasz,
és folyamatban lévő döntésnél ugyanarra az elemre sem kínál új kezelést.
Ha a kezelővégpont nincs konfigurálva, az olvasás megmarad, az íráshiba
látható. A token és az észrevétel szövege nem kerül a konzolnaplóba;
az észrevétel kizárólag szövegként jelenik meg.

**Fordítási hiánylista API:** a `GET /api/admin/v1/translation-gaps`
aktív, jelszócserére nem kötelezett szerkesztőnek a CLI hiánylista
metaadatait adja, szöveg nélkül. Rendezés `key, lang`; `page` és
`per_page` (1–100, alapértelmezés 50), túl nagy offset 422.
Az offsetes oldalak külön kérések: közben változó adatoknál nem képeznek
közös pillanatképet. A válaszok és hibák `no-store`, hiányzó session 401,
jelszócsere 403, nem konfigurált vagy nem biztonságos kapcsolat 503.
A külön `TRANSLATION_READER_DATABASE_URL` alapból kikapcsolt; külön
`LOGIN NOINHERIT` felhasználó szükséges, kizárólag a
`vt_translation_gap_reader` szerep felvételének jogával. A kapcsolat
eredeti és felvett szerepének effektív jogait minden lekérés ellenőrzi;
PostgreSQL 16 vagy újabb tagsági szemantika kell. A `0020` owner szerep
szöveget olvashat, ezért azt alkalmazáslogin nem kaphatja meg. A nézet,
szerepek, grantok és más adatbázisok adminisztrációja megbízható DB-admin
határ; a PostgreSQL/proxy/driver naplóinak titokvédelme és az éles
konfiguráció külön release-kapu. A magyar, noindex
`/szerkeszto/forditasok/` nézet a generált klienssel, credential include,
no-store és no-referrer kéréssel oldalanként legfeljebb 50 metaadatsort
jelenít meg. A kulcs, domain és nyelvek is szövegként kerülnek a DOM-ba,
adat nem kerül konzolnaplóba. Betöltés, üres oldal, 401/403/503 és egyéb
hibák külön jelzést kapnak; új kérés abortálja a régit, késői válasz nem
módosíthat új nézetet. Oldalelhagyáskor a metaadatok törlődnek, bfcache-ből
visszatérve új lekérés történik. Ez csak a `content_key`/`content_text`
hiánylista, nem referencia-fordítások teljes szerkesztése. Login opt-in;
az időbélyeg és lektorjelölés nem igazol tartalmi elavulást vagy minőséget.

A `0017` migráció superusert igényel, és megszakad, ha a szerepeknek
előzetes tagságuk, szerepkörbeállításuk, veszélyes tulajdonuk vagy táblajoguk, írható sémájuk,
veszélyes alapértelmezett ACL-jük vagy elérhető más SECURITY DEFINER
függvényük van, illetve ha a védett séma már létezik. A létrehozás és a
PUBLIC-végrehajtás visszavonása egy tranzakció. A DB-szerepek klaszterszintűek:
az üzemeltetőnek a más adatbázisokban meglévő jogokat és a későbbi
grantokat is külön ellenőriznie kell. Downgrade előtt az íróforgalmat meg
kell állítani, a futó tranzakciókat befejeztetni és a szereptagságokat
visszavonni. A migráció a szerepeket megtartja; újraalkalmazás után a
szükséges hívói tagságot külön kell kiosztani. A tulajdonos, séma,
függvény, adattáblák és triggerjeik adminisztrációja megbízható határ.

A sessionhash bearer-titok: kiszivárgása és DB-hívói jog együtt másik
session nevében is használható. A rejtett SQLAlchemy-paraméterek és az
alkalmazás általános hibaüzenetei nem védik a PostgreSQL-, proxy- és
driveroldali naplókat; ezek paramétervédelme, a TLS, a telepítés és a
megfelelő hozzáférés-korlátozás továbbra is üzemeltetési release-kapu.
Futó művelet alatt SQL DEBUG-naplózás nem kapcsolható be. Bejelentkezés
és biztonságos éles telepítés nélkül ez nem kész munkafolyamat.
A lezárt észrevételek módosításának vagy újranyitásának üzleti szabálya
továbbra is nyitott.

A megvalósított publikus `POST /api/v1/feedback` kötelező `vessel_id`
mezője meglévő hajó azonosítója vagy explicit `null`. Az utóbbi a
kereső üres találati állapotából küldött, még nem azonosított hajóra
vonatkozó észrevételt támogatja. A `body` szabad szöveg, a `subject`
és a `category` külön mezők. Hajó törlésekor a kapcsolat `null` lesz,
ezért az ilyen visszajelzés kezelésekor az eredeti kapcsolat nem állítható
helyre pusztán ebből a mezőből.

### 3.4 Az üzemeltetői önbevallás (a F-ADM-08)

| Method | Path | Leírás |
|---|---|---|
| GET | `/api/admin/v1/claims` | a beérkezett kérelmek listája |
| GET | `/api/admin/v1/claims/{id}` | egy kérelem (az AIS-rekorddal együtt) |
| POST | `/api/admin/v1/claims/{id}/approve` | a jóváhagyás (a `vessel_data_origin` írása) |
| POST | `/api/admin/v1/claims/{id}/reject` | az elutasítás (indoklással) |

**A kérelem** a `feedback` táblában van (`category='data_correction'`,
`status='new'`) — **külön `claims` tábla nincs** a 02-es sémában.

**A jóváhagyás mechanizmusa:**

```python
def approve_claim(claim_id: int, user: AppUser, values: dict) -> None:
    """A kérelm elfogadása: a `vessel_data_origin` új sora
    `origin='operator_claimed'` értékkel, a `vessel` oszlopok
    frissítésével."""
    claim = db.fetchone("SELECT * FROM feedback WHERE id = :i", {"i": claim_id})
    vessel_id = claim["vessel_id"]
    for field_name, value in values.items():
        # a kanonikus értek a vessel-en
        db.execute(
            f"UPDATE vessel SET {field_name} = :v WHERE id = :id",
            {"v": value, "id": vessel_id},
        )
        # az eredet nyilvántartása (a konfliktus megőrzésével)
        db.execute(
            "INSERT INTO vessel_data_origin "
            "(vessel_id, field_name, origin, value_snapshot, source_id, "
            " observed_at, confidence, is_current) "
            "VALUES (:vid, :f, 'operator_claimed', :v, :src, now(), 0.8, true) "
            "ON CONFLICT (vessel_id, field_name, origin) "
            "WHERE is_current DO UPDATE SET value_snapshot = :v, "
            "observed_at = now(), confidence = 0.8",
            {"vid": vessel_id, "f": field_name, "v": str(value),
             "src": claim.get("source_id")},
        )
```

**A `ON CONFLICT` a partial unique indexre mutat** (a 02-es terv
§5.3: `vessel_data_origin_active_uniq`) — ez a `WHERE is_current`
predikátummal definiált index, és a Postgres támogatja az ilyen
`ON CONFLICT ... WHERE` klauzulát.

**A konfliktus megmarad**: az AIS `origin='ais'` sora **érintetlen**,
az üzemeltetői állítás `origin='operator_claimed'` új sor. A
`vessel_data_origin_conflicts` nézet mindkettőt mutatja (a
F-ADM-09).

### 3.5 A konfliktuskezelés (a F-ADM-09)

| Method | Path | Leírás |
|---|---|---|
| GET | `/api/admin/v1/conflicts` | az összes konfliktus (a mezőnkénti eredet alapján) |
| POST | `/api/admin/v1/conflicts/{vessel_id}/{field}` | a **szerkesztő döntése** |

**A döntés három lehetősége:**

| A döntés | A hatás |
|---|---|
| **Az AIS értéke az igaz** | az `operator_claimed` sor `is_current=false` |
| **Az üzemeltetői állítás az igaz** | a `vessel` oszlop az üzemeltetői érték; az AIS sor is `is_current=false` (de a `value_snapshot` megmarad) |
| **Mindkettő igaz** (eltérő, de egyaránt érvényes) | mindkettő `is_current=true`; a UI **mindkettőt mutatja** |

**A `value_snapshot` megmarad** — a történet nem vész el (a 02-es
terv §5.3).

### 3.6 A tömeges import (a F-ADM-07)

**Terv, nem működő endpointok:** jelenleg csak az alábbi önálló,
DB-írás nélküli elővalidátor készült el. A HTTP/offline munkafolyamat,
az engedélyezés és a commit még nyitott.

| Method | Path | Leírás |
|---|---|---|
| POST | `/api/admin/v1/imports` | egy CSV feltöltése (a validáció előnézete) |
| GET | `/api/admin/v1/imports/{id}` | az import állapota (a hibák sorával) |
| POST | `/api/admin/v1/imports/{id}/commit` | az import véglegesítése |
| DELETE | `/api/admin/v1/imports/{id}` | az import eldobása (a validáció előnézete) |

**Az import két lépéses** — a **validálás** (a hibák listája, a
félbehagyás nélkül) és a **commit** (a tényleges írás).

**A CSV formátum (a minimum):**

```csv
eni,name,hajotipus_code,operator_legal_name,length_m,beam_m,draught_max_m
12345678,TESZTHAJO,INLAND_CARGO,Example Kft,110.0,11.5,6.2
```

**A tervezett validáció során:**
- egy ENI több CSV-rekordban, vagy több hajóhoz kapcsolódó/inkonzisztens
  DB-azonosító → ütközés; nincs automatikus felülírás
- az ENI **hiányzik** → hiba (a hajószám önmagában nem elég az
  azonosításhoz — a Duna-katalógusban az ENI kötelező)
- a `hajotipus_code` **nem létezik** a `vessel_type`-ban → hiba
- a `length_m` **nem szám** vagy negatív → hiba
- egyetlen konzisztens, az ENI-hez tartozó meglévő `vessel` →
  frissítési jelölt; jóváhagyás és azonosítóellenőrzés szükséges

**Az import a `vessel_service_period`/`vessel_ownership` érintése nélkül**
— az import a statikus adatokat tölti be, a történetet nem módosítja.

**A tervezett CSV feldolgozása a `job_run` táblába írna** (a `job_name =
'import-csv'`) — a hosszú importok nyomon követhetők.

**A 10 000 soros limit** — a memória és a futásidő korlátja. Felette
a felhasználó fel kell bontja a fájlt.

#### Önálló CSV-elővalidátor (megvalósult, nem import)

```sh
python scripts/validate_vessel_csv.py hajok.csv
```

A macOS/Linux CLI kizárólag helyi, reguláris UTF-8 fájlt olvas (UTF-8 BOM
megengedett), DB-kapcsolat és írás nélkül; `job_run`/audit sort sem ír.
A stdout egy JSON-objektum: `scope=structural_value_prevalidation_only`,
`status`, `records_checked`, rendezett `errors`, `pending_checks`.
Siker esetén a `status=prevalidation_passed` **nem** megbízhatósági,
importálhatósági vagy teljes dry-run igazolás.

Az exit code **0** a strukturális/érték-elővalidáció hibamentessége,
**1** az elutasítás (üres fájl/fejléc utáni nulla rekord is),
**2** a fájlmegnyitási/olvasási vagy CLI-használati hiba.
A fájlhibák is strukturált JSON-t adnak; hibás CLI-argumentumoknál
az argparse használati üzenete kerül stderrre.
Az eredmény nem tartalmaz fájlnevet, nyers cellát vagy normalizált adatot.
Az `errors` mezői: `record_index`, `field`, `code`; a fejléc indexe 0,
az adatrekordoké 1-től indul, fájlszintű hibánál az index `null`,
nem mezőspecifikus hibánál a `field` is `null`.

A fejléc **pontosan a fenti hét oszlop a megadott sorrendben**;
extra, hiányzó, ismételt vagy átrendezett oszlop elutasított.
Vessző az elválasztó, dupla idézőjel az idézés, `""` az escape;
LF/CRLF/CR és idézett sortörés támogatott. Hibás UTF-8, idézés,
rekordszerkezet és NUL cellakarakter explicit hibát ad.
A név és típuskód nem lehet whitespace-only; a típuskód létezését
nem ellenőrzi. Az ENI környező whitespace eltávolítása után nyolc ASCII
számjegy, nem `00000000`; a vezető nulla megmarad az egyezésvizsgálatban.
Minden ismételt ENI összes előfordulását jelzi, strukturálisan hibás,
de felismerhető ENI-oszlopú rekord esetén is, ha a fájl előzetes
lexikai és méretellenőrzése sikerült. Egy rekord legfeljebb 128 oszlopot
tartalmazhat; e határ felett a feldolgozás `column_limit` hibával korán
leáll, hogy a hibás sor se foglalhasson korlátlan memóriát. A ténylegesen
elfogadott oszlopszám továbbra is pontosan hét.

A méretek opcionálisak, környező whitespace nélkül értelmezett,
véges nemnegatív decimális értékek: csak számjegyek, opcionálisan pont
és 1–2 tizedesjegy. Előjel, exponens, NaN/Infinity és automatikus
kerekítés nem megengedett. Maximumok a tárolási típus szerint:
`length_m=9999.99`, `beam_m=999.99`, `draught_max_m=99.99`.
Üres opcionális cella nem törlési utasítás.

Korlátok: **20 MB = 20 000 000 nyers bájt** (BOM-mal együtt),
**10 000 logikai adatrekord** fejléc nélkül, **4096 dekódolt karakter
cellánként** (idézésjelölők nélkül). Az üres/hibás rekord is számít;
az idézett cella sortörése nem külön rekord. A §7.2 korábbi 50 000-es
tervjavaslata ellentmondott a §3.6 10 000-es határának; az elővalidátor
a szigorúbb 10 000-et követi, a 20 MB-os fájlméretet megtartva.
Limit- vagy lexikai hiba a teljes bemenet elutasítása, nem csonkolt siker;
a bájtlimitnél legfeljebb 20 000 001 bájtot olvas. A korlátos bemenetet
memóriában vizsgálja, nem DB-batch-import. Először teljes lexikai
ellenőrzés fut; annak hibájánál `records_checked=0`, akkor is, ha
a hibajelzés későbbi rekordra mutat.

Hátravan a DB-/aktív és történeti azonosítóütközés, referenciakód,
operátorfeloldás, névnyelv, mező-/azonosítóeredet, audit,
engedélyezés és szerkesztői jóváhagyás. Ezeket a CLI nem találgatja.
A meglévő ENI csak frissítési jelölt, nem automatikus felülírás;
a DB egyedi indexei és kanonikus `vessel_identifier` tárolója miatt a
„duplikált ENI” nem azonos egyetlen konzisztens meglévő hajóval.
A Q7 azonosítótábla-kizárását, az editorial mezőeredet és az azonosító
eltérő origin-készletét, valamint a történetmegőrzést a tényleges
import előtt rendezni kell. A `job_run` nem helyettesíti az aktorhoz
kötött, tranzakciós auditot. A HTTP/offline terveltérés sem lezárt.

---

## 4. A felület képernyői

### 4.1 A képernyők

| Képernyő | Útvonal | A F-ADM |
|---|---|---|
| **A hajólista** | `/szerkeszto/hajok` | F-ADM-01 |
| **A hajó szerkesztése** | `/szerkeszto/hajok/{id}` | F-ADM-01, F-ADM-02, F-ADM-03 |
| **A konfliktusok** | `/szerkeszto/konfliktusok` | F-ADM-09 |
| **A kérelmek** | `/szerkeszto/keresek` | F-ADM-08 |
| **A visszajelzések** | `/szerkeszto/visszajelzesek` | F-ADM-04 |
| **A fordítások** | `/szerkeszto/forditasok` | F-ADM-05 |
| Képernyő | Útvonal | A F-ADM |
|---|---|---|
| **A hajólista** | `/szerkeszto/hajok` | F-ADM-01 |
| **A hajó szerkesztése** | `/szerkeszto/hajok/{id}` | F-ADM-01, F-ADM-02, F-ADM-03 |
| **A konfliktusok** | `/szerkeszto/konfliktusok` | F-ADM-09 |
| **A kérelmek** | `/szerkeszto/keresek` | F-ADM-08 |
| **A visszajelzések** | `/szerkeszto/visszajelzesek` | F-ADM-04 |
| **A fordítások** | `/szerkeszto/forditasok` | F-ADM-05 |
| **Az import** | `/szerkeszto/import` | F-ADM-07 |
| **Az AIS-import** | `/szerkeszto/import/ais` | F-ADM-07 |
| **A fordítási hiánylista** | `/szerkeszto/forditasok/hianyok` | F-NF-16 |
| **Az előnézet** | `/szerkeszto/elonezet/hajok/{id}` | F-ADM-06 |

**Az AIS-import (a `bori` reviewer B-C-4 findingje)** — **a szerkesztő
nem üres lappal indul**:

**A mérési adat** (a `bud01` vevő) SQLite-ban van
(`ais_message`, `ais_position`, `ais_static`, `ais_state`) → **a
szerkesztő közvetlenül olvassa**:

```
/szerkeszto/import/ais
  Forrás:  db/fixtures/ais/manifest.json   (vagy a Pi ais.db)
  Talált hajók: 78  (a MMSI-k alapján)
  Névvel azonosított: 76
  ENI-vel azonosított: 1
  Importálható: 78        [Importálás]
```

**A leképezés** (a `02` – DDL-terv §5.3 alapján):

| Az AIS-adat | A `vessel` / `vessel_i18n` / `vessel_identifier` |
|---|---|
| a `mmsi` | a `vessel_identifier` (`identifier_type='mmsi'`) |
| a `callsign` (a `ais_static`-ból) | a `vessel_identifier` (`identifier_type='callsign'`) |
| a `name` (a `ais_static`-ból) | a `vessel_i18n.name` (`lang='en'`, a hivatalos latin név) |
| a `ship_type` (a `ais_static`-ból) | a `vessel_type` (az UNECE-kód → a `vessel_type` seed) |
| a `length`/`width`/`draught` | a `vessel.length_m` / `width_m` / `draught_max_m` (`origin='ais'`) |
| a `imo` | a `vessel_identifier` (`identifier_type='imo'`) |
| a `destination` (a `ais_static`-ból) | a `vessel.destination` |
| a `eta` (a `ais_static`-ból) | a `vessel.eta` |

**Az `origin` mindig `'ais'`** → a F-ADM-03 szerint a forrás **rögzített**,
a `vessel_data_origin` pedig az AIS-szal → **a konfliktus a kézzel
módosításkor keletkezik** (lásd a B-H-4 blokk).

**A fordítási hiánylista (a `prof` reviewer M-5 findingje)** — a
`/szerkeszto/forditasok/hianyok` képernyő **a `content_key` × a
hiányzó `lang` szerint** listázza a `published` státuszú, de **lefordítatlan**
szövegeket → **ez méri a F-NF-16-ot (a 100% átnézett fordítás)**.

**A hajólista és a hajószerkesztő képernyő:** a `/szerkeszto/hajok/`
oldal a **nyilvános katalógust** böngészi (a vízterület, a kereső és a
lapozás szűrői) → **a katalógus adatai nyilvánosak, a szerkesztéshez
kell a munkamenet** → **a kiválasztott hajó szerkesztő panelje ugyanazon
az oldalon nyílik** (nem a terv `/szerkeszto/hajok/{id}` útvonalán, mert
a `web` statikus build → **a dinamikus azonosító a panelben van**). A
panel a mezőket, a nyelvenkénti neveket, az engedélyeket és a
mezőnkénti eredetet mutatja, és a szerkesztői végpontokkal ment.

**A megvalósítási állapot (az üzemeltetői önbevallás):** a kérelem a
`feedback` táblában van (`category='data_correction'`, `status='new'`, a
`feedback_claims_idx` index éppen ezt fedi) → **a `GET
/api/admin/v1/claims` a nyitott kérelmeket listázza, a `GET
/api/admin/v1/claims/{id}` a hajó aktuális értékeivel és az eredetekkel
együtt adja a kérelmet** → **a `POST /api/admin/v1/claims/{id}/approve` a
kérelemben megadott mezőket írja a hajóra, az `operator_claimed` eredetsorral
rögzíti (az AIS érték megmarad), a kérelmet elfogadottra zárja és auditálja**
→ **a `POST /api/admin/v1/claims/{id}/reject` indoklással zárja le a
kérelmet**. A jóváhagyandó mezők a szerkeszthető mezők (a `06` §3.1 szerint);
az indoklás kötelező. A `/szerkeszto/keresek/` oldal a listát, a részletet és
a jóváhagyási űrlapot mutatja.

**Az előnézet (a F-ADM-06) — a megvalósítási állapot:** a `06` §4.3
szerver-memóriás `preview_state`-et javasol, de a `web` statikus build →
**a megoldás a szerkesztői panelen van: a mentés előtti változások listája**
(a mező, a tárolt érték, az új érték) → **a nyilvános oldal érintetlen
marad, és nincs szükség szerveroldali állapotra**.

**A konfliktuskezelés (a F-ADM-09) — a megvalósítási állapot:** a
`GET /api/admin/v1/conflicts` a konfliktusos mezőket listázza (a
`vessel_data_origin_conflicts` nézet alapján) a forrás értékével együtt, a
`POST /api/admin/v1/conflicts/{vessel_id}/{field}` pedig a szerkesztő
döntését rögzíti: az AIS értéke az igaz → a szerkesztői sor archiválódik; az
üzemeltetői állítás az igaz → a `vessel` oszlop az üzemeltetői értéket kapja
és az AIS sor archiválódik; mindkettő igaz → mindkettő aktuális marad. A
`value_snapshot` megmarad, a döntés auditált. A `/szerkeszto/konfliktusok/`
oldal a listát és a három döntési gombot mutatja.

**A konfliktusok képernyő — a valós forrás (a `bori` reviewer B-H-4
findingje):**

> **R1-ben a képernyő üres** — a hajóadatok **egyetlen forrásból**
> (az AIS-ből) jönnek → **nincs konfliktus**.
>
> **A konfliktus akkor keletkezik, amikor a szerkesztő kézzel
> felülírja az AIS-adatot** → a `vessel_data_origin.value_snapshot`
> az AIS értékét tartja meg, az `is_current` az új, szerkesztett értéket
> jelöli → **a konfliktus képernyő az ilyen eltéréseket mutatja**
> (a `02` – DDL-terv §6.3 `vessel_data_origin_conflicts` nézete).
>
> **Ez a F-ADM-09 valós értelmezése** — nem a két forrás közötti
> eredeti ellentérés, hanem **a szerkesztői felülírás**.

| **Az előnézet** | `/szerkeszto/elonezet/hajok/{id}` | F-ADM-06 |

### 4.2 A hajó szerkesztő képernyője

**A képernyő három hasábra oszlik:**

```
┌─────────────────────────────────────────────────────────────────┐
│ ← Vissza  TESZTHAJO (ENI 12345678)     [Előnézet] [Mentés]     │
├──────────────────┬────────────────────────┬─────────────────────┤
│ A MEZŐK          │ A FORDÍTÁSOK           │ AZ EREDET           │
│                  │                        │                     │
│ Típus  [INLAND…]│ 🇭🇺 Név    [TESZTHAJO ] │ Hossz               │
│ Hossz  [110,0 ] │ 🇩🇪 Name    [TESTFRACH…] │  AIS · 11-15        │
│ Szélesség [11,5]│ 🇬🇧 Name    [TEST CARG…] │  Üzemeltető · 11-02 │
│ Merülés  [6,2 ] │                        │  ⚠ ellentérés        │
│ Üzemeltető [Kft]│ Leírás                  │                     │
│ Célállomás [—]  │ [szövegszerkesztő]     │ Bizonyosság:         │
│                  │                        │  AIS-azonosított    │
└──────────────────┴────────────────────────┴─────────────────────┘
```


**A „Célállomás" mező (a `bori` reviewer B-C-3 findingje)** — a
`vessel.destination` oszlopba ír:

| A mező | A forrás | A megjegyzés |
|---|---|---|
| **a célállomás** | a `vessel.destination` | a mérésben **100%-ban üres** (a `04` – parser-terv szerint a FI 10-ből jönne) → **a szerkesztő kézzel adja meg** |

> **Miért kell:** a fuvarozók legfontosabb kérdése a célállomás
> (a funkcióleírás US-04-je: *„a folyamatban lévő útját és várható
> érkezését akarom látni"*). **Ha nincs a mező, a felhasználó soha nem
> látja.**
>
> **A `03` – API-terv `VesselDetail`-je** a `destination` mezőt
> tartalmazza → **a `05` – frontend-terv §8.1 blokk-listájában a
> „Üzemeltető blokk" mellett új blokk: „Utazási adatok"** (a
> célállomás, az indulási idő, az `eta` — ha van).

**A „Mentés" gomb** a `PATCH`-et küldi — **csak a módosított mezőkkel**
(a diff alapján).

**A „Mentés" a módosítás előtt megmutatja, mi fog változni** — egy
megerősítő dialógus:

```
Módosítások (2):
  Hossz: 110,0 m → 112,5 m
  Üzemeltető: Example Kft → Example Shipping Zrt.
  Forrás: editorial (a szerkesztő)
```

**Ez a F-ADM-03 követelménye** („*forrás- és bizonyítékmező minden
kézzel módosított adathoz*") — a felület a bizonyítékot **a
módosításkor** rögzíti, nem utólag.

### 4.3 Az előnézet (a F-ADM-06)

**Az előnézet a valódi hajóoldalt mutatja** — mindhárom nyelven.

**A megoldás: az `?preview=1` query paraméter** a publikus oldalon:

```
/hu/hajos/test-hajo?preview=1&token=<egyszeri token>
```

**A token** a szerkesztő sessionjéből származó **egyszeri, rövid
életű** érték (a `preview_token` a `job_run`-nál? — nem: egy külön
tábla kellene). **A legegyszerűbb: a session cookie maga** — a
`web` a `?preview=1`-lel a szerkesztői sessionnel rendelkező látogató
nek mutatja az **el nem mentett** változásokat.

**Az el nem mentett változások átadása:** a `web` a szerkesztői
képernyő state-jét a sessionben tárolja (egy `preview_state` a
`job_run`-ban? — a `app_user` táblához egy `jsonb` oszlop kellene).

**A javasolt megoldás:** a `preview_state` **a `web` szerver
memóriájában** (a session cookie azonosítójához kötve) — a 2 GB-os
VPS-en ez néhány MB, és a state **nincs perzisztens** (ez rendben
van: az előnézet átmeneti).

**Az előnézet a mentett állapotot mutatja** (a DB-ből), **plusz** az
el nem mentett mezőket (a memóriából) — a kettő összevonva.

### 4.4 A fordítási hiánylista (a F-ADM-05)

**A hiánylista nézete:**

| Kulcs | Domain | hu | de | en | Állapot |
|---|---|---|---|---|---|
| `vessel.type.dry_cargo` | vessel | ✅ | ✅ | ❌ | 1 hiányzik |
| `map.legend.locks` | ui | ✅ | ❌ | ✅ | 1 hiányzik |
| `notice.water_level.restriction` | content | ✅ | ✅ | ✅ | **elavult** (a hu 2026-06-01 óta) |

**Lehetséges elavulás jelzése:** ha a `content_key.source_lang` fordításának
`content_text.updated_at` értéke újabb a célfordításénál, a CLI-riport
`source_newer` jelzést ad. Ez nem bizonyít tartalmi elavulást: a séma az
időbélyeget nem tartja automatikusan karban, és státuszváltás is módosíthatja.
Hiányzó forrás vagy cél és a forrásnyelv esetén a jelzés `null`.

**A szűrés:** a hiányzó / az elavult / a `status='draft'` /
a `status='review'` — mindegyikre külön fül.

---

## 5. A kliensoldali architektúra

### 5.1 A React-sziget

**A szerkesztői felület **egyetlen nagy React-sziget** — a formok
állapota, a diff, az előnézet.

```
/szerkeszto/hajok/[id].astro
  └── <VesselEditor client:load vesselId={id} />
        ├── <FieldPanel />         ← a mezők (a diff kiemeléssel)
        ├── <TranslationPanel />   ← a fordítások
        ├── <OriginPanel />        ← az eredet + a konfliktusok
        └── <SaveBar />            ← a mentés + a megerősítés
```

**A `client:load`** — a szerkesztői felületnek **azonnal** működnie
kell (a `client:idle` itt túl lassú lenne).

### 5.2 Az állapotkezelés

**Nincs külső state-könyvtár** (a Redux/Zustand overkill) — a React
beépített `useState`/`useReducer` + egy `useReducer` a formhoz.

```tsx
type EditorState = {
  // az eredeti értekek (a diff alapja)
  original: VesselEditorData;
  // a módosítások (a mezőnkénti)
  changes: Record<string, { value: unknown; lang?: string }>;
  // az el nem mentett fordítások
  translations: Record<string, Partial<Record<Lang, string>>>;
};
```

**A diff** a `changes` kulcsokból — nincs külön diff-könyvtár.

### 5.3 A mentés

```tsx
async function save() {
  // a diff -> a PATCH payload
  const patch = buildPatch(state.changes);
  const res = await fetch(`/api/admin/v1/vessels/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(patch),
  });
  if (!res.ok) { showError(res); return; }
  // a friss adat vissza a state-be
  setState({ original: await res.json(), changes: {} });
}
```

**A `buildPatch`** a `changes` kulcsokat csoportosítja:
- a nem nyelvfüggő mezők → `/vessels/{id}`
- a nyelvfüggő mezők → `/vessels/{id}/i18n` (a `lang` szerint)

---

## 6. A hibakezelés és a jogosultság

| A hiba | A felület válasza |
|---|---|
| A session lejárt (401) | átirányítás a `/szerkeszto/bejelentkezes`-re |
| Nincs jogosultság (403) | „Nincs jogosultságod ehhez a művelethez" — a gomb letiltva |
| A `validation-error` (422) | a mező alatt, a hiba szövegével |
| Az `optimistic locking` konfliktus (409) | „Valaki közben módosította ezt a hajót" + az új adatok betöltése + a diff újra |
| A hálózati hiba | a mentés gomb újrapróbálható, a változások megmaradnak |

**Az optimista zárolás:** a `PATCH` a `updated_at`-et is elküldi —
ha a DB-ben más, `409`-et kap. A `vessel.updated_at` a 02-es terv
triggerével karbantartott.

---

## 7. A teljesítmény

| Művelet | Cél |
|---|---|
| A hajólista betöltése (100 hajó) | < 800 ms |
| Egy hajó betöltése (minden nyelvvel, az eredettel) | < 500 ms |
| A mentés | < 800 ms |
| Az import validálása (1000 sor) | < 10 s |
| Az import commitja (1000 sor) | < 30 s |

**Az import** a leglassabb — **a batch beszúrás** kötelező (a
soronkénti `INSERT` 1000 sorra > 10 másodperc). A `psycopg` +
`executemany` vagy a `COPY` a megoldás.

**A tömeges import limitje (a `bori` reviewer B-H-3 és a `prof`
reviewer M-10 findingje):**

Az alábbi feldolgozási mód és batchméret továbbra is terv; a ténylegesen
elkészült offline elővalidátor korlátait és működését lásd a §3.6-ban.

| A limit | Az érték | Miért |
|---|---|---|
| **a sorok száma** | **10 000 rekord** | a §3.6 szigorúbb korlátja; a korábbi 50 000-es javaslat nem irányadó az elővalidátorban |
| **a fájlméret** | **20 MB** | a 2 GB-os VPS (a `09` – üzemeltetés-terv §8.1) |
| **a feldolgozás** | **a szerveroldalon, batchenként** (2 000 sor/batch) | **nem** a böngésző memóriájában |

**A korábbi HTTP-tervben** a böngésző csak a fájlt küldi el (`multipart/form-data`) → **a
validáció és a beszúrás a szerveren történik** → **a `09` §8.3
szerint a `statement_timeout` (5 s) **batchre** vonatkozik, nem a
teljes importra.

**Az AIS-import (a `04` – parser-terv §9 alapján)** a `COPY`-t használja
→ **egy külön út**, a JSON-formátum limitje nem érvényes rá.

---

## 8. A nyitott kérdések

| # | Kérdés | Alapértelmezés | Állapot |
|---|---|---|---|
| Q1 | A `feedback` kapjon `vessel_id` oszlopot? | **igen** — a F-DET-11 a konkrét hajó hibájára vonatkozik; a módosítás a 02-es tervhez | **a 02-es tervben javítandó** |
| Q2 | A `feedback` kapjon `subject` oszlopot (a `category` helyett)? | **igen** — a `category` a visszajelzés *típusa* (a F-ADM-08 a claim), a `subject` a *tárgya* | nyitva |
| Q3 | Az előnézet hogyan adja át az el nem mentett változásokat? | **a `web` memóriájában**, a sessionhöz kötve (nem perzisztens) | **lezárva** |
| Q4 | A tömeges import a `vessel_alias`-t is kezelje? | **nem** — az import a statikus adatokat tölti be | nyitva |
| Q5 | A kérelmek (`claims`) külön táblát kapjanak? | **nem** — a `feedback` táblában van (`category='data_correction'`) | nyitva |
| Q6 | A szerkesztői felület a saját nyelvén működjön, vagy mindhármon egyszerre? | **mindhármon egyszerre** (a forrás + a fordítás) | **lezárva** |
| Q7 | A CSV import a `position`/`vessel_identifier` adatait is kezelje? | **nem** — az import a statikus vessel-adatokra vonatkozik | nyitva |
| Q8 | **Milyen DB-szerepkörrel olvassa a `session`-t?** | a csak olvasó `vt_session_reader`; a `public_api` nem olvashatja az `app_user`-t | **lezárva** (§2.1a); a külön írási jogosultság tervezése még nyitott |
| Q9 | **A több eszközös munkát hogyan?** | **R1-ben egy session** (a `02` v1.5 sémája egy `session_token_hash` oszlop) → a második belépés kiléptezi az elsőt | **lezárva** (a `prof` reviewer H-3 findingje — a §2.1b; a több eszközös munka a `session_token_hash` → `app_user_session` átalakítás, **R2**) |
| Q10 | **A célállomás mező a szerkesztőben?** | **igen** — a `vessel.destination` (a mérésben 100%-ban üres) | **lezárva** (a `bori` reviewer B-C-3 findingje — a §4.2) |

**A sorozat állapota** — a terv-sorozat táblázata a
[`README.md`](README.md)-ben (a `docs/megvalosulas/README.md`) → **a
státusz egy helyen legyen** (a `prof` reviewer L-3 findingje).

---

*Ez a terv a `docs/megvalósulas/` sorozat hatodik darabja. Következik: 07 –
CI/CD és környezetek.*
