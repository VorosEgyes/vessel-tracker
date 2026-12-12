"""A 6 bites dekódolás unit tesztje (a `08` §4.1, a `04` §4.1).

**A REFERENCIA: a `pyais`** (a `04` §11 Q6) — **a GPSD hivatalos
példáin a `pyais` és a mi dekódolásunk egyezik.**

**A GPSD/AIS referencia-példa:**
```
!AIVDM,1,1,,A,15M67FC000G?ufbE`FepT@3n00Sa,0*5C
```
→ a `type=1`, az **MMSI 366 053 209**, a `lat=37.802118`,
a `lon=-122.341618`.

**A `bud01` vevő fizikai `nmea` oszlopa ugyanez a kódolás** (a mérés
igazolja: a `type` 8000/8000 egyezik) → **a `physical=True` csak a
szándék kifejezésére szolgál.**
"""

import pytest

from duna.ingest.decoder import (
    STANDARD_ARMOR,
    decode_aid_to_navigation,
    decode_class_b_extended,
    decode_class_b_static,
    decode_inland_static,
    decode_message,
    decode_physical_6bit,
    decode_position,
    decode_standard_6bit,
    decode_static,
    encode_standard_6bit,
    payload_to_bits,
)


def _assemble(sentences: list[str]) -> tuple[str, int]:
    """A számozott NMEA sorok összefűzése (a `04` §3.2).

    **Visszaadja** a payloadot és a `fill_bits`-t.
    """
    parts: list[str] = []
    fill = 0
    for sentence in sentences:
        fields = sentence.split(",")
        parts.append(fields[5].split("*")[0])
        fill = int(fields[6].split("*")[0])
    return "".join(parts), fill


# ---------------------------------------------------------------------
# a 6 bites karakterkódolás (a 04 §4.1, a GPSD/pyais szerint)
# ---------------------------------------------------------------------
@pytest.mark.parametrize(
    ("value", "char"),
    [
        (0, "0"),
        (9, "9"),
        (10, ":"),
        (15, "?"),
        (39, "W"),
        (40, "`"),
        (50, "j"),
        (61, "u"),
        (62, "v"),
        (63, "w"),
    ],
)
def test_a_standard_armor_ertekei(value, char):
    """**A GPSD/pyais kódolás:** a 0-39 ertek -> `chr(v+48)`, a
    40-63 -> `chr(v+56)`.

    **A 40-es érték a backtick, az 50-es a `j`** → **a klasszikus
    armor (`A`-`Z`, `a`-`z`) NEM a standard** → **a `04` §4.1
    táblázata a GPSD-táblázatot írja le.**
    """
    assert STANDARD_ARMOR[char] == value


def test_a_standard_armor_a_dekodalas_es_visszaalakitas():
    """A `decode_standard_6bit` és az `encode_standard_6bit` egymás
    fordítottja."""
    payload = "15M67FC000G?ufbE`FepT@3n00Sa"
    assert encode_standard_6bit(decode_standard_6bit(payload)) == payload


def test_a_fizikai_dekodalas_azonos_a_standarddal():
    """A vevo fizikai formatuma = a standard armor (a GPSD szerint).

    **A mérés igazolja:** a `type` oszlop **8000/8000** egyezik.

    **A fizikai forma a `chr(v+48)` armor (a 0-39 tartomany) -> a
    standarddal egyezik a 0-39 tartomanyban.**
    """
    payload = "15M67FC000G?ufbE`FepT@3n00Sa"
    assert decode_physical_6bit(payload) == decode_standard_6bit(payload)


def test_az_ervenytelen_karakter_hibat_dob():
    """Az érvénytelen karakter → `ValueError` (a `04` §7)."""
    with pytest.raises(ValueError, match="ervénytelen AIS karakter"):
        decode_standard_6bit("13HO!")


def test_a_ervenytelen_ertek_hibat_dob():
    """A 64-es érték nem érvényes."""
    with pytest.raises(ValueError, match="ervénytelen 6 bites érték"):
        encode_standard_6bit([64])


