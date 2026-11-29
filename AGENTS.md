# AI-végrehajtás

- A felhasználó konkrét kérését oldd meg; ne bővítsd más funkciókkal,
  refaktorral, jelentésekkel vagy új infrastruktúrával.
- Ha csak a folytatást kéri, válassz egy kicsi, önálló, R1-hez kapcsolódó
  feladatot; ellenőrzés és összefoglalás után állj meg. Ne indíts újabb
  ütemet automatikusan. Valódi döntési vagy adatfüggőséget ne találgass.
- A legegyszerűbb, meglévő mintákra épülő megoldást keresd. Ne vezess be
  új réteget, konfigurációt vagy függőséget igazolt szükség nélkül; a
  biztonsági, adatmegőrzési és kiadási követelményeket ne gyengítsd.
- Csak a változáshoz szükséges kódot és dokumentációt olvasd vagy módosítsd.
  A történeti tervek és munkanaplók nem automatikus feladatlisták; az
  aktuális állapotot a kóddal és a [fejlesztési indexszel](docs/megvalosulas/README.md)
  együtt vizsgáld.
- A célzott tesztet és releváns lintet futtasd; teljes kaput, buildet vagy
  E2E-t akkor, ha a változás vagy a kérés megköveteli. Új teszt a változó
  viselkedést védje, ne egy lefedettségi számot. A sikert és a kihagyott
  ellenőrzéseket pontosan jelezd.
- Második agent, külön worktree, commit, push vagy telepítés nem alapértelmezett;
  ezeket csak kérésre vagy ténylegesen indokolt esetben használd.
  Commitot és push-t csak kifejezett felhatalmazással végezz. Több agentnél
  a [közös munkafa szabályai](docs/megvalosulas/ket-agent-munkafolyamat.md)
  érvényesek; más munkáját ne állítsd vissza.
- Ne futtass adatvesztést okozó parancsot nem eldobható adatbázison.
  Release-kapu és éles üzem igazolását ne következtesd célzott tesztsikerből.
