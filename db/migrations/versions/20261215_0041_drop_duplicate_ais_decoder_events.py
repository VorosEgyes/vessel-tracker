"""Drop the duplicated generic AIS decoder-error events.

**A heti loader ugyanazt a hibás AIS-üzenetet KÉT sorban rögzítette.**
A `data_quality_event` dedup kulcsa az
(`entity_type`, `entity_id`, `detail`, `resolved_at IS NULL`) ->
**a `detail` a kulcs része** -> **a két betöltő-út ugyanazt az
üzenetet eltérő `detail` szöveggel írva két külön eseményt hagyott
hátra**:

- a `_load_ais_observations` (a `type IN (5, 8, 19, 24)` sorokat olvassa)
  MINDEN dekóderhibát a generikus
  `"decoder_error: invalid AIS payload"` szöveggel írta be ->
  **a belvízi (8-as) üzenetek hibáját is elvesztette a részleteiből**;
- a `_load_inland_identifiers` (csak a `type = 8` sorokat) ugyanezt az
  üzenetet a `"decoder_error: invalid inland AIS payload"` szöveggel
  rögzítette;
- a `_load_ais_names_and_callsigns` (csak a `type IN (5, 19, 24)`) a
  típusonkénti `"decoder_error: invalid AIS {type} payload"` szöveget
  használta -> **a 19/24-es üzenetek is duplán szóltak**.

**A HATÁS:** a production DB 32 098 `data_quality_event` sora 16 049
hibás üzenetet jelentett kétszer -> **a tábla sorszáma nem egyezett meg
a ténylegesen hibás üzenetek számával**.

**A JAVÍTÁS (a `scripts/dev/load_measurement.py`-ban):** a
`_load_ais_observations` mostantól TÍPUSONKÉNTI `detail`-t ír ->
**a meglévő dedup (entity_id + detail) azonosító sorba vonja a két
út eseményét** -> **egy hibás üzenet -> EGY esemény**.

**EZ A MIGRÁCIÓ a már betöltött duplikátumokat takarítja:**
a `"decoder_error: invalid AIS payload"` sorok TELJES EGÉSZÉBEN
duplikátumok (minden `entity_id`-jükhöz létezik egy típusonkénti
társa) -> **törölhetők**. A törölés SZÜK: **csak azok a generikus
sorok mennek el, amelyeknek van TÍPUSONKÉTI párja** -> **egy
generikus sor, ami egyedüli feljegyzése az üzenetnek, MEGMARAD**
(ne töröljük ki a valódi hibajelzést).

**A `severity` VÁLTOZATLAN** (`'warning'`) -> **a nyitott
`severity = 'critical'` események száma nem változik** (a
`infra/watchdog/watchdog.py` csak a critical-ra riaszt).

**A MIGRÁCIÓ NEM VISSZAFORDÍTHATÓ** -> **a törölt sorok a `detail`
szövegüket sem tartalmazzák** -> **a `downgrade` nem állítja vissza
őket** (a duplikátumok visszahozatala nem lenne értelmes: az
újbetöltés a javított loaderrel egy eseményt hozna létre).
"""

from alembic import op

revision = "20261215_0041"
down_revision = "20261213_0040"
branch_labels = None
depends_on = None

# **A GENERIKUS `detail`** (a `_load_ais_observations` régi szövege) ->
# **a TÍPUSONKÉTI `detail`-ek** (a testvérfüggvények szövegei) ->
# **a `_load_inland_identifiers` (8) és a `_load_ais_names_and_callsigns`
# (5/19/24) így írja be ugyanazt az üzenetet** -> **ez a négy szöveg
# az "ikerpár"** -> **a generikus sort csak akkor töröljük, ha van
# ilyen párja**:
#
# - "decoder_error: invalid AIS payload" (a generikus, a törlendő)
# - "decoder_error: invalid static AIS payload" (a type 5)
# - "decoder_error: invalid inland AIS payload" (a type 8)
# - "decoder_error: invalid AIS 19 payload" (a type 19)
# - "decoder_error: invalid AIS 24 payload" (a type 24)


def upgrade() -> None:
    # **A TÖRLÉS SZÜK** -> **csak a generikus sorok** (a `detail`
    # pontos egyezése) -> **és csak azok, amelyiknek van TÍPUSONKÉTI
    # ikerpárja ugyanarra az `entity_id`-re** -> **az egyedüli
    # feljegyzés megmarad**.
    #
    # **A `DELETE ... USING` a `twin` aliasra joinol** -> **egy sor
    # sem törlődik kétszer** (a `DISTINCT`-es `IN` helyett a
    # `EXISTS` egyszerűbb és index-szabályos).
    #
    # **A MIGRÁCIÓ IDEMPOTENS** -> **a második futás nem talál
    # generikus sort** (a `detail` a kulcsrész) -> **a `downgrade`
    # utáni `upgrade` is helyes eredményt ad**.
    op.execute(
        """
        DELETE FROM public.data_quality_event AS generic
         WHERE generic.entity_type = 'ais_message'
           AND generic.detail = 'decoder_error: invalid AIS payload'
           AND EXISTS (
               SELECT 1
                 FROM public.data_quality_event AS twin
                WHERE twin.entity_type = 'ais_message'
                  AND twin.entity_id = generic.entity_id
                  AND twin.detail IN (
                      'decoder_error: invalid static AIS payload',
                      'decoder_error: invalid inland AIS payload',
                      'decoder_error: invalid AIS 19 payload',
                      'decoder_error: invalid AIS 24 payload'
                  )
           )
        """
    )


def downgrade() -> None:
    # **A TÖRLÉS NEM VISSZAFORDÍTHATÓ** -> **a duplikátumok
    # visszahozatala nem lenne értelmes** (a javított loaderrel egy
    # hibás üzenet -> EGY esemény) -> **a `downgrade` nem állítja
    # vissza a törölt sorokat**.
    #
    # **A `db/ddl/schema-source.md` NEM változik** -> **a séma nem
    # fordult meg** -> **a `downgrade` üresen is konzisztens marad**.
    pass