# ---------------------------------------------------------------------
# a bitek (a 04 §3.3: a fill_bits)
# ---------------------------------------------------------------------
def test_a_fill_bits_eltavolitas():
    """A kitöltő bitek nem kerülnek a kimenetbe (a `04` §3.3)."""
    assert len(payload_to_bits("13HO", 2)) == len(payload_to_bits("13HO", 0)) - 2


def test_a_payload_to_bits_a_hossz():
    """A 6 bites kódolás → a bitek száma a karakterek száma × 6."""
    assert len(payload_to_bits("12345")) == 30


# ---------------------------------------------------------------------
# a GPSD referencia-peldak (a 08 §4.1)
# ---------------------------------------------------------------------
def test_a_gpsd_referencia_pelda():
    """**A GPSD/AIS referencia-példa** — a `pyais` referenciaértékei.

    A `!AIVDM,1,1,,A,15M67FC000G?ufbE`FepT@3n00Sa,0*5C` → a `type=1`,
    az **MMSI 366 053 209**.
    """
    msg = decode_message("15M67FC000G?ufbE`FepT@3n00Sa")
    assert msg.message_type == 1
    assert msg.mmsi == 366053209
    assert msg.is_position
    assert not msg.is_static


def test_a_meresi_peldak():
    """A `bud01` mérési payloadjai (a `08` §4.1).

    **A `physical=True` a vevő oszlopát jelöli** → **a `type` a
    mérési `type` oszloppal egyezik** (a mérés 8000/8000).
    """
    # a 08 §4.1 peldak (a fizikai MMSI-vel, a 2026-11-24-i javitas)
    assert decode_message("13HOI:0P0000VOHLCnHQKwvL05Ip", physical=True).message_type == 1
    assert decode_message("83Wj9l@j2dv=d<N=MhO@S@QU3L00", physical=True).message_type == 8


def test_a_rovid_payload_hibat_dob():
    """A túl rövid payload → `ValueError` (a `04` §7)."""
    with pytest.raises(ValueError, match="túl rövid"):
        decode_message("13")


# ---------------------------------------------------------------------
# a pozicio dekódolasa (a 04 §4.3) — a `pyais` referenciával
# ---------------------------------------------------------------------
def test_a_pozicio_a_gpsd_peldan():
    """**A GPSD pozíció-példa** — a `pyais` minden referenciaértéke.

    A `15M67FC000G?ufbE`FepT@3n00Sa` → a `lat=37.802118`,
    a `lon=-122.341618`, a `sog=0.0`, a `cog=219.3`, a `heading=1`
    (a nyers 9 bites érték), a `status=3`, a `second=59`,
    a `maneuver=0`, a `raim=False`, a `radio=2281`.
    """
    p = decode_position("15M67FC000G?ufbE`FepT@3n00Sa")
    assert p.message_type == 1
    assert p.mmsi == 366053209
    assert p.lat == 37.802118
    assert p.lon == -122.341618
    assert p.sog_mps == 0.0
    assert p.cog_deg == 219.3
    assert p.heading_deg == 1.0
    assert p.nav_status == 3
    assert p.timestamp == 59
    assert p.maneuver == 0
    assert p.raim is False
    assert p.radio == 2281
    assert p.is_position


def test_a_pozicio_egyezik_a_pyais_szal():
    """**A `pyais` a hivatalos referencia** (a 04 §11 Q6) → **a
    pozíciómezők minden GPSD-példán egyeznek.**
    """
    import pyais

    payload = "15M67FC000G?ufbE`FepT@3n00Sa"
    reference = pyais.decode(f"!AIVDM,1,1,,A,{payload},0*5C".encode())
    p = decode_position(payload)

    assert p.message_type == reference.msg_type
    assert p.mmsi == reference.mmsi
    assert p.lat == reference.lat
    assert p.lon == reference.lon
    assert p.sog_mps == pytest.approx(reference.speed * 1852 / 3600)
    assert p.cog_deg == reference.course
    assert p.heading_deg == reference.heading
    assert p.nav_status == reference.status
    assert p.timestamp == reference.second
    assert p.maneuver == reference.maneuver
    assert p.raim == reference.raim
    assert p.radio == reference.radio


