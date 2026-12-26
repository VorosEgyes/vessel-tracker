"""A `password_change` hatokor a `login_attempt_limit` tablaban.

**A jelszocsere vegpontnak a `0006`-os login-limiter tablajanak
felhasznalasaval kell probalkozas-korlatot adni** (a
`docs/fejlesztesi-iranyok.md` 9. pont) -> **a `vt_login_limiter`
szerep a `login_attempt_limit` tablat mar eleri** -> **nincs uj
szerep es uj tabla** -> **csak a `scope` CHECK kiterjesztese kell a
`password_change` ertekre**.

**A `0006` migracio FAGYASZTOTT** -> **a valtoztatas uj migracio**.
"""

from alembic import op

revision = "20261227_0048"
down_revision = "20261226_0047"
branch_labels = None
depends_on = None

EXTEND_SQL = """
ALTER TABLE public.login_attempt_limit
    DROP CONSTRAINT login_attempt_limit_scope_check;
ALTER TABLE public.login_attempt_limit
    ADD CONSTRAINT login_attempt_limit_scope_check
    CHECK (scope IN ('ip', 'account', 'password_change'));
"""

RESTORE_SQL = """
DELETE FROM public.login_attempt_limit WHERE scope = 'password_change';
ALTER TABLE public.login_attempt_limit
    DROP CONSTRAINT login_attempt_limit_scope_check;
ALTER TABLE public.login_attempt_limit
    ADD CONSTRAINT login_attempt_limit_scope_check
    CHECK (scope IN ('ip', 'account'));
"""


def upgrade() -> None:
    op.execute(EXTEND_SQL)


def downgrade() -> None:
    op.execute(RESTORE_SQL)
