import importlib.util
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
spec = importlib.util.spec_from_file_location(
    "build_web_image", ROOT / "scripts/ci/build_web_image.py"
)
assert spec is not None and spec.loader is not None
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def test_image_build_uses_target_api_for_both_build_and_browser(monkeypatch):
    calls = []
    monkeypatch.setattr(runner.shutil, "which", lambda _: "/usr/bin/docker")
    monkeypatch.setattr(runner.subprocess, "run", lambda command, **kwargs: calls.append(command))
    monkeypatch.setattr(runner, "_catalogue_count", lambda _: 42)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_web_image.py",
            "--tag",
            "example:sha",
            "--site-url",
            "https://site.example",
            "--public-api-base-url",
            "https://api.example",
        ],
    )
    assert runner.main() == 0
    assert "API_BASE_URL=https://api.example" in calls[0]
    assert "PUBLIC_API_BASE_URL=https://api.example" in calls[0]


def test_image_build_rejects_an_empty_catalogue(monkeypatch):
    """**Az ures katalogus buildhiba** -> **a zold deploy ures oldalt adna**."""
    calls = []
    monkeypatch.setattr(runner.shutil, "which", lambda _: "/usr/bin/docker")
    monkeypatch.setattr(runner.subprocess, "run", lambda command, **kwargs: calls.append(command))
    monkeypatch.setattr(runner, "_catalogue_count", lambda _: 0)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_web_image.py",
            "--tag",
            "example:sha",
            "--site-url",
            "https://site.example",
            "--public-api-base-url",
            "https://api.example",
        ],
    )
    with pytest.raises(SystemExit):
        runner.main()
    assert calls == []


def test_image_build_allows_an_empty_catalogue_when_explicitly_allowed(monkeypatch):
    """**A `--allow-empty-catalogue` a helyi proba** -> **a build halad**."""
    calls = []
    monkeypatch.setattr(runner.shutil, "which", lambda _: "/usr/bin/docker")
    monkeypatch.setattr(runner.subprocess, "run", lambda command, **kwargs: calls.append(command))
    monkeypatch.setattr(runner, "_catalogue_count", lambda _: 0)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_web_image.py",
            "--tag",
            "example:sha",
            "--site-url",
            "https://site.example",
            "--public-api-base-url",
            "https://api.example",
            "--allow-empty-catalogue",
        ],
    )
    assert runner.main() == 0
    assert len(calls) == 1


def test_image_build_fails_when_the_catalogue_is_unreachable(monkeypatch):
    """**A nem elerheto katalogus is buildhiba** -> **nem megy ki a deploy**."""
    calls = []
    monkeypatch.setattr(runner.shutil, "which", lambda _: "/usr/bin/docker")
    monkeypatch.setattr(runner.subprocess, "run", lambda command, **kwargs: calls.append(command))

    def _boom(_):
        raise OSError("nincs DNS")

    monkeypatch.setattr(runner, "_catalogue_count", _boom)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_web_image.py",
            "--tag",
            "example:sha",
            "--site-url",
            "https://site.example",
            "--public-api-base-url",
            "https://api.example",
        ],
    )
    with pytest.raises(SystemExit):
        runner.main()
    assert calls == []


def test_the_build_and_the_browser_use_their_own_api_url(monkeypatch):
    """**A build a sajat halozatanabol hívja az API-t** -> **a build
    oldali cim** (a reverse proxy elotti, a http is jo) -> **a
    bongeszo oldali cim** (a public, a https) -> **a ketto külon
    lehet** (a NAS-proban a self-signed TLS miatt kell).
    """
    calls = []
    checked = []
    monkeypatch.setattr(runner.shutil, "which", lambda _: "/usr/bin/docker")
    monkeypatch.setattr(runner.subprocess, "run", lambda command, **kwargs: calls.append(command))
    monkeypatch.setattr(runner, "_catalogue_count", lambda url: checked.append(url) or 42)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_web_image.py",
            "--tag",
            "example:sha",
            "--site-url",
            "https://site.example",
            "--public-api-base-url",
            "https://api.example",
            "--build-api-base-url",
            "http://127.0.0.1:8001",
        ],
    )
    assert runner.main() == 0
    assert "API_BASE_URL=http://127.0.0.1:8001" in calls[0]
    assert "PUBLIC_API_BASE_URL=https://api.example" in calls[0]
    # **a katalogus-ellenorzes a BUILD oldali cimen** -> **a build azt
    # latja, amit a build is**.
    assert checked == ["http://127.0.0.1:8001"]


