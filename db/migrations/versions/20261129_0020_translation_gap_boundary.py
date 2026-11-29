"""Provide a text-free translation gap view behind separate roles."""

from alembic import op

revision = "20261129_0020"
down_revision = "20261129_0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "SELECT pg_catalog.set_config('vt_translation.original_search_path', "
        "pg_catalog.current_setting('search_path'), true)"
    )
    op.execute("SET LOCAL search_path = pg_catalog, pg_temp")
    op.execute("""
        DO $check$
        DECLARE r text;
        BEGIN
            IF NOT (SELECT rolsuper FROM pg_catalog.pg_roles WHERE rolname = current_user) THEN
                RAISE EXCEPTION 'translation gap migration requires a superuser';
            END IF;
            IF EXISTS (
                SELECT 1 FROM pg_catalog.pg_roles
                WHERE rolname IN ('vt_translation_gap_owner', 'vt_translation_gap_reader')
            ) OR EXISTS (
                SELECT 1 FROM pg_catalog.pg_namespace WHERE nspname = 'vt_translation_private'
            ) THEN
                RAISE EXCEPTION 'translation gap roles and schema must not exist';
            END IF;
            CREATE ROLE vt_translation_gap_owner NOLOGIN NOINHERIT;
            CREATE ROLE vt_translation_gap_reader NOLOGIN NOINHERIT;
            FOREACH r IN ARRAY ARRAY['vt_translation_gap_owner', 'vt_translation_gap_reader']
            LOOP
                IF EXISTS (
                    SELECT 1 FROM pg_catalog.pg_namespace n
                    WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
                      AND pg_catalog.has_schema_privilege(r, n.oid, 'CREATE')
                ) OR pg_catalog.has_database_privilege(r, current_database(), 'CREATE')
                OR EXISTS (
                    SELECT 1 FROM pg_catalog.pg_class c
                    JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                    WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
                      AND (
                        (c.relkind IN ('r', 'p', 'v', 'm', 'f') AND (
                            pg_catalog.has_table_privilege(r, c.oid,
                                'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')
                            OR pg_catalog.has_any_column_privilege(r, c.oid,
                                'SELECT, INSERT, UPDATE, REFERENCES')))
                        OR (c.relkind = 'S' AND pg_catalog.has_sequence_privilege(
                            r, c.oid, 'USAGE, SELECT, UPDATE'))
                      )
                ) OR EXISTS (
                    SELECT 1 FROM pg_catalog.pg_default_acl d,
                        LATERAL pg_catalog.aclexplode(d.defaclacl) a
                    WHERE a.grantee = 0 AND
                        (d.defaclobjtype IN ('r', 'S')
                         OR (d.defaclobjtype = 'n' AND a.privilege_type = 'CREATE'))
                ) OR EXISTS (
                    SELECT 1 FROM pg_catalog.pg_proc p
                    JOIN pg_catalog.pg_namespace n ON n.oid = p.pronamespace
                    WHERE p.prosecdef AND left(n.nspname, 3) <> 'pg_'
                      AND n.nspname <> 'information_schema'
                      AND pg_catalog.has_schema_privilege(r, n.oid, 'USAGE')
                      AND pg_catalog.has_function_privilege(r, p.oid, 'EXECUTE')
                ) THEN
                    RAISE EXCEPTION 'translation gap roles have excessive public privileges';
                END IF;
            END LOOP;
        END
        $check$
    """)
    op.execute("CREATE SCHEMA vt_translation_private")
    op.execute("REVOKE ALL ON SCHEMA vt_translation_private FROM PUBLIC")
    op.execute("""
        DO $check$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM pg_catalog.pg_namespace n,
                    LATERAL pg_catalog.aclexplode(n.nspacl) a
                WHERE n.nspname = 'vt_translation_private' AND a.grantee <> n.nspowner
            ) THEN
                RAISE EXCEPTION 'unexpected translation schema privileges';
            END IF;
        END
        $check$
    """)
    op.execute("GRANT USAGE ON SCHEMA public TO vt_translation_gap_owner")
    op.execute(
        "GRANT SELECT (key, domain, source_lang, is_placeholder) ON public.content_key TO vt_translation_gap_owner"
    )
    op.execute(
        "GRANT SELECT (content_key, lang, text, status, reviewed_by, updated_at) ON public.content_text TO vt_translation_gap_owner"
    )
    op.execute("GRANT SELECT (code) ON public.language TO vt_translation_gap_owner")
    op.execute(r"""
        CREATE VIEW vt_translation_private.gaps WITH (security_barrier = true) AS
        SELECT k.key, k.domain, k.source_lang, k.is_placeholder, l.code AS lang,
               COALESCE(t.status, 'missing') AS status,
               (t.reviewed_by IS NOT NULL) AS has_reviewer,
               CASE WHEN t.content_key IS NULL THEN NULL
                    ELSE pg_catalog.btrim(t.text,
                        U&' \0009\000A\000D\000B\000C\001C\001D\001E\001F\0085\00A0\1680\2000\2001\2002\2003\2004\2005\2006\2007\2008\2009\200A\2028\2029\202F\205F\3000') = ''
               END AS is_empty,
               CASE WHEN l.code = k.source_lang OR t.content_key IS NULL
                              OR source.content_key IS NULL THEN NULL
                    ELSE source.updated_at > t.updated_at END AS source_newer
        FROM public.content_key AS k
        CROSS JOIN public.language AS l
        LEFT JOIN public.content_text AS t ON t.content_key = k.key AND t.lang = l.code
        LEFT JOIN public.content_text AS source
            ON source.content_key = k.key AND source.lang = k.source_lang
        WHERE k.is_placeholder
           OR t.status IS DISTINCT FROM 'published'
           OR t.reviewed_by IS NULL
           OR pg_catalog.btrim(t.text,
                U&' \0009\000A\000D\000B\000C\001C\001D\001E\001F\0085\00A0\1680\2000\2001\2002\2003\2004\2005\2006\2007\2008\2009\200A\2028\2029\202F\205F\3000') = ''
           OR (l.code <> k.source_lang AND source.updated_at > t.updated_at)
    """)
    op.execute("REVOKE ALL ON vt_translation_private.gaps FROM PUBLIC")
    op.execute("""
        DO $check$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM pg_catalog.pg_class c,
                    LATERAL pg_catalog.aclexplode(c.relacl) a
                WHERE c.oid = 'vt_translation_private.gaps'::pg_catalog.regclass
                  AND a.grantee <> c.relowner
            ) THEN
                RAISE EXCEPTION 'unexpected translation view privileges';
            END IF;
        END
        $check$
    """)
    op.execute("ALTER VIEW vt_translation_private.gaps OWNER TO vt_translation_gap_owner")
    op.execute("GRANT USAGE ON SCHEMA vt_translation_private TO vt_translation_gap_reader")
    op.execute("GRANT SELECT ON vt_translation_private.gaps TO vt_translation_gap_reader")
    op.execute(
        "SELECT pg_catalog.set_config('search_path', "
        "pg_catalog.current_setting('vt_translation.original_search_path'), true)"
    )


