"""A tesztek hermetikus beallitasa (a fejlesztoi `.env` nelkul).

**A `Settings` (a pydantic-settings) a `.env` FAIJL-T is olvassa**
(`env_file=".env"`, a repo gyokereben) -> **a fejleszto helyi
beallitasai (a `FEEDBACK_LIMITER_*`, a `LOGIN_*`, a `*_DATABASE_URL`)
atirtak a tesztek alapertelmezettjeit** -> **a teszt a fejleszto
gepen mas eredmenyt ad, mint a CI-ban**.

**A 2026-12-02-i NAS-probanal derult ki:** a helyi `.env` (a
szerkesztoi lanchoz) miatt **5 feedback teszt elbukott** a Macen ->
**a hiba a kornyezettol fuggott** -> **a CI (ahol nincs `.env`) zold
volt** -> **a tesztnek HERMETIKUSnak kell lennie**.

**A `DATABASE_URL` megmarad** -> **az a runner adja** (a
`scripts/ci/run_integration.py` a `pgserver`-t inditja) -> **a
tesztek `os.environ["DATABASE_URL"]`-bol olvasnak**.

**AZ IMPORTKOR TORTENIK** -> **a tesztmodulok modul-szinten
`create_app()`-t hivnak** -> **a fixture (a teszt ELOTT) már nem
segitene** -> **a conftest modulja a pytest elott importalodik** ->
**a beallitas itt tortenik**.
"""

from __future__ import annotations

import os

from duna.config import Settings, get_settings

# **A `.env` NEM olvasodik** -> **a fejlesztoi fajl nem szamithat bele
# a tesztbeallitasokba**.
Settings.model_config["env_file"] = None

# **az app env-varjai** -> **kiveve a `DATABASE_URL`-t** (az a runner
# adja) -> **a tesztek a defaultot latjak**.
for _field in Settings.model_fields:
    if _field == "database_url":
        continue
    os.environ.pop(_field.upper(), None)

# **a beallitasok cache-e** -> **a modul-szinten letrehozott app a
# tisztitott erteket kapja**.
get_settings.cache_clear()