def test_the_build_api_url_defaults_to_the_public_one(monkeypatch):
    """**A default a public cim** -> **a produkcios ut valtozatlan**."""
    calls = []
    checked = []
    monkeypatch.setattr(runner.shutil, "which", lambda _: "/usr/bin/docker")
    monkeypatch.setattr(runner.subprocess, "run", lambda command, **kwargs: calls.append(command))
    monkeypatch.setattr(runner, "_catalogue_count", lambda url: checked.append(url) or 42)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_web_image.py",
            "--tag",
            "example:sha",
            "--site-url",
            "https://site.example",
            "--public-api-base-url",
            "https://api.example",
        ],
    )
    assert runner.main() == 0
    assert "API_BASE_URL=https://api.example" in calls[0]
    assert checked == ["https://api.example"]


@pytest.mark.parametrize("api", ["", "https://user:secret@api.example", "file:///tmp/api"])
def test_image_build_rejects_missing_or_unsafe_api(monkeypatch, api):
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_web_image.py",
            "--tag",
            "example:sha",
            "--site-url",
            "https://site.example",
            "--public-api-base-url",
            api,
        ],
    )
    with pytest.raises(SystemExit):
        runner.main()


@pytest.mark.parametrize(
    ("ref", "target"),
    [
        ("refs/heads/main", "staging"),
        ("refs/heads/release/1", "production"),
        ("refs/tags/v1", "production"),
    ],
)
def test_workflow_publishes_separate_environment_tags(tmp_path, ref, target):
    workflow = (ROOT / ".github/workflows/build.yml").read_text()
    # **A CSAK A BUILD PARANCS** (a lepesek egyeb resze - a build API
    # leallitasa - nem a buildhoz tartozik) -> **a szelet a `run: |`
    # blokk elejetol a következo lepesig** (a `docker push` a blokk
    # vege).
    match = re.search(
        r"      - name: a web image buildje\n        run: \|\n(.*?)(?=\n      - name:)",
        workflow,
        re.S,
    )
    assert match
    script = textwrap.dedent(match.group(1))
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name in ("python3", "docker"):
        command = bindir / name
        command.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$CALLS"\n')
        command.chmod(0o755)
    log = tmp_path / "calls"
    env = os.environ | {
        "PATH": f"{bindir}:{os.environ['PATH']}",
        "CALLS": str(log),
        "SITE_URL": "https://site.example",
        "PUBLIC_API_BASE_URL": "https://api.example",
        "REGISTRY": "ghcr.io",
        "IMAGE_PREFIX": "example",
        "GITHUB_REF": ref,
        "GITHUB_SHA": "a" * 40,
        # **A BUILD OLDALI API-CIM** (a workflow a SAJAT halozatanaban
        # dolgozik -> **a buildbeli API a localhoston**) -> **a
        # `--build-api-base-url` erre mutat** -> **a static build a
        # buildbeli API-t hívja** -> **a LAN-cimre nincs szukseg**.
        "BUILD_API_URL": "http://127.0.0.1:8099",
    }
    result = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert f"vessel-tracker-web:{target}-{'a' * 40}" in log.read_text()
    assert f"vessel-tracker-web:{target}-latest" in log.read_text()
    # **A BUILD A SAJAT API-JAT HIVJA** -> **a build oldali cim a
    # `--build-api-base-url` argumentum** -> **a public cim (a
    # bongeszooldali) kulon marad**.
    calls = log.read_text()
    assert "--build-api-base-url http://127.0.0.1:8099" in calls
    assert "--public-api-base-url https://api.example" in calls