def test_a_sebesseg_es_irany_mertekegysege():
    bits = payload_to_bits("15M67FC000G?ufbE`FepT@3n00Sa")
    bits[50:60] = [int(bit) for bit in f"{100:010b}"]
    bits[128:137] = [int(bit) for bit in f"{90:09b}"]
    values = [int("".join(str(bit) for bit in bits[i : i + 6]), 2) for i in range(0, len(bits), 6)]
    report = decode_position(encode_standard_6bit(values))
    assert report.sog_mps == pytest.approx(10 * 1852 / 3600)
    assert report.heading_deg == 90


@pytest.mark.parametrize("fill_bits", [-1, 6, 100])
def test_a_hibas_fill_bits_hibat_dob(fill_bits):
    with pytest.raises(ValueError, match="fill_bits"):
        payload_to_bits("1234567", fill_bits)


def test_a_pozicio_a_meresi_peldan():
    """A `bud01` mérési payloadja (a fizikai oszlop) → **a `type` és
    az `mmsi` a mérésivel egyezik** (a `08` §4.1).

    **A `lat`/`lon` NEM a mérésivel egyezik** → **a vevő
    normalizálja** (a `04` §5, a Q8) → **a mérési adatot nem szabad
    nyers payloadként kezelni.**
    """
    p = decode_position("13HOI:0P0000VOHLCnHQKwvL05Ip", physical=True)
    assert p.message_type == 1
    assert p.mmsi == 227006760


def test_a_rovid_pozicio_payload_hibat_dob():
    """A túl rövid payload → `ValueError` (a `04` §7)."""
    with pytest.raises(ValueError, match="túl rövid"):
        decode_position("13HOI")


# ---------------------------------------------------------------------
# a statikus uzenet (a Msg 5) — a `pyais` referenciával
# ---------------------------------------------------------------------
def test_a_statikus_a_pyais_szal():
    """**A Msg 5 minden mezője egyezik a `pyais`-szal.**

    A `pyais`-szal kódolt magyar hajó (a `MAHAB ORSZAG`) → **a
    hívójel, a név, a célállomás, a méretek, a merülés, az EPFD és
    a DTE.**
    """
    import pyais
    from pyais.messages import MessageType5

    reference = MessageType5(
        msg_type=5,
        repeat=0,
        mmsi=243072204,
        ais_version=0,
        imo=9123456,
        callsign="HGXC",
        shipname="MAHAB ORSZAG",
        ship_type=70,
        to_bow=20,
        to_stern=80,
        to_port=6,
        to_starboard=4,
        epfd=1,
        draught=4.2,
        destination="BUDAFEST",
        dte=0,
        month=11,
        day=30,
        hour=14,
        minute=23,
        spare_1=b"",
    )
    sentences = pyais.encode_msg(reference)
    payload, fill = _assemble(sentences)

    ref = pyais.decode(*[s.encode() for s in sentences])
    ours = decode_static(payload, fill)

    assert ours.message_type == ref.msg_type
    assert ours.mmsi == ref.mmsi
    assert ours.imo == ref.imo
    assert ours.callsign == ref.callsign
    assert ours.shipname == ref.shipname
    assert ours.ship_type == ref.ship_type
    assert ours.destination == ref.destination
    assert ours.draught_m == ref.draught
    assert ours.epfd == ref.epfd
    assert ours.dte == ref.dte
    assert ours.length_m == ref.to_bow + ref.to_stern
    assert ours.beam_m == ref.to_port + ref.to_starboard
    assert (ours.eta_month, ours.eta_day, ours.eta_hour, ours.eta_minute) == (11, 30, 14, 23)

    reference.month = 0
    reference.day = 0
    reference.hour = 24
    reference.minute = 60
    unknown = decode_static(*_assemble(pyais.encode_msg(reference)))
    assert (unknown.eta_month, unknown.eta_day, unknown.eta_hour, unknown.eta_minute) == (
        None,
        None,
        None,
        None,
    )


