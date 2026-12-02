#!/usr/bin/env python3
"""Build a web image from the target environment's live public API."""

from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import subprocess
from urllib.parse import urlsplit

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def _http_url(value: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None:
        raise argparse.ArgumentTypeError("an HTTP(S) URL without credentials is required")
    return value


def _catalogue_count(base_url: str) -> int:
    """A celkornyezet katalogusának merete (a `per_page=1` mellett a
    `meta.total` a teljes darabszam)."""
    import json
    import urllib.request

    url = f"{base_url.rstrip('/')}/api/v1/vessels?area=duna&per_page=1"
    with urllib.request.urlopen(url, timeout=30) as response:
        payload = json.loads(response.read().decode("utf-8"))
    meta = payload.get("meta") or {}
    return int(meta.get("total") or 0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--latest-tag")
    parser.add_argument("--site-url", required=True, type=_http_url)
    parser.add_argument("--public-api-base-url", required=True, type=_http_url)
    parser.add_argument(
        "--allow-empty-catalogue",
        action="store_true",
        help="a ures katalogus is megengedett (a helyi proba)",
    )
    args = parser.parse_args()

    docker = shutil.which("docker")
    if not docker:
        raise SystemExit("HIBA: a docker nem található")

    # **A KATALOGUS NEM lehet URES** -> **a build egy ures oldalt adna**
    # -> **a deploy zold lenne, de a site ures** (a `07` §9: a smoke
    # teszt csak figyelmeztet) -> **a build itt elbukik**.
    if not args.allow_empty_catalogue:
        try:
            total = _catalogue_count(args.public_api_base_url)
        except Exception as exc:
            raise SystemExit(
                f"HIBA: a célkörnyezet katalógusa nem elérhető ({args.public_api_base_url}): {exc}"
            ) from None
        if total < 1:
            raise SystemExit(
                "HIBA: a célkörnyezet katalógusa üres -> a statikus build "
                "üres oldalakat adna -> a deploy nem folytatható "
                "(előbb töltsd be az adatot)"
            )
        print(f"a katalógus {total} hajót tartalmaz")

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
        f"API_BASE_URL={args.public_api_base_url}",
        "--build-arg",
        f"PUBLIC_API_BASE_URL={args.public_api_base_url}",
    ]
    if args.latest_tag:
        command.extend(["-t", args.latest_tag])
    command.append(".")
    subprocess.run(command, cwd=REPO_ROOT, env=dict(os.environ), check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
