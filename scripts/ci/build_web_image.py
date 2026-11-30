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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--latest-tag")
    parser.add_argument("--site-url", required=True, type=_http_url)
    parser.add_argument("--public-api-base-url", required=True, type=_http_url)
    args = parser.parse_args()

    docker = shutil.which("docker")
    if not docker:
        raise SystemExit("HIBA: a docker nem található")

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
