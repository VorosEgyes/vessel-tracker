#!/usr/bin/env python3
"""A riasztó watchdog (a `09` §5.1).

Ellenőrzi a `job_run` és a `data_quality_event` táblákat. A `02` – DDL-terv
§13.2 szerint ez a 09-es terv dolg a `pg_cron` mellett.

**A CSATORNA A NAPLÓ** (a `stderr` -> a cron logja) -> **a hiba a
kilépési kóddal együtt látszik** -> **a Telegram-riasztás nem kell**
(a felhasználó döntése, 2026-12-12).

**A futtatás:** a host cron-ja óránként hívja a
`infra/watchdog/watchdog.sh`-t -> **az a `docker compose exec`-tel az
API konténerben futtatja ezt a scriptet** (az `asyncpg` a konténerben van,
a DB URL a konténer env-jében).

**A `09` §5.1 literálja + a két javítás:**
- **a belépési pont** (a `main()`) hiányzott a tervből -> **a DSN a
  `DATABASE_URL`-ből jön** (a `postgresql+asyncpg://` -> `postgresql://`);
- **az A5 check a `vessel_last_position` nézet `ts` oszlopát nézi**
  (a terv `last_position_ts`-t írt, de a nézetben `ts` van);
- **az A7 check a `pg_stat_statements` hiányát kezeli** (a metric
  nem elérhető -> figyelmeztetés, nem bukás).
"""

from __future__ import annotations

import asyncio
import os
import sys

import asyncpg

# a hatarok (a 02 §13.2)
THRESHOLDS = {
    "failed_jobs": 0,  # a job_run failed/partial darabszama
    "critical_events": 0,  # a nyitott critical esemenyek
    "position_stale_pct": 20,  # a hajok hány %-a nincs 1 oras poziciom
}


def disk_usage_percent(path: str | None = None) -> float:
    """A lemez hasznalatanak szazaleka (a A8 riasztas).

    A `pg_database_size` a DB-re vonatkozik, nem a lemezre ->
    a hoszt oldali `df`-bol olvasunk.

    **A PATH A KONTENERBEN NEM LETEZIK** -> **a `/var/lib/postgresql`
    a PostgreSQL imageben van, a watchdog viszont az API kontenerben fut**
    (a `python:3.14-slim` image) -> **a `FileNotFoundError` az OSSZES
    ELLENORZEST MEGHIUSITOTTA** -> **a default a gyokerc (`/`)**, ami
    mindig ltezik -> **a `WATCHDOG_DISK_PATH` env varral a gazda
    lemezere lehet mutatni** (a `09` §4.1).
    """
    target = path or os.environ.get("WATCHDOG_DISK_PATH", "/")
    st = os.statvfs(target)
    # **A `f_bsize` a POSIX neve** (a `frsize` nem ltezik) ->
    # **a hiba az AttributeError volt** -> **a teljes ellenorzes
    # megszakadt** -> **egyik riasztas sem ment ki**.
    total = st.f_blocks * st.f_bsize
    free = st.f_bavail * st.f_bsize
    return 100 * (total - free) / total


