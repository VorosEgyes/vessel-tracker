"""Shared numeric limits of the database contract.

A PostgreSQL `bigint` maximális értéke: a path- és query-paraméterek, valamint
a bigint mezőket tartalmazó kérésmodellek felső korlátja ugyanez, így a
túlcsorduló bemenet 422-t kap, nem 500-at a driver hibájából.
"""

from __future__ import annotations

# **A PostgreSQL bigint maximuma** (a `OFFSET` és a bigint oszlopok határa).
MAX_INT64 = 9_223_372_036_854_775_807
