import importlib.util
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from .deploy_support import run_environment_script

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


def test_the_build_workflow_builds_the_images_in_parallel_without_latest_tags():
    """**A main build ~1 perc** -> a `postgres` és az `api` párhuzamosan
    buildel (nincs `needs`), és csak SHA taget publikál -> a `latest`
    tagek kivezetve (a deploy SHA-t használ).
    """
    yaml = pytest.importorskip("yaml")
    workflow = (ROOT / ".github/workflows/build.yml").read_text()
    jobs = yaml.safe_load(workflow)["jobs"]
    assert set(jobs) == {"postgres", "api"}
    assert all("needs" not in job for job in jobs.values())
    assert all(":latest" not in str(job) for job in jobs.values())
    assert "${{ github.sha }}" in str(jobs["postgres"])
    assert "${{ github.sha }}" in str(jobs["api"])


def test_the_build_workflow_has_no_web_job_and_no_production_gate():
    """**A web image a NAS-on épül** (a seedelt DB-s CI web image nincs
    használva) -> a `web` job kikerült a `build.yml`-ből -> ezzel a
    `production` environment sem szerepel a build workflow-ban (a
    jóváhagyás a `deploy-production.yml`-é marad).
    """
    yaml = pytest.importorskip("yaml")
    workflow = (ROOT / ".github/workflows/build.yml").read_text()
    jobs = yaml.safe_load(workflow)["jobs"]
    assert set(jobs) == {"postgres", "api"}
    assert all("environment" not in job for job in jobs.values())
    rendered = str(jobs)
    assert "vessel-tracker-web" not in rendered
    assert "duna_build" not in rendered
    assert "seed_build_catalogue" not in rendered


@pytest.mark.parametrize(
    ("script", "environment"),
    [
        ("deploy-staging.sh", "staging"),
        ("deploy-production.sh", "production"),
    ],
)
def test_the_nas_deploy_scripts_build_the_web_image_without_latest_tags(
    tmp_path, script, environment
):
    """**A web image a NAS-on, a valós API ellen épül** -> a deploy
    scriptek hívják a `build_web_image.py`-t, `latest` tag nélkül (a
    deploy a `staging-<sha>` / `production-<sha>` taget használja).
    """
    sha = "d" * 40
    result, lines = run_environment_script(
        script,
        environment,
        tmp_path,
        image_tag=sha,
        env_content=("API_PORT=8001\nVT_SITE_ADDRESS=https://site.example.test\nIMAGE_TAG=old\n"),
        extra_env={"FAKE_CATALOGUE": "1"},
    )
    assert result.returncode == 0, result.stderr
    build = next(line for line in lines if "build_web_image.py" in line)
    assert f"ghcr.io/vorosegyes/vessel-tracker-web:{environment}-{sha}" in build
    assert "--latest-tag" not in build
    web_deploy = next(
        line
        for line in lines
        if f"./infra/deploy.sh {environment}" in line and "--api-only" not in line
    )
    assert "WEB_IMAGE_SOURCE=local" in web_deploy


def test_the_build_passes_the_data_version_so_the_cached_html_is_refreshed(monkeypatch):
    """**A statikus build a CÉL KÖRNYEZET DB-jéből olvas** (a
    `getStaticPaths` a build időben hívja az API-t) -> **a Docker cache a
    kódon belül számít** -> **a DB változását a cache NEM látja** ->
    **a `pnpm build` rétege cache-elt marad** -> **a deploy a régi HTML-t
    szolgálja ki** (a napi betöltő eredménye nem jelenik meg a site-on)
    -> **a `DATA_VERSION` a cache-kulcs része** -> **a build argumentum
    változik -> a build újrafut**.
    """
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
    versions = [arg for arg in calls[0] if arg.startswith("DATA_VERSION=")]
    assert len(versions) == 1
    # **a default is változó érték** (az aktuális UTC idő) -> **a build
    # nem marad cache-elt** -> **a deploy mindig a friss adatot építi**
    assert versions[0] != "DATA_VERSION="


def test_the_data_version_is_a_part_of_the_cache_key():
    """**A `DATA_VERSION` a Dockerfile `ENV`-jében** -> **a `pnpm build`
    rétegének cache-kulcsa tartalmazza** -> **a változó érték
    invalidálja a réteget** -> **a build újrafut** -> **a site a friss
    adatot mutatja**.
    """
    dockerfile = (ROOT / "apps/web/Dockerfile").read_text()
    assert "ARG DATA_VERSION" in dockerfile
    # **az `ENV` (nem csak az `ARG`)** -> **a build utasítás környezete
    # változik** -> **a cache-kulcs változik**.
    env_block = re.search(r"^ENV SITE_URL=.*?(?=\nRUN )", dockerfile, re.S | re.M)
    assert env_block
    assert "DATA_VERSION=${DATA_VERSION}" in env_block.group(0)
    # **a build a `pnpm build` rétege** -> **a `DATA_VERSION` előtte van**
    # -> **a build argumentumai érvényben vannak a buildben**.
    assert dockerfile.index("ARG DATA_VERSION") < dockerfile.index(
        "RUN pnpm --filter @vessel-tracker/web build"
    )


def test_the_data_version_can_be_pinned_by_the_caller(monkeypatch):
    """**A `--data-version` a hívó döntése** -> **a reprodukálható build
    (a CI ugyanazt az értéket adja)** -> **a `DATA_VERSION` a parancsban a
    megadott érték**.
    """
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
            "--data-version",
            "2026-12-12T00:00:00Z",
        ],
    )
    assert runner.main() == 0
    assert "DATA_VERSION=2026-12-12T00:00:00Z" in calls[0]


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
