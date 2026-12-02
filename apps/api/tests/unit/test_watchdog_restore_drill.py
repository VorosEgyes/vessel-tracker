import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
spec = importlib.util.spec_from_file_location("watchdog", ROOT / "infra/watchdog/watchdog.py")
watchdog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watchdog)


@pytest.mark.asyncio
@pytest.mark.parametrize("failed_drill", [False, True])
async def test_a9_reports_blocked_even_with_recent_success(monkeypatch, failed_drill):
    class Connection:
        async def fetchrow(self, query, *args):
            if "vessel_last_position" in query:
                return {"stale": 0, "total": 0}
            if "job_name = 'restore-drill'" in query:
                jobs = ["success", *(["failed"] if failed_drill else [])]
                return {"n": sum(status != "success" for status in jobs)}
            if "24 hours" in query and "status IN" not in query:
                return {"n": 1}
            return {"n": 0}

    monkeypatch.setattr(watchdog, "disk_usage_percent", lambda: 10)
    problems = await watchdog.check(Connection())

    assert any("blokkolva" in problem and "(A9)" in problem for problem in problems)
    assert any("sikertelen visszaállítási próba" in problem for problem in problems) == failed_drill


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
                return {"n": 0}
            if "24 hours" in query and "status IN" not in query:
                return {"n": 0}
            return {"n": 0}

    def broken_disk():
        raise FileNotFoundError(2, "No such file or directory", "/var/lib/postgresql")

    monkeypatch.setattr(watchdog, "disk_usage_percent", broken_disk)
    problems = await watchdog.check(Connection())

    assert any("nem mérhető" in problem and "(A8)" in problem for problem in problems)
    # **a tobbi ellenorzes is lefutott** -> **a drill blokkolasa is kiment**.
    assert any("blokkolva" in problem for problem in problems)


def test_the_disk_path_defaults_to_an_existing_directory(monkeypatch):
    """**A kontenerben nincs `/var/lib/postgresql`** -> **a default a
    gyokerc** -> **a `os.statvfs` nem dob**.
    """
    monkeypatch.delenv("WATCHDOG_DISK_PATH", raising=False)
    usage = watchdog.disk_usage_percent()
    assert 0 <= usage <= 100


@pytest.mark.asyncio
async def test_a9_reported_when_watchdog_database_access_fails(monkeypatch):
    sent = []

    async def fail(_dsn):
        raise watchdog.asyncpg.InsufficientPrivilegeError("test")

    async def notify(messages):
        sent.extend(messages)

    monkeypatch.setenv("DATABASE_URL", "postgresql://test@localhost/test")
    monkeypatch.setattr(watchdog.asyncpg, "connect", fail)
    monkeypatch.setattr(watchdog, "notify", notify)
    with pytest.raises(watchdog.asyncpg.InsufficientPrivilegeError):
        await watchdog.main()
    # **A hiba IS egy riasztas** -> **a kezelo tudjon rola** ->
    # **nem csak a drill-blokkolas megy ki**.
    assert sent[0] == watchdog.RESTORE_DRILL_BLOCKED
    assert len(sent) == 2
    assert "nem futott le" in sent[1]
