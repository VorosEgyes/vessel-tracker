# A build- és üzemeltetési környezet

**Állapot:** ez a dokumentum a jelenlegi környezet felépítését és az elfogadott
működési szabályokat írja le. Korábbi mérési eredmények és deployment-pillanatképek
nem részei.

**Hatókör:** a három alkalmazási image (api, web, postgres), a NAS-on futó
staging és production környezet, az image-életciklus, az adat helye és a deploy.

## 1. Környezetek

- A **staging** a funkciófejlesztés és a staging ellenőrzés környezete.
- A **production** a mérvadó adat környezete.
- A két környezet ugyanazon a NAS-on fut, külön compose projektként, adatkötettel,
  környezeti fájllal és cron-fájllal.
- A production deploy nem a GitHub-hosted runnerből, hanem engedélyezett NAS
  felhasználó és SSH kapcsolaton keresztül indul.

## 2. Image-ek

- A `postgres` és az `api` image-et a GitHub Actions SHA-címkével buildeli.
- A `latest` és környezet-specifikus latest címkék nem szolgálnak deployforrásként.
- A web image helyben, a NAS-on épül a deployolt API szerződésével.
- A deployed SHA a compose image címkében és a rollback állapotban rögzüljön.

## 3. Adat és mentés

- A staging és production adatköteteit a környezeti konfiguráció határozza meg.
- Az adatbázis mentése a `pg_basebackup`-on alapul.
- A teljes mentés visszaállíthatóságát a restore drill ellenőrzi.
- A WAL-archívum és a PITR külön lánc; a helyreállítási célt csak tényleges,
  sikeres PITR-próba igazolhatja.
- A nyers AIS fájlok takarítását a `nas_receive_ais.sh` végzi a 35 napos
  megőrzési időszak alapján.

## 4. Deploy és rollback

- A staging deployt a `main` állapotából vagy a release szkriptből kell indítani.
- A production a `release/*` ágról indul, és a `production` GitHub environment
  jóváhagyását igényli.
- A deploy előtt és után rögzíteni kell az Alembic-revíziót.
- Ha a séma változik, rollback esetén a korábbi revízióra downgrade kell.
- A deploy és a cron feladatok kizáró vagy megosztott zárakon keresztül nem
  futnak egymás alatt.

## 5. Retenció

- A hoston a `infra/prune-images.sh` kezeli a vessel-tracker image-eket.
- Alapértelmezés a dry-run; törlés csak `--apply`-pal történhet.
- A futó konténerek image-eit és a környezetenként megőrzött SHA-címkéket nem
  szabad törölni.
- A `docker image prune -a` tiltott, mert a NAS-on más alkalmazások image-eit is
  érintheti.
- A GHCR-takarítás külön, explicit jóváhagyású művelet.

## 6. Nyitott üzemeltetési tételek

- A `check-pull.sh` hetentei riasztása a deploy által telepített cronból fut.
- A PITR-t tényleges pont-helyreállítással kell igazolni.
- Az offsite másolat fájlegyezését a backup ellenőrzi; a restore-drill az offsite
  mentést használja, ha az offsite út be van állítva.
- Ahelyett, hogy dokumentált mérési pillanatképekre támaszkodnánk, a telepített
  környezetet a `smoke.sh`, a cron naplók és a backup/restore riportok ellenőrzésével
  kell értékelni.
