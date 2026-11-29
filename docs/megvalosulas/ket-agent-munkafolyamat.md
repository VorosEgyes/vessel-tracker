# Több agent közös munkája

Második agent nem kötelező. Ha a feladat vagy a felhasználó indokolja,
csak körülhatárolt, valóban önálló munkát vagy célzott review-t kapjon.
Ez az útmutató nem indít új feladatot; az aktuális kérés és az
[AI-végrehajtási szabályok](../../AGENTS.md) határozzák meg a munka körét.

## Közös munkafa

- Egyszerre egy kijelölt író módosít; a másik agent olvas vagy review-zik.
  Íróváltás előtt legyen egyértelmű handoff.
- Az író őrizze meg a már meglévő változásokat, és csak az érintett fájlokat
  módosítsa. Más munkáját ne állítsa vissza.
- Generátort, migrációt vagy közös kimenetet író buildet egyszerre csak
  az érintett kimenetért felelős agent futtasson. A frontend build és E2E
  közös Astro-köztes fájlokat használhat, ezért egymás után fussanak.

## Külön worktree és átadás

Külön worktree csak indokolt esetben kell. Párhuzamos íráshoz egyező
kiinduló állapot és nem ütköző fájlkör szükséges; a közös integrációs
fájloknak is legyen kijelölt felelőse.

A feladat elején elég rögzíteni a célt, a fájlkört, az írót és az érdemi
ellenőrzést. Átadáskor a módosítások, az ellenőrzés eredménye és a
megmaradt korlátok szükségesek. A koordináló agent az integrált eredményt
ellenőrzi; más agent korábbi tesztje önmagában nem igazolja az új diffet.
Commit és push csak kifejezett felhatalmazással történik.
