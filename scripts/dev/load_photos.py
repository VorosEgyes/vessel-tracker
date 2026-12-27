#!/usr/bin/env python3
"""A hajóképek betöltése a `vessel_photo` táblába.

**A KÉP FORRÁSA JELÖLT** -> a Wikimedia Commons szabad licencű fájlja ->
a manifest a hajó azonosítóját, a helyi képfájlt, a **forrást** (a
Commons fájloldal URL-je) és a **felhasználási jogot** (a licenc) adja
meg -> a `vessel_photo` sor a `source` + `rights` oszlopban megőrzi a
jogalapot (a 04 F-NF-12: "minden adathoz a forrás").

**A HELY** (a `0039` bovites) -> **a manifest `position` mezője** (a
`1` a fő kép, a `2-3` a galéria) -> **a default a `1`** -> **a fő kép
feltöltése nem igényel külön lépést**.

**A BETÖLTÉS A SAJÁT SZOLGÁLTATÁSON ÁT** -> a `decode_photo` (a
formátum + a méret ellenőrzése) -> a `save_photo` (a `vessel_photo`
sor + az `audit_log` bejegyzés) -> **nincs kézi SQL** -> **az audit
nyom megvan**.

A `--dry-run` a képet ellenőrzi, de NEM írja be.

Hasznalat:
    uv run python scripts/dev/load_photos.py --manifest photos.json
    uv run python scripts/dev/load_photos.py --manifest photos.json --dry-run

A kapcsolat: a `VESSEL_EDITOR_DATABASE_URL` környezeti változó (a
szerkesztői szerepkör, a `vt_vessel_editor` jogokkal) -> ha nincs,
a `DATABASE_URL` a tartalék.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import sys
from pathlib import Path


def _manifest_entries(manifest_path: Path) -> list[dict]:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("A manifestnek egy lista kell legyen")
    return data


async def load_photos(entries: list[dict], url: str, actor_id: int, dry_run: bool) -> int:
    """Load every manifest entry; return the number of failures."""
    from sqlalchemy.exc import SQLAlchemyError

    from duna.db.session import create_session_factory, create_vessel_editor_engine
    from duna.services.vessel_photo import InvalidPhotoError, decode_photo, save_photo

    engine = create_vessel_editor_engine(url)
    factory = create_session_factory(engine)
    failures = 0
    try:
        for entry in entries:
            # **A HIBAZ MANIFEST-SOR NEM ALLITJA MEG A TELJES
            # FELTOLTEST** (a korabbi DB-hiba mellett a hianyzo vagy
            # hibas mezo is) -> **a sor kiesik, a tobbi kep betoltodik**.
            try:
                vessel_id = int(entry["vessel_id"])
                path = Path(entry["file"])
                source = str(entry["source"])
                rights = str(entry["rights"])
                # **A HELY** (a `0039` bovites) -> **a pozicio 1 a FO KEP**,
                # **a 2-3 a galeria** -> **a manifest opcionalisan megadja**.
                position = int(entry.get("position", 1))
            except (KeyError, TypeError, ValueError) as error:
                print(
                    f"HIBA: a manifest-sor érvénytelen ({str(entry)[:120]}): {error}",
                    file=sys.stderr,
                )
                failures += 1
                continue
            if not path.exists():
                print(f"HIBA: a képfájl nem létezik: {path}", file=sys.stderr)
                failures += 1
                continue
            try:
                content, media_type = decode_photo(
                    base64.b64encode(path.read_bytes()).decode("ascii")
                )
            except ValueError as error:
                print(f"HIBA: a kép érvénytelen ({path}): {error}", file=sys.stderr)
                failures += 1
                continue
            if dry_run:
                print(
                    f"ellenőrzés: hajó {vessel_id} | {position}. hely | {media_type} | "
                    f"{len(content)} bájt | {source} | {rights}"
                )
                continue
            try:
                saved = await save_photo(
                    factory,
                    vessel_id=vessel_id,
                    actor_id=actor_id,
                    content=content,
                    media_type=media_type,
                    source=source,
                    rights=rights,
                    position=position,
                )
            except (SQLAlchemyError, InvalidPhotoError) as error:
                # **A BETÖLTÉS NE ÁLLJON MEG EGY SOR MIATT** -> a DB
                # megszorítása (pl. a `vessel_photo_source_check` 500
                # karakteres korlátja) vagy egy hibás manifest-mező nem
                # buktathatja el a teljes feltöltést -> a hiba megjelenik,
                # a hibás sor kiesik, a többi kép betöltődik.
                print(
                    f"HIBA: a kép betöltése nem sikerült (hajó {vessel_id}, "
                    f"{position}. hely): {str(error).splitlines()[0][:200]}",
                    file=sys.stderr,
                )
                failures += 1
                continue
            if not saved:
                print(f"HIBA: a hajó nem létezik: {vessel_id}", file=sys.stderr)
                failures += 1
                continue
            print(
                f"betöltve: hajó {vessel_id} | {position}. hely | {media_type} | "
                f"{len(content)} bájt | {source}"
            )
    finally:
        await engine.dispose()
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, help="a képek JSON leírása")
    parser.add_argument(
        "--actor-id",
        type=int,
        default=1,
        help="a feltöltő szerkesztő azonosítója (az audit nyomhoz)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="a képek ellenőrzése írás nélkül",
    )
    args = parser.parse_args()

    manifest_path = Path(args.manifest)
    if not manifest_path.exists():
        print(f"HIBA: a manifest nem létezik: {manifest_path}", file=sys.stderr)
        return 2

    url = os.environ.get("VESSEL_EDITOR_DATABASE_URL") or os.environ.get("DATABASE_URL", "")
    if not url:
        print(
            "HIBA: a VESSEL_EDITOR_DATABASE_URL (vagy a DATABASE_URL) nincs beállítva",
            file=sys.stderr,
        )
        return 2

    try:
        entries = _manifest_entries(manifest_path)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"HIBA: a manifest nem olvasható: {error}", file=sys.stderr)
        return 2

    failures = asyncio.run(load_photos(entries, url, args.actor_id, args.dry_run))
    if failures:
        print(f"{failures} kép betöltése nem sikerült", file=sys.stderr)
        return 1
    print("kész")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
