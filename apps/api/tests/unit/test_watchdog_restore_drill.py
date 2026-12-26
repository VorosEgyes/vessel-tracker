import importlib.util
import os
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
spec = importlib.util.spec_from_file_location("watchdog", ROOT / "infra/watchdog/watchdog.py")
watchdog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watchdog)


@pytest.mark.parametrize(("newest_age", "exit_code"), [(None, 1), (6, 0), (7, 1)])
def test_weekly_pull_check_uses_newest_snapshot(tmp_path, newest_age, exit_code):
    now = int(time.time())
    if newest_age is not None:
        for filename, age in (("ais-a.db", newest_age), ("ais-z.db", 12)):
            snapshot = tmp_path / filename
            snapshot.touch()
            timestamp = now - age * 86400
            os.utime(snapshot, (timestamp, timestamp))

    result = subprocess.run(
        ["bash", str(ROOT / "infra/watchdog/check-pull.sh")],
        env=os.environ | {"AIS_DATA_DIR": str(tmp_path)},
        capture_output=True,
        text=True,
    )
    assert result.returncode == exit_code, result.stderr
    assert ("HIBA:" in result.stderr) == bool(exit_code)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("failed", "succeeded", "expected"),
    [
        (0, 1, None),
        (1, 1, "1 sikertelen visszaállítási próba (A9)"),
        (0, 0, "8 napja nem volt sikeres visszaállítási próba (A9)"),
    ],
)
async def test_a9_reports_failed_or_missing_drills(monkeypatch, failed, succeeded, expected):
    class Connection:
        async def fetchrow(self, query, *args):
            if "vessel_last_position" in query:
                return {"stale": 0, "total": 0}
            if "job_name = 'restore-drill'" in query:
                return {"failed": failed, "succeeded": succeeded}
            if "24 hours" in query and "status IN" not in query:
                return {"n": 1}
            return {"n": 0}

    monkeypatch.setattr(watchdog, "disk_usage_percent", lambda: 10)
    problems = await watchdog.check(Connection())

    assert problems == ([expected] if expected else [])


@pytest.mark.asyncio
@pytest.mark.parametrize("interval", ["", "10 days"])
async def test_heartbeat_requires_configuration(monkeypatch, interval):
    class Connection:
        async def fetchrow(self, query, *args):
            if "ais_receiver_site" in query:
                assert args == ("10 days",)
                return {"n": 1}
            if "vessel_last_position" in query:
                return {"total": 0}
            if "job_name = 'restore-drill'" in query:
                return {"failed": 0, "succeeded": 1}
            if "24 hours" in query and "status IN" not in query:
                return {"n": 1}
            return {"n": 0}

    monkeypatch.setenv("STALE_RECEIVER_INTERVAL", interval)
    monkeypatch.setattr(watchdog, "disk_usage_percent", lambda: 10)
    problems = await watchdog.check(Connection())

    assert problems == (["1 vevő nem adott heartbeatot 10 days óta (A3)"] if interval else [])


@pytest.mark.asyncio
async def test_the_disk_check_failure_does_not_hide_the_other_problems(monkeypatch):
    """**A lemez meresnek nem szabad MEGHIUSITANIA a tobbi ellenorzest**
    -> **a hiba maga egy problema** -> **a valodi riasztasok is kimennek**.
    """

    class Connection:
        async def fetchrow(self, query, *args):
            if "vessel_last_position" in query:
                return {"stale": 0, "total": 0}
            if "job_name = 'restore-drill'" in query:
                return {"failed": 0, "succeeded": 1}
            if "24 hours" in query and "status IN" not in query:
                return {"n": 0}
            return {"n": 0}

    def broken_disk():
        raise FileNotFoundError(2, "No such file or directory", "/var/lib/postgresql")

    monkeypatch.setattr(watchdog, "disk_usage_percent", broken_disk)
    problems = await watchdog.check(Connection())

    assert any("nem mérhető" in problem and "(A8)" in problem for problem in problems)
    assert any("(A10)" in problem for problem in problems)


def test_the_disk_path_defaults_to_an_existing_directory(monkeypatch):
    """**A kontenerben nincs `/var/lib/postgresql`** -> **a default a
    gyokerc** -> **a `os.statvfs` nem dob**.
    """
    monkeypatch.delenv("WATCHDOG_DISK_PATH", raising=False)
    usage = watchdog.disk_usage_percent()
    assert 0 <= usage <= 100


