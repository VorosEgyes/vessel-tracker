import os
import re
import subprocess
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
WORKFLOW = (ROOT / ".github/workflows/deploy-production.yml").read_text()


def step(name):
    match = re.search(
        rf"      - name: {re.escape(name)}\n(.*?)(?=\n      - |\Z)",
        WORKFLOW,
        re.DOTALL,
    )
    assert match
    return match.group(1)


def script(name):
    return textwrap.dedent(step(name).split("        run: |\n", 1)[1])


def git(repo, *args):
    return subprocess.run(
        ["git", "-c", "commit.gpgsign=false", *args],
        cwd=repo,
        text=True,
        capture_output=True,
        check=True,
    ).stdout.strip()


@pytest.fixture
def release_repo(tmp_path):
    git(tmp_path, "init", "-b", "main")
    git(tmp_path, "config", "user.email", "test@example.invalid")
    git(tmp_path, "config", "user.name", "Test")
    (tmp_path / "tracked").write_text("base")
    git(tmp_path, "add", "tracked")
    git(tmp_path, "commit", "-m", "base")
    git(tmp_path, "branch", "release/1")
    (tmp_path / "tracked").write_text("later main")
    git(tmp_path, "commit", "-am", "main")
    git(tmp_path, "checkout", "release/1")
    (tmp_path / "tracked").write_text("release fix")
    git(tmp_path, "commit", "-am", "release")
    git(tmp_path, "remote", "add", "origin", str(tmp_path))
    return tmp_path


def run_script(name, cwd, **env):
    return subprocess.run(
        ["bash", "-c", script(name)],
        cwd=cwd,
        env=os.environ | env,
        text=True,
        capture_output=True,
        check=False,
    )


@pytest.mark.parametrize(
    ("branch", "valid"),
    [
        ("release/1", True),
        ("main", False),
        ("release/", False),
        ("release/one/two", False),
        ("release/invalid..name", False),
        ("release/x;echo injected", False),
    ],
)
def test_branch_validation_before_checkout(tmp_path, branch, valid):
    result = run_script("a release branch nevenek ellenorzese", tmp_path, RELEASE_BRANCH=branch)
    assert (result.returncode == 0) is valid
    assert "injected" not in result.stdout
    assert WORKFLOW.index("- name: a release branch nevenek ellenorzese") < WORKFLOW.index(
        "- uses: actions/checkout@v4"
    )
    assert "ref: refs/heads/${{ inputs.release_branch }}" in WORKFLOW
    assert "fetch-depth: 0" in WORKFLOW


def test_diverged_release_accepts_only_its_full_head_sha(release_repo):
    sha = git(release_repo, "rev-parse", "HEAD")
    main_sha = git(release_repo, "rev-parse", "main")
    output = release_repo / "output"
    for tag in (sha, main_sha, sha[:12], sha.upper(), sha + ";echo injected"):
        output.write_text("")
        result = run_script(
            "a release branch es az image ellenorzese",
            release_repo,
            IMAGE_TAG=tag,
            GITHUB_OUTPUT=str(output),
        )
        assert (result.returncode == 0) is (tag == sha)
        assert output.read_text() == (f"sha={sha}\n" if tag == sha else "")
        assert "injected" not in result.stdout


def test_release_without_common_main_ancestor_is_rejected(release_repo):
    tree = git(release_repo, "write-tree")
    unrelated = git(release_repo, "commit-tree", tree, "-m", "unrelated")
    git(release_repo, "checkout", "--detach", unrelated)
    output = release_repo / "output"
    output.write_text("")
    result = run_script(
        "a release branch es az image ellenorzese",
        release_repo,
        IMAGE_TAG=unrelated,
        GITHUB_OUTPUT=str(output),
    )
    assert result.returncode != 0
    assert output.read_text() == ""


@pytest.mark.parametrize("sudo_fails", [False, True])
def test_deploy_uses_validated_sha_and_noninteractive_sudo(tmp_path, sudo_fails):
    deploy_step = step("a deploy a production VPS-re")
    assert "IMAGE_TAG: ${{ steps.release.outputs.sha }}" in deploy_step
    assert "environment:\n      name: production" in WORKFLOW
    assert "workflow_dispatch:" in WORKFLOW

    home = tmp_path / "home"
    (home / ".ssh").mkdir(parents=True)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    remote = tmp_path / "remote"
    (remote / "infra").mkdir(parents=True)
    log = tmp_path / "calls"

    def command(path, content):
        path.write_text("#!/bin/sh\nset -eu\n" + content + "\n")
        path.chmod(0o755)

    command(bindir / "ssh-keyscan", "echo host-key")
    command(
        bindir / "ssh",
        'for arg do last="$arg"; done\n'
        'last="${last#cd /opt/duna && }"\n'
        'cd "$MOCK_REMOTE"\nexec sh -c "$last"',
    )
    command(bindir / "git", 'printf "git %s\\n" "$*" >> "$MOCK_LOG"')
    command(
        bindir / "sudo",
        'printf "sudo %s\\n" "$*" >> "$MOCK_LOG"\n'
        '[ "$1" = -n ]\nshift\n'
        '[ "$SUDO_FAIL" = 0 ] || exit 1\nexec "$@"',
    )
    command(
        remote / "infra/deploy.sh",
        'printf "deploy %s %s\\n" "$1" "$IMAGE_TAG" >> "$MOCK_LOG"',
    )
    sha = "a" * 40
    result = run_script(
        "a deploy a production VPS-re",
        tmp_path,
        HOME=str(home),
        PATH=f"{bindir}:{os.environ['PATH']}",
        MOCK_REMOTE=str(remote),
        MOCK_LOG=str(log),
        SUDO_FAIL=str(int(sudo_fails)),
        DEPLOY_HOST="host",
        DEPLOY_USER="user",
        DEPLOY_SSH_KEY="private",
        IMAGE_TAG=sha,
    )
    assert (result.returncode == 0) is not sudo_fails
    calls = log.read_text().splitlines()
    assert calls[:3] == [
        "git fetch --quiet origin",
        f"git checkout --quiet {sha}",
        f"sudo -n env IMAGE_TAG={sha} ./infra/deploy.sh production",
    ]
    assert calls[3:] == ([] if sudo_fails else [f"deploy production {sha}"])
