"""Az audit-trigger `entity_id`-ja a tábla elsődleges kulcsából jön (25. pont)."""

import os
import tempfile
from pathlib import Path

import pgserver
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)

ROOT = Path(__file__).resolve().parents[4]

EXPECTED_TRIGGERS = (
    ("vessel", "trg_vessel_audit", "id"),
    ("vessel_i18n", "trg_vessel_i18n_audit", "vessel_id"),
    ("port", "trg_port_audit", "id"),
    ("port_i18n", "trg_port_i18n_audit", "port_id"),
    ("vessel_cert", "trg_vessel_cert_audit", "id"),
    ("vessel_service_period", "trg_vessel_service_period_audit", "id"),
    ("notice", "trg_notice_audit", "id"),
    ("notice_i18n", "trg_notice_i18n_audit", "notice_id"),
    ("event", "trg_event_audit", "id"),
    ("event_i18n", "trg_event_i18n_audit", "event_id"),
    ("article", "trg_article_audit", "id"),
    ("article_i18n", "trg_article_i18n_audit", "article_id"),
    ("content_text", "trg_content_text_audit", "content_key"),
    ("route", "trg_route_audit", "id"),
    ("route_i18n", "trg_route_i18n_audit", "route_id"),
    ("basin", "trg_basin_audit", "id"),
    ("waterway", "trg_waterway_audit", "id"),
    ("operator", "trg_operator_audit", "id"),
    ("vessel_type", "trg_vessel_type_audit", "code"),
    ("cargo_type", "trg_cargo_type_audit", "code"),
    ("marina", "trg_marina_audit", "id"),
    ("berth", "trg_berth_audit", "id"),
    ("terminal", "trg_terminal_audit", "id"),
    ("gauge", "trg_gauge_audit", "id"),
    ("river_section", "trg_river_section_audit", "id"),
)


def _engine() -> sa.Engine:
    url = sa.engine.make_url(os.environ["DATABASE_URL"])
    return sa.create_engine(url.set(drivername="postgresql+psycopg"), poolclass=sa.pool.NullPool)


def _latest(conn, entity_type: str, entity_id: int | None):
    return conn.execute(
        sa.text(
            """
            SELECT action, entity_id
              FROM public.audit_log
             WHERE entity_type = :entity_type
               AND entity_id IS NOT DISTINCT FROM :entity_id
             ORDER BY id DESC
             LIMIT 1
            """
        ),
        {"entity_type": entity_type, "entity_id": entity_id},
    ).one()


def test_every_audit_trigger_passes_its_primary_key_name() -> None:
    engine = _engine()
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                sa.text(
                    """
                    SELECT c.relname, t.tgname, pg_get_triggerdef(t.oid)
                      FROM pg_catalog.pg_trigger AS t
                      JOIN pg_catalog.pg_class AS c ON c.oid = t.tgrelid
                     WHERE NOT t.tgisinternal
                       AND t.tgfoid = 'public.audit_row_change()'::regprocedure
                     ORDER BY c.relname
                    """
                )
            ).all()
            actual = {(row[0], row[1]) for row in rows}
            expected = {(table, trigger) for table, trigger, _ in EXPECTED_TRIGGERS}
            assert actual == expected
            definitions = {(row[0], row[1]): row[2] for row in rows}
            for table, trigger, pk_column in EXPECTED_TRIGGERS:
                definition = definitions[(table, trigger)]
                assert f"audit_row_change('{pk_column}')" in definition
                assert "AFTER INSERT" in definition
                assert "DELETE" in definition
                assert "UPDATE" in definition
    finally:
        engine.dispose()


