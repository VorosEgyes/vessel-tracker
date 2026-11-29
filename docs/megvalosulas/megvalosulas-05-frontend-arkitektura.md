# Implementációs terv – 05: frontend-arkitektúra

**Verzió:** 0.3 (review utáni terv, a jelenlegi implementáció állapotával kiegészítve)
**Dátum:** 2026-11-19
**Kapcsolódó dokumentumok:**
[`../../README.md`](../../README.md) (adatbázis-terv v1.3) ·
[`megvalosulas-01-stack-es-struktura.md`](megvalosulas-01-stack-es-struktura.md) (stack + struktúra) ·
[`megvalosulas-02-adatbazis-ddl.md`](megvalosulas-02-adatbazis-ddl.md) (a séma) ·
[`megvalosulas-03-api-specifikacio.md`](megvalosulas-03-api-specifikacio.md) (az API, amit ez hív) ·
[`../../docs/funkcio-leiras.md`](../../docs/funkcio-leiras.md) ·
[`../../docs/release-terv.md`](../../docs/release-terv.md) ·
[`README.md`](README.md) (a terv-sorozat tagjai)

**Projekt:** `vessel-tracker` — a hajókövető a Dunán és a Balatonon.

> A dokumentum a repóban a `docs/megvalosulas/05-frontend-arkitektura.md`
> útvonalon van — a relatív linkek ehhez képest számolnak.

> **Megvalósítási állapot (2026-11-27):** az alábbi terv nagy része
> továbbra is célállapot, nem kész funkció. A jóváhagyott első változat
> statikus, buildkor API-ból betöltött katalógust és böngészőből indított,
> élő API-s keresést, típus-, üzemeltető-, állapot-, mozgás-, hazai vízterület-
> és tárolt bizonyossági szűrést, rendezést és
> lapozást használ. A bizonyosság szűrése a tárolt érték alapján történik,
> amely eltérhet a megjelenített számított értéktől.
> A „mozgás nem igazolt” választás a hiányzó vagy elavult AIS-adatot nem
> állítja bizonyított álló helyzetnek.
> A Duna-oldal hazai folyószakaszt, a Balaton-oldal hazai medencét kínál;
> a választék buildkor az adott vízterület referenciaadataiból készül.
> A katalógus és az adatlap fejlécében külön globális név- és pontos
> azonosítókereső is van; találati oldala az aktuális területen keres,
> legfeljebb 100 találatot jelenít meg, és nem indexelendő.
> A katalógus és a kereső a hajónév tényleges API-beli nyelvét jelzi,
> akkor is, ha az nem támogatott oldalnyelv; az ismeretlen törzsnév
> nyelvét nem találja ki. Adatlaplink csak támogatott névnyelvhez készül.
> Hat katalógusoldal készült
> (`hu`/`en`/`de` × `duna`/`balaton`), valamint egy választó kezdőlap.
> A statikus hajóadatlap első, részleges változata is elkészült; a rebuild-hook
> és az automatikus telepítés még hiányzik. Az abszolút canonical URL-hez a
> production build `SITE_URL` origint vár; a katalógus- és hajóoldalakon
> canonical és a tényleges nyelvi változatokhoz illeszkedő hreflang, az
> adatlapokon pedig `Vehicle` JSON-LD készül. A darabolt sitemap-index és a
> robots.txt is elkészült.
> A típus, üzemeltető és honos kikötő nevénél az API metaadata jelzi a
> ténylegesen használt nyelvet vagy a hiányzó fordítást; ez nem fedi le az
> összes adatlapmezőt. A honos és célkikötő neve a buildben ténylegesen
> létező, a név nyelvének megfelelő kikötőoldalra mutat, máskülönben nem
> link. A szabad szöveges célállomás külön marad; a kikötőhöz kötött
> zsiliphivatkozás nem jelenti azt, hogy a hajó áthalad a zsilipen.
> A dunai folyószakaszok buildkori adatlapjai a hazai szakaszra szűrt
> katalógushoz kapcsolódnak; a szűréshez JavaScript kell. Az adatlap,
> a canonical, a hreflang és a sitemap csak tényleges, nem üres
> névfordításra készül. A lista a hiányzó fordítást nyelvjelölt másik
> változattal helyettesíti. Az adatok nem aktuális hajózási tájékoztatást
> jelentenek, és a build alatti több API-lekérés nem tranzakciós pillanatkép.
> A hajótípusok statikus oldala a tényleges kódból képzett, ütközésre
> ellenőrzött SHA-256 útvonalat használja. A névfordítások és a sitemap
> a szakaszoldalak szabályát követik. A két terület katalógusára mutató
> szűrőlinkek JavaScriptet igényelnek; üres kódra nem állítható be szűrő,
> ezért az adatlap külön jelzi és nem linkel. A hajóadatlap az API-ból
> kapott pontos típuskód és névnyelv alapján, az egyező buildkori névre
> és ténylegesen generált változatra linkel.
> A buildkori üzemeltetőválasztó mindkét terület katalógusára kínál
> azonosító szerinti szűrőlinket; nem következtet flottaméretre vagy arra,
> hogy egy adott területen van találat. A választó `noindex`, a szűréshez
> JavaScript kell, üres fordításnál a hivatalos név jelenik meg jelöléssel.
> A buildkori adatlap az újraépítésig elavulhat; az élő listában új hajó
> linkje addig 404 lehet. A build ellenőrzése teszt-API-val történt, nem éles
> adatbázissal. Lásd a [frontend README-t](../../apps/web/README.md) és
> az [állapotot](ALLAPOT.md).
> A részletes azonosítók a forrásokat és időszakokat, az engedélyek a
> rendelkezésre álló dátumokat és dokumentumhivatkozásokat is mutatják,
> de hiányzó adatokból nem állapítanak meg érvényességet.
> A közvetlenül megfeleltethető mezőknél a forrásértékek, megfigyelési idők
> és ismert megbízhatósági értékek is láthatók; a többi forrás külön
> blokkban jelenik meg. Az API csak az aktuális mezőeredeteket szolgáltatja.

---

## 1. Az alapelv: a SEO megköveteli a **build-kori** szerveroldali renderelést

