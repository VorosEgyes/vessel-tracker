# A Pi előállítása – az AIS-vevő és az opcionális ADS-B lánc

**Hatókör:** a `bud01` AIS-vevő (a termék adatforrása) előkészítése. Az ADS-B
lánc **nem része a terméknek és a repónak** (nincs hozzá script); a dokumentum
csak a közös hardver-korlátot és a bekötés feltételeit írja le, ha a Pi-t
második láncra is használod.

**Kapcsolódó:** [`ais-vevo-terv.md`](ais-vevo-terv.md) (a vevőhálózat és a
budapesti konfiguráció) ·
[`PI-TELEPITES.md`](../scripts/ais-receiver/PI-TELEPITES.md) (a konkrét telepítési
sorrend és a cloud-init feltételek) · [`adatbetoltes-utmutato.md`](adatbetoltes-utmutato.md)
(az adatút) · [`funkcio-leiras.md`](funkcio-leiras.md) (a hatókör)

---

## 0. A fő korlát

> **Egy SDR-dongle egyszerre egy frekvenciát figyel.** Az AIS 161,975 / 162,025
> MHz-en, az ADS-B 1090 MHz-en működik → **két lánchoz két dongle és két antenna
> kell.**

A Pi 4 USB-portjait a VL805 vezérli; a két USB 3.0 port nem jelent két
független vezérlőt. A Pi 3B+ portjai egy USB 2.0 kapcsolaton osztoznak.
Két vevő használatakor a mintavesztést terhelés alatt kell ellenőrizni.

**A `bud01` jelenlegi összeállítása:** Pi 4 + egy RTL2832U dongle + AIS antenna;
csak az AIS-lánc fut.

---

## 1. Az AIS-lánc (a termékhez)

```
[162 MHz antenna] → [162 MHz SAW szűrő – nincs telepítve] → [koax] → [RTL2832U dongle]
      → [Pi: AIS-catcher v0.71] → [helyi SQLite: /var/lib/ais/ais.db]
      → [napi CSV + heti nyers SQLite] → [NAS fogadó] → [PostgreSQL]
```

| Elem | Megjegyzés |
|---|---|
| Antenna | AIS-re hangolt, 162 MHz |
| Szűrő | 162 MHz SAW sávszűrő (~20 EUR) – csökkentené a túlterhelést és az LO-szivárgást; **nincs telepítve** |
| Vevő | RTL2832U dongle (a valódi AIS-vevőre váltás a fejlesztési irányok között) |
| Szoftver | AIS-catcher v0.71 (a belvízi FI 10 dekódolás kell az ENI-hez) |
| Kimenet | helyi SQLite (`ais_message`, `ais_state`, `ais_stats_hourly`) |

A telepítés részletei (a cloud-init, a driver blacklista, a build, a
PPM-kalibráció, a systemd unitok, a cron) a
[`PI-TELEPITES.md`](../scripts/ais-receiver/PI-TELEPITES.md)-ben vannak.

---

## 2. A Pi előkészítése – a közös lépések

| # | Lépés | Megjegyzés |
|---|---|---|
| 1 | Raspberry Pi OS **Lite** (64-bit) | a Full feleslegesen fogyaszt RAM-ot |
| 2 | Telepítéskor: hostname, felhasználó, **SSH bekapcsolva**, időzóna `Europe/Budapest`, Wi-Fi | a cloud-init feltételeket lásd a `PI-TELEPITES.md`-ben |
| 3 | Frissítés | `sudo apt update && sudo apt full-upgrade -y` |
| 4 | Statikus IP (DHCP-foglalás a routeren) | a `8080` (az AIS-catcher webes felülete) LAN-on belül marad |
| 5 | Időszinkron | `timedatectl` – az NTP-nek működnie kell |
| 6 | `rtl-sdr` telepítése | `sudo apt install -y rtl-sdr` |
| 7 | **A DVB-T driver letiltása** | `/etc/modprobe.d/rtl-sdr-blacklist.conf`: `blacklist dvb_usb_rtl28xxu`, `blacklist rtl2832`, `blacklist e4000` |
| 8 | A dongle felismerése | `rtl_test` – a `Found Rafael Micro R820T tuner` sor |
| 9 | **PPM-kalibráció** | `rtl_test -p` (10 perc) → a `config.json` `ppm_error` |
| 10 | AIS-catcher build | forrásból, ARM64 (a Pi 4-en ~8 perc) |
| 11 | A belvízi FI 10 ellenőrzése | ezen múlik az ENI, azaz a katalógus azonosítója |
| 12 | Az üzemmód beállítása | `start_measurement.sh` (a unitok, a cron, a sudoers) |

---

## 3. Az opcionális ADS-B lánc (nem része a terméknek)

```
[1090 MHz antenna, ablak] → [1090 MHz szűrő] → [USB] → [Pi: dump1090-fa] → [fr24feed] → [FR24]
                                                                        └→ [ADSB.fi / ADS-B Exchange]
```