def test_audit_entity_id_is_the_primary_key_not_the_foreign_key() -> None:
    engine = _engine()
    try:
        with engine.connect() as conn:
            transaction = conn.begin()
            try:
                lang = conn.scalar(
                    sa.text("SELECT code FROM public.language ORDER BY code LIMIT 1")
                )
                waterway_id = conn.scalar(
                    sa.text("SELECT id FROM public.waterway ORDER BY id LIMIT 1")
                )
                country = conn.scalar(
                    sa.text("SELECT code FROM public.country ORDER BY code LIMIT 1")
                )
                event_type = conn.scalar(
                    sa.text("SELECT code FROM public.event_type ORDER BY code LIMIT 1")
                )
                notice_type = conn.scalar(
                    sa.text("SELECT code FROM public.notice_type ORDER BY code LIMIT 1")
                )
                vessel_type = conn.scalar(
                    sa.text("SELECT code FROM public.vessel_type ORDER BY code LIMIT 1")
                )
                cargo_type = conn.scalar(
                    sa.text("SELECT code FROM public.cargo_type ORDER BY code LIMIT 1")
                )
                conn.execute(
                    sa.text(
                        """
                        INSERT INTO public.content_key (key, domain, source_lang)
                        VALUES ('test.audit.entity', 'ui', :lang)
                        """
                    ),
                    {"lang": lang},
                )
                event_type = conn.scalar(
                    sa.text(
                        """
                        INSERT INTO public.event_type (code, name_key)
                        VALUES ('AUDIT_EVENT', 'test.audit.entity') RETURNING code
                        """
                    )
                )
                notice_type = conn.scalar(
                    sa.text(
                        """
                        INSERT INTO public.notice_type (code, name_key)
                        VALUES ('AUDIT_NOTICE', 'test.audit.entity') RETURNING code
                        """
                    )
                )

                port_id = conn.scalar(
                    sa.text(
                        """
                        INSERT INTO public.port (code, port_type, waterway_id, country_code)
                        VALUES ('TS-AUDIT-1', 'public_port', :waterway_id, :country)
                        RETURNING id
                        """
                    ),
                    {"waterway_id": waterway_id, "country": country},
                )
                vessel_id = conn.scalar(
                    sa.text(
                        """
                        INSERT INTO public.vessel (slug, vessel_type_code, operating_area)
                        VALUES ('audit-entity-test', :vessel_type, 'duna')
                        RETURNING id
                        """
                    ),
                    {"vessel_type": vessel_type},
                )

                # **marina**: a port_id FK van a sorban, de az entity_id a marina.id
                conn.execute(
                    sa.text("INSERT INTO public.marina (port_id, berth_count) VALUES (:port, 1)"),
                    {"port": port_id},
                )
                marina_id = conn.scalar(
                    sa.text("SELECT id FROM public.marina WHERE port_id = :port"),
                    {"port": port_id},
                )
                assert _latest(conn, "marina", marina_id) == ("INSERT", marina_id)
                conn.execute(
                    sa.text("UPDATE public.marina SET berth_count = 2 WHERE id = :id"),
                    {"id": marina_id},
                )
                assert _latest(conn, "marina", marina_id) == ("UPDATE", marina_id)

                # **berth / terminal**: szintén van port_id FK
                berth_id = conn.scalar(
                    sa.text(
                        """
                        INSERT INTO public.berth (port_id, code)
                        VALUES (:port, 'B1') RETURNING id
                        """
                    ),
                    {"port": port_id},
                )
                assert _latest(conn, "berth", berth_id) == ("INSERT", berth_id)
                conn.execute(
                    sa.text("UPDATE public.berth SET length_m = 10 WHERE id = :id"),
                    {"id": berth_id},
                )
                assert _latest(conn, "berth", berth_id) == ("UPDATE", berth_id)
                terminal_id = conn.scalar(
                    sa.text("INSERT INTO public.terminal (port_id) VALUES (:port) RETURNING id"),
                    {"port": port_id},
                )
                assert _latest(conn, "terminal", terminal_id) == ("INSERT", terminal_id)
                conn.execute(sa.text("DELETE FROM public.berth WHERE id = :id"), {"id": berth_id})
                assert _latest(conn, "berth", berth_id) == ("DELETE", berth_id)

                # **vessel_cert / vessel_service_period**: a vessel_id FK előbbre volt
                cert_id = conn.scalar(
                    sa.text(
                        """
                        INSERT INTO public.vessel_cert (vessel_id, cert_type)
                        VALUES (:vessel, 'audit') RETURNING id
                        """
                    ),
                    {"vessel": vessel_id},
                )
                assert _latest(conn, "vessel_cert", cert_id) == ("INSERT", cert_id)
                period_id = conn.scalar(
                    sa.text(
                        """
                        INSERT INTO public.vessel_service_period (vessel_id)
                        VALUES (:vessel) RETURNING id
                        """
                    ),
                    {"vessel": vessel_id},
                )
                assert _latest(conn, "vessel_service_period", period_id) == ("INSERT", period_id)

                # **event**: a vessel_id és a port_id is jelen van, de az event.id nyer
                event_id = conn.scalar(
                    sa.text(
                        """
                        INSERT INTO public.event (event_type, starts_at, port_id, vessel_id)
                        VALUES (:event_type, now(), :port, :vessel) RETURNING id
                        """
                    ),
                    {"event_type": event_type, "port": port_id, "vessel": vessel_id},
                )
                assert _latest(conn, "event", event_id) == ("INSERT", event_id)
                conn.scalar(
                    sa.text(
                        """
                        INSERT INTO public.event_i18n (event_id, lang, title)
                        VALUES (:event, :lang, 'Audit') RETURNING event_id
                        """
                    ),
                    {"event": event_id, "lang": lang},
                )
                assert _latest(conn, "event_i18n", event_id) == ("INSERT", event_id)

                # **a *_i18n táblák**: a szülő azonosítója
                notice_id = conn.scalar(
                    sa.text(
                        """
                        INSERT INTO public.notice (notice_type)
                        VALUES (:notice_type) RETURNING id
                        """
                    ),
                    {"notice_type": notice_type},
                )
                assert _latest(conn, "notice", notice_id) == ("INSERT", notice_id)
                conn.execute(
                    sa.text(
                        """
                        INSERT INTO public.notice_i18n (notice_id, lang, title)
                        VALUES (:notice, :lang, 'Audit')
                        """
                    ),
                    {"notice": notice_id, "lang": lang},
                )
                assert _latest(conn, "notice_i18n", notice_id) == ("INSERT", notice_id)
                conn.execute(
                    sa.text(
                        """
                        UPDATE public.notice_i18n SET title = 'Audit 2'
                         WHERE notice_id = :notice AND lang = :lang
                        """
                    ),
                    {"notice": notice_id, "lang": lang},
                )
                assert _latest(conn, "notice_i18n", notice_id) == ("UPDATE", notice_id)
                conn.execute(
                    sa.text(
                        """
                        INSERT INTO public.vessel_i18n (vessel_id, lang, name)
                        VALUES (:vessel, :lang, 'Audit hajo')
                        """
                    ),
                    {"vessel": vessel_id, "lang": lang},
                )
                assert _latest(conn, "vessel_i18n", vessel_id) == ("INSERT", vessel_id)

                # **a szöveges PK-jú táblák**: entity_id NULL, de nem hibázik
                conn.execute(
                    sa.text(
                        """
                        UPDATE public.vessel_type SET un_code_28 = 'VT-AUDIT'
                         WHERE code = :code
                        """
                    ),
                    {"code": vessel_type},
                )
                assert _latest(conn, "vessel_type", None)[0] == "UPDATE"
                conn.execute(
                    sa.text(
                        """
                        UPDATE public.cargo_type SET nst_code = 'CT-AUDIT'
                         WHERE code = :code
                        """
                    ),
                    {"code": cargo_type},
                )
                assert _latest(conn, "cargo_type", None)[0] == "UPDATE"
                conn.execute(
                    sa.text(
                        """
                        INSERT INTO public.content_text (content_key, lang, text)
                        VALUES ('test.audit.entity', :lang, 'Audit')
                        """
                    ),
                    {"lang": lang},
                )
                assert _latest(conn, "content_text", None) == ("INSERT", None)
            finally:
                transaction.rollback()
    finally:
        engine.dispose()


def test_the_downgrade_restores_the_argument_free_triggers() -> None:
    root = ROOT
    server = pgserver.get_server(tempfile.mkdtemp(prefix="vt-audit-entity-"), cleanup_mode="delete")
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = url
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        config = Config(str(root / "alembic.ini"))
        config.set_main_option("path_separator", "os")
        command.upgrade(config, "20261228_0050")
        command.downgrade(config, "20261227_0049")
        with engine.connect() as conn:
            definitions = [
                row[0]
                for row in conn.execute(
                    sa.text(
                        """
                        SELECT pg_get_triggerdef(t.oid)
                          FROM pg_catalog.pg_trigger AS t
                         WHERE NOT t.tgisinternal
                           AND t.tgfoid = 'public.audit_row_change()'::regprocedure
                        """
                    )
                )
            ]
            assert len(definitions) == 25
            assert all("audit_row_change()" in definition for definition in definitions)
            body = conn.scalar(
                sa.text(
                    "SELECT prosrc FROM pg_catalog.pg_proc "
                    "WHERE oid = 'public.audit_row_change()'::regprocedure"
                )
            )
            assert "TG_ARGV" not in body
    finally:
        engine.dispose()
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous
        server.cleanup()
