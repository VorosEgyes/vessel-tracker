# Fejlesztési irányok és nyitott lépések

**Hatókör:** a jelenlegi nyitott adat-, biztonsági és üzemeltetési feladatok.
Korábbi review-riportok, időpontok, commitok és deployment-pillanatképek nem részei
a dokumentációnak.

**Kapcsolódó dokumentumok:** [funkcióleírás](funkcio-leiras.md) ·
[kiadási feltételek](release-terv.md) · [fejlesztési index](megvalosulas/README.md)

## 1. Adatintegritás és tárolás

- **PITR célhelyreállítási eszköz készült.** A restore drill támogatja a
  `PITR_TARGET_TIME` céldátumos WAL-visszajátszását. Éles bizonyításként még
  tényleges NAS-i próba és helyreállított állapotellenőrzés kell.
- **Nyers adat lehúzási riasztás ütemezve.** A deploy a `check-pull.sh` szkriptet
  hetente, hétfő 09:00-kor telepíti; a 7 napnál régebbi legutolsó lehúzás hibát
  ad.
- **Offsite másolat igazolása nyitott.** A backup fájlegyezést ellenőriz, és a
  restore-drill használhatja az offsite mentést. Az USB-csatolás automatikus
  ellenőrzése és a tényleges visszaállítás még hiányzik. Távoli telephelyi másolat
  és mentéstitkosítás üzemeltetői döntés marad.
- **Az önkéntes AIS-hálózat nincs bekötve.** A `0059` a közreműködők és
  node-ok adatmodelljének alapját adja. A firmware, a csatlakozás, az
  MQTT-hitelesítés, az ingest, az idempotencia és a partíciókezelés még hiányzik;
  a követelményeket és nyitott döntéseket a
  [közösségi hálózat terve](ais-kozossegi-halozat-terv.md) részletezi.

## 2. Üzemeltetés

- **Az ütemezett feladatok futását ellenőrizni kell.** A deploy ellenőrzi a
  cronbejegyzéseket, de ez nem bizonyítja a backup, restore drill, napi betöltés,
  watchdog, prune és naplórotáció tényleges sikerét.
- **A production gate változatlanul kötelező.** A deployt csak jóváhagyott
  `production` environment workflow és ellenőrzött release SHA alapján szabad
  végrehajtani.
- **A rollback nem helyettesíti a sémaellenőrzést.** Sémamódosítás esetén a rollback
  előírja a korábbi Alembic-revízió tesztelt downgrade-ját.

## 3. Dokumentációs szabály

- Csak a kóddal és a telepített környezettel közvetlenül igazolható állapotot
  dokumentálni.
- Nem írni feltételezett futási eredményeket, tagállományokat, commitokat,
  képméreteket vagy időpontokat.
- Állapotváltozáskor a kapcsolódó dokumentumot ugyanabban a változásban frissíteni.
- Dokumentált historikus esemény vagy mérés helyett a git-történetet kell használni.

## 4. Ellenőrzési lista

- Adatbázis: érintett migrációteszt, `just models-check`, `just ddl-validate`,
  `just ddl-diff`.
- API: `just lint`, `just typecheck`, `just test-unit`, `just openapi-check`.
- Web: `just lint-frontend`, `just typecheck`, `just test-frontend`, `just test-e2e`.
- Deploy: `just check`, staging deploy, smoke, majd production környezeti jóváhagyás.
