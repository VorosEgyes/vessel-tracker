#!/usr/bin/env python3
"""Report incomplete vessel records and possible duplicate names and identifiers."""

import json
import os
import sys

import sqlalchemy as sa
from sqlalchemy.engine import Connection

from duna.config import Settings
from duna.domain.text import NAME_WHITESPACE


def vessel_quality(conn: Connection) -> dict[str, object]:
    groups = conn.execute(
        sa.text("""
            WITH flags AS (
                SELECT v.id, v.operating_area, v.status,
                       EXISTS (
                           SELECT 1 FROM vessel_i18n n
                           WHERE n.vessel_id = v.id AND btrim(n.name, :space) <> ''
                       ) AS has_name,
                       btrim(v.vessel_type_code, :space) <> '' AS has_type_code,
                       v.vessel_type_code IN ('UNKNOWN', 'ERI_8000') AS unknown_type,
                       v.flag_country_code IS NULL AS missing_flag,
                       v.mmsi IS NOT NULL OR NULLIF(btrim(v.eni, :space), '') IS NOT NULL
                           OR NULLIF(btrim(v.imo, :space), '') IS NOT NULL OR EXISTS (
                               SELECT 1 FROM vessel_identifier i
                               WHERE i.vessel_id = v.id AND i.valid_to IS NULL
                                 AND i.identifier_type IN ('eni', 'imo', 'mmsi', 'national_reg_no')
                                 AND btrim(i.value, :space) <> ''
                           ) AS has_identifier,
                       NULLIF(btrim(v.eni, :space), '') IS NOT NULL OR EXISTS (
                           SELECT 1 FROM vessel_identifier i
                           WHERE i.vessel_id = v.id AND i.valid_to IS NULL
                             AND i.identifier_type = 'eni' AND btrim(i.value, :space) <> ''
                       ) AS has_eni,
                       NULLIF(btrim(v.imo, :space), '') IS NOT NULL OR EXISTS (
                           SELECT 1 FROM vessel_identifier i
                           WHERE i.vessel_id = v.id AND i.valid_to IS NULL
                             AND i.identifier_type IN ('imo', 'national_reg_no')
                             AND btrim(i.value, :space) <> ''
                       ) AS has_national_reg_no_or_imo,
                       EXISTS (
                           SELECT 1 FROM vessel_identifier i
                           WHERE i.vessel_id = v.id AND i.valid_to IS NULL
                             AND btrim(i.value, :space) <> '' AND i.source_id IS NULL
                       ) AS identifier_missing_source,
                       EXISTS (
                           SELECT 1
                           FROM (VALUES
                               ('mmsi', v.mmsi::text),
                               ('eni', btrim(v.eni, :space)),
                               ('imo', btrim(v.imo, :space))
                           ) AS core(kind, value)
                           WHERE core.value IS NOT NULL AND core.value <> ''
                             AND NOT EXISTS (
                                 SELECT 1 FROM vessel_identifier i
                                 WHERE i.vessel_id = v.id AND i.identifier_type = core.kind
                                   AND i.is_primary AND i.valid_to IS NULL
                                   AND (
                                       btrim(i.value, :space) = core.value
                                       OR (
                                           core.kind = 'mmsi'
                                           AND btrim(i.value, :space) ~ '^[+-]?[0-9]+$'
                                           AND ltrim(regexp_replace(btrim(i.value, :space),
                                                                    '^[+-]', ''), '0') =
                                               ltrim(regexp_replace(core.value, '^[+-]', ''), '0')
                                           AND (
                                               core.value = '0'
                                               OR (left(btrim(i.value, :space), 1) = '-') =
                                                  (left(core.value, 1) = '-')
                                           )
                                       )
                                   )
                             )
                       ) AS unmatched_core_identifier,
                       EXISTS (
                           SELECT 1 FROM vessel_identifier i
                           WHERE i.vessel_id = v.id AND i.valid_to IS NULL AND i.is_primary
                             AND btrim(i.value, :space) <> ''
                             AND (
                                 (i.identifier_type = 'mmsi' AND v.mmsi IS NULL)
                                 OR (i.identifier_type = 'eni'
                                     AND NULLIF(btrim(v.eni, :space), '') IS NULL)
                                 OR (i.identifier_type = 'imo'
                                     AND NULLIF(btrim(v.imo, :space), '') IS NULL)
                             )
                       ) AS missing_core_identifier,
                       v.operator_id IS NOT NULL AS has_operator,
                       v.length_m IS NOT NULL AS has_length
                FROM vessel v
            )
            SELECT operating_area, status, count(*) AS total,
                   count(*) FILTER (WHERE NOT has_name) AS missing_name,
                   count(*) FILTER (WHERE NOT has_type_code) AS missing_type_code,
                   count(*) FILTER (WHERE unknown_type) AS unknown_type,
                   count(*) FILTER (WHERE missing_flag) AS missing_flag,
                   count(*) FILTER (WHERE NOT has_identifier) AS missing_identifier,
                   count(*) FILTER (WHERE has_eni) AS with_eni,
                   count(*) FILTER (WHERE has_national_reg_no_or_imo)
                       AS with_national_reg_no_or_imo,
                   count(*) FILTER (WHERE identifier_missing_source)
                       AS identifier_missing_source,
                   count(*) FILTER (WHERE NOT has_operator) AS missing_operator,
                   count(*) FILTER (WHERE NOT has_length) AS missing_length,
                   count(*) FILTER (WHERE unmatched_core_identifier) AS unmatched_core_identifier,
                   count(*) FILTER (WHERE missing_core_identifier) AS missing_core_identifier,
                   coalesce(array_agg(id ORDER BY id) FILTER (WHERE NOT has_name), '{}')
                       AS missing_name_ids,
                   coalesce(array_agg(id ORDER BY id) FILTER (WHERE NOT has_type_code), '{}')
                       AS missing_type_code_ids,
                   coalesce(array_agg(id ORDER BY id) FILTER (WHERE unknown_type), '{}')
                       AS unknown_type_ids,
                   coalesce(array_agg(id ORDER BY id) FILTER (WHERE missing_flag), '{}')
                       AS missing_flag_ids,
                   coalesce(array_agg(id ORDER BY id) FILTER (WHERE NOT has_identifier), '{}')
                       AS missing_identifier_ids,
                   coalesce(array_agg(id ORDER BY id) FILTER (WHERE identifier_missing_source), '{}')
                       AS identifier_missing_source_ids,
                   coalesce(array_agg(id ORDER BY id) FILTER (WHERE NOT has_operator), '{}')
                       AS missing_operator_ids,
                   coalesce(array_agg(id ORDER BY id) FILTER (WHERE NOT has_length), '{}')
                       AS missing_length_ids,
                   coalesce(array_agg(id ORDER BY id) FILTER (WHERE unmatched_core_identifier), '{}')
                       AS unmatched_core_identifier_ids,
                   coalesce(array_agg(id ORDER BY id) FILTER (WHERE missing_core_identifier), '{}')
                       AS missing_core_identifier_ids
            FROM flags GROUP BY operating_area, status ORDER BY operating_area, status
        """),
        {"space": NAME_WHITESPACE},
    ).mappings()
    group_rows = [dict(row) for row in groups]
    duplicates = conn.execute(
        sa.text("""
            SELECT v.operating_area, lower(btrim(n.name, :space)) AS normalized_name,
                   array_agg(DISTINCT v.id ORDER BY v.id) AS vessel_ids
            FROM vessel v JOIN vessel_i18n n ON n.vessel_id = v.id
            WHERE btrim(n.name, :space) <> ''
            GROUP BY v.operating_area, lower(btrim(n.name, :space))
            HAVING count(DISTINCT v.id) > 1
            ORDER BY v.operating_area, normalized_name
        """),
        {"space": NAME_WHITESPACE},
    ).mappings()
    duplicate_identifiers = conn.execute(
        sa.text("""
            SELECT identifier_type, lower(btrim(value, :space)) AS normalized_value,
                   array_agg(DISTINCT vessel_id ORDER BY vessel_id) AS vessel_ids
            FROM vessel_identifier
            WHERE valid_to IS NULL AND btrim(value, :space) <> ''
            GROUP BY identifier_type, lower(btrim(value, :space))
            HAVING count(DISTINCT vessel_id) > 1
            ORDER BY identifier_type, normalized_value
        """),
        {"space": NAME_WHITESPACE},
    ).mappings()
    invalid_eni = conn.execute(
        sa.text("""
            WITH candidates AS (
                SELECT id AS vessel_id, NULL::bigint AS identifier_id, btrim(eni, :space) AS value
                FROM vessel WHERE eni IS NOT NULL
                UNION ALL
                SELECT vessel_id, id AS identifier_id, btrim(value, :space) AS value
                FROM vessel_identifier WHERE identifier_type = 'eni' AND valid_to IS NULL
            )
            SELECT vessel_id, identifier_id,
                   CASE WHEN value = '00000000' THEN 'placeholder_eni'
                        ELSE 'invalid_eni' END AS issue
            FROM candidates
            WHERE value <> '' AND (value !~ '^[0-9]{8}$' OR value = '00000000')
            ORDER BY vessel_id, identifier_id NULLS FIRST, issue
        """),
        {"space": NAME_WHITESPACE},
    ).mappings()
    dimension_origin_gaps = conn.execute(
        sa.text("""
            SELECT v.id AS vessel_id, dimension.field, origin.id AS origin_id,
                   CASE WHEN origin.id IS NULL THEN 'missing_current_origin'
                        ELSE 'current_origin_missing_source' END AS issue
            FROM vessel v
            CROSS JOIN LATERAL (VALUES
                ('length_m', v.length_m),
                ('beam_m', v.beam_m),
                ('draught_max_m', v.draught_max_m)
            ) AS dimension(field, value)
            LEFT JOIN vessel_data_origin origin
                ON origin.vessel_id = v.id AND origin.field_name = dimension.field
                   AND origin.is_current
            WHERE dimension.value IS NOT NULL
              AND (origin.id IS NULL OR origin.source_id IS NULL)
            ORDER BY v.id, dimension.field, origin.id NULLS FIRST, issue
        """)
    ).mappings()
    technical_origin_gaps = conn.execute(
        sa.text("""
            SELECT v.id AS vessel_id, technical.field, origin.id AS origin_id,
                   CASE WHEN origin.id IS NULL THEN 'missing_current_origin'
                        ELSE 'current_origin_missing_source' END AS issue
            FROM vessel v
            CROSS JOIN LATERAL (VALUES
                ('gross_tonnage', v.gross_tonnage IS NOT NULL),
                ('deadweight_t', v.deadweight_t IS NOT NULL),
                ('power_kw', v.power_kw IS NOT NULL),
                ('teu', v.teu IS NOT NULL),
                ('passenger_capacity', v.passenger_capacity IS NOT NULL),
                ('build_year', v.build_year IS NOT NULL),
                ('has_enclosed_deck', v.has_enclosed_deck IS NOT NULL),
                ('has_toilet', v.has_toilet IS NOT NULL),
                ('has_restaurant', v.has_restaurant IS NOT NULL),
                ('has_reported_accessibility', v.has_reported_accessibility IS NOT NULL)
            ) AS technical(field, present)
            LEFT JOIN vessel_data_origin origin
                ON origin.vessel_id = v.id AND origin.field_name = technical.field
                   AND origin.is_current
            WHERE technical.present AND (origin.id IS NULL OR origin.source_id IS NULL)
            ORDER BY v.id, technical.field, origin.id NULLS FIRST, issue
        """)
    ).mappings()
    core_origin_gaps = conn.execute(
        sa.text("""
            SELECT v.id AS vessel_id, core.field, origin.id AS origin_id,
                   CASE WHEN origin.id IS NULL THEN 'missing_current_origin'
                        ELSE 'current_origin_missing_source' END AS issue
            FROM vessel v
            CROSS JOIN LATERAL (VALUES
                ('operating_area', true),
                ('vessel_type_code', btrim(v.vessel_type_code, :space) <> ''),
                ('status', true),
                ('is_passenger_certified', v.is_passenger_certified IS NOT NULL),
                ('flag_country_code', v.flag_country_code IS NOT NULL),
                ('operator_id', v.operator_id IS NOT NULL),
                ('home_port_id', v.home_port_id IS NOT NULL),
                ('destination_port_id', v.destination_port_id IS NOT NULL),
                ('destination', NULLIF(btrim(v.destination, :space), '') IS NOT NULL),
                ('destination_eta', v.destination_eta IS NOT NULL),
                ('draught_reference', v.draught_reference IS NOT NULL
                                      AND v.draught_reference <> 'unknown'),
                ('draught_reference_text',
                 NULLIF(btrim(v.draught_reference_text, :space), '') IS NOT NULL)
            ) AS core(field, present)
            LEFT JOIN vessel_data_origin origin
                ON origin.vessel_id = v.id AND origin.field_name = core.field
                   AND origin.is_current
            WHERE core.present AND (origin.id IS NULL OR origin.source_id IS NULL)
            ORDER BY v.id, core.field, origin.id NULLS FIRST, issue
        """),
        {"space": NAME_WHITESPACE},
    ).mappings()
    possible_origin_conflicts = conn.execute(
        sa.text("""
            SELECT vessel_id, field_name AS field,
                   count(DISTINCT btrim(value_snapshot, :space)) AS distinct_values
            FROM vessel_data_origin
            WHERE is_current AND NULLIF(btrim(value_snapshot, :space), '') IS NOT NULL
            GROUP BY vessel_id, field_name
            HAVING count(DISTINCT btrim(value_snapshot, :space)) > 1
            ORDER BY vessel_id, field_name
        """),
        {"space": NAME_WHITESPACE},
    ).mappings()
    inactive_sources = conn.execute(
        sa.text("""
            SELECT 'identifier' AS kind, i.vessel_id, i.id AS record_id, i.source_id
            FROM vessel_identifier i
            JOIN data_source s ON s.id = i.source_id
            WHERE i.valid_to IS NULL AND NOT s.active
            UNION ALL
            SELECT 'origin', o.vessel_id, o.id, o.source_id
            FROM vessel_data_origin o
            JOIN data_source s ON s.id = o.source_id
            WHERE o.is_current AND NOT s.active
            ORDER BY kind, vessel_id, record_id
        """)
    ).mappings()
    return {
        "groups": group_rows,
        "possible_duplicate_names": [dict(row) for row in duplicates],
        "possible_duplicate_identifiers": [dict(row) for row in duplicate_identifiers],
        "invalid_eni": [dict(row) for row in invalid_eni],
        "dimension_origin_gaps": [dict(row) for row in dimension_origin_gaps],
        "technical_origin_gaps": [dict(row) for row in technical_origin_gaps],
        "core_origin_gaps": [dict(row) for row in core_origin_gaps],
        "possible_origin_conflicts": [dict(row) for row in possible_origin_conflicts],
        "inactive_sources": [dict(row) for row in inactive_sources],
    }


def main() -> int:
    if not os.environ.get("DATABASE_URL"):
        print("DATABASE_URL is required for the vessel quality report", file=sys.stderr)
        return 1
    engine = sa.create_engine(Settings().sync_database_url, poolclass=sa.pool.NullPool)
    try:
        with engine.connect() as conn, conn.begin():
            conn.execute(sa.text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
            print(json.dumps(vessel_quality(conn), ensure_ascii=False, indent=2))
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