def test_a_static_merules_szentineljei_nem_ertekek():
    """**A statikus merülés szentinelljei nem értékek** (az ITU-R M.1371
    szerint a 8 bites, 0,1 m-es mezőben a `0` és a `255` (25,5 m) a
    "nem elérhető" jelzés) -> **a dekóder `None`-t ad** -> **a kanonikus
    `draught_max_m` nem töltődik** -> **a hajóadatlapon nincs hamis
    érték**.
    """
    import pyais
    from pyais.messages import MessageType5

    def _decode(draught: float) -> object:
        message = MessageType5(
            msg_type=5,
            repeat=0,
            mmsi=243072204,
            ais_version=0,
            imo=9123456,
            callsign="HGXC",
            shipname="MAHAB ORSZAG",
            ship_type=70,
            to_bow=20,
            to_stern=80,
            to_port=6,
            to_starboard=4,
            epfd=1,
            draught=draught,
            destination="BUDAFEST",
            dte=0,
            month=11,
            day=30,
            hour=14,
            minute=23,
            spare_1=b"",
        )
        return decode_static(*_assemble(pyais.encode_msg(message)))

    assert _decode(25.5).draught_m is None
    assert _decode(0).draught_m is None
    assert _decode(4.2).draught_m == 4.2


def test_inland_static_matches_reference():
    import pyais
    from pyais.messages import MessageType8Dac200Fid10

    reference = MessageType8Dac200Fid10(
        msg_type=8,
        repeat=0,
        mmsi=243072204,
        spare_1=b"",
        dac=200,
        fid=10,
        vin="02345678",
        length=105.2,
        beam=11.4,
        shiptype=8010,
        hazard=2,
        draught=2.37,
        loaded=1,
        speed_q=True,
        course_q=False,
        heading_q=True,
        spare=b"",
    )
    sentences = pyais.encode_msg(reference)
    payload, fill = _assemble(sentences)
    result = decode_inland_static(payload, fill)

    assert result.mmsi == reference.mmsi
    assert result.eni == reference.vin
    assert result.length_m == pytest.approx(reference.length)
    assert result.beam_m == pytest.approx(reference.beam)
    assert result.vessel_type == reference.shiptype
    assert result.hazardous_cargo == reference.hazard
    assert result.draught_m == pytest.approx(reference.draught)
    assert result.loaded == 1
    assert (result.speed_quality, result.course_quality, result.heading_quality) == (
        True,
        False,
        True,
    )


def test_inland_static_defaults_and_invalid_values():
    import pyais
    from pyais.messages import MessageType8Dac200Fid10

    payload, fill = _assemble(
        pyais.encode_msg(
            MessageType8Dac200Fid10(
                msg_type=8,
                repeat=0,
                mmsi=243072204,
                spare_1=b"",
                dac=200,
                fid=10,
                vin="",
                length=0,
                beam=0,
                shiptype=0,
                hazard=5,
                draught=0,
                loaded=0,
                speed_q=False,
                course_q=False,
                heading_q=False,
                spare=b"",
            )
        )
    )
    result = decode_inland_static(payload, fill)
    assert result.eni is None
    assert result.length_m is None
    assert result.beam_m is None
    assert result.vessel_type is None
    assert result.hazardous_cargo is None
    assert result.draught_m is None
    assert result.loaded is None

    zero_eni = payload_to_bits(payload, fill)
    zero_eni[56:104] = [int(bit) for bit in "110000" * 8]
    zero_eni.extend([0] * (-len(zero_eni) % 6))
    values = [
        int("".join(str(bit) for bit in zero_eni[i : i + 6]), 2) for i in range(0, len(zero_eni), 6)
    ]
    assert decode_inland_static(encode_standard_6bit(values), fill).eni is None

    bits = payload_to_bits(payload, fill)
    bits[155:157] = [1, 1]
    bits.extend([0] * (-len(bits) % 6))
    values = [int("".join(str(bit) for bit in bits[i : i + 6]), 2) for i in range(0, len(bits), 6)]
    with pytest.raises(ValueError, match="érvénytelen érték"):
        decode_inland_static(encode_standard_6bit(values), fill)
    with pytest.raises(ValueError, match="nem belvízi"):
        decode_inland_static("15M67FC000G?ufbE`FepT@3n00Sa")


