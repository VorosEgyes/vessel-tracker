"""Queries for the public reference catalog."""

from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

from duna.domain.areas import PUBLISHED_AREA
from duna.domain.text import NAME_WHITESPACE

ReferenceKind = Literal[
    "ports",
    "locks",
    "waterways",
    "river-sections",
    "basins",
    "vessel-types",
    "vessel-categories",
    "operators",
    "routes",
    "cargo-types",
]


@dataclass(frozen=True)
class ReferenceQuery:
    table: str
    key: str
    columns: str
    translation_table: str
    translation_key: str
    name_column: str = "name"
    fallback_column: str = "code"
    order_by: str = ""


QUERIES: dict[ReferenceKind, ReferenceQuery] = {
    "ports": ReferenceQuery(
        "port",
        "id",
        "id, code, unlocode, port_type, waterway_id, country_code, river_km, is_active",
        "port_i18n",
        "port_id",
    ),
    "locks": ReferenceQuery(
        "lock",
        "id",
        "id, code, port_id, chamber_count, chamber_length_m, chamber_width_m, max_draft_m, operator_id, avg_transit_min, river_km",
        "lock_i18n",
        "lock_id",
    ),
    "waterways": ReferenceQuery(
        "waterway",
        "id",
        "id, code, waterway_type, length_km, is_active",
        "waterway_i18n",
        "waterway_id",
    ),
    "river-sections": ReferenceQuery(
        "river_section",
        "id",
        "id, code, waterway_id, country_code, km_from, km_to, risk_level, max_draft_m, fairway_code",
        "river_section_i18n",
        "river_section_id",
    ),
    "basins": ReferenceQuery("basin", "id", "id, code, waterway_id", "basin_i18n", "basin_id"),
    "vessel-types": ReferenceQuery(
        "vessel_type",
        "code",
        "code, un_code_28, ais_type_code, cargo_category, is_self_propelled,"
        " operating_area, category_code",
        "vessel_type_i18n",
        "vessel_type_code",
    ),
    "vessel-categories": ReferenceQuery(
        "vessel_category",
        "code",
        "code, sort_order",
        "vessel_category_i18n",
        "category_code",
        order_by="r.sort_order, r.code",
    ),
    "operators": ReferenceQuery(
        "operator",
        "id",
        "id, legal_name, country_code, website, founded",
        "operator_i18n",
        "operator_id",
        "display_name",
        "legal_name",
    ),
    "routes": ReferenceQuery(
        "route",
        "id",
        "id, code, origin_port_id, dest_port_id, distance_km, typical_duration_h, cargo_types",
        "route_i18n",
        "route_id",
    ),
    "cargo-types": ReferenceQuery(
        "cargo_type",
        "code",
        "code, nst_code, adn_code, imdg_code, is_bulk, is_container",
        "cargo_type_i18n",
        "cargo_type_code",
    ),
}


def _base_query(kind: ReferenceKind) -> str:
    spec = QUERIES[kind]
    # Identifiers here come exclusively from the static QUERIES map.
    nonblank = (
        "AND trim(t.name, :name_whitespace) <> '' "
        if kind in {"ports", "locks", "vessel-types", "vessel-categories"}
        else ""
    )
    translation = (
        f"SELECT t.{spec.name_column} FROM {spec.translation_table} t "
        f"WHERE t.{spec.translation_key} = r.{spec.key} AND t.{spec.name_column} IS NOT NULL "
        f"{nonblank}AND t.lang IN (:lang, 'en', 'hu') "
        "ORDER BY CASE WHEN t.lang = :lang THEN 0 WHEN t.lang = 'en' THEN 1 ELSE 2 END "
        "LIMIT 1"
    )
    language = translation.replace(f"SELECT t.{spec.name_column}", "SELECT t.lang", 1)
    columns = ", ".join(f"r.{col.strip()}" for col in spec.columns.split(","))
    availability = ""
    if kind in {"ports", "locks"}:
        availability = "".join(
            f", EXISTS (SELECT 1 FROM {spec.translation_table} p "
            f"WHERE p.{spec.translation_key} = r.{spec.key} "
            f"AND p.lang = '{language_code}' AND p.{spec.name_column} IS NOT NULL "
            f"AND trim(p.{spec.name_column}, :name_whitespace) <> '') AS has_name_{language_code}"
            for language_code in ("hu", "en", "de")
        )
    return (
        f"SELECT {columns}, COALESCE(({translation}), r.{spec.fallback_column}) AS name, "
        f"({language}) AS name_language{availability} FROM {spec.table} r"
    )


