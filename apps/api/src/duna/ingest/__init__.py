"""Az ingest réteg — az AIS parser és a pipeline (a 04 – parser-terv).

**A szabály:** a parser **tiszta függvények** → nincs DB, nincs
hálózat → unit és property tesztelhető (a `04` §10).

**A mostani modulok:** a `decoder.py` — a 6 bites karakterkódolás és az
AIS üzenetek dekódolása (a `04` §4.1–§4.5); a `frames.py` — a több
mondatból álló NMEA keretek összeállítása.
"""