async def check(conn: asyncpg.Connection) -> list[str]:
    """A riasztasfeltetelek ellenorzese (a A2–A10)."""
    problems: list[str] = []

    r = await conn.fetchrow("""
        SELECT count(*) AS n FROM job_run
        WHERE status IN ('failed','partial')
          AND started_at > now() - interval '24 hours'
    """)
    if r["n"] > THRESHOLDS["failed_jobs"]:
        problems.append(f"{r['n']} hibás feldolgozás az elmúlt 24 órában")

    r = await conn.fetchrow("""
        SELECT count(*) AS n FROM data_quality_event
        WHERE severity = 'critical' AND resolved_at IS NULL
    """)
    if r["n"] > THRESHOLDS["critical_events"]:
        problems.append(f"{r['n']} nyitott critical esemény")

    # Enable A3 only once the deployment has a heartbeat producer.
    stale_receiver_interval = os.environ.get("STALE_RECEIVER_INTERVAL", "").strip()
    if stale_receiver_interval:
        r = await conn.fetchrow(
            """
            SELECT count(*) AS n FROM ais_receiver_site
            WHERE status = 'active'
              AND (last_seen_at IS NULL
                   OR last_seen_at < now() - $1::text::interval)
            """,
            stale_receiver_interval,
        )
        if r["n"] > 0:
            problems.append(
                f"{r['n']} vevő nem adott heartbeatot {stale_receiver_interval} óta (A3)"
            )

    # --- A5: a poziciofedettseg (a 20% hatar) ---
    # **A `vessel_last_position` nezet oszlopa `ts`** (a `02` §5.1) ->
    # **nem `last_position_ts`** -> **a `ts` a frissessegi hatar**.
    #
    # **A HATAR A FRISSITESI GYAKORISAGHOZ IGAZODIK** (a
    # `STALE_POSITION_INTERVAL` env var) -> **a napi CSV-lehuzas mellett
    # az 1 oras hatar MINDIG stale-et jelezne** (a poziciok atlagosan
    # 12 orasak) -> **a watchdog orankent hibaallapotban lenne** ->
    # **az alapertelmezes 1 nap** (a napi lehuzas) -> **az R2-ben (az
    # elo MQTT) 1 perc** -> **a `STALE_RECEIVER_INTERVAL` mintaja**.
    stale_position_interval = os.environ.get("STALE_POSITION_INTERVAL", "1 day")
    r = await conn.fetchrow(
        """
        SELECT max(ts) AS newest,
               count(*) AS total,
               (max(ts) IS NULL
                  OR max(ts) < now() - $1::text::interval) AS stale
        FROM vessel_last_position
        """,
        stale_position_interval,
    )
    if r["total"] > 0 and r["stale"]:
        problems.append(
            f"A pozíciófrissítés elmaradt (a legfrissebb pozíció: "
            f"{r['newest']}, a határ: {stale_position_interval}) (A5)"
        )

    # --- A6: egy particio > 5 GB ---
    r = await conn.fetchrow("""
        SELECT count(*) AS n FROM (
            SELECT c.relname
            FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relkind IN ('r','p')
              -- **A `5 * 1024 * 1024 * 1024` INT4-BEN TULCSORDUL**
              -- -> **a PostgreSQL integer literalkent szamolja** ->
              -- **"integer out of range"** -> **a watchdog MINDEN
              -- ellenorzese elbukott** (a NAS-proban) ->
              -- **a `::bigint` a szorzat ele** -> **a hatar 5 GiB**.
              AND pg_total_relation_size(c.oid) > 5::bigint * 1024 * 1024 * 1024
        ) t
    """)
    if r["n"] > 0:
        problems.append(f"{r['n']} partíció nagyobb 5 GB-nál (A6)")

    # --- A7: a lekérdezesi latencia (a mean_exec_time) ---
    # **A `pg_stat_statements` extension a custom image-ben van a
    # `shared_preload_libraries`-ben**, de **a DB-be nem biztos, hogy
    # bele van telepitve** -> **ha nincs, a metric nem elerheto** ->
    # **figyelmeztetes, nem bukas**.
    try:
        r = await conn.fetchrow("""
            SELECT count(*) AS n FROM pg_stat_statements
            WHERE mean_exec_time > 100 AND calls > 10
        """)
    except (asyncpg.UndefinedTableError, asyncpg.InsufficientPrivilegeError):
        print(
            "FIGYELEM: a pg_stat_statements extension nincs a DB-ben vagy "
            "a watchdog szerep nem olvashatja -> a lekérdezési latencia (A7) nem mérhető",
            file=sys.stderr,
        )
    else:
        if r["n"] > 0:
            problems.append(f"{r['n']} lekérdezés lassabb 100 ms-nál (A7)")

    # --- A8: a lemez megtelt ---
    # **A meres HIBA nem abortalhatja a tobbi ellenorzest** ->
    # **a hiba maga egy problema** -> **a tobbi feltetel is lefut**.
    try:
        disk_pct = disk_usage_percent()
    except (OSError, ValueError, AttributeError) as exc:
        problems.append(f"a lemez használata nem mérhető ({exc}) (A8)")
    else:
        if disk_pct > 85:
            problems.append(f"a lemez {disk_pct:.0f}%-on tele (a határ 85%) (A8)")

    # --- A9: a visszaallitasi proba (a job_run 'restore-drill') ---
    # **KET ESET RIASZT**: (1) az elmult 8 napban volt sikertelen proba;
    # (2) az elmult 8 napban EGYALTALAN NEM volt sikeres proba (a proba
    # elmaradt / nincs utemezve) -> **a csendes "nincs sor" nem jelenti
    # azt, hogy a visszaallithatosag rendben van** (a `fejlesztesi-iranyok`
    # 16. pontja).
    r = await conn.fetchrow("""
        SELECT count(*) FILTER (WHERE status <> 'success') AS failed,
               count(*) FILTER (WHERE status = 'success') AS succeeded
        FROM job_run
        WHERE job_name = 'restore-drill'
          AND started_at > now() - interval '8 days'
    """)
    if r["failed"] > 0:
        problems.append(f"{r['failed']} sikertelen visszaállítási próba (A9)")
    elif r["succeeded"] == 0:
        problems.append("8 napja nem volt sikeres visszaállítási próba (A9)")

    # --- A10: a job_run 24 orara nem futott ---
    r = await conn.fetchrow("""
        SELECT count(*) AS n FROM job_run
        WHERE started_at > now() - interval '24 hours'
    """)
    if r["n"] == 0:
        problems.append("24 óra alatt nem futott egyetlen job_run sem (A10)")

    return problems


