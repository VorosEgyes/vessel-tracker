"""Protect feedback decisions with a restricted SECURITY DEFINER function."""

from alembic import op

revision = "20261129_0017"
down_revision = "20261129_0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $check$
        DECLARE r text;
        BEGIN
            IF NOT (SELECT rolsuper FROM pg_catalog.pg_roles WHERE rolname = current_user) THEN
                RAISE EXCEPTION 'feedback review migration requires a superuser';
            END IF;
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_namespace WHERE nspname = 'vt_feedback_private') THEN
                RAISE EXCEPTION 'vt_feedback_private schema already exists';
            END IF;
            FOREACH r IN ARRAY ARRAY['vt_feedback_review_owner', 'vt_feedback_review_caller']
            LOOP
                IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = r) THEN
                    EXECUTE pg_catalog.format('CREATE ROLE %I NOLOGIN NOINHERIT', r);
                END IF;
                IF EXISTS (
                    SELECT 1 FROM pg_catalog.pg_roles p
                    WHERE p.rolname = r AND (
                        p.rolcanlogin OR p.rolsuper OR p.rolcreatedb OR p.rolcreaterole
                        OR p.rolreplication OR p.rolbypassrls OR p.rolinherit
                        OR EXISTS (SELECT 1 FROM pg_catalog.pg_auth_members m
                                   WHERE m.member = p.oid OR m.roleid = p.oid)
                        OR EXISTS (SELECT 1 FROM pg_catalog.pg_shdepend d
                                   WHERE d.refclassid = 'pg_catalog.pg_authid'::regclass
                                     AND d.refobjid = p.oid AND d.deptype = 'o')
                        OR EXISTS (SELECT 1 FROM pg_catalog.pg_db_role_setting s
                                   WHERE s.setrole = p.oid)
                    )
                ) OR EXISTS (
                    SELECT 1 FROM pg_catalog.pg_namespace n,
                        LATERAL pg_catalog.aclexplode(n.nspacl) a
                    WHERE a.grantee = (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = r)
                ) OR EXISTS (
                    SELECT 1 FROM pg_catalog.pg_namespace n
                    WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname <> 'information_schema'
                      AND pg_catalog.has_schema_privilege(r, n.oid, 'CREATE')
                ) OR EXISTS (
                    SELECT 1 FROM pg_catalog.pg_class c
                    JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname <> 'information_schema'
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
                    WHERE a.grantee IN (0, (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = r))
                      AND (d.defaclobjtype IN ('r', 'S')
                           OR (d.defaclobjtype = 'n' AND a.privilege_type = 'CREATE'))
                ) OR EXISTS (
                    SELECT 1 FROM pg_catalog.pg_proc p
                    JOIN pg_catalog.pg_namespace n ON n.oid = p.pronamespace
                    WHERE p.prosecdef AND n.nspname NOT LIKE 'pg_%'
                      AND n.nspname <> 'information_schema'
                      AND pg_catalog.has_schema_privilege(r, n.oid, 'USAGE')
                      AND pg_catalog.has_function_privilege(r, p.oid, 'EXECUTE')
                ) THEN
                    RAISE EXCEPTION 'feedback review roles must be restricted and unprivileged';
                END IF;
            END LOOP;
        END
        $check$
    """)
    op.execute("CREATE SCHEMA vt_feedback_private")
    op.execute("REVOKE ALL ON SCHEMA vt_feedback_private FROM PUBLIC")
    op.execute("""
        DO $check$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM pg_catalog.pg_namespace n,
                    LATERAL pg_catalog.aclexplode(n.nspacl) a
                WHERE n.nspname = 'vt_feedback_private' AND a.grantee <> n.nspowner
            ) THEN
                RAISE EXCEPTION 'unexpected default schema privileges';
            END IF;
        END
        $check$
    """)
    op.execute("GRANT USAGE ON SCHEMA vt_feedback_private TO vt_feedback_review_caller")
    op.execute("GRANT USAGE ON SCHEMA public TO vt_feedback_review_owner")
    op.execute("""
        GRANT SELECT (id, session_token_hash, session_expires_at, status, role,
                      password_change_required), UPDATE (session_expires_at)
        ON public.app_user TO vt_feedback_review_owner
    """)
    op.execute("""
        GRANT SELECT (id, status), UPDATE (status, handled_by, handled_at)
        ON public.feedback TO vt_feedback_review_owner
    """)
    op.execute("""
        GRANT INSERT (actor_id, action, entity_type, entity_id, before, after)
        ON public.audit_log TO vt_feedback_review_owner
    """)
    op.execute("""
        CREATE FUNCTION vt_feedback_private.review_feedback(
            p_session_hash text, p_feedback_id bigint, p_decision text
        ) RETURNS text
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER PARALLEL UNSAFE
        SET search_path = pg_catalog, pg_temp
        AS $function$
        DECLARE
            v_actor_id bigint;
            v_status text;
            v_authorized boolean;
            v_changed bigint;
        BEGIN
            IF p_session_hash IS NULL OR pg_catalog.octet_length(p_session_hash) <> 64
               OR p_session_hash !~ '^[0-9a-f]{64}$'
               OR p_feedback_id IS NULL OR p_feedback_id < 1
               OR p_decision IS NULL OR p_decision NOT IN ('accepted', 'rejected') THEN
                RAISE EXCEPTION 'Invalid feedback review arguments' USING ERRCODE = '22023';
            END IF;

            SELECT u.id INTO v_actor_id FROM public.app_user AS u
            WHERE u.session_token_hash = p_session_hash
              AND u.session_expires_at > pg_catalog.clock_timestamp()
              AND u.status = 'active' AND u.role IN ('editor', 'admin')
              AND NOT u.password_change_required
            FOR UPDATE;
            IF v_actor_id IS NULL THEN
                RETURN 'unauthorized';
            END IF;

            SELECT f.status INTO v_status FROM public.feedback AS f
            WHERE f.id = p_feedback_id FOR UPDATE;
            SELECT EXISTS (
                SELECT 1 FROM public.app_user AS u
                WHERE u.id = v_actor_id AND u.session_token_hash = p_session_hash
                  AND u.session_expires_at > pg_catalog.clock_timestamp()
                  AND u.status = 'active' AND u.role IN ('editor', 'admin')
                  AND NOT u.password_change_required
            ) INTO v_authorized;
            IF NOT v_authorized THEN
                RETURN 'unauthorized';
            END IF;
            IF v_status IS NULL THEN
                RETURN 'not_found';
            END IF;
            IF v_status <> 'new' THEN
                RETURN 'already_handled';
            END IF;

            UPDATE public.feedback AS f
            SET status = p_decision, handled_by = v_actor_id,
                handled_at = pg_catalog.clock_timestamp()
            WHERE f.id = p_feedback_id AND f.status = 'new'
              AND EXISTS (
                  SELECT 1 FROM public.app_user AS u
                  WHERE u.id = v_actor_id AND u.session_token_hash = p_session_hash
                    AND u.session_expires_at > pg_catalog.clock_timestamp()
                    AND u.status = 'active' AND u.role IN ('editor', 'admin')
                    AND NOT u.password_change_required
              )
            RETURNING f.id INTO v_changed;
            IF v_changed IS NULL THEN
                RETURN 'unauthorized';
            END IF;
            INSERT INTO public.audit_log (actor_id, action, entity_type, entity_id, before, after)
            VALUES (v_actor_id, 'UPDATE', 'feedback', p_feedback_id,
                    pg_catalog.jsonb_build_object('status', 'new'),
                    pg_catalog.jsonb_build_object('status', p_decision));
            RETURN 'handled';
        END
        $function$
    """)
    op.execute("""
        REVOKE ALL ON FUNCTION vt_feedback_private.review_feedback(text, bigint, text) FROM PUBLIC
    """)
    op.execute("""
        DO $check$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM pg_catalog.pg_proc p,
                    LATERAL pg_catalog.aclexplode(p.proacl) a
                WHERE p.oid = 'vt_feedback_private.review_feedback(text,bigint,text)'::regprocedure
                  AND a.grantee <> p.proowner
            ) THEN
                RAISE EXCEPTION 'unexpected default function privileges';
            END IF;
        END
        $check$
    """)
    op.execute("""
        ALTER FUNCTION vt_feedback_private.review_feedback(text, bigint, text)
        OWNER TO vt_feedback_review_owner
    """)
    op.execute("""
        GRANT EXECUTE ON FUNCTION vt_feedback_private.review_feedback(text, bigint, text)
        TO vt_feedback_review_caller
    """)


def downgrade() -> None:
    op.execute("""
        DO $check$
        BEGIN
            IF NOT (SELECT rolsuper FROM pg_catalog.pg_roles WHERE rolname = current_user) THEN
                RAISE EXCEPTION 'feedback review migration requires a superuser';
            END IF;
            IF EXISTS (
                SELECT 1 FROM pg_catalog.pg_auth_members m
                JOIN pg_catalog.pg_roles r ON r.oid IN (m.roleid, m.member)
                WHERE r.rolname IN ('vt_feedback_review_owner', 'vt_feedback_review_caller')
            ) THEN
                RAISE EXCEPTION 'revoke feedback review role memberships before downgrade';
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM pg_catalog.pg_proc p
                JOIN pg_catalog.pg_roles r ON r.oid = p.proowner
                WHERE p.oid = pg_catalog.to_regprocedure(
                    'vt_feedback_private.review_feedback(text,bigint,text)')
                  AND r.rolname = 'vt_feedback_review_owner'
            ) OR EXISTS (
                SELECT 1 FROM pg_catalog.pg_proc p,
                    LATERAL pg_catalog.aclexplode(p.proacl) a
                WHERE p.oid = pg_catalog.to_regprocedure(
                    'vt_feedback_private.review_feedback(text,bigint,text)')
                  AND a.grantee <> p.proowner
                  AND (a.grantee <> (SELECT oid FROM pg_catalog.pg_roles
                                     WHERE rolname = 'vt_feedback_review_caller')
                       OR a.privilege_type <> 'EXECUTE' OR a.is_grantable)
            ) OR EXISTS (
                SELECT 1 FROM pg_catalog.pg_namespace n,
                    LATERAL pg_catalog.aclexplode(n.nspacl) a
                WHERE n.nspname = 'vt_feedback_private' AND a.grantee <> n.nspowner
                  AND (a.grantee <> (SELECT oid FROM pg_catalog.pg_roles
                                     WHERE rolname = 'vt_feedback_review_caller')
                       OR a.privilege_type <> 'USAGE' OR a.is_grantable)
            ) THEN
                RAISE EXCEPTION 'unexpected feedback review function or schema ownership or grants';
            END IF;
        END
        $check$
    """)
    op.execute("DROP FUNCTION vt_feedback_private.review_feedback(text, bigint, text)")
    op.execute("DROP SCHEMA vt_feedback_private")
    op.execute("""
        REVOKE INSERT (actor_id, action, entity_type, entity_id, before, after)
        ON public.audit_log FROM vt_feedback_review_owner
    """)
    op.execute("""
        REVOKE SELECT (id, status), UPDATE (status, handled_by, handled_at)
        ON public.feedback FROM vt_feedback_review_owner
    """)
    op.execute("""
        REVOKE SELECT (id, session_token_hash, session_expires_at, status, role,
                       password_change_required), UPDATE (session_expires_at)
        ON public.app_user FROM vt_feedback_review_owner
    """)
    op.execute("REVOKE USAGE ON SCHEMA public FROM vt_feedback_review_owner")