def test_the_workflow_builds_the_web_image_on_its_own_database():
    """**A web image a GitHub-hosted runneren is epul** -> **a jobnak
    a SAJAT PostgreSQL-je kell** -> **a migracio** -> **a seed** ->
    **a buildbeli API** -> **a `--build-api-base-url` erre mutat**.

    **A LAN-cimre NEM kell** -> **a runner a GitHub halozatan van, a
    staging a te LAN-on** -> **a korábbi "connection refused" megszunt**.
    """
    workflow = (ROOT / ".github/workflows/build.yml").read_text()
    # **A SAJAT DB** -> **a PostgreSQL service a jobban**
    assert "duna_build" in workflow
    assert "ghcr.io/baosystems/postgis:16-3.4" in workflow
    # **A MIGRACIO** -> **a sajat DB-be**
    assert "just db-migrate" in workflow
    # **A SEED** (a static buildnek nem lehet ures katalogusa)
    assert "seed_build_catalogue.py" in workflow
    # **A BUILD API A LOCALHOSTON** -> **a `--build-api-base-url` erre
    # mutat** -> **a static build a buildbeli API-t hívja**
    assert "--build-api-base-url" in workflow
    assert "BUILD_API_URL" in workflow
    # **A SEED SCRIPT MEGLIK** (a script a repoban van)
    assert (ROOT / "scripts/ci/seed_build_catalogue.py").exists()


def test_workflow_does_not_publish_when_api_is_unconfigured(tmp_path):
    workflow = (ROOT / ".github/workflows/build.yml").read_text()
    script = textwrap.dedent(
        re.search(
            r"      - name: a web image buildje\n        run: \|\n(.*?)(?=\n      - name:)",
            workflow,
            re.S,
        ).group(1)
    )
    result = subprocess.run(
        ["bash", "-c", script],
        env=os.environ | {"SITE_URL": "https://site.example", "PUBLIC_API_BASE_URL": ""},
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "PUBLIC_API_BASE_URL" in result.stderr


@pytest.mark.parametrize(
    ("build_result", "success"), [("completed:success", True), ("completed:failure", False)]
)
def test_staging_waits_for_matching_build_before_deploy(tmp_path, build_result, success):
    workflow = (ROOT / ".github/workflows/deploy-staging.yml").read_text()
    script = textwrap.dedent(
        workflow.split("      - name: a deploy a staging VPS-re", 1)[1].split(
            "        run: |\n", 1
        )[1]
    )
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "calls"
    for name, body in {
        "gh": 'printf "gh %s\\n" "$*" >> "$CALLS"; printf "%s\\n" "$BUILD_RESULT"',
        "ssh-keyscan": "echo host-key",
        "ssh": 'printf "ssh %s\\n" "$*" >> "$CALLS"',
    }.items():
        command = bindir / name
        command.write_text("#!/bin/sh\n" + body + "\n")
        command.chmod(0o755)
    home = tmp_path / "home"
    (home / ".ssh").mkdir(parents=True)
    sha = "a" * 40
    result = subprocess.run(
        ["bash", "-c", script],
        env=os.environ
        | {
            "PATH": f"{bindir}:{os.environ['PATH']}",
            "HOME": str(home),
            "CALLS": str(log),
            "BUILD_RESULT": build_result,
            "IMAGE_TAG": sha,
            "DEPLOY_HOST": "host",
            "DEPLOY_USER": "user",
            "DEPLOY_SSH_KEY": "test-key",
        },
        capture_output=True,
        text=True,
    )
    assert (result.returncode == 0) is success
    calls = log.read_text()
    assert f"--commit {sha}" in calls
    assert "--branch main" in calls
    # **A HALOZATI ELLENORZES MINDIG FUTHAT** (a staging a LAN-on van ->
    # a runner nem eri el -> a deploy kihagyasa a figyelmeztetesben
    # jelenik meg) -> **a DEPLOY SSH csak a sikeres build UTAN fut**.
    deploy_calls = [line for line in calls.splitlines() if "deploy-staging.sh" in line]
    assert bool(deploy_calls) is success