def _localized_item(row: Any, kind: ReferenceKind, lang: str) -> dict[str, Any]:
    item = dict(row)
    item["name_fallback"] = item["name_language"] != lang
    if kind in {"ports", "locks"}:
        item["available_languages"] = [
            language for language in ("hu", "en", "de") if item.pop(f"has_name_{language}")
        ]
    return item


async def list_countries(
    session: AsyncSession, page: int, per_page: int
) -> tuple[list[dict[str, Any]], int]:
    """List the countries ordered by their local name."""
    total = (await session.execute(text("SELECT count(*) FROM country"))).scalar_one()
    rows = (
        (
            await session.execute(
                text(
                    "SELECT code, name_local, eu_member FROM country "
                    "ORDER BY name_local, code LIMIT :limit OFFSET :offset"
                ),
                {"limit": per_page, "offset": (page - 1) * per_page},
            )
        )
        .mappings()
        .all()
    )
    return [dict(row) for row in rows], total


async def list_data_sources(
    session: AsyncSession, page: int, per_page: int
) -> tuple[list[dict[str, Any]], int]:
    """List the active public data sources, primary first."""
    total = (
        await session.execute(text("SELECT count(*) FROM data_source WHERE active"))
    ).scalar_one()
    rows = (
        (
            await session.execute(
                text(
                    "SELECT code, name, provider, license_type, license_ref, "
                    "coverage_desc, is_primary FROM data_source WHERE active "
                    "ORDER BY is_primary DESC, id LIMIT :limit OFFSET :offset"
                ),
                {"limit": per_page, "offset": (page - 1) * per_page},
            )
        )
        .mappings()
        .all()
    )
    return [dict(row) for row in rows], total


async def list_ais_receivers(
    session: AsyncSession, page: int = 1, per_page: int = 50
) -> tuple[list[dict[str, Any]], int]:
    """List the AIS receiver sites with their offset public coordinates."""
    total = (
        await session.execute(text("SELECT count(code) FROM public.ais_receiver_site"))
    ).scalar_one()
    rows = (
        (
            await session.execute(
                text("""
                    SELECT code, name, status, last_seen_at,
                           public_lat AS latitude,
                           public_lon AS longitude
                    FROM public.ais_receiver_site
                    ORDER BY code
                    LIMIT :limit OFFSET :offset
                """),
                {"limit": per_page, "offset": (page - 1) * per_page},
            )
        )
        .mappings()
        .all()
    )
    return [{**dict(row), "position_offset_max_m": 500} for row in rows], int(total)