def _database_dsn() -> str:
    """**A DB URL** -> **az `asyncpg` nem ismeri a `+asyncpg` utotagot**.

    **A WATCHDOGNAK A SUPERUSER KAPCSOLAT KELL** -> **a `cron.job`
    (a `pg_cron` katalogusa) es a `job_run` tabla csak a superusernek
    olvashato** (a `02` §9: a `public_api` szerep a publikus olvasasra
    van szukkentve) -> **a `DATABASE_URL` (a `public_api`) NEM elég** ->
    **a `MIGRATION_DATABASE_URL` (a `postgres` superuser) kell**.

    **A NAS-PROBABAN DERULT KI:** a `job_run` olvasasa
    "permission denied for table job_run" hibaval elbukott -> **a
    visszaallitasi proba (az A9) ellenorzese SOHA nem futott le**.

    **A sorrend:** **a `WATCHDOG_DATABASE_URL`** (a kesz, csak-olvaso
    `vt_watchdog_reader` szerep; a `deploy.sh` az app-env allowlistjebe
    teszi, a superuser jelszo nem kerul a kontenerbe) -> **a
    `MIGRATION_DATABASE_URL`** (a superuser) -> **a `DATABASE_URL`** (a
    kesz kulcs, a nem elegendo atmeneti allapot).
    """
    for name in ("WATCHDOG_DATABASE_URL", "MIGRATION_DATABASE_URL", "DATABASE_URL"):
        url = os.environ.get(name, "")
        if url:
            return url.replace("postgresql+asyncpg://", "postgresql://")
    raise SystemExit(
        "HIBA: a DB URL nincs beallitva (a kontener env-je vagy a .env): "
        "a WATCHDOG_DATABASE_URL vagy a MIGRATION_DATABASE_URL kell"
    )


async def main() -> int:
    """A watchdog belepesi pontja."""
    dsn = _database_dsn()
    try:
        conn = await asyncpg.connect(dsn)
        try:
            problems = await check(conn)
        finally:
            await conn.close()
    except (asyncpg.PostgresError, OSError) as exc:
        print(f"HIBA: a watchdog adatbázis-ellenőrzése sikertelen: {exc}", file=sys.stderr)
        raise
    if not problems:
        print("a watchdog nem talalt problemat")
        return 0
    for problem in problems:
        print(f"HIBA: {problem}", file=sys.stderr)
    # **A nem nulla kilepesi kód a cron logban is lathato** ->
    # **a riasztas mellett a hoston is nyom marad**.
    return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