def test_inland_static_measurement_sample():
    report = decode_inland_static("83Wj9l@j2dv=d<N=MhO@S@QU3L00", physical=True)
    assert report.eni == "38601857"
    assert report.vessel_type == 8460
    assert report.length_m == 25.0
    assert report.beam_m == 7.0
    assert report.draught_m == 1.1


def test_extended_class_b_matches_reference_and_rejects_invalid_frames():
    import pyais

    sentences = pyais.encode_dict(
        {
            "type": 19,
            "mmsi": 243123456,
            "shipname": "EXTENDED",
            "ship_type": 60,
            "to_bow": 10,
            "to_stern": 15,
            "to_port": 3,
            "to_starboard": 4,
            "epfd": 1,
        }
    )
    reference = pyais.decode(*[sentence.encode() for sentence in sentences])
    report = decode_class_b_extended(*_assemble(sentences))
    assert (report.mmsi, report.name, report.vessel_type) == (
        reference.mmsi,
        reference.shipname,
        reference.ship_type,
    )
    assert (report.length_m, report.beam_m, report.position_device) == (25.0, 7.0, 1)
    with pytest.raises(ValueError):
        decode_class_b_extended("15M67FC000G?ufbE`FepT@3n00Sa")
    with pytest.raises(ValueError):
        decode_class_b_extended(_assemble(sentences)[0][:-1])


@pytest.mark.parametrize(("raim", "dte", "assigned"), [(0, 1, 0), (1, 0, 1)])
def test_extended_class_b_status_flags_match_reference(raim, dte, assigned):
    import pyais

    sentences = pyais.encode_dict(
        {"type": 19, "mmsi": 243123456, "raim": raim, "dte": dte, "assigned": assigned}
    )
    reference = pyais.decode(*[sentence.encode() for sentence in sentences])
    report = decode_class_b_extended(*_assemble(sentences))
    assert (report.raim, report.dte, report.assigned) == (
        reference.raim,
        reference.dte,
        reference.assigned,
    )


def test_class_b_static_parts_match_reference():
    import pyais
    from pyais.messages import MessageType24PartA, MessageType24PartB

    part_a = MessageType24PartA(
        msg_type=24, repeat=0, mmsi=243123456, partno=0, shipname="TEST BOAT", spare_1=b""
    )
    part_b = MessageType24PartB(
        msg_type=24,
        repeat=0,
        mmsi=243123456,
        partno=1,
        ship_type=60,
        vendorid="ABC",
        model=1,
        serial=123,
        callsign="HG1234",
        to_bow=10,
        to_stern=15,
        to_port=3,
        to_starboard=4,
        spare_1=b"",
    )
    a = decode_class_b_static(*_assemble(pyais.encode_msg(part_a)))
    b = decode_class_b_static(*_assemble(pyais.encode_msg(part_b)))
    assert (a.mmsi, a.part, a.name) == (243123456, 0, "TEST BOAT")
    assert (b.mmsi, b.part, b.callsign, b.vessel_type) == (243123456, 1, "HG1234", 60)
    assert (b.length_m, b.beam_m, b.mothership_mmsi) == (25.0, 7.0, None)
    with pytest.raises(ValueError, match="nem 24-es"):
        decode_class_b_static("15M67FC000G?ufbE`FepT@3n00Sa")


