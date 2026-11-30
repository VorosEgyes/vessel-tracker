#!/usr/bin/env python3
"""A **web image** buildje a valódi API-val (a `07` §3.2).

**A static Astro build a KATALOGUST az API-bol tolti be** (a `05` §1:
a `getStaticPaths` a build idoeben hivja az API-t) -> **a Docker buildnek
elérheto API kell** -> **a build elott elinditunk egyet** (a sajat
ideiglenes PostgreSQL-junkkel es az `uvicorn`-nal) -> **a Docker builder
a `--network=host` miatt a gazda loopback-jen eri el**.

**A `--network=host` Linux-only** -> **a GitHub runner Linux** ->
**a macOS-on a script nem mukodik** (a `just build-frontend` az ottani
mindenommal mukodo ut).

Hasznalat:
    uv run python scripts/ci/build_web_image.py --tag vessel-tracker-web:ci
"""

from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def _run_command(command: list[str], env: dict[str, str]) -> None:
    """Egy parancs futtatasa a repo gyokereben."""
    print(f"==> {' '.join(command)}")
    result = subprocess.run(command, cwd=str(REPO_ROOT), env=env)
    if result.returncode != 0:
        raise RuntimeError(f"a parancs elbukott (exit {result.returncode}): {' '.join(command)}")


def _start_pgserver() -> str:
    """Egy ideiglenes PostgreSQL a `pgserver`-rel -> **a `DATABASE_URL`**."""
    import pgserver

    pgdata = pathlib.Path(tempfile.mkdtemp(prefix="vt-webimg-pgdata-"))
    server = pgserver.get_server(str(pgdata), cleanup_mode="delete")
    url = server.get_uri()
    if url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]
    return url


def _run_migrations() -> None:
    """**Az Alembic `upgrade head`** (a `db/migrations/`)."""
    import alembic.command
    import alembic.config

    ini = REPO_ROOT / "alembic.ini"
    config = alembic.config.Config(str(ini))
    cwd = pathlib.Path.cwd()
    try:
        os.chdir(ini.parent)
        alembic.command.upgrade(config, "head")
    finally:
        os.chdir(cwd)


def _free_port() -> int:
    """Egy szabad TCP port."""
    import socket

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_health(base_url: str, timeout: float = 60.0) -> None:
    """**A `/health` megvarasa** -> **az API kesz.**"""
    deadline = time.monotonic() + timeout
    last: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/health", timeout=2) as resp:
                if resp.status == 200:
                    return
        except (urllib.error.URLError, OSError) as exc:
            last = exc
        time.sleep(0.5)
    raise RuntimeError(f"az API nem indult el ({base_url}/health): {last}")


def main() -> int:
    """A web image buildje."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", default="vessel-tracker-web:ci", help="az image neve")
    parser.add_argument(
        "--latest-tag",
        default=None,
        help="a masodik tag (a `:latest`) -> **a build mindket taggel megy**",
    )
    parser.add_argument(
        "--site-url",
        default=os.environ.get("SITE_URL", "http://localhost:4321"),
        help="a site URL (a `SITE_URL`)",
    )
    parser.add_argument(
        "--public-api-base-url",
        default=os.environ.get("PUBLIC_API_BASE_URL"),
        help="a bongeszo oldali API URL (a `PUBLIC_API_BASE_URL`)",
    )
    args = parser.parse_args()

    docker = shutil.which("docker")
    if not docker:
        raise SystemExit("HIBA: a docker nem talalhato -> a web image nem buildelheto")

    if not os.environ.get("DATABASE_URL"):
        os.environ["DATABASE_URL"] = _start_pgserver()
        print("a ideiglenes PostgreSQL elindult")
    _run_migrations()

    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    public_url = args.public_api_base_url or base_url

    api = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "duna.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=str(REPO_ROOT),
        env=dict(os.environ),
    )
    try:
        _wait_for_health(base_url)
        print(f"az API fut: {base_url}")
        # **A `--network=host`** -> **a builder a gazda loopback-jet
        # eri el** -> **a build a felszolo API-bol tolti be a
        # katalogust**.
        command = [
            docker,
            "build",
            "--network=host",
            "-f",
            "apps/web/Dockerfile",
            "-t",
            args.tag,
            "--build-arg",
            f"SITE_URL={args.site_url}",
            "--build-arg",
            f"API_BASE_URL={base_url}",
            "--build-arg",
            f"PUBLIC_API_BASE_URL={public_url}",
        ]
        if args.latest_tag:
            # **A masodik tag** -> **a push mindkettohoz mukodjon**
            # (a 2026-11-30-i CI: a build jo volt, de a `:latest` push
            # elbukott, mert **a build csak egy taggel ment**).
            command += ["-t", args.latest_tag]
        command.append(".")
        _run_command(command, env=dict(os.environ))
    finally:
        api.terminate()
        try:
            api.wait(timeout=15)
        except subprocess.TimeoutExpired:  # pragma: no cover
            api.kill()
    print(f"OK: a web image kesz: {args.tag}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
