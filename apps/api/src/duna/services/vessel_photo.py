"""Validated vessel photos and their editorial audit records."""

import base64
import binascii
from io import BytesIO

from PIL import Image, UnidentifiedImageError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from duna.db.session import (
    require_private_parameters,
    require_restricted_system_functions,
    set_audit_actor,
)

MAX_PHOTO_BYTES = 5_000_000
MAX_PHOTO_PIXELS = 20_000_000
PHOTO_TYPES = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
# **A látogatói képfeltöltés jognyilatkozata** -> **a nyilvános űrlapon a
# feltöltő ezt erősíti meg** -> **a jóváhagyás után a `vessel_photo.rights`
# oszlopba ez a szöveg kerül** (a nyilvános oldal „Felhasználási jog”
# mezője ezt mutatja).
UPLOADER_RIGHTS_DECLARATION = (
    "Feltöltői nyilatkozat: saját vagy engedélyezett kép, "
    "hozzájárulás a dunaihajok.hu-n való közzétételhez"
)
# **A HELYEK** (a `0039` bovites) -> **legfeljebb harom kep hajonkent**
# -> **az 1-es pozicio a FO KEP** (a hero) -> **a 2-es es a 3-as a
# galeria** -> **a pozicio a hely, nem a sorrend** (a feltoltes a
# helyet foglalja el).
PHOTO_POSITIONS = (1, 2, 3)
PRIMARY_PHOTO_POSITION = 1


class InvalidPhotoError(ValueError):
    """The submitted image is invalid or unsupported."""


def decode_photo(encoded: str) -> tuple[bytes, str]:
    try:
        content = base64.b64decode(encoded, validate=True)
        if not content or len(content) > MAX_PHOTO_BYTES:
            raise InvalidPhotoError("Invalid photo size")
        with Image.open(BytesIO(content)) as image:
            media_type = PHOTO_TYPES.get(image.format or "")
            if (
                not media_type
                or image.width * image.height > MAX_PHOTO_PIXELS
                or getattr(image, "is_animated", False)
            ):
                raise InvalidPhotoError("Unsupported photo")
            image.verify()
        with Image.open(BytesIO(content)) as image:
            image.load()
    except (
        binascii.Error,
        ValueError,
        OSError,
        UnidentifiedImageError,
        Image.DecompressionBombError,
    ):
        raise InvalidPhotoError("Invalid photo") from None
    return content, media_type


async def save_photo(
    factory: async_sessionmaker[AsyncSession],
    *,
    vessel_id: int,
    actor_id: int,
    content: bytes,
    media_type: str,
    source: str,
    rights: str,
    position: int = PRIMARY_PHOTO_POSITION,
) -> bool:
    """A kep elmentese a megadott helyre (a `position` 1-3).

    **A feltoltes a HELYET foglalja el** (a `ON CONFLICT (vessel_id,
    position)`) -> **a regi kep lecserelodik** -> **a galeria nem
    novek**.
    """
    if position not in PHOTO_POSITIONS:
        raise InvalidPhotoError("Invalid photo position")
    require_private_parameters(factory)
    async with factory() as session, session.begin():
        await require_restricted_system_functions(session)
        await set_audit_actor(session, actor_id=actor_id)
        saved = await session.scalar(
            text("""
                INSERT INTO public.vessel_photo
                    (vessel_id, position, content, media_type, source, rights, uploaded_by)
                SELECT id, :position, :content, :media_type, :source, :rights, :actor_id
                FROM public.vessel WHERE id = :vessel_id
                ON CONFLICT (vessel_id, position) DO UPDATE SET
                    content = EXCLUDED.content, media_type = EXCLUDED.media_type,
                    source = EXCLUDED.source, rights = EXCLUDED.rights,
                    uploaded_by = EXCLUDED.uploaded_by, updated_at = now()
                RETURNING vessel_id
            """),
            {
                "vessel_id": vessel_id,
                "position": position,
                "actor_id": actor_id,
                "content": content,
                "media_type": media_type,
                "source": source,
                "rights": rights,
            },
        )
        if saved is None:
            return False
        await session.execute(
            text("""
                INSERT INTO public.audit_log (actor_id, action, entity_type, entity_id, after)
                VALUES (:actor_id, 'UPDATE', 'vessel', :vessel_id,
                    jsonb_build_object('operation', 'photo_upload', 'source', CAST(:source AS text),
                        'rights', CAST(:rights AS text), 'media_type', CAST(:media_type AS text),
                        'position', CAST(:position AS integer),
                        'size', CAST(:size AS integer)))
            """),
            {
                "actor_id": actor_id,
                "vessel_id": vessel_id,
                "source": source,
                "rights": rights,
                "media_type": media_type,
                "position": position,
                "size": len(content),
            },
        )
    return True


async def remove_photo(
    factory: async_sessionmaker[AsyncSession],
    *,
    vessel_id: int,
    actor_id: int,
    position: int = PRIMARY_PHOTO_POSITION,
) -> bool:
    """A kep torlese a megadott helyrol (a `position` 1-3)."""
    if position not in PHOTO_POSITIONS:
        return False
    require_private_parameters(factory)
    async with factory() as session, session.begin():
        await require_restricted_system_functions(session)
        await set_audit_actor(session, actor_id=actor_id)
        removed = (
            (
                await session.execute(
                    text("""
                    DELETE FROM public.vessel_photo
                    WHERE vessel_id = :vessel_id AND position = :position
                    RETURNING source, rights, media_type, octet_length(content) AS size
                """),
                    {"vessel_id": vessel_id, "position": position},
                )
            )
            .mappings()
            .one_or_none()
        )
        if removed is None:
            return False
        await session.execute(
            text("""
                INSERT INTO public.audit_log (actor_id, action, entity_type, entity_id, after)
                VALUES (:actor_id, 'UPDATE', 'vessel', :vessel_id,
                    jsonb_build_object('operation', 'photo_remove', 'source', CAST(:source AS text),
                        'rights', CAST(:rights AS text), 'media_type', CAST(:media_type AS text),
                        'position', CAST(:position AS integer),
                        'size', CAST(:size AS integer)))
            """),
            {
                "actor_id": actor_id,
                "vessel_id": vessel_id,
                "position": position,
                **removed,
            },
        )
    return True
