"""A crontab kornyezete (a deploy altal generalt sorok).

**A `watchdog.sh` a compose fajlt a `DUNA_ENVIRONMENT` alapjan
valasztja** (`${DUNA_ENVIRONMENT:-production}`) -> **a stagingen a
production compose-t targetta volna** -> **a szolgalat nem futott
volna** (a NAS-proban: "service api is not running").

**A `backup.sh` a `BACKUP_DIR`-t es a `DUNA_ENV_FILE`-t hasznalja** ->
**a cron ezeket nem kapta meg** -> **a default helyek mukodtek, de a
beallitott helyek nem** -> **a crontabban a KORNYEZETET is
at kell adni**.

**A HEREDOK IDEZOJELES** (a `<<'CRON'`) -> **a valtozok nem
bonthatoak ki benne** -> **a helyettesites utag tortenik** (a
`@@...@@` jeloles) -> **a nyers `${ENVIRONMENT}` a crontabban
szovegkent maradna** -> **a cron nem ismerné a valtozot**.
"""

from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[4]
DEPLOY = ROOT / "infra/deploy.sh"


def test_the_crontab_carries_the_environment():
    """**A `DUNA_ENVIRONMENT` a crontab sorában** -> **a watchdog a
    megfelelő compose-t célozza** -> **a stagingen nem a
    productiont** (a `09` §5.1).
    """
    source = DEPLOY.read_text()
    assert "DUNA_ENVIRONMENT=@@ENVIRONMENT@@" in source
    assert "DUNA_ENV_FILE=@@ENV_FILE@@" in source
    assert "BACKUP_DIR=@@BACKUP_DIR@@" in source


def test_the_placeholders_are_substituted():
    """**A heredok idezojeles** -> **a helyettesites utag kell** ->
    **a crontabban a tenyleges ertekek szerepelnek**.
    """
    source = DEPLOY.read_text()
    assert "CRON_CONTENT=${CRON_CONTENT//@@ENVIRONMENT@@/${ENVIRONMENT}}" in source
    assert "CRON_CONTENT=${CRON_CONTENT//@@ENV_FILE@@/${DUNA_ENV_FILE}}" in source
    assert "CRON_CONTENT=${CRON_CONTENT//@@BACKUP_DIR@@/${BACKUP_DIR}}" in source
    assert "CRON_CONTENT=${CRON_CONTENT//@@OFFSITE_DIR@@/${DUNA_OFFSITE_DIR:-}}" in source


def test_the_log_prefix_is_substituted():
    """**A naplo neve kornyezetenkent kulonbozo** -> **a production nem
    ir a staging naplojaba** -> **a helyettesites a `@@LOG_PREFIX@@`** ->
    **a staging `duna`, a production `duna-production`**.
    """
    source = DEPLOY.read_text()
    assert "CRON_CONTENT=${CRON_CONTENT//@@LOG_PREFIX@@/${LOG_PREFIX}}" in source
    assert "@@LOG_PREFIX@@-backup.log" in source
    assert "@@LOG_PREFIX@@-load-state.log" in source
    assert "@@LOG_PREFIX@@-restore-drill.log" in source
    assert "@@LOG_PREFIX@@-watchdog.log" in source


def test_the_watchdog_selects_the_compose_by_the_environment():
    """**A `watchdog.sh` a `DUNA_ENVIRONMENT`-bol olvas** -> **a cron
    sorának meg kell adnia** -> **kulonben a production compose-t
    targetna**.
    """
    launcher = (ROOT / "infra/watchdog/watchdog.sh").read_text()
    assert "${DUNA_ENVIRONMENT:-production}" in launcher
