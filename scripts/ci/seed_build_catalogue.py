#!/usr/bin/env python3
"""Seed the disposable build database so the static build has a catalogue.

The web image is a **static** build: the Astro `getStaticPaths` asks the
API for every vessel page while the image is built
(`scripts/ci/build_web_image.py` -> `--build-api-base-url`). The build
therefore needs a **reachable API with a non-empty catalogue**.

The GitHub-hosted runner cannot reach the LAN address of the staging
environment, so the build job runs its **own** PostgreSQL service and
seeds it here. The NAS build (`phase3.sh`) keeps using the live
staging API.

The seed is deliberately minimal: **one vessel** is enough (the build
only refuses an **empty** catalogue), and it reuses the `run_e2e.py`
pattern (a login role that inherits `anon`, so the public API can read
it).

The script prints the anon database URL to the given file so the
workflow can start the API with it.
"""

from __future__ import annotations

import argparse
import os
import pathlib

import sqlalchemy as sa

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_URL"),
        help="a superuser URL (a migracio utan)",
    )
    parser.add_argument(
        "--database-url-file",
        required=True,
        help="ide irjuk a DB URL-t (a workflow ezt hasznalja)",
    )
    args = parser.parse_args()
    if not args.database_url:
        raise SystemExit("HIBA: a DATABASE_URL kotelezo (a migracio utan)")

    engine = sa.create_engine(
        args.database_url.replace("postgresql+asyncpg://", "postgresql+psycopg://"),
        poolclass=sa.pool.NullPool,
    )
    try:
        with engine.begin() as conn:
            # **A SUPERUSER URL** -> **a build API ezzel olvas** ->
            # **a `create-login-roles.sh` a buildben NEM fut** (a login
            # szerepek a `.env` URL-jeibol jonnek) -> **nincs
            # `public_api` login szerep** -> **a superuser a sajat DB-jet
            # latja** -> **a katalogus a buildben teljes**.
            anon_url = args.database_url

            operator_id = conn.scalar(
                sa.text(
                    """
                    INSERT INTO operator (legal_name, country_code)
                    VALUES ('Build catalogue operator', 'DE') RETURNING id
                """
                )
            )
            conn.execute(
                sa.text(
                    """
                    INSERT INTO operator_i18n (operator_id, lang, display_name)
                    VALUES (:id, 'hu', 'Build catalogue operator')
                    """
                ),
                {"id": operator_id},
            )
            conn.execute(
                sa.text(
                    """
                    WITH inserted AS (
                        INSERT INTO vessel
                            (slug, sort_name, eni, vessel_type_code, flag_country_code,
                             home_river_section_id, length_m, draught_max_m,
                             draught_reference, destination_eta, operator_id)
                        VALUES ('build-catalogue-vessel', 'BUILD CATALOGUE', '87654321',
                                (SELECT code FROM vessel_type WHERE ais_type_code = 60 LIMIT 1),
                                'HU',
                                (SELECT id FROM river_section WHERE code = 'DUNA-01'),
                                85.5, 2.5, 'RNW', '2026-12-01 10:30:00+00', :operator_id)
                        RETURNING id
                    )
                    INSERT INTO vessel_i18n (vessel_id, lang, name)
                    SELECT inserted.id, l.code, 'BUILD CATALOGUE'
                    FROM inserted CROSS JOIN language AS l
                    WHERE l.code IN ('hu', 'de', 'en')
                    """
                ),
                {"operator_id": operator_id},
            )
            conn.execute(
                sa.text(
                    """
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, is_primary, origin)
                    SELECT id, 'mmsi', '243000001', true, 'ais'
                    FROM vessel WHERE slug = 'build-catalogue-vessel'
                    """
                )
            )
            conn.execute(
                sa.text(
                    """
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, is_primary, origin)
                    SELECT id, 'eni', '87654321', true, 'official'
                    FROM vessel WHERE slug = 'build-catalogue-vessel'
                    """
                )
            )
            conn.execute(
                sa.text(
                    """
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, is_primary, origin)
                    SELECT id, 'callsign', 'BUILD1', false, 'ais'
                    FROM vessel WHERE slug = 'build-catalogue-vessel'
                    """
                )
            )
            conn.execute(
                sa.text(
                    """
                    UPDATE vessel SET last_position_ts = '2026-12-01 10:30:00+00',
                                      last_lat_e7 = 475094680, last_lon_e7 = 190399910,
                                      last_sog_mps = 0.0
                    WHERE slug = 'build-catalogue-vessel'
                    """
                )
            )
    finally:
        engine.dispose()

    target = pathlib.Path(args.database_url_file)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(anon_url, encoding="utf-8")
    # **A JELSZO A FÁJLBAN VAN** -> **a 0600 a kotelezo** (a CI
    # artifactba nem kerul, de a runneren a fajl olvashato marad).
    target.chmod(0o600)
    print("a build katalogus seedelve (egy hajo)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
