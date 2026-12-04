#!/usr/bin/env python3
"""Measure performance on a private synthetic vessel database."""

import argparse
import functools
import http.server
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import sqlalchemy as sa
from build_frontend import REPO_ROOT, _run_command, _wait_for_health
from run_integration import _run_migrations, _start_pgserver

LIMITS_MS = {
    "catalog": 800,
    "catalog_identifier": 800,
    "catalog_destination": 800,
    "catalog_filtered": 800,
    "catalog_literal": 800,
    "detail": 400,
    "search": 200,
    "search_literal": 200,
}
MOVING_LIMITS_MS = {"moving_true": 800, "moving_false": 800}
MIN_REQUESTS = 20


def verify_stats(path: Path, limits: dict[str, int] = LIMITS_MS) -> None:
    rows = json.loads(path.read_text(encoding="utf-8"))
    for name, limit in limits.items():
        if name not in rows:
            raise RuntimeError(f"No {name} performance samples")
        row = rows[name]
        count = row["count"]
        failures = row["failures"]
        interrupted = row["interrupted"]
        sample_count = row["sample_count"]
        p95 = row["p95"]
        if not isinstance(p95, (int, float)):
            raise RuntimeError(f"No valid {name} p95 measurement")
        print(
            f"{name}: {count} requests, {failures} failures, {interrupted} interrupted, "
            f"{sample_count} samples, p95 {p95:g} ms (limit < {limit} ms)"
        )
        if (
            count < MIN_REQUESTS
            or failures
            or interrupted
            or sample_count != count
            or not 0 <= p95 < limit
        ):
            raise RuntimeError(f"{name} API performance check failed")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", action="store_true", help="also measure browser page loads")
    parser.add_argument("--moving", action="store_true", help="measure movement-filtered lists")
    args = parser.parse_args()
    if args.browser and args.moving:
        parser.error("--moving is a separate API diagnostic, not a browser performance test")

    def terminate(signum, _frame):
        raise SystemExit(128 + signum)

    previous = signal.signal(signal.SIGTERM, terminate)
    try:
        return _run(browser=args.browser, moving=args.moving)
    finally:
        signal.signal(signal.SIGTERM, previous)


def _run(*, browser: bool, moving: bool = False) -> int:
    locust = shutil.which("locust")
    if not locust:
        raise RuntimeError("locust is required for the API performance diagnostic")
    pnpm = shutil.which("pnpm") if browser else None
    if browser and not pnpm:
        raise RuntimeError("pnpm is required for browser performance tests")
    os.environ["DATABASE_URL"] = _start_pgserver()
    _run_migrations()
    engine = sa.create_engine(
        os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://"),
        poolclass=sa.pool.NullPool,
    )
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text("""
                    INSERT INTO vessel (slug, sort_name, vessel_type_code, flag_country_code)
                    SELECT 'perf-vessel-' || n, 'PERF VESSEL ' || n,
                           (SELECT code FROM vessel_type LIMIT 1),
                           (SELECT code FROM country LIMIT 1)
                    FROM generate_series(1, 300) AS n
                """)
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_i18n (vessel_id, lang, name)
                    SELECT id, 'hu', sort_name FROM vessel WHERE slug LIKE 'perf-vessel-%'
                """)
            )
            conn.execute(
                sa.text("""
                    UPDATE vessel_i18n SET name = name || '%'
                    WHERE vessel_id IN (
                        SELECT id FROM vessel WHERE slug LIKE 'perf-vessel-%'
                        ORDER BY id OFFSET 1 LIMIT 120
                    )
                """)
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel (slug, sort_name, operating_area, vessel_type_code,
                                        flag_country_code, passenger_capacity)
                    SELECT 'perf-lake-' || n, 'PERF LAKE ' || n, 'balaton',
                           (SELECT code FROM vessel_type LIMIT 1),
                           (SELECT code FROM country LIMIT 1), n
                    FROM generate_series(1, 100) AS n
                """)
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_i18n (vessel_id, lang, name)
                    SELECT id, 'hu', sort_name FROM vessel WHERE slug LIKE 'perf-lake-%'
                """)
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, is_primary, origin)
                    SELECT id, 'national_reg_no', 'PERF-REG-1', false, 'official'
                    FROM vessel WHERE slug = 'perf-vessel-1'
                """)
            )
            conn.execute(
                sa.text("""
                    WITH destination AS (
                        INSERT INTO port (code, unlocode, port_type, waterway_id, country_code)
                        VALUES ('PERF-DESTINATION', 'ZZQ9Z', 'public_port',
                                (SELECT id FROM waterway WHERE code = 'DUNA'), 'HU')
                        RETURNING id
                    )
                    UPDATE vessel SET destination_port_id = (SELECT id FROM destination)
                    WHERE slug = 'perf-vessel-1'
                """)
            )
            if moving:
                conn.execute(
                    sa.text("""
                        UPDATE vessel SET last_position_ts = CASE
                            WHEN (substring(slug from '[0-9]+$')::int % 4) = 2
                                THEN now() - interval '25 hours'
                            ELSE now()
                        END
                        WHERE slug LIKE 'perf-vessel-%'
                          AND (substring(slug from '[0-9]+$')::int % 4) <> 3
                    """)
                )
                conn.execute(
                    sa.text("""
                        INSERT INTO position (vessel_id, ts, sog_mps)
                        SELECT id, last_position_ts,
                               CASE WHEN (substring(slug from '[0-9]+$')::int % 4) = 1
                                    THEN 0 ELSE 1 END
                        FROM vessel WHERE slug LIKE 'perf-vessel-%'
                          AND last_position_ts IS NOT NULL
                    """)
                )
            else:
                conn.execute(
                    sa.text("""
                          INSERT INTO position (vessel_id, ts, river_km, river_section_id)
                          SELECT id, now(), 1642, (SELECT id FROM river_section WHERE code = 'DUNA-01')
                          FROM vessel WHERE slug = 'perf-vessel-1'
                    """)
                )
            vessel_id = conn.scalar(sa.text("SELECT id FROM vessel WHERE slug = 'perf-vessel-1'"))
            count = conn.scalar(sa.text("SELECT count(*) FROM vessel"))
            if vessel_id is None or count != 400:
                raise RuntimeError("Failed to create the 400-vessel performance dataset")
    finally:
        engine.dispose()

    with tempfile.TemporaryDirectory(prefix="vt-perf-") as directory:
        return _run_servers(locust, pnpm, str(vessel_id), Path(directory), moving=moving)


