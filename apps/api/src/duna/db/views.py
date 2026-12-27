"""A DB nézetek (a `02` §6.2, §6.3a) — a SQLAlchemy `Table`-ek.

**A nézetek NEM ORM-modellek** → **a `Table`-ek a `Base.metadata`-ba
kerülnek** (a `extend_existing=True` nélkül) → **egy modulban
 definiálva**, hogy két repository ne duplikálja a definíciót (a
SQLAlchemy `InvalidRequestError`-t dobna).

**A nézetek:**
- a `vessel_verification` (a `02` §6.2) → **a számított
  bizonyossági szint + az `is_stale` eltérés jelzése**;
- a `vessel_last_position` (a `02` §6.3a) → **a legfrissebb pozíció
  hajónként** (a `DISTINCT ON (vessel_id)`).
"""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Integer,
    Interval,
    Numeric,
    String,
    Table,
)

from duna.db.models import Base, Geometry

# **a `vessel_verification` nézet** (a 02 §6.2)
VESSEL_VERIFICATION = Table(
    "vessel_verification",
    Base.metadata,
    Column("vessel_id", BigInteger, primary_key=True),
    Column("computed_verification_level", String),
    Column("is_stale", Boolean),
    extend_existing=True,
)

# **a `vessel_last_position` nézet** (a 02 §6.3a) -> **a legfrissebb
# pozíció hajónként** (a `river_km`, a `river_section_id`, a `ts`) ->
# **az oszlopok a nézet DEFINÍCIÓJÁVAL egyeznek** (a `check_models`
# a típust és a hiányzó oszlopokat is ellenőrzi: a `river_km` a
# `numeric(8,3)`, a `geom` a `last_geom`, a `shoreline_km` `numeric`,
# az `age` `interval`)
VESSEL_LAST_POSITION = Table(
    "vessel_last_position",
    Base.metadata,
    Column("vessel_id", BigInteger, primary_key=True),
    Column("ts", DateTime(timezone=True)),
    Column("geom", Geometry),
    Column("sog_mps", Numeric(5, 2)),
    Column("river_km", Numeric(8, 3)),
    Column("river_section_id", BigInteger),
    Column("basin_id", BigInteger),
    Column("shoreline_km", Numeric),
    # **a `source_kind`** (a `position` tábla `source_kind` mezője volt ->
    # **a `0036` utána a nézeten a fix 'ais'** -> **a hajóadatlap a
    # mező eredetét ezen olvassa**)
    Column("source_kind", String),
    Column("age", Interval),
    # **a pozíció-koordináták** (a `0036` migráció utána a `vessel`
    # tábláról jönnek -> **a hajóadatlapnak nem kell külön `position`
    # join** -> **egyetlen nézet adja a teljes legutolsó állapotot**)
    Column("lat_e7", Integer),
    Column("lon_e7", Integer),
    Column("cog_deg", Numeric(5, 2)),
    Column("heading_deg", Numeric(5, 2)),
    Column("nav_status", Integer),
    extend_existing=True,
)