# ---------------------------------------------------------------------
# a 21-es uzenet (a belvizi statikus / az AtoN) — a `pyais` referenciával
# ---------------------------------------------------------------------
def test_a_21_es_uzenet_a_pyais_szal():
    """**A 21-es üzenet egyezik a `pyais`-szal.**

    **A `bud01` vevőn a 21-es a belvízi statikus** (a `04` §4.5) →
    **a hívójel a `name` mezőben van** (a mérésben: a `1658.8_G`).
    """
    import pyais

    payload = "ENjMWo@HsJtGL?SP00000000000@ccok=WUg`00001oRP0"
    ref = pyais.decode(f"!AIVDM,1,1,,A,{payload},4*64".encode())
    ours = decode_aid_to_navigation(payload, 4)

    assert ours.message_type == ref.msg_type
    assert ours.mmsi == ref.mmsi
    assert ours.name == ref.name
    assert ours.lat == ref.lat
    assert ours.lon == ref.lon
    assert ours.aid_type == ref.aid_type
    assert ours.name == "1658.8_G"


def test_a_21_es_uzenet_a_meresi_peldan():
    """A mérési `type=21` példa → **a `type` és az MMSI a mérésivel
    egyezik** (a `08` §4.1)."""
    payload = "ENjMWo@HsJtGL?SP00000000000@ccok=WUg`00001oRP0"
    ours = decode_aid_to_navigation(payload, 4)
    assert ours.message_type == 21
    assert ours.mmsi == 992438237


def test_a_rovid_statikus_payload_hibat_dob():
    """A túl rövid payload → `ValueError` (a `04` §7)."""
    with pytest.raises(ValueError, match="túl rövid"):
        decode_static("53Wktk")


def test_a_rovid_21_es_payload_hibat_dob():
    """A túl rövid payload → `ValueError` (a `04` §7)."""
    with pytest.raises(ValueError, match="túl rövid"):
        decode_aid_to_navigation("ENjMW")


def test_a_rovid_szovegmezok_a_payload_vegen():
    """**A mező a payload végén is lefut** → **a részleges szöveg
    visszaadódik** (a `ValueError` nem keletkezik).

    **A `decode_text_field` a payload végén megáll, és a megmaradt
    karaktereket visszaadja** → **a csonka mező nem ürstring.**
    """
    from duna.ingest.decoder import decode_text_field

    payload = "15M67FC000G?ufbE`FepT@3n00Sa"
    short = payload[:20]
    # a hivojel a 70. bittol (a 11,67. karaktertol) -> a 20 karakteres
    # payloadbol a mezo csak reszben van benne
    result = decode_text_field(short, 70, 42)
    assert isinstance(result, str)
    assert result != ""


def test_a_fill_bits_a_statiszkusban():
    """**A `fill_bits` levágása a szövegmezőket is érinti** (a `04` §3.3)."""
    import pyais
    from pyais.messages import MessageType5

    reference = MessageType5(
        msg_type=5,
        repeat=0,
        mmsi=243072204,
        ais_version=0,
        imo=9123456,
        callsign="HGXC",
        shipname="MAHAB ORSZAG",
        ship_type=70,
        to_bow=20,
        to_stern=80,
        to_port=6,
        to_starboard=4,
        epfd=1,
        draught=4.2,
        destination="BUDAFEST",
        dte=0,
        month=0,
        day=0,
        hour=0,
        minute=0,
        spare_1=b"",
    )
    sentences = pyais.encode_msg(reference)
    payload, fill = _assemble(sentences)
    assert fill > 0  # a pyais ket sorra bontja -> a kitolto bitek vannak

    ours = decode_static(payload, fill)
    assert ours.shipname == "MAHAB ORSZAG"
    assert ours.callsign == "HGXC"