| Elem | Megjegyzés |
|---|---|
| Antenna | 1090 MHz ADS-B antenna – a hatótáv meghatározója |
| Szűrő | **A 1090 MHz sávszűrő kötelező a generikus dongle-hoz**; enélkül a városi zaj elnyomja a jelet |
| Vevő | FlightAware Pro Stick Plus (beépített 1090 szűrő + erősítő); alternatíva: Nooelec NESDR SMArt v5 + külön szűrő |
| Szoftver | dump1090-fa → fr24feed → FR24 |

**Az elhelyezés szabálya:** a hosszú koaxkábel tönkreteszi a jelet, a hosszú
USB-kábel nem. Az antenna **és** a dongle legyen együtt az ablaknál
(USB-hosszabbítóval). Ha csak hosszú koax lehetséges, szűrős LNA kell az antenna
közelébe.

**A több aggregátor szabálya:** ha egynél több hálózatnak feedelsz (pl. FR24 +
ADSB.fi + ADS-B Exchange), az FR24 feeden **az MLAT-et ki kell kapcsolni**,
különben az FR24 kitilthatja a feedet. Az ADS-B Exchange a MLAT-et saját
kezelésében végzi.

**Jogi megjegyzés:** az ADS-B titkosítatlan sugárzás, bárki fogadhatja. Amit az
FR24 megköt, az a saját pozíciód és a vevőd adatainak megosztása a hálózatukkal,
a felhasználási feltételeik szerint.

> **A hajós termék szempontjából az ADS-B-lánc független projekt** – csak a Pi,
> az internetkapcsolat és a ház közös. A repóban nincs hozzá script, és a
> hajókatalógushoz nincs köze.

---

## 4. Az üzemeltetési szabályok

| Téma | Szabály |
|---|---|
| **Időszinkron** | a Pi-nek nincs RTC-je: tápkiesés után a rendszeróra rossz, amíg az NTP-hez nem csatlakozik |
| **Tápellátás** | 5 V / 3 A; a dongle-lel együtt a kisebb táp brownoutot okoz |
| **UPS** | hosszú áramkiesés = adatlyuk |
| **Hűtés** | `vcgencmd get_throttled`; a Pi és a dongle is melegszik, zárt szekrényben szellőzés kell |
| **Tárolás** | az OS az SD-kártyán; a folyamatos írás a kártya kopását okozza — a nyers adat helyben a `/var/lib/ais/ais.db`-ben van, a heti másolat a NAS-on |
| **Biztonság** | kulcsalapú SSH, `ufw` (csak a LAN portok), **nincs port forwarding** a 8080-ra |
| **Kalibráció** | a ppm a hőmérséklettel driftel → félévente újra kell kalibrálni |

---

## 5. A fejlesztési irányok

- **Valódi AIS-vevő** az SDR-dongle helyett: két csatorna, nagyobb érzékenység,
  nincs ppm-drift. A feltétel: a kimenet tartalmazza az Inland AIS FI 10 bináris
  üzeneteket, mert az ENI abban van.
- **A 162 MHz SAW szűrő** telepítése a túlterhelés és az LO-szivárgás ellen.
- **A vevő heartbeatja** (kész): az `ais_receiver_site.last_seen_at` mezőt a napi
  betöltő írja a CSV legfrissebb `received_at`-jéből, ezért a watchdog A3 riaszt a
  vevő kiesésére — lásd a [fejlesztési irányok](fejlesztesi-iranyok.md)
  17. pontját.
- **A boot utáni lehúzás egységesítése** és a `start_measurement.sh` beégetett
  felhasználóneve — lásd a `PI-TELEPITES.md` fejlesztési irányait.
- **A jelszó kivétele** a cloud-init sablonból és a dokumentumból.

---

## 6. Forráshivatkozások

- FR24 T Feed manual – a receiver-típusok, a portok (30002 AVR / 30005 Beast / 30334 RAW) és a `fr24feed --signup` – [FR24](https://www.flightradar24.com/blog/wp-content/uploads/2023/02/fr24feed-manual.pdf)
- ADS-B Exchange – „Already Feeding?": több aggregátor egyszerre, és az FR24 megköveteli az MLAT kikapcsolását, ha más hálózatnak is feedelsz – [adsbexchange](https://www.adsbexchange.com/already-feeding/)
- openskynetwork/raspberry-pi-adsb – a 1090 MHz sávszűrő ajánlása, a kábel/adaptor részletek, a dump1090 telepítése – [GitHub](https://github.com/openskynetwork/raspberry-pi-adsb/blob/master/README.md)
- „Choosing an ADS-B Receiver" – a vevőválasztás, az antenna elhelyezése – [GitHub wiki](https://github.com/Valar-Systems/valar-scopes/wiki/Choosing-an-ADS-B-Receiver)
- readsb/dump1090 build – gpsd + chrony az időzítéshez, a Pi RTC hiánya, az antenna/koax vs. USB hossz – [GitHub](https://github.com/Wezdenko-L-L-C/adsb-receiver/blob/main/docs/BUILD.md)
- MarineTraffic – DVB-T stick AIS-vevőként, frekvenciakorrekció, egycsatornás korlát – [MT](https://support.marinetraffic.com/en/articles/9552960-how-to-build-an-ais-station-with-sdr-dvb-t)
