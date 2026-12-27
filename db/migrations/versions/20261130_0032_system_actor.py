"""Create the dedicated system actor for the row-level audit trail.

The `audit_row_change` trigger falls back to the dedicated system user
when the session did not set `app.user_id` (the `02` §5.6 "the safety
net"). **The user was never created** -> the fallback left `actor_id`
NULL, although the schema promises "not NULL".

The editor write paths now set the real actor (the `set_audit_actor`
helper in `duna/db/session.py`) -> the fallback is for the writes that
do not come from the application (the reference seed, the migrations).
"""

from alembic import op

revision = "20261130_0032"
down_revision = "20261130_0031"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # **A DDL-SEED UGYANAZT A SORT HOZZA LETRE** (a
    # `schema-v1.1.sql` a `seed` reszeben) -> **a `schema-v1.1.sql`-bol
    # epulo DB-n a `ON CONFLICT` a no-op** -> **az Alembic-lanc
    # (a `0001_initial_schema.sql` a seedet NEM futtatja)on a sor
    # hianyzik** -> **ez a migracio pofolja a seedet**.
    # **A `password_hash` NULL marad** -> **a `system` providerhez a
    # `CHECK` nem kovetel (a `schema-v1.1.sql` §app_user) -> **a
    # rendszeraktor nem tud bejelentkezni** (a szándék).
    op.execute("""
        INSERT INTO public.app_user
            (email, display_name, role, auth_provider, password_hash)
        VALUES ('system@vessel-tracker.local', 'System', 'admin', 'system', NULL)
        ON CONFLICT (email) DO NOTHING
    """)


def downgrade() -> None:
    # **Az audit-nyomvonal a rendszeraktortol szarmazhat** (a seed es a
    # migraciok irasai) -> **az `audit_log.actor_id` FK a torles elott
    # NULL-ra allitva** -> **a rendszeraktor a regi sémában nem letezik,
    # de az audit-sorok megmaradnak** (a `REFERENCES app_user(id)`
    # `ON DELETE SET NULL` nelkul a torlest blokkolná).
    op.execute("""
        UPDATE public.audit_log
        SET actor_id = NULL
        WHERE actor_id = (
            SELECT id FROM public.app_user
            WHERE email = 'system@vessel-tracker.local'
              AND auth_provider = 'system'
        )
    """)
    op.execute("""
        DELETE FROM public.app_user
        WHERE email = 'system@vessel-tracker.local'
          AND auth_provider = 'system'
    """)