**Az R1 termék lényege a kereshetőség** (a F-NF-04: „*Indexelhető
hajóoldalak minden nyelven — 100%*"), és ez **nem** megvalósítható
tiszta kliensoldali rendereléssel (a Google a JS-t renderszeli, de
a kezdeti HTML üres).

**Ezért Astro `output: 'static'`:** a jelenlegi katalógus a build során
az API-ból kapja a kezdő adatokat, nem közvetlenül a DB-ből. A
hajóoldalak első változata is buildkor generálódik. A jelenlegi alkalmazás nem
használ Node adaptert; a kész statikus fájlokat webszerver szolgálhatja ki.

> **A `F-USR-04` szerint** (a funkcióleírás §4.9) **a katalógus
> F-IÓK NÉLKÜL is teljes értékű** → **ezért van a statikus kimenet**:
> nincs session, nincs bejelentkezés, **minden nyilvános oldal
> bárki számára elérhető** → **a `F-USR-03` (a regisztráció) R2-ben
> van, a fiók csak a figyelőlista és az értesítések miatt kell
> (R2)**.

> **A `prof` reviewer C-9 findingje (a 2. kör, BLOKKOLÓ):** az eredeti
> alakban ez a fejezet **kizárta** az `output: 'static'`-ot (a
> `output: 'server'`-t írva) → **a `01` §3.2.1 rebuild-mechanizmusa
> (a hook, a `published` gating, a build-idő) levegőben maradt**, és a
> `07` §3.3 **egy nem létező kimenetre** épült.
>
> **A `01` §3.2.1 egyértelmű:** *„Statikus vs. szerver | **statikus
> marad** (a `output: 'static'` a SEO-hoz kell) — az újraépítés a
> tartalom változására triggerelődő deploy, **nem** per-request SSR"*.
>
> A tervezett tartalom-újraépítés biztosítaná a statikus oldalak
> frissességét; a heti ingest által indított rebuild még nincs megvalósítva.

| Renderelés | Hol | Mikor |
|---|---|---|
| **Build-kori renderelés** | jelenleg a katalógus kezdő listája az API-ból | az Astro build során |
| **Kliensoldali interakció** | keresés, rendezés, lapozás az élő API-val | böngészőben, JavaScripttel |
| **Statikus kimenet** | katalógus- és választóoldalak | a build során |

**A tervezett rebuild-mechanizmus (a `01` §3.2.1 szerint — még nem kész):**

| Ki indítja | Hogyan | Mikor |
|---|---|---|
| a `content_text`/`article` mentése (a `06`) | a `web` build-hook (`WEBHOOK_URL`) → `POST /rebuild` → a CI `web-build` job | a szerkesztés után |
| **a heti ingest** (a `09` §3.2) | ugyanez a hook → a katalógus **hetente** frissül | hétfő 04:17 után |

**Amit ez NEM zár ki:**
- a `output: 'static'` **marad**; a kiszolgálás módja a telepítés
  részeként még megvalósítandó;
- a `docs/megvalosulas/` és a `README.md` **statikus** marad (a
  GitHubon olvasható, nem a weboldalon).

**Amit ez megenged:**
- a `docs/megvalosulas/` és a `README.md` **statikus** maradhat — a
  `docs/` a GitHub Pages-en (a `docs/_config.yml` a Jekyll configja —
  a projekt dokumentációja a GitHubon olvasható, nem a weboldalon).

---

## 2. A könyvtárstruktúra

```
apps/web/
├── astro.config.mjs         ← az i18n, az adapter, a middleware
├── src/
│   ├── middleware.ts         ← a nyelv kiválasztása, a canonical URL
│   ├── pages/
│   │   ├── [lang]/
│   │   │   ├── index.astro               ← a kezdőlap
│   │   │   ├── hajos/
│   │   │   │   ├── [slug].astro          ← a hajóadatlap (F-DET-01…16)
│   │   │   │   └── index.astro           ← a katalóguslista (F-CAT-02…14)
│   │   │   ├── kikotok/
│   │   │   │   ├── index.astro           ← a kikötők listája
│   │   │   │   └── [code].astro          ← a kikötőoldal
│   │   │   ├── zsilipek/index.astro      ← a zsilipek
│   │   │   ├── szakaszok/[code].astro    ← a folyószakaszok
│   │   │   ├── tankonyvak/[slug].astro   ← a blog (a DB-ből)
│   │   │   ├── hirek/[slug].astro        ← a hír (a notice)
│   │   │   ├── esemenyek/index.astro     ← az események
│   │   │   ├── vizallaszint/[code].astro ← a mérőállomás
│   │   │   ├── kereses/index.astro       ← a kereső eredménye
│   │   │   ├── informacio/[...slug].astro ← a statikus tartalom
│   │   │   └── 404.astro
│   │   └── api/                          ← a proxy a belső API-hoz
│   │       └── [...path].ts
│   ├── components/
│   │   ├── ui/                           ← a design system (Astro)
│   │   │   ├── Button.astro, Card.astro, Badge.astro, …
│   │   ├── catalog/                      ← a katalógus
│   │   │   ├── VesselList.astro, VesselFilters.tsx, VesselCard.astro
│   │   ├── vessel/                       ← a hajóadatlap
│   │   │   ├── VesselHeader.astro, VesselSpecs.astro,
│   │   │   ├── VesselOriginList.astro, VesselHistory.astro
│   │   ├── content/                      ← a tartalom
│   │   └── islands/                      ← a React-szigetek
│   │       ├── VesselFilters.tsx
│   │       ├── CompareTable.tsx          ← R4
│   │       └── SearchBox.tsx
│   ├── lib/
│   │   ├── api.ts                        ← a belső API kliens
│   │   ├── i18n.ts                       ← a nyelv, a formázás
│   │   ├── seo.ts                        ← a meta, a hreflang, a JSON-LD
│   │   └── format.ts                     ← a szám/dátum/mértékegység
│   ├── content/                          ← a UI-szövegek (a content_key-ből)
│   │   └── keys.ts                       ← a kulcsok állandója (TS)
│   └── styles/
│       └── global.css                    ← a Tailwind v4
└── public/
    ├── favicon.svg
    └── robots.txt
```

---

## 3. A nyelvkezelés (a F-INTL-01…08)

### 3.1 Az Astro i18n konfiguráció

> **A `F-INTL-02` szerint** (a funkcióleírás §4.12) **a nyelv az
> URL-prefixben van** (`/de/hajos/…`) — **SEO- és megoszthatósági
> célból** → **ez a `path prefix` a `03` – API-terv §6.1 nyelvi
> sorrendjének első eleme** (a `?lang=` felett).

```js
// astro.config.mjs
export default defineConfig({
  output: 'static',
  adapter: node({ mode: 'standalone' }),
  i18n: {
    defaultLocale: 'hu',
    locales: ['hu', 'de', 'en'],
    routing: {
      // A 'prefix-default-locale' a magyar URL-t is prefixeli
      // (/hu/hajos/...) — a funkcioleiras 7. fejezete ezt írja elő
      // ("/hu/duna/hajok"), TEHAT a magyar is prefixelt.
      prefixDefaultLocale: true,
      redirectToDefaultLocale: false,   // a F-INTL-03: a sajat
                                       // nyelvválasztó sütijének
                                       // felülirhatósaga miatt nem
                                       // automatikus atiranyitas
    },
  },
});
```

**A `prefixDefaultLocale: true` és a `redirectToDefaultLocale: false`**
kombináció a kulcs: a magyar URL `/hu/...` (a funkcióleírás szerint),
de **nincs automatikus átirányítás** — a látogató böngészőnyelve
alapján csak **első látogatáskor** ajánlunk nyelvet (a F-INTL-03).

### 3.2 A nyelv kiválasztása (a middleware)

> **Jelenlegi statikus megvalósítás:** az alábbi middleware csak terv.
> A fejléc és a kezdőoldal nyelvi linkjére adott explicit választást
> kliensoldal menti egyéves, `SameSite=Lax` `site_lang` sütibe; HTTPS-en
> `Secure` is beállított. A kezdőoldal a mentett, ennek hiányában az első
> támogatott böngészőnyelvet ajánlja, de nem irányít át. A konkrét nyelvi
> URL elsőbbséget élvez; JavaScript nélkül a linkek működnek, de a mentés
> és az ajánlás nem. Sessionlocale- és `?lang=`-elsőbbség nincs bekötve.

> **A `F-USR-01` szerint** (a funkcióleírás §4.9) **a nyelvválasztó a
> fejlécben van, és a választás megmarad a böngészőben** → **a
> `site_lang` süti 1 évig él** (`maxAge`) → **a `F-INTL-03` szerint
> a böngésző nyelve csak az első látogatáskor számít**.

```ts
// src/middleware.ts
import { defineMiddleware } from 'astro:middleware';

export const onRequest = defineMiddleware(async (context, next) => {
  // A nyelv sorrendje a 03-as terv 6.1-e szerint:
  //   1. a ?lang= query parametrer (a web explicit dontese)
  //   2. a session / app_user.locale (csak az /api/admin/v1/-en)
  //   3. az Accept-Language header (csak fallback)
  //   4. a 'hu' default
  const SUPPORTED = ['hu', 'de', 'en'];

  const queryLang = context.url.searchParams.get('lang');
  const pathLang = context.params.lang;
  const cookieLang = context.cookies.get('site_lang')?.value;

  let lang = 'hu';

  // 1. a ?lang= a legerosebb (a README 4.3 szerint felulirhatja)
  if (queryLang && SUPPORTED.includes(queryLang)) {
    lang = queryLang;
  }
  // 2. a session — csak az admin feluleten (a 03-as terv 6.1)
  else if (context.url.pathname.startsWith('/api/admin/v1/')) {
    const sessionLang = context.locals.session?.user?.locale;
    if (sessionLang && SUPPORTED.includes(sessionLang)) {
      lang = sessionLang;
    }
  }
  // 3. az utvonal-prefix (a /de/hajos oldal)
  else if (pathLang && SUPPORTED.includes(pathLang)) {
    lang = pathLang;
  }
  // 4. a suti — csak ha nincs utvonal-prefix (a kezdeti latogatas)
  else if (!pathLang && cookieLang && SUPPORTED.includes(cookieLang)) {
    lang = cookieLang;
  }
  // 5. az Accept-Language — csak fallback (a bongeszo nyelve)
  else {
    const browserLang = pickFromAcceptLanguage(
      context.request.headers.get('accept-language'),
      SUPPORTED,
    );
    lang = browserLang ?? 'hu';
  }

  context.locals.lang = lang;

  // A F-INTL-03: a bongeszo nyelve alapjan csak elso latogataskor
  // tesszuk el a sütit (a path-prefix nem győzi le a kesőbbi latogatasokon)
  if (!context.cookies.get('site_lang') && !pathLang) {
    context.cookies.set('site_lang', lang, {
      path: '/', maxAge: 60 * 60 * 24 * 365, sameSite: 'lax',
    });
  }

  return next();
});
```

**A `pickFromAcceptLanguage`** a README 4.3 szerint **egyszerű** —
**nem `q=` súlyozással** (a README: *„nem releváns: a weboldal nyelve
explicit módon választott"*): a nyelv-prefixet nézi (`de-DE` → `de`),
és a **támogatott nyelvek sorrendjében** (`hu`, `de`, `en`) az első
egyezést adja.

> **A `prof` reviewer C-2 findingje (a 05–09-es swarm review-ból):**
> az eredeti verzió **a sütivel felülírta az útvonal-prefixet** → a
> `/de/hajos` oldalon magyar jöhetett egy magyar süti miatt → **a
> `hreflang` (a F-NF-04) és a megjelenített nyelv ellentmondott**.
> A fenti sorrendben **a prefix erősebb a sütinél**, a `?lang=` pedig
> **mindenkinél erősebb**.

**A `context.locals.lang` a `src/env.d.ts`-ben deklarálva** — a
TypeScript típusát a `App.Locals` interface adja.

### 3.3 A formázás (a F-INTL-06, a 09. fejezet)

Az adatlap a `src/lib/vessel.ts` formázóit használja a statikus buildben.
A `hu-HU`, `de-DE` és `en-GB` beállítások szerint jeleníti meg a számokat
és dátumokat; a dátumok UTC-ben, napeltolódás nélkül formázódnak. A
decimális szövegek egészrésze `BigInt`-tel csoportosul, a tört számjegyei
változatlanok: nincs pontatlan `Number`-konverzió vagy kerekítés.
Az MMSI, ENI és más azonosítók nem kapnak számformázást.
Az üzemeltető országa és a hajó lobogója külön API-mezőkben kapott
országkódokból nyelvhelyes névként és kóddal jelenik meg; nem
következtetjük egyiket a másikból.
Ismeretlen név esetén csak a nyilvántartott kód látható.

**A tárolás és az R1 megjelenítés SI-alapú.** A külön választható
mértékegység-rendszer az F-USR-02 szerint R2. A 02-es terv
sémája a hosszt `length_m`-ben, a merülést `draught_max_m`-ben tárolja
— **nincs mértékegység-konverzió a DB-ben**.
Az adatlap a tárolt merülési referenciát és annak opcionális szövegét
mutatja; hiányzó referencia esetén nem állítja, hogy RNW. A hossz és a
szélesség AIS-forrásainál külön jelzi, hogy az érték konvojméret is lehet.

> **A `prof` reviewer H-2 findingje (a 05–09-es swarm review-ból):**
> a `03` – API-terv szerint a `numeric` mezők **`string`-ként** jönnek
> vissza (a pontosság megőrzése miatt) → a formázó **`string`-et
> fogad** → **nincs `string → number → string` körút**.

### 3.4 A paraméterezett szövegek (a F-INTL-07)

**A `content_text.text` mezője** a `content_key` szerint tartalmazhat
változókat. **A behelyettesítés ICU MessageFormat szerint** történik —
a `messageformat` npm csomag (a `FormatJS` család).

```ts
// src/lib/i18n.ts
import { MessageFormat } from 'messageformat';

export function renderContent(
  template: string, lang: string, params: Record<string, unknown> = {},
): string {
  const mf = new MessageFormat(template);
  return mf.format(params as never);
}
```

**Példa:** a `vessel.list.count` kulcs →

| Nyelv | Szöveg |
|---|---|
| hu | `{count} hajó a katalógusban` |
| de | `{count} Schiffe im Katalog` |
| en | `{count} vessels in the catalogue` |

**A `messageformat` a `de`-ben is a helyes mondatsorrendet adja**
(a német főnév után a szám a második helyen megy: „2 Schiffe").

### 3.5 A hiányzó fordítás (a F-INTL-05)

**A hiányzó fordítás nem üresen jelenik meg** — a **forrásnyelv
szövegével, jelöléssel**:

```astro
---
// A content_text-ből: a kért nyelv, vagy a forrásnyelv csere
const { text, isFallback, fallbackLang } = await getContent('vessel.type.dry_cargo', lang);
---
<span class:list={['content', { 'content--fallback': isFallback }]}>
  {text}
  {isFallback && <span class="content__badge" title={t('ui.translationMissing')}>
    {fallbackLang.toUpperCase()}
  </span>}
</span>
```

**A `getContent` a 03-as API `/api/v1/content/{key}` végpontját hívja**
— a válasz `meta.translation_fallback` mezője jelzi a csere tényleges
nyelvét.

**A jelölés nyelvenként különböző?** A funkcióleírás 9. fejezete: „*a
magyar nyelvű szöveg nincs kész, a német és az angol változat külön-
külön jelölést kap*". **Azaz: ha a német nincs kész, de az angol igen,
az angol jelenik meg** — nem a magyar.

**A `getContent` implementációja a szerveroldalon:**

```ts
export async function getContent(key: string, lang: string) {
  const res = await apiFetch(`/api/v1/content/${key}?lang=${lang}`);
  const body = await res.json();
  const fb = body.meta?.translation_fallback?.[key];
  return {
    text: body.data.text,
    isFallback: Boolean(fb),
    fallbackLang: fb?.available ?? lang,
  };
}
```

**A hiánylista:** a szerkesztői felület (a 06-os terv) a
`translation_task` táblából építi — a hiányzó fordítások listája
nem a frontend aggadata.

---

## 4. A SEO (a F-NF-04)

### 4.1 A meta

```ts
// src/lib/seo.ts
export function buildMeta(params: {
  title: string; description: string; lang: string;
  canonical: string; alternates: Record<string, string>;
}) {
  return {
    title: params.title,
    description: params.description,
    canonical: params.canonical,
    alternates: params.alternates,   // a hreflang
    openGraph: { ... },
    jsonLd: { ... },
  };
}
```

**A `canonical` URL** mindig a **teljes abszolút URL** a nyelvi
prefixszel — a `site` a `astro.config.mjs`-ből (`SITE_URL` env). A production
build kötelezően kéri az origin értéket; csak `http`/`https` origin fogadható
el, útvonal, query és fragment nélkül. Fejlesztéskor az alapérték
`http://localhost:4321`.

### 4.2 A `hreflang` (a F-INTL-04)

> **A `F-CNT-06` szerint** (a funkcióleírás §4.8) **minden
> TARTALOMOLDALON** (a kikötők, a szakaszok, a cikkek, a
> közlemények) is kell a nyelvválasztó + a `hreflang` + a kanonikus
> URL → **nem csak a hajóoldalakon**.

**A célállapotban minden valóban létező nyelvi változatra** (a hajóoldalak
és a tartalomoldalak), valamint `x-default`:

```astro
<link rel="alternate" hreflang="hu" href={alts.hu} />
<link rel="alternate" hreflang="de" href={alts.de} />
<link rel="alternate" hreflang="en" href={alts.en} />
<link rel="alternate" hreflang="x-default" href={alts.hu} />
```

**A `x-default` a magyar** — a nemzetközi felhasználóknak az angol
lenne a jobb, de a **célközönség magyar** (a README 1. fejezete) →
a magyar az alapértelmezett.

**A `hreflang` kötelező a megfelelő nyelvi változatokra** — ha egy
nyelvi változat **nem létezik** (a hajóról nincs angol adatlap), akkor
**arra nem kerül `hreflang`** (a keresőmotorok ezt büntetik).

**Jelenlegi megvalósítás:** a katalógus mindhárom lokalizált oldalára kiteszi
a `hu`/`en`/`de` és `x-default` linkeket. A hajólista API `available_languages`
mezője jelzi a ténylegesen létező hajónév-fordításokat; csak ezekre épül
adatlap-útvonal, nyelvváltó, `hreflang` és sitemap-bejegyzés. A `x-default`
az első létező nyelvi URL-re mutat.
A sitemap minden tényleges nyelvi URL-t egyszer sorol fel; az `x-default`
alternatíva nem hoz létre külön, duplikált URL-bejegyzést.

### 4.3 A JSON-LD

**A hajóadatlapon** a `Vessel` séma (a schema.org):

```json
{
  "@context": "https://schema.org",
  "@type": "Vehicle",
  "name": "TEST HAJO",
  "identifier": [{"@type": "PropertyValue", "name": "ENI", "value": "12345678"}],
  "description": "...",
  "url": "https://vessel-tracker.example/hu/hajos/test-hajo"
}
```

**A `WebSite` + `SearchAction`** a kezdőlapra:

```json
{
  "@context": "https://schema.org",
  "@type": "WebSite",
  "name": "Vessel Tracker",
  "url": "https://vessel-tracker.example",
  "potentialAction": {
    "@type": "SearchAction",
    "target": "https://vessel-tracker.example/{lang}/kereses?q={search_term_string}",
    "query-input": "required name=search_term_string"
  }
}
```

### 4.4 A sitemap

**Megvalósult:** a `sitemap.xml` sitemap-index, amely a katalógus- és
adatlap URL-eket tartalmazó, legfeljebb 45 000 URL-es sitemap-darabokra
mutat. A darabok hreflang-halmaza megegyezik az oldalak HTML-metaadataival.
Az API-lapozási, slug- és URL-hibák buildhibát okoznak. A buildkor generált
`robots.txt` ugyanerre az indexre mutat.

**Mely URL-eket tartalmazza?** — a **F-NF-04** (100% indexelhető)
szerint a sitemap a **minden nyelvi változatot** tartalmazza, **a
`hreflang`-hoz igazodva**:

| A hajó állapota | A sitemap URL-jei |
|---|---|
| **a `vessel_i18n`-ben van mindhárom nyelv** | `/hu/hajos/<slug>`, `/de/hajos/<slug>`, `/en/hajos/<slug>` |
| **csak a magyar van** | `/hu/hajos/<slug>` **egyedül** (a többi nem létezik → a `05` §12 Q1 szerint a `hreflang` sem kerül rá) |

> **A `prof` reviewer M-2 findingje (a 05–09-es swarm review-ból):**
> a `hreflang` (a §4.2) és a sitemap **ugyanazt a nyelvi halmazt** kell
> lefedje → **a sitemap generátor a `vessel_i18n` nyelveit használja**,
> **nem** mindig mindhármat.

**A `robots.txt`** a `public/` mappában:

```
User-agent: *
Allow: /
Sitemap: https://vessel-tracker.example/sitemap.xml
```

---

## 5. Az adatlekérés (a szerveroldali renderelés)

### 5.1 A belső API kliens

**Jelenlegi megoldás:** a buildhez kötelező `API_BASE_URL`, a böngésző
alapértelmezésben ugyanazon eredeten hívja az API-t; eltérő eredethez
buildkor `PUBLIC_API_BASE_URL` és megfelelő CORS szükséges. A build
API-hiba esetén leáll, a böngésző hibaüzenetet mutat. Az alábbi
`API_INTERNAL_URL`-os példa korábbi terv, nem a jelenlegi konfiguráció.

```ts
// src/lib/api.ts
const API_BASE = import.meta.env.API_INTERNAL_URL;  // http://api:8000

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  });
  if (!res.ok) throw new ApiError(res.status, await res.text());
  return res.json();
}
```

**Az `API_INTERNAL_URL` a compose-on belüli hálózat** (`http://api:8000`)
— **nem** a publikus URL. A belső API **nem** publikálódik (a
03-as terv §1).

### 5.2 A build-kori adatlekérés (a `getStaticPaths`)

**Jelenlegi megvalósítás:** a `getStaticPaths` mindkét terület minden
lapját beolvassa, ütköző vagy érvénytelen slug esetén hibával leáll, majd
mindhárom nyelvhez statikus útvonalat készít. A listából kapott numerikus
azonosítóval kéri az adatlapot és a történeti neveket. Az alábbi korábbi
példa csak terv: az API nem támogatja az 5000-es oldalméretet.

```astro
---
// src/pages/[lang]/hajos/[slug].astro
export async function getStaticPaths() {
  // a build-kor egy lekérdezés — a hajólista a DB-ből
  const vessels = await apiFetch('/api/v1/vessels?area=duna&per_page=5000');
  return vessels.flatMap((v) =>
    ['hu', 'de', 'en'].map((lang) => ({
      params: { lang, slug: v.slug },
      props: { vessel: v },
    })),
  );
}

const { lang } = Astro.params;
const { vessel } = Astro.props;
---
```

> **A `prof` reviewer C-9 findingje (a 2. kör, BLOKKOLÓ):** az eredeti
> alakban ez a fejezet **„a `getStaticPaths` helyett"** szöveggel
> **kizárta** a statikus generálást → **az `01` §3.2.1 rebuild-mechanizmusa
> nem kapcsolódott semmihez** → most **a `getStaticPaths` a kanonikus**,
> és **a `slug` alapján is kell keresni** (a `03` §3.6 szerint a
> `/vessels/{id}` a `slug`-ot is elfogadja).

**Tervezett `by-slug` végpont** — a 03-as tervben a `/vessels/{id}` van (a
`{id}` a numerikus azonosító). **A mély link a `slug`-ot használja**
(F-CAT-07) → **a `slug` alapján is kell keresni**.

**Ez a 03-as terv egy hiánya**: a `/api/v1/vessels/{id}` az `id`-t
veszi, de az URL a `slug`. **A megoldás: a `slug` alapján is kell
lookup** — vagy a 03-as tervben a `{id}` a `slug` is lehet.

### 5.3 A `no-store` és a gyorsítótár

**A hajóadatlap adatai** a `position`-ből származnak (a
`vessel_last_position` nézet) — **egy percnél frissebbek lehetnek**.

| Oldal | Cache-Control |
|---|---|
| A hajóadatlap | `public, max-age=60, s-maxage=60` |
| A katalóguslista | `public, max-age=300, s-maxage=300` |
| A kereső | `no-store` (a szűrő a URL-ben van) |
| A statikus tartalom | `public, max-age=3600` |

**A `s-maxage` a CDN-nek szól** — a böngésző a `max-age`-et használja.

---

## 6. A komponensmodell

### 6.1 Az Astro-komponensek (a legtöbb)

**A `layout` → `page` → `component` hierarchia:**

```
Layout.astro              ← a html, a head, a nav, a footer, a nyelvválasztó
├── CatalogLayout.astro    ← a katalógus: a szűrő + a lista
│   ├── VesselFilters.tsx  ← a React-sziget (a szűrő)
│   └── VesselList.astro   ← a lista (a szűrő szerint)
├── VesselLayout.astro     ← a hajóadatlap: a fejléc + a blokkok
│   ├── VesselHeader.astro
│   ├── VesselSpecs.astro
│   ├── VesselOriginList.astro
│   └── VesselHistory.astro
└── ContentLayout.astro    ← a cikk, a hír
```

**Az `astro:content`** a `docs/` mappához — a fejlesztői dokumentáció
a `docs/megvalosulas/` alatt van, és az Astro Markdown-ként kezeli.

### 6.2 A React-szigetek (ahol a JavaScript kell)

**Tervezett komponensek:** a jelenlegi katalógus nem React-szigeteket,
hanem kliensoldali TypeScriptet használ.

| Sziget | Miért kell a JS | A hydration |
|---|---|---|
| `VesselFilters.tsx` | a szűrő az URL-t módosítja (a `history.replaceState`) | `client:idle` |
| `SearchBox.tsx` | a `cmd+K` gyorskereső (R3) | `client:visible` |
| `CompareTable.tsx` | az összehasonlítás (R4) | `client:visible` |

**A `client:idle`** a szűrőnél: a lapgörgetés után töltődik be, így
az első festés nem vár JS-re.

**A szűrő a URL-t módosítja, nem a state-et** — ez a F-CAT-10
(„*a lista nézete megőrzi a szűrőt és a rendezést az URL-ben*").

### 6.3 A katalógus interaktív feldolgozása

```
A felhasznalo keres, rendez vagy lapoz
   → a bongeszo frissiti a URL allapotat
   → a bongeszo meghivja az elo API-t
   → a lista vagy a hibaallapot frissul
```

A hajóadatlap visszalinkje JavaScript mellett megőrzi a katalógus területét,
szűrőit, rendezését és oldalszámát, az adatlap nyelvváltásakor is. Közvetlen
megnyitásnál vagy JavaScript nélkül a hajó saját területének alapértelmezett
katalógusára mutat.

Nincs kérésenkénti Astro-szerveroldali renderelés. JavaScript nélkül a
buildkori kezdő lista látható, az interaktív műveletek nem működnek.
Az API-híváshoz elérhető backend és szükség szerint proxy vagy CORS kell.

---

## 7. A katalóguslista (a F-CAT-02…14)

### 7.1 A lista oszlopai (a F-CAT-03)

Az alábbi oszlopok és lehetőségek a teljes katalógus tervei; a jelenlegi
első változat nem valósítja meg mindegyiket.
| Oszlop | Forrás | Megjegyzés |
|---|---|---|
| A hajónév | `vessel_i18n.name` (a kért nyelven) | **nem fordul** → a latin hivatalos név (a 02-es terv §5.8.4) |
| A típus | `vessel_type_i18n.name` | **fordul** |
| Az azonosító | `vessel_identifier` (területenként) | a Duna: ENI, a Balaton: hajószám |
| Az üzemeltető | `operator_i18n.display_name` | **fordul** |
| Az állapot | a `vessel.status` + a `verification_level` | a bizonyossági badge |

**A lista 50 hajót mutat laponként** — a F-NF-01: „*Katalógusoldal
betöltése (300 hajós lista) < 800 ms p95*".

### 7.2 A szűrő és a rendezés az URL-ben

Az alábbi példa a tervezett teljes szűrőkészletet szemlélteti. Jelenleg a
katalógus útvonala `/{lang}/{area}/hajok/`, a keresés, a típus, üzemeltető,
állapot, mozgás, hazai vízterület és tárolt bizonyosság szerinti szűrés, a rendezés és a lapozás
működik; a többi tervezett szűrő nincs mind megvalósítva. A típus- és
üzemeltetőválaszték a buildkori referencia-API-adatokból készül; a más
nyelvű nevet és annak nyelvét, illetve a hiányzó fordítást az opciók jelzik.
Fordítás hiányában a típuskód vagy az üzemeltető hivatalos neve látható,
a szűrő értéke nem változik. A választék csak új buildnél frissül.
```
/hu/hajos?area=duna&type=INLAND_CARGO&operator=7&sort=name&order=asc&page=2
```

**A `page` a lapozás** — a 03-as terv szerint.

**A rendezési lehetőségek (a `03` – API-terv §3.1 szerint):**

| A `sort` értéke | A rendezés | A UI-ban |
|---|---|---|
| `name` | a `vessel_i18n.name` (a `unaccent` + `lower` szerint) | ✅ **mutatjuk** |
| `type` | a `vessel_type` (a hajótípus neve) | ✅ mutatjuk |
| `length` | a `vessel.length_m` | ✅ mutatjuk |
| `updated_at` | a `vessel.updated_at` | ✅ mutatjuk |
| `operator` | a **`vessel.operator_id`** (a `03` §3.1 szerint) | ❌ **nem mutatjuk** |

> **A `prof` reviewer H-1 findingje (a 05–09-es swarm review-ból):**
> a `sort=operator` a `03` szerint **az `operator_id`-re** rendez
> (indexelt) → **a felhasználó a kezelő nevét látja, de ID szerint
> rendez** → **zavaró**. **A megoldás: a UI nem kínálja ezt a
> rendezést** (a `03` whitelistjében maradhat, ha később kell).
>
> *(Ez a `bori` B-M-2 findingje is — ugyanaz a döntés, két oldal.)*

**A szűrő mellé számot mutatunk?** — **nem** (a `03` §9 szerint a
`meta.total` a **szűrés utáni** darabszám) → a szűrő **előtti** szám
nincs a válaszban → a UI ne ígérje meg.

### 7.3 Az üres állapot (a F-SRCH-06)

**Nincs találat → a javasolt lépések:**

```
Nincs találat a "xyz" keresésre.
- Nézd meg a kikötők listáját
- Küldj egy korrekciót
- Próbáld a másik területen (Balaton)
```

**A „küldj egy korrekciót" link** a `POST /api/v1/feedback` űrlapjára
megy (a F-DET-11).

Jelenleg a keresett szöveg, a másik terület jelzése, az aktuális
hajókatalógus és a kikötők listájának linkje valósult meg. A
`/{lang}/kikotok/?area=duna|balaton` lista JavaScript mellett az élő
referencia-API-t használja, lapozott, és csak a megadott vízúthoz közvetlenül
rendelt, valamennyi típusú, aktív és inaktív helyet mutatja. A típus és az
állapot látható; a hiányos adatokra, mellékágak kimaradására és
névfordítási fallbackre figyelmeztet. A kikötőazonosítóra épülő statikus
adatlap csak a tényleges névfordítások nyelvén készül; a canonical,
hreflang és sitemap is ezeket követi. Az URL a stabil numerikus azonosítót
használja, mert a kikötőkód tetszőleges szöveg lehet. Az élő lista csak a
buildben meglévő, azonos kódú és vízútú adatlapokra linkel; az új kikötők
és fordítások a következő buildig nem kapnak linket. Az adatlap az API törzsadatait
mutatja, és élő, lapozott listában a kapcsolódó hajók ismert üzemeltetőit
a hazai és célkikötő viszony elkülönítésével, valamint a kapcsolódó hajók
tételes listáját. A hajólista nem linkel adatlapokra, mert a live rekordokhoz
nem garantált a statikus buildben meglévő megfelelő oldal. Ez nem igazol valós
kikötőforgalmat; az ismeretlen üzemeltetők közös csoportja több különböző
üzemeltetőt is jelenthet. A listák JavaScriptet igényelnek, és API-hiba esetén
nem üres találatként jelennek meg; a sikertelen lap újrapróbálható.
Ez nem teljes kikötőkatalógus.
Az üres keresési állapotból hajóhoz nem kötött korrekció is küldhető.
A keresőkifejezés nem kerül automatikusan a visszajelzésbe vagy a
Referer fejlécbe; a felhasználó maga adja meg az azonosításhoz szükséges
adatokat. A keresés közben az API továbbra is megkapja a keresőkifejezést.

A build egy összegyűjtött kikötőlista-pillanatképet használ az útvonalakhoz,
listamanifesztumhoz és sitemaphez, de a lapozott API-lekérés nem adatbázis-
pillanatkép. A build alatt a törzsadatok módosítását ezért kerülni kell; az
adatlapok inkonzisztens identitás vagy nyelvek esetén hibával leállítják a buildet.
A nyelvenként külön lekért adatok állapotváltozása nem minden esetben
észlelhető, ezért az adatlapok egyéb mezői is eltérhetnek módosítás közben.

**Zsilipadatlap:** a `/{lang}/zsilipek/z-{id}/` oldalak a tényleges
névfordításokra készülnek. A kikötőadatlap és a dunai hajóadatlap csak a
buildben azonosított, megfelelő nyelvi oldalra linkel; a hajóhoz a hazai
vagy célkikötő kapcsolata alapján társított zsilip nem bizonyít áthaladást.
Az oldal a buildkori méreteket tartalmazza, aktuális zsilipállapotot nem.
A közös, lapozva összegyűjtött buildlista itt sem tranzakciós pillanatkép.
Az önálló `/{lang}/zsilipek/` lista mindhárom nyelven, JavaScript nélkül
használható. Saját nyelvű adatlapra linkel, ennek hiányában ténylegesen
generált fallback oldalra, látható nyelvjelzéssel. Fordítás nélküli rekord
kóddal és adathiánnyal jelenik meg, link nélkül; üres lista külön jelzett.
Az adatlap visszalinkje az adatlap nyelvű listára vezet. A lista buildkori,
nem mutat aktuális zsilipállapotot és nem igazol hajóáthaladást.
`noindex`, a sitemap nem tartalmazza; a meglévő adatlap-SEO változatlan.
Build alatt a törzsadatok módosítását továbbra is kerülni kell.

**Cikkek jelenlegi felülete:** a `/{lang}/cikkek/` oldalsablon a
publikált cikkek lapozott listáját és a `slug` query-paraméterrel kért
cikket az élő API-ból tölti. A nyelvi fallback látható; a Markdown
feldolgozása után az engedélyezett HTML és URL-ek szűrtek. A statikus
sablon nem tartalmazza a cikkek törzsét; távozáskor a kliens törli az
adatokat, visszatéréskor új lekérés indul, és a régi függő válasz nem
írhatja felül az újat. JavaScript szükséges, az oldalak `noindex`
jelölésűek: a keresőmotoroknak szánt statikus cikkoldal még hiányzik.

---

## 8. A hajóadatlap (a F-DET-01…16)

### 8.1 A blokkok sorrendje

| # | Blokk | Tartalom | F |
|---|---|---|---|
| 1 | **Fejléc** | a név, a típus, az állapotjelző, a terület, a **bizonyossági badge**, a **frissítés dátuma** | F-DET-01, F-DET-14, F-NF-08 |
| 2 | **Azonosító blokk** | az ENI/MMSI/IMO/hajószám + a **forrásjelölés** | F-DET-02, F-DET-15 |
| 3 | **„Hol van"** | a szöveges hely (R1-ben) | F-DET-06 |
| 4 | **Műszaki adatok** | a hossz, a szélesség, a merülés, a GT, a DWT, a TEU, a teljesítmény, az építési év | F-DET-03 |
| 5 | **Üzemeltető blokk** | a cég neve, az ország | F-DET-04 |
| 5b | **Utazási adatok** | a **célállomás**, az indulási idő, az `eta` (ha van) | US-04 |
| 6 | **„A hajó szerepe"** | az önjáró / bárka / toló / vontató / személyhajó | F-DET-08 |
| 7 | **Hajótörténet** | a korábbi nevek, a tulajdonosváltások | F-DET-05 |
| 8 | **Bizonyítékok** | a hajóhoz kötött kikötők, zsilipek | F-DET-07 |
| 9 | **Javító észrevétel** | a visszajelzési űrlap | F-DET-11 |
| 10 | **Fordítási állapot** | a hiányzó fordítások jelölése | F-DET-13 |

Az adatlap javító űrlapja a `POST /api/v1/feedback` végpontot hívja.
Ehhez a szerver külön `ANON_DATABASE_URL` kapcsolatot használ egy
`NOINHERIT` login szerepkörrel, amely tranzakciónként `SET LOCAL ROLE anon`
parancsot ad ki; a `public_api` olvasási szerepkör nem kap írási jogot.
A beállítás hiányában
az API 503-at jelez, a felület nem állítja, hogy a beküldés sikerült.
IP-címenként legfeljebb öt beküldés engedélyezett egy órán belül,
folyamatonkénti memóriában; több API-workerhez megosztott tároló szükséges.
A felület csak a várt 201-es, azonosítót és `new` állapotot tartalmazó
választ jelzi sikernek, és nem törli a küldés közben módosított szöveget.

A balatoni azonosítóblokk a nemzeti lajstromszámokat külön kiemeli az
érvényességi időkkel és forrással; több rekordból nem választja ki
önkényesen az aktuálisat. A dunai blokkban az ENI és az MMSI kerül előre.

A jelenlegi adatlap a `vessel.updated_at` időpontját a hajó törzsadatának
módosításaként, UTC-ben mutatja; ez nem jelzi a pozíció vagy a kapcsolódó
adatok frissességét. A `power_kw` ismert értéke kW-ban, hiánya „Nincs adat”
jelzéssel jelenik meg. A hajótípus önjáró jelzése és a személyhajó-
tanúsítás igen/nem állapota szerepel; ezek nem teljesítik a részletes
hajóosztály-besorolást.
A nyomtatási gomb a böngésző natív nyomtatását/„Mentés PDF-ként” műveletét
nyitja meg; a navigáció elrejtve, az adatlap fehér háttérrel nyomtatódik.

### 8.2 A mezőnkénti forrásjelölés (a F-DET-15)

**Minden adatnál** látszik, honnan jött és mikor frissült:

```astro
<dd>
  {formatLength(vessel.length_m, lang)}
  <OriginBadge origin={originOf('length_m')} observedAt={...} />
</dd>
```

**Az `OriginBadge`** a `vessel_data_origin` alapján:

| `origin` | Jelölés | Magyar |
|---|---|---|
| `ais` | egy ikon | „AIS" |
| `operator_claimed` | egy ikon | „Üzemeltető állítása" |
| `official` | egy ikon | „Hatósági adat" |
| `editorial` | egy ikon | „Szerkesztői adat" |

**A konfliktus (a 02-es terv `vessel_data_origin_conflicts` nézete):**
ha egy mezőnek **több forrása** van, **mindkettő megjelenik**:

```
Hossz: 110,0 m
  AIS · 2026-11-15
  Üzemeltető állítása · 2026-11-02 · 105,0 m   ← ellentérés
```

**A `confidence`** a `vessel_data_origin.confidence` mezője — ha van,
egy sávgrafikon jelzi.

**A bizonyossági szint (a F-CAT-14, a `03` – API-terv §5.4
`verification_level`)** — a fejlécben:

| A `verification_level` | A badge | Magyar felirat |
|---|---|---|
| `ais_identified` | egy ikon | „AIS-azonosított" |
| `ais_partial` | egy ikon | „AIS-részleges" |
| `operator_claimed` | egy ikon | „Üzemeltető állítása" |
| `name_only` | egy ikon | „Név alapján — ENI nélkül" |
| `unverified` | egy ikon | „Forrás nélkül" |

> **A `bori` reviewer B-C-5 findingje (a 05–09-es swarm review-ból):**
> a mérésben (a `bud01` vevő, 199 hajó) **a hajók 99,5%-a `name_only`**
> (az ENI-arány 0,5%) → **a badge NEM opcionális kiegészítő, hanem a
> leggyakoribb állapot** → **a felületnek ezt kell mutatnia**.

**A hivatalos név és a közhasználatú név (a F-DET-02)** — **két külön
mező**, külön jelöléssel:

| A mező | A forrás | A jelölés |
|---|---|---|
| a **hivatalos név** (latin betűkkel) | a `vessel_i18n.name` (a `03` §6.2 szerint **nem fordított**) | nincs jelölés (ez a hivatalos) |
| a **közhasználatú név** (a magyar név) | a `content_text` (`content_key` = `vessel.name`) | a forrásjelölés |

> **A `bori` reviewer B-H-1 findingje:** a mérésben a hivatalos nevek
> angolul jönnek (`MILLENNIUM 2`, `ZIN URU`) → **két helyen van a
> név**, és **a felületnek meg kell mondania, melyik a hivatalos**.

**A frissítés dátuma (a F-NF-08)** — a fejlécben, a
`last_position_ts` alapján (a `09` – üzemeltetés-terv §4.1 szerint a
`job_run.ended_at` az utolsó feldolgozás ideje):

```
Utolsó pozíció: 2026-11-22 19:50 · Katalógus frissítve: 2026-11-23 04:17
```

### 8.3 A hiányzó adat (a F-DET-16)

**A hiányzó adat üresen és jelölve** — nem találgatott értékkel:

```astro
<dd class="value--missing">
  — <span class="badge">Nincs adat</span>
</dd>
```

**A jelölés nyelvfüggő** — a `content_key` (`vessel.field.missing`).

**Két különböző hiányzó állapot (a `bori` reviewer B-H-2 findingje):**

| Az állapot | A `content_key` | A jelölés | Mikor |
|---|---|---|---|
| **nincs ilyen adat** | `vessel.field.missing` | „Nincs adat" | a hajó nem közlekedik ilyen mezővel (pl. a `draught_reference` a Balatonnál) |
| **még nem tudjuk** | `vessel.field.unknown` | „Még nem tudjuk" | a mező létezik, de a forrás még nem adta (pl. a `destination` — a mérésben 100%-ban üres) |

**A súgó (a README 4.2, a F-INTL-07)** — minden mező mellett egy
súgó-ikon, a `content_key` alapján (`content_text` → a `tooltip`):

```astro
<dd>
  {formatLength(vessel.length_m, lang)}
  <OriginBadge origin={originOf('length_m')} observedAt={...} />
  <HelpTooltip contentKey="vessel.field.length" />
</dd>
```

> **A `bori` reviewer B-H-7 findingje:** a README 4.2 szerint a
> `content_key` **a súgókat is** tartja → a felületen a „mi az ENI?"
> kérdésre **a súgó-ikon** válaszol.

---

## 9. A „hol van" (a F-DET-06) — R1-ben szövegesen

**A szöveges hely összeállítása** a `vessel_last_position` nézetből
(a 02-es terv §6.3a) + a `river_section_i18n.name`-ből:

```
Duna, 1642–1635 km, Szob–Budapest szakasz
```

**A részletek:**
1. a `waterway_i18n.name` (a folyó neve)
2. a `river_km` — a formázás **a nyelv szerint** (`1 642 km` / `1.642 km`)
3. a `river_section_i18n.name` (a szakasz neve)

**A `river_section` a `position.river_section_id`-ből jön** — a
`vessel_last_position` nézet tartalmazza.

**A `river_km` három forrása (a `04` – parser-terv §4.5)** — a `02`
sémában **nincs** `river_km` oszlop, ezért **három helyről** jöhet:

| A forrás | A sorrend | Mikor |
|---|---|---|
| 1. a **fairway-mező** az AIS-üzenetből | az első | a magyar szakaszokon **üres** (a mérésben!) |
| 2. a **`river_section` geo-illesztés** | a második | a `position.river_section_id`-ből |
| 3. a **`fairway_distance`** (a közeli ponttól mért távolság) | a harmadik | a hajó a korridoron belül van |

> **A `bori` reviewer B-C-2 findingje (a 05–09-es swarm review-ból):**
> a mérésben (a `bud01` vevő) **a fairway-mező 100%-ban üres** → **a
> `river_km` a 2. és a 3. forrásból jön** → **és ha ezek sem adnak
> értéket, a „hol van" blokk a F-DET-16 szerinti „Nincs pozícióadat"
> jelölést mutassa** — **ne egy félig kitöltött mondatot**.

**Ha nincs pozíció** (a hajó még nem küldött, vagy a szűrő kizárta):
**„Nincs pozícióadat"** — a F-DET-16 szerint.

---

## 10. A teljesítmény

| Oldal | Cél (p95) | Hogyan |
|---|---|---|
| A kezdőlap | **< 500 ms** | a `max-age=300` cache + a statikus részek |
| A katalóguslista | **< 800 ms** (a 300 hajós listára) | az API p95 < 300 ms + a renderelés |
| A hajóadatlap | **< 500 ms** | az egyetlen API-hívás + a `max-age=60` |
| A kereső | **< 600 ms** | a trigram index a DB-ben |

**A hajóadatlap a legkritikusabb** — a SEO-crawl egy millió oldalt
járhat be, és **a TTFB számít**.

**A `Web Vitals`:** az LCP < 2,5 s, a CLS < 0,1. A **CLS** a
veszély: a hiányzó fordítások betöltése után eltolhatja a layoutot →
**a betöltött tartalom helyére foglaló foglaló elem** (`min-height`).

---

## 11. A tesztelés

| Szint | Tartalom | Eszköz |
|---|---|---|
| **Unit** | a `format.ts`, az `i18n.ts`, a `seo.ts` | `vitest` |
| **Komponens** | az Astro komponensek (a `astro-container`) | `vitest` + `@astrojs/testing-library` |
| **E2E** | a fő felhasználói utak (a katalógus → a szűrés → a hajóadatlap) | `playwright` |
| **SEO** | a `hreflang`, a `canonical`, a sitemap, a JSON-LD | `playwright` + a séma-ellenőrző |
| **i18n** | mindhárom nyelven minden oldal | a `playwright` parametrizálva |
| **Vizuális** | a design system regressziója | a `playwright` screenshot |

**Az i18n-teszt** kritikus: **minden oldal** mindhárom nyelven
betöltődik-e, és a `hreflang` létezik-e?

**A linkellenőrzés** a CI-ben: minden belső link létező oldalra
mutat-e (a `docs/megvalosulas/` és a `docs/` között is).

---

## 12. A nyitott kérdések

| # | Kérdés | Alapértelmezés | Állapot |
|---|---|---|---|
| Q1 | A `hreflang` a **nem létező** nyelvi változatra | **nem kerül rá** (a keresőmotorok büntetik a hibás `hreflang`-et) | nyitva |
| Q2 | A `x-default` melyik nyelv legyen? | **a magyar** (a célközönség magyar, a README 1. fejezete) | nyitva |
| Q3 | A katalóguslista a `vessel_i18n.name`-re rendez (a latin névre) vagy a `sort_name`-re? | a `sort_name`-re — a 02-es terv denormalizálta a gyors olvasáshoz | **lezárva** |
| Q4 | A `/api/v1/vessels/{id}` a numerikus `id`-t vagy a `slug`-ot veszi? | **mindkettőt** — a mély link a `slug` (F-CAT-07), de az API a `slug` alapján is kereshet | **a 03-as tervben javítandó** |
| Q5 | A sötét mód (a dark mode) | **R1-ben nincs** — a világos téma a design alapja | nyitva (R3+) |
| Q6 | A „hasonló hajók" ajánlás (a katalógus oldalán) | **R4** (a F-CAT-13) | nyitva (R4) |
| Q7 | A React-szigetek hydration strategiája | `client:idle` a szűrőnél, `client:visible` a többinél | **lezárva** |

---

**A sorozat állapota** — a terv-sorozat táblázata a
[`README.md`](README.md)-ben (a `docs/megvalosulas/README.md`) → **a
státusz egy helyen legyen** (a `prof` reviewer L-3 findingje):

| A terv | A szomszéd |
|---|---|
| a 04 – parser (v1.0) | a `05` – frontend (ez a terv) |
| a `05` – frontend (ez a terv) | a `06` – szerkesztői felület |
| a `07` – CI/CD | a `08` – teszt-stratégia |
| a `09` – üzemeltetés | a sorozat vége |

---

*Ez a terv a `docs/megvalósulas/` sorozat ötödik darabja. Következik: 06 –
szerkesztői felület.*
