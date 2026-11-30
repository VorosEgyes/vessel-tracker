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
    assert sent == [watchdog.RESTORE_DRILL_BLOCKED]
