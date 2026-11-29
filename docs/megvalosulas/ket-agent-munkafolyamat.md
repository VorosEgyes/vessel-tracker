# Két-agent munkafolyamat

Ez a dokumentum a Vessel Tracker VS Code-ban párhuzamosan dolgozó
Copilot-agentjeinek biztonságos feladatfelosztását írja le. Az
[ALLAPOT.md](ALLAPOT.md) marad a projektállapot és a roadmap hiteles
forrása; ez az oldal a közös munkavégzés szabályait és a következő
végrehajtási tervet tartalmazza.

## 1. Előfeltétel: közös munkafa vagy külön worktree

Agent indítása előtt tisztázni kell, hogy mindkét agent ugyanazt a
könyvtárat és Git-munkafát használja-e.

- **Közös munkafa:** mindkét agent ugyanazokat a fájlokat, indexet és
  munkakönyvtárat látja. Ebben a módban egyszerre csak egy agent írhat
  kódot vagy dokumentációt. A másik agent feladata olvasás, feltárás,
  teszteredmény-ellenőrzés vagy review; ne futtasson olyan parancsot,
  amely build outputot, generált fájlt vagy forráskódot módosít.
- **Külön worktree:** az agentek külön Git-munkafán és külön ágon dolgoznak.
  Ez teszi lehetővé a valódi párhuzamos kódmódosítást, ha mindketten
  ugyanabból az egyeztetett commitból indulnak és a fájlköreik nem
  fedik egymást. Az integráció előtt a módosításokat és teszteket
  össze kell vetni.

**Ha a munkafában még nem commitolt fejlesztések vannak**, ezeket nem
szabad visszaállítani, automatikusan átmozgatni vagy egy másik worktree
alapjának tekinteni. Amíg nincs a változásokhoz jóváhagyott, közös alap,
a közös munkafás szabályt kell alkalmazni. Commit, push, reset vagy
checkout csak kifejezett felhatalmazással történhet.

## 2. Feladatátadás és fájltulajdon

Minden munkaszelethez indulás előtt rögzítsük:

1. **cél és elfogadási feltétel**;
2. **felelős író** és a másik agent olvasó/reviewer szerepe;
3. **engedélyezett fájlok** és a kerülendő közös fájlok;
4. **ellenőrző parancsok** és a sikeres eredmény;
5. **handoff állapot**: módosított fájlok, nyitott kérdések, tesztek.

Közös munkafában az író a módosítás előtt és az átadáskor ellenőrzi a
`git status --short` kimenetét; kizárólag a saját, feladathoz tartozó
fájlokat módosítja. A másik agent az író handoffjáig nem szerkeszti
ezeket, és nem stage-el vagy commitol. A reviewer a handoff után a
változtatást olvassa és a releváns ellenőrzéseket futtatja, majd a
megállapításait fájlokkal, tesztkimenettel és konkrét hibával adja át.

Külön worktree-ben is legyen egyetlen tulajdonosa minden megosztott
integrációs fájlnak. A `pyproject.toml`, `uv.lock`, `main.py`,
`config.py`, az OpenAPI-generált fájlok, a CI workflow-k és az
`ALLAPOT.md` tipikusan ilyenek: ezekhez előzetes egyeztetés szükséges.
Generátort, migrációt vagy buildet egyszerre csak az a munkaszál futtasson,
amelyik az érintett kimeneti fájlok tulajdonosa.
A közös worktree-ben a `test-frontend`, `test-e2e` és más Astro buildet
indító parancsok egymás után fussanak akkor is, ha külön `outDir`-t
használnak: a közös `apps/web/.astro` köztes fájljai különben ütköznek.

## 3. Következő munkaszeletek

| Szelet | Elsődleges felelős | Olvasó/reviewer | Fő fájlkör | Függőség / kapu |
|---|---|---|---|---|
| **A3 – élő MQTT → PostgreSQL ingest worker (R2)** | egy kijelölt implementáló agent | a másik agent: követelmény- és hibakezelési review | `apps/api/src/duna/ingest/`, célzott ingest tesztek, a `04` parser-terv | Az R1 a heti SQLite-átvételt használja; az élő út nem R1-kapu. A későbbi worker előtt rögzíteni kell a bejövő MQTT payload/topic szerződést, a forrásazonosítást és a DB-tranzakció/idempotencia viselkedést. A worker maradjon külön indítható; a mostani SQLite-os vevőút ne változzon meg. |
| **A4 – statikus frontend rebuild-hook** | először read-only feltáró agent; utána kijelölt implementáló | másik agent: threat-model és teszt-review | `apps/web/`, `docs/megvalosulas/05`, a kiválasztott CI/deploy konfiguráció | Előbb meg kell állapítani a tényleges deploy-platformot, az eseményforrást és a rebuild jogosultságát. Platformot, tokent vagy endpointot nem szabad kitalálni; a hook csak rögzített szerződés és biztonsági ellenőrzés után implementálható. |

### Ajánlott végrehajtási sorrend az alábbi későbbi szeletekhez

Az R1 nyitott kapui megelőzik az R2-es MQTT-workert. Ha ezekre a
szeletekre sor kerül:

1. **A3 író:** a worker szerződésének és írási/idempotencia-tervének
   elkészítése, majd a worker és célzott tesztjei. A reviewer csak olvas,
   külön ellenőrzi a dokumentált határeseteket, és nem nyúl az A3
   fájlköréhez.
2. **Handoff:** az író átadja a fájllistát, futtatott teszteket és
   maradék kockázatokat. A reviewer célzott review-t ad; a javításokat
   ugyanaz az író végzi.
3. **A4 feltáró agent:** read-only módon ellenőrzi a `07` tervet, a
   `.github/workflows/` és `infra/` állapotát, és leírja a tényleges
   deploy/rebuild lehetőségeket. A platformválasztást nem helyettesíti
   feltételezés.
4. **A4 implementáció:** csak az elfogadott deploy-szerződés után indul.
   Ha a hook API-oldali fájlokat is érint (`main.py`, `config.py`), az
   A3 munkaszelet lezárása után következzen, vagy külön worktree-ben,
   előre kijelölt tulajdonossal történjen.
5. **Végső ellenőrzés:** a koordináló agent futtatja az érintett
   Python/frontend/API-generálási kapukat, összesíti az eredményt, és
   frissíti az [állapotot](ALLAPOT.md). Sikertelen kaput nem jelölünk
   késznek.

## 4. Párhuzamosítási szabály

**Két agent nem jelent két egyidejű írót ugyanabban a munkafában.**
Ha mindkét feladat valóban kódmódosítást igényel, előbb külön worktree-t
kell biztosítani egyező kiinduló állapottal. Ha ez nincs meg, az egyik
agent legyen író, a másik pedig read-only reviewer/feltáró; a feladatok
írási szerepe handoff után cserélhető.

Az agentek ugyanazt a minőségkaput és elfogadási kritériumot használják.
Az egyik agent sikeres tesztje nem igazolja automatikusan a másik agent
eltérő fájljainak helyességét; integráció után az összes érintett
ellenőrzést újra kell futtatni.
