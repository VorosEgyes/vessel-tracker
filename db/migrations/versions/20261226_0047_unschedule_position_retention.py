"""A `drop-position-partitions` pg_cron job torlese a `position` tabla eldobasa utan.

**A `0036` migracio eldobta a `position` tablat** -> **a `0001`/`0003`
migracio altal utemezett `drop-position-partitions` job a `cron.job`-ban
maradt** -> **hetente hibas futast ad** (a `drop_expired_partitions` a
nem letezo tablara hivatkozik) -> **a friss DDL csak ket jobot utemez**
(`drop-raw-partitions`, `drop-water-level-partitions`).

**A javitas:** a job torlese a `cron.unschedule`-pal (csak ha a
`pg_cron` telepitve van); a `downgrade` ujra utemezi (a `0036` downgrade
a `position` tablat visszaallitja).

**A `0001` migracio FAGYASZTOTT** -> **minden valtozas uj migracio**.
"""

from alembic import op

revision = "20261226_0047"
down_revision = "20261226_0046"
branch_labels = None
depends_on = None

UNSCHEDULE_SQL = """
DO $retention$
DECLARE
    job record;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_cron') THEN
        RAISE WARNING 'pg_cron is unavailable: no position retention job to remove';
        RETURN;
    END IF;
    IF current_setting('is_superuser') <> 'on' THEN
        RAISE EXCEPTION 'Removing the position retention job requires a superuser';
    END IF;
    IF EXISTS (
        SELECT 1 FROM cron.job
         WHERE jobname = 'drop-position-partitions'
           AND (database <> current_database() OR username <> current_user)
    ) THEN
        RAISE EXCEPTION 'Conflicting position retention job ownership or database; reconcile it before unscheduling';
    END IF;
    FOR job IN
        SELECT jobid FROM cron.job
         WHERE jobname = 'drop-position-partitions'
           AND database = current_database() AND username = current_user
    LOOP
        PERFORM cron.unschedule(job.jobid);
    END LOOP;
END;
$retention$;
"""

SCHEDULE_SQL = """
DO $retention$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_cron') THEN
        RAISE WARNING 'pg_cron is unavailable: the position retention job is not scheduled';
        RETURN;
    END IF;
    IF current_setting('is_superuser') <> 'on' THEN
        RAISE EXCEPTION 'Scheduling the position retention job requires a superuser';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM cron.job
         WHERE jobname = 'drop-position-partitions'
           AND database = current_database() AND username = current_user
    ) THEN
        PERFORM cron.schedule('drop-position-partitions', '27 3 * * 1',
            'SELECT public.drop_expired_partitions(''public.position'', 90)');
    END IF;
END;
$retention$;
"""


def upgrade() -> None:
    op.execute(UNSCHEDULE_SQL)


def downgrade() -> None:
    op.execute(SCHEDULE_SQL)