async def list_reference(
    session: AsyncSession,
    kind: ReferenceKind,
    lang: str,
    page: int,
    per_page: int,
    *,
    filters: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    filters = filters or {}
    allowed = (
        {"waterway_id", "port_type", "country_code", "q"}
        if kind == "ports"
        else {"has_vessels"}
        if kind in {"operators", "vessel-types", "vessel-categories"}
        else set()
    )
    if set(filters) - allowed:
        raise ValueError("Unsupported reference filters")
    clauses = [
        f"r.{key} = :{key}"
        for key in ("waterway_id", "port_type", "country_code")
        if key in filters
    ]
    # **A HAS_VESSELS SZURO** (a katalogus operator-legordulojen) ->
    # **csak azok az operatorok, amelyekhez a publikalt teruleten van
    # hajo** -> **a hajo nelkuli referencia-sorok nem jelennek meg**.
    if filters.get("has_vessels"):
        if kind == "operators":
            clauses.append(
                "EXISTS (SELECT 1 FROM vessel v WHERE v.operator_id = r.id"
                " AND v.operating_area = :published_area)"
            )
        else:
            # **A KATALÓGUSBAN LÁTHATÓ (NEVVEL BÍRÓ) HAJÓK** ->
            # **a típus- és a kategória-legördülő csak a használt
            # értékeket mutatja**.
            effective_type = (
                "v.vessel_type_code = r.code"
                if kind == "vessel-types"
                else "COALESCE(v.category_code, vt.category_code) = r.code"
            )
            join_type = (
                ""
                if kind == "vessel-types"
                else " JOIN vessel_type vt ON vt.code = v.vessel_type_code"
            )
            clauses.append(
                f"EXISTS (SELECT 1 FROM vessel v{join_type} WHERE {effective_type}"
                " AND v.operating_area = :published_area"
                " AND (v.sort_name <> '' OR EXISTS (SELECT 1 FROM vessel_i18n vi"
                " WHERE vi.vessel_id = v.id AND trim(vi.name, :name_whitespace) <> '')))"
            )
    if "q" in filters:
        clauses.append(
            "(lower(r.code) LIKE :q ESCAPE '!' OR lower(COALESCE(r.unlocode, '')) LIKE :q ESCAPE '!'"
            " OR EXISTS (SELECT 1 FROM port_i18n p WHERE p.port_id = r.id"
            " AND lower(p.name) LIKE :q ESCAPE '!'))"
        )
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    params = dict(
        filters,
        lang=lang,
        limit=per_page,
        offset=(page - 1) * per_page,
        name_whitespace=NAME_WHITESPACE,
        published_area=PUBLISHED_AREA,
    )
    if "q" in filters:
        value = (
            str(filters["q"])
            .strip()
            .lower()
            .replace("!", "!!")
            .replace("%", "!%")
            .replace("_", "!_")
        )
        params["q"] = f"%{value}%"
    spec = QUERIES[kind]
    total = (
        await session.execute(text(f"SELECT count(*) FROM {spec.table} r{where}"), params)
    ).scalar_one()
    order_by = spec.order_by or f"r.{spec.key}"
    sql = f"{_base_query(kind)}{where} ORDER BY {order_by} LIMIT :limit OFFSET :offset"
    rows = (await session.execute(text(sql), params)).mappings().all()
    items = [_localized_item(row, kind, lang) for row in rows]
    if kind == "routes" and items:
        statement = text(
            "SELECT route_id, seq, port_id, typical_offset_h FROM route_stop "
            "WHERE route_id IN :ids ORDER BY route_id, seq"
        ).bindparams(bindparam("ids", expanding=True))
        stops = (
            await session.execute(statement, {"ids": [item["id"] for item in items]})
        ).mappings()
        by_route: dict[int, list[dict[str, Any]]] = {item["id"]: [] for item in items}
        for stop in stops:
            by_route[stop["route_id"]].append(dict(stop))
        for item in items:
            item["stops"] = by_route[item["id"]]
    return items, total


async def get_reference(
    session: AsyncSession,
    kind: Literal["ports", "locks"],
    object_id: int,
    lang: str,
) -> dict[str, Any] | None:
    row = (
        (
            await session.execute(
                text(f"{_base_query(kind)} WHERE r.id = :id"),
                {"id": object_id, "lang": lang, "name_whitespace": NAME_WHITESPACE},
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        return None
    item = _localized_item(row, kind, lang)
    if kind == "ports":
        for key, sql in {
            "berths": "SELECT id, code, length_m, depth_m, max_draft_m, unload_rate_t_h FROM berth WHERE port_id = :id ORDER BY id",
            "terminals": "SELECT id, operator_id, annual_capacity_t, storage_capacity_t, rail_access, gear_types FROM terminal WHERE port_id = :id ORDER BY id",
        }.items():
            item[key] = [
                dict(r) for r in (await session.execute(text(sql), {"id": object_id})).mappings()
            ]
        lock_sql = f"{_base_query('locks')} WHERE r.port_id = :id ORDER BY r.id"
        locks = (
            await session.execute(
                text(lock_sql),
                {"id": object_id, "lang": lang, "name_whitespace": NAME_WHITESPACE},
            )
        ).mappings()
        item["locks"] = [_localized_item(r, "locks", lang) for r in locks]
    else:
        sql = "SELECT id, status, valid_from, valid_to, note, source FROM lock_status WHERE lock_id = :id ORDER BY valid_from DESC, id DESC"
        item["statuses"] = [
            dict(r) for r in (await session.execute(text(sql), {"id": object_id})).mappings()
        ]
    return item


async def list_port_operators(
    session: AsyncSession, port_id: int, lang: str, page: int, per_page: int
) -> tuple[list[dict[str, Any]], int, dict[str, Any]] | None:
    grouped = """
        SELECT v.operator_id,
               MAX(CASE WHEN v.home_port_id = :id THEN 1 ELSE 0 END) AS is_home,
               0 AS is_destination
        FROM vessel v
        WHERE v.home_port_id = :id
          AND v.operating_area = :area
        GROUP BY v.operator_id
    """
    params = {
        "id": port_id,
        "lang": lang,
        "whitespace": NAME_WHITESPACE,
        "area": PUBLISHED_AREA,
        "limit": per_page,
        "offset": (page - 1) * per_page,
    }
    translation = """
        SELECT oi.display_name FROM operator_i18n oi
        WHERE oi.operator_id = g.operator_id
          AND oi.display_name IS NOT NULL AND trim(oi.display_name, :whitespace) <> ''
        ORDER BY CASE WHEN oi.lang = :lang THEN 0 WHEN oi.lang = 'en' THEN 1
                      WHEN oi.lang = 'hu' THEN 2 ELSE 3 END, oi.lang
        LIMIT 1
    """
    language = translation.replace("SELECT oi.display_name", "SELECT oi.lang", 1)
    sql = f"""
        WITH grouped AS ({grouped}),
        page AS (
            SELECT * FROM grouped
            ORDER BY CASE WHEN operator_id IS NULL THEN 1 ELSE 0 END, operator_id
            LIMIT :limit OFFSET :offset
        )
        SELECT p.code AS port_code, p.waterway_id,
               (SELECT count(*) FROM grouped) AS total,
               g.operator_id, g.is_home, g.is_destination,
               COALESCE(({translation}), o.legal_name) AS name,
               ({language}) AS name_language
        FROM port p
        LEFT JOIN page g ON 1 = 1
        LEFT JOIN operator o ON o.id = g.operator_id
        WHERE p.id = :id
        ORDER BY CASE WHEN g.operator_id IS NULL THEN 1 ELSE 0 END, g.operator_id
    """
    rows = (await session.execute(text(sql), params)).mappings().all()
    if not rows:
        return None
    first = rows[0]
    return (
        [
            {
                "operator_id": row["operator_id"],
                "name": row["name"],
                "name_language": row["name_language"],
                "name_fallback": row["name"] is not None and row["name_language"] != lang,
                "relations": [
                    relation
                    for relation, present in (
                        ("home", row["is_home"]),
                        ("destination", row["is_destination"]),
                    )
                    if present
                ],
            }
            for row in rows
            if row["is_home"] is not None
        ],
        first["total"],
        {"code": first["port_code"], "waterway_id": first["waterway_id"]},
    )


async def list_port_vessels(
    session: AsyncSession, port_id: int, lang: str, page: int, per_page: int
) -> tuple[list[dict[str, Any]], int, dict[str, Any]] | None:
    translation = """
        SELECT vi.name FROM vessel_i18n vi
        WHERE vi.vessel_id = v.id AND trim(vi.name, :whitespace) <> ''
        ORDER BY CASE WHEN vi.lang = :lang THEN 0 WHEN vi.lang = 'en' THEN 1
                      WHEN vi.lang = 'hu' THEN 2 ELSE 3 END, vi.lang
        LIMIT 1
    """
    language = translation.replace("SELECT vi.name", "SELECT vi.lang", 1)
    sql = f"""
        WITH matching AS (
            SELECT id, slug, sort_name, operating_area,
                   CASE WHEN home_port_id = :id THEN 1 ELSE 0 END AS is_home,
                   0 AS is_destination
            FROM vessel
            WHERE home_port_id = :id
              AND operating_area = :area
        ),
        page AS (SELECT * FROM matching ORDER BY id LIMIT :limit OFFSET :offset)
        SELECT p.code AS port_code, p.waterway_id,
               (SELECT count(*) FROM matching) AS total,
               v.id, v.slug, v.operating_area, v.is_home, v.is_destination,
               COALESCE(({translation}),
                        CASE WHEN trim(v.sort_name, :whitespace) <> '' THEN v.sort_name END,
                        v.slug) AS name,
               ({language}) AS name_language
        FROM port p LEFT JOIN page v ON 1 = 1
        WHERE p.id = :id ORDER BY v.id
    """
    rows = (
        (
            await session.execute(
                text(sql),
                {
                    "id": port_id,
                    "lang": lang,
                    "whitespace": NAME_WHITESPACE,
                    "area": PUBLISHED_AREA,
                    "limit": per_page,
                    "offset": (page - 1) * per_page,
                },
            )
        )
        .mappings()
        .all()
    )
    if not rows:
        return None
    first = rows[0]
    return (
        [
            {
                "id": row["id"],
                "slug": row["slug"],
                "operating_area": row["operating_area"],
                "name": row["name"],
                "name_language": row["name_language"],
                "name_fallback": row["name_language"] != lang,
                "relations": [
                    relation
                    for relation, present in (
                        ("home", row["is_home"]),
                        ("destination", row["is_destination"]),
                    )
                    if present
                ],
            }
            for row in rows
            if row["id"] is not None
        ],
        first["total"],
        {"code": first["port_code"], "waterway_id": first["waterway_id"]},
    )