def downgrade() -> None:
    op.execute(
        "SELECT pg_catalog.set_config('vt_translation.original_search_path', "
        "pg_catalog.current_setting('search_path'), true)"
    )
    op.execute("SET LOCAL search_path = pg_catalog, pg_temp")
    op.execute("""
        DO $check$
        BEGIN
            IF NOT (SELECT rolsuper FROM pg_catalog.pg_roles WHERE rolname = current_user) THEN
                RAISE EXCEPTION 'translation gap migration requires a superuser';
            END IF;
            IF EXISTS (
                SELECT 1 FROM pg_catalog.pg_auth_members m
                JOIN pg_catalog.pg_roles r ON r.oid IN (m.roleid, m.member)
                WHERE r.rolname IN ('vt_translation_gap_owner', 'vt_translation_gap_reader')
            ) THEN
                RAISE EXCEPTION 'revoke translation gap role memberships before downgrade';
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM pg_catalog.pg_class c
                JOIN pg_catalog.pg_roles r ON r.oid = c.relowner
                WHERE c.oid = pg_catalog.to_regclass('vt_translation_private.gaps')
                  AND c.relkind = 'v' AND r.rolname = 'vt_translation_gap_owner'
            ) OR NOT EXISTS (
                SELECT 1 FROM pg_catalog.pg_namespace n
                WHERE n.nspname = 'vt_translation_private'
                  AND n.nspowner = (SELECT oid FROM pg_catalog.pg_roles
                                    WHERE rolname = current_user)
            ) OR EXISTS (
                SELECT 1 FROM pg_catalog.pg_class c,
                    LATERAL pg_catalog.aclexplode(c.relacl) a
                WHERE c.oid = pg_catalog.to_regclass('vt_translation_private.gaps')
                  AND a.grantee <> c.relowner
                  AND (a.grantee <> (SELECT oid FROM pg_catalog.pg_roles
                                     WHERE rolname = 'vt_translation_gap_reader')
                       OR a.privilege_type <> 'SELECT' OR a.is_grantable)
            ) OR EXISTS (
                SELECT 1 FROM pg_catalog.pg_attribute a,
                    LATERAL pg_catalog.aclexplode(a.attacl) grant_entry
                WHERE a.attrelid = pg_catalog.to_regclass('vt_translation_private.gaps')
            ) OR EXISTS (
                SELECT 1 FROM pg_catalog.pg_namespace n,
                    LATERAL pg_catalog.aclexplode(n.nspacl) a
                WHERE n.nspname = 'vt_translation_private' AND a.grantee <> n.nspowner
                  AND (a.grantee <> (SELECT oid FROM pg_catalog.pg_roles
                                     WHERE rolname = 'vt_translation_gap_reader')
                       OR a.privilege_type <> 'USAGE' OR a.is_grantable)
            ) THEN
                RAISE EXCEPTION 'unexpected translation gap view or schema ownership or grants';
            END IF;
        END
        $check$
    """)
    op.execute("DROP VIEW vt_translation_private.gaps")
    op.execute("DROP SCHEMA vt_translation_private")
    op.execute(
        "REVOKE SELECT (key, domain, source_lang, is_placeholder) ON public.content_key FROM vt_translation_gap_owner"
    )
    op.execute(
        "REVOKE SELECT (content_key, lang, text, status, reviewed_by, updated_at) ON public.content_text FROM vt_translation_gap_owner"
    )
    op.execute("REVOKE SELECT (code) ON public.language FROM vt_translation_gap_owner")
    op.execute("REVOKE USAGE ON SCHEMA public FROM vt_translation_gap_owner")
    op.execute("DROP ROLE vt_translation_gap_owner, vt_translation_gap_reader")
    op.execute(
        "SELECT pg_catalog.set_config('search_path', "
        "pg_catalog.current_setting('vt_translation.original_search_path'), true)"
    )