def _run_servers(
    locust: str, pnpm: str | None, vessel_id: str, directory: Path, *, moving: bool = False
) -> int:
    env = dict(os.environ, PERF_VESSEL_ID=vessel_id)
    web_server = None
    web_thread = None
    if pnpm is not None:
        output = directory / "web"
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=output)
        web_server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        web_thread = threading.Thread(target=web_server.serve_forever, daemon=True)
        web_url = f"http://127.0.0.1:{web_server.server_port}"
        env.update(
            SITE_URL=web_url,
            PERF_BASE_URL=web_url,
            PERF_OUTPUT_DIR=str(directory / "playwright"),
            CORS_ORIGINS=json.dumps([web_url]),
        )

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(128)
        url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        env.update(API_BASE_URL=url, PUBLIC_API_BASE_URL=url)
        api = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "duna.main:app",
                "--fd",
                str(listener.fileno()),
                "--log-level",
                "warning",
            ],
            cwd=REPO_ROOT,
            env=env,
            pass_fds=(listener.fileno(),),
        )
        try:
            _wait_for_health(url)
            if api.poll() is not None:
                raise RuntimeError("The performance API exited before the load test")
            if pnpm is not None:
                _run_command(
                    [pnpm, "--filter", "./apps/web", "build", "--outDir", str(output)],
                    env=env,
                )
                assert web_thread is not None
                web_thread.start()
            _run_load(locust, pnpm, url, env, directory, moving=moving)
            if api.poll() is not None:
                raise RuntimeError("The performance API exited during the load test")
        finally:
            if web_thread is not None and web_thread.is_alive():
                assert web_server is not None
                web_server.shutdown()
                web_thread.join()
            if web_server is not None:
                web_server.server_close()
            api.terminate()
            try:
                api.wait(timeout=15)
            except subprocess.TimeoutExpired:
                api.kill()
                api.wait()
    return 0


def _run_load(
    locust: str,
    pnpm: str | None,
    url: str,
    env: dict[str, str],
    directory: Path,
    *,
    moving: bool = False,
) -> None:
    seconds = 60 if pnpm is not None else 20
    stats = directory / "results.json"
    ready = directory / "load-ready"
    finished = directory / "load-finished"
    env.update(
        PERF_STATS_PATH=str(stats),
        PERF_READY_PATH=str(ready),
        PERF_FINISHED_PATH=str(finished),
        PERF_LOAD_SECONDS=str(seconds),
        PERF_MOVING="1" if moving else "0",
    )
    command = [
        locust,
        "-f",
        str(REPO_ROOT / "tests/perf/api_locustfile.py"),
        "--headless",
        "--host",
        url,
        "--users",
        "5",
        "--spawn-rate",
        "5",
        "--run-time",
        f"{seconds + 2}s",
        "--stop-timeout",
        "15",
        "--only-summary",
        "MovingUser" if moving else "CatalogUser",
    ]
    load = subprocess.Popen(command, cwd=REPO_ROOT, env=env)
    try:
        if pnpm is not None:
            deadline = time.monotonic() + 15
            while not ready.exists():
                if load.poll() is not None:
                    raise RuntimeError("Locust exited before the browser test started")
                if time.monotonic() >= deadline:
                    raise RuntimeError("Locust did not start the browser test load in time")
                time.sleep(0.1)
            _run_command(
                [
                    pnpm,
                    "--filter",
                    "./apps/web",
                    "exec",
                    "playwright",
                    "test",
                    "--config",
                    "playwright.perf.config.mjs",
                ],
                env=env,
                timeout=60,
            )
            if finished.exists() or load.poll() is not None:
                raise RuntimeError("The API load ended before browser measurements completed")
        if load.wait(timeout=seconds + 20) != 0:
            raise RuntimeError("Locust performance test failed")
        verify_stats(stats, MOVING_LIMITS_MS if moving else LIMITS_MS)
    finally:
        if load.poll() is None:
            load.terminate()
            try:
                load.wait(timeout=20)
            except subprocess.TimeoutExpired:
                load.kill()
                load.wait()


if __name__ == "__main__":
    raise SystemExit(main())