@pytest.mark.asyncio
async def test_database_access_failure_is_reported(monkeypatch, capsys):
    async def fail(_dsn):
        raise watchdog.asyncpg.InsufficientPrivilegeError("test")

    monkeypatch.setenv("DATABASE_URL", "postgresql://test@localhost/test")
    monkeypatch.setattr(watchdog.asyncpg, "connect", fail)
    with pytest.raises(watchdog.asyncpg.InsufficientPrivilegeError):
        await watchdog.main()
    printed = capsys.readouterr()
    assert "(A9)" not in printed.err
    assert "sikertelen" in printed.err


def test_the_watchdog_has_no_telegram_dependency():
    """**A Telegram-riasztás nem kell** (a felhasználó döntése,
    2026-12-12) -> **a watchdognak nincs kulcsigénye** -> **a hiba a
    naplóban és a kilépési kódban látszik**.
    """
    source = (ROOT / "infra/watchdog/watchdog.py").read_text()
    assert "api.telegram.org" not in source
    assert "TELEGRAM_BOT_TOKEN" not in source
    assert "TELEGRAM_CHAT_ID" not in source
    assert "httpx" not in source


def test_the_watchdog_uses_a_privileged_database_url(monkeypatch):
    """**A `cron.job` (a `pg_cron` katalogusa) es a `job_run` tabla csak a
    superusernek olvashato** (a `02` §9: a `public_api` a publikus
    olvasasra van szukkentve) -> **a `DATABASE_URL` (a `public_api`) NEM
    elég** -> **a watchdognak a superuser kell** ->
    **a NAS-proban: "permission denied for table job_run"** ->
    **a visszaallitasi proba (az A9) ellenorzese SOHA nem futott le**.

    **A sorrend:** a `WATCHDOG_DATABASE_URL` -> a
    `MIGRATION_DATABASE_URL` (a superuser) -> a `DATABASE_URL` (a kesz
    kulcs, a nem elegendo atmeneti allapot).
    """
    monkeypatch.setenv("WATCHDOG_DATABASE_URL", "postgresql+asyncpg://a:b@host/w")
    monkeypatch.setenv("MIGRATION_DATABASE_URL", "postgresql+asyncpg://c:d@host/m")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://e:f@host/d")
    assert watchdog._database_dsn() == "postgresql://a:b@host/w"

    monkeypatch.delenv("WATCHDOG_DATABASE_URL")
    assert watchdog._database_dsn() == "postgresql://c:d@host/m"

    monkeypatch.delenv("MIGRATION_DATABASE_URL")
    assert watchdog._database_dsn() == "postgresql://e:f@host/d"


def test_the_watchdog_without_a_database_url_fails_loudly(monkeypatch):
    """**Nincs DB URL** -> **a hiba vilagos** (nem egy csendes
    "everything is fine")**.
    """
    for name in ("WATCHDOG_DATABASE_URL", "MIGRATION_DATABASE_URL", "DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(SystemExit):
        watchdog._database_dsn()


def test_the_interval_parameter_is_cast_on_the_server(monkeypatch):
    """**AZ `asyncpg` NEM fogad stringet `interval` helyett** (a
    PostgreSQL `timestamptz - interval` operandusa) -> **a tipust a
    lekérdezésből találja ki** -> **a stringet Python-oldalon akarna
    konvertalni** -> **"invalid input for query argument $1: '10
    days'"** -> **a `$1::text::interval` a szerveren csupasz sztringet
    castol** -> **a Python-oldali konverzio nem kell**.

    **A NAS-PROBABAN DERULT KI:** a watchdog a DB elerese utan ezzel
    elbukott (a heartbeat-ellenorzes).
    """
    source = (ROOT / "infra/watchdog/watchdog.py").read_text()
    assert "now() - $1::text::interval" in source
    assert "now() - $1::interval" not in source


def test_the_partition_size_threshold_does_not_overflow():
    """**A `5 * 1024 * 1024 * 1024` INT4-BEN TULCSORDUL** -> **a
    PostgreSQL integer literalkent szamolja** -> **"integer out of
    range"** -> **a watchdog az A6 (a particioméret) ellenorzesen
    elbukott** -> **a tobbi ellenorzes sem futott le**.

    **A NAS-PROBABAN DERULT KI.**
    """
    source = (ROOT / "infra/watchdog/watchdog.py").read_text()
    assert "5::bigint * 1024 * 1024 * 1024" in source
    assert "> 5 * 1024 * 1024 * 1024" not in source
