# Az AIS-vevő telepítése (bud01)

A `vessel-tracker` egyetlen AIS-vevője a `bud01` telephelyen fut. Ez a dokumentum
a telepítés sorrendjét és a kötelező előfeltételeket írja le. A scriptek
felsorolása a [README](README.md)-ben van, a teljes adatút pedig az
[adatbetöltési útmutatóban](../../docs/adatbetoltes-utmutato.md).

## A hardver

| Elem | Specifikáció |
|---|---|
| **Raspberry Pi** | Pi 4 (külön USB 3.0 busz, 5 GHz-es Wi-Fi) |
| **Táp** | USB-C, 5 V / 3 A (a 2,5 A-es táppal a Pi brownoutot kap) |
| **SD-kártya** | 32 GB |
| **Dongle** | RTL2832U (`0bda:2838` Realtek RTL2838UHIDIR + R820T tuner) |
| **Antenna** | AIS-re hangolt, 162 MHz |
| **162 MHz SAW szűrő** | nincs telepítve |
| **Hálózat** | Wi-Fi |

**A telephely:** Budapest, 3. emelet, a parttól ~2 km-re.

## A telepítés előfeltételei

Ezek a feltételek csendes hibát okoznak, ha kimaradnak.

### 1. Az `ssh` fájl a boot partíción kötelező

A cloud-init a `users:` modult csak az `ssh` service elindulása után futja. Ha
nincs `ssh` fájl a boot partíció gyökerében, a hálózat beáll (a hostname, a
Wi-Fi), de az `sshd` soha nem indul el → `Connection refused` a 22. porton.

### 2. A cloud-init `network-config` gyökere a `network:`

```yaml
network:                    # nem "version: 2" a legfelső szinten
  version: 2
  wifis:
    renderer: NetworkManager    # kötelező (a cloud-init alapértelmezése a networkd)
    wlan0:
      dhcp4: true
      regulatory-domain: "HU"  # kötelező, enélkül a Wi-Fi nem csatlakozik
      access-points:
        "<SSID>":
          password: "<a Wi-Fi jelszó>"
```

### 3. Az SSH-kulcs a felhasználó blokkjában van

```yaml
users:
  - name: <felhasználó>
    groups: users,adm,dialout,...,sudo
    shell: /bin/bash
    lock_passwd: false
    plain_text_passwd: "<a jelszó>"   # a cloud-init a boot után maga hasheli
    ssh_authorized_keys:              # a felhasználó blokkjában, nem top-level
      - ssh-ed25519 AAAA...
    sudo: ALL=(ALL) NOPASSWD:ALL
```

A top-level `ssh_authorized_keys` a Raspberry Pi OS Trixie-ben nem kerül a
felhasználó `~/.ssh/authorized_keys` fájljába. Ha ez történt, a kulcsot kézzel
kell elhelyezni (a D) lépés).

### 4. A dongle a kék (USB 3.0) portba

A fehér/fekete USB 2.0 portban a dongle `Cannot enable. Maybe the USB cable is
bad?` (`error -71`, EPROTO) hibát ad. A kék USB 3.0 portban felismerődik:

```
Bus 001 Device 024: ID 0bda:2838 Realtek Semiconductor Corp. RTL2838 DVB-T
Found Rafael Micro R820T tuner
```

### 5. A PPM-kalibráció kötelező

Kalibrálatlan dongle-nél a dekóder `[R82XX] PLL not locked!` hibát ír, és a
dekódolás rossz lesz. A `rtl_test -p` ~10 percig fut (a dongle melegszik, a ppm
driftel), és az eredményt a `config.json` `ppm_error` mezőjébe kell írni. A
kalibrációt háttérben érdemes futtatni, hogy az SSH-kapcsolat megszakadása ne
számítson:

```bash
sudo rtl_test -p > /tmp/ppm.txt 2>&1
```

## A telepítés lépései

### A) Az SD-kártya előkészítése (a Macen)

```bash
# a cloud-init fájlok (a Wi-Fi + a felhasználó + a kulcs)
bash ~/dev/make_cloudinit.sh bud01 <felhasználó> '<jelszó>' '<SSID>' '<wifi-jelszó>' \
     "$(cat ~/.ssh/<kulcs>.pub)" HU

# az OS képének letöltése + kiírása a kártyára
sudo bash ~/dev/install_pi_os.sh

# az ssh fájl (a kártya újra bedugása után)
diskutil unmountDisk /dev/disk6
diskutil mount /dev/disk6s1
touch /Volumes/bootfs/ssh
diskutil unmountDisk /dev/disk6
```

### B) Az első boot

A kártya a Pi-ba, a táp, a dongle a kék portba, az antenna. Ezután:

```bash
ssh <felhasználó>@bud01.local
```

### C) Az SDR és az AIS-catcher telepítése

```bash
sudo apt install -y rtl-sdr
sudo tee /etc/modprobe.d/rtl-sdr-blacklist.conf <<'EOF'
blacklist dvb_usb_rtl28xxu
blacklist rtl2832
blacklist e4000
EOF
sudo modprobe -r dvb_usb_rtl28xxu   # a reboot nem kell

# az AIS-catcher build forrásból (a Pi 4-en ~8 perc)
sudo apt install -y git make gcc g++ cmake pkg-config \
     libsqlite3-dev libssl-dev zlib1g-dev librtlsdr-dev
git clone --depth 1 https://github.com/jvde-github/AIS-catcher.git
cd AIS-catcher && mkdir build && cd build && cmake .. -DCMAKE_BUILD_TYPE=Release
make -j4 && sudo make install
```

### D) A kulcs elhelyezése (ha a cloud-init nem tette)

```bash
cat ~/.ssh/<kulcs>.pub | ssh <felhasználó>@bud01.local \
  'mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys'
```

### E) A kalibráció és az üzemmód

```bash
ssh <felhasználó>@bud01.local
sudo rtl_test -p > /tmp/ppm.txt 2>&1   # 10 perc
tail -3 /tmp/ppm.txt                   # a ppm correction értéke

sudo bash ~/ais-scripts/start_measurement.sh
```

A `start_measurement.sh` írja a `config.json`-t, a két systemd unitot
(`ais-receiver.service`, `ais-pull.service`), a crontab két sorát és a
sudoers-szabályt, majd elindítja a vevőt.

## Az ütemezés

| Mikor | Mi |
|---|---|
| **naponta 04:17** | `ais-fetch-state.sh` — az `ais_state` tábla CSV-exportja a NAS-ra |
| **hétfőn 04:23** | `ais-fetch-weekly.sh` — a teljes nyers SQLite másolata a NAS-ra |
| **boot után egyszer** | `ais-pull.service` → `ais-pull-after-boot.sh` |

A cron a telepítő felhasználó **saját crontabjába** kerül, nem a `/etc/cron.d`-be:
a Debian cron a `/etc/cron.d` fájljait a `run-parts` szűrővel olvassa, és a nem
root felhasználóval megadott sor nem fut le.

A Pi este ki van kapcsolva, ezért a fix 04:17-es cron nem a fő út: a boot utáni
`ais-pull.service` (`Type=oneshot`, `RemainAfterExit=yes`,
`TimeoutStartSec=30min`) egyszer lefut, és a vevő újraindulása nem indít új
lehúzást.

> **Ismert eltérés:** a `start_measurement.sh` a boot utáni lehúzás saját,
> beágyazott példányát telepíti (amely a napi state scriptet hívja), míg a
> repóban lévő `ais-pull-after-boot.sh` a heti, teljes SQLite lehúzást. A
> telepítéskor a beágyazott példány kerül a helyére. A javítás a
> [fejlesztési irányok](../../docs/fejlesztesi-iranyok.md) 2.3 pontjában van.

## A lehúzás: Pi → NAS

A Pi a NAS-ra az `~/.ssh/ais_pull_key` kulccsal kapcsolódik. A NAS oldali
`authorized_keys` `command=` korlátozása miatt a kulccsal csak a fogadó
futtatható:

```
command="sudo -n /usr/local/bin/nas-receive-ais.sh",no-agent-forwarding,\
no-port-forwarding,no-pty,no-X11-forwarding ssh-ed25519 AAAA... <a Pi kulcsa>
```

### A Pi oldalon

```bash
# a kulcs (ha még nincs)
ssh-keygen -t ed25519 -N "" -C "ais-pull@bud01" -f ~/.ssh/ais_pull_key

# a lehúzó scriptek
sudo install -m 755 ais-fetch-state.sh /usr/local/bin/ais-fetch-state.sh
sudo install -m 755 ais-fetch-weekly.sh /usr/local/bin/ais-fetch-weekly.sh
sudo install -m 755 ais-pull-after-boot.sh /usr/local/bin/ais-pull-after-boot.sh

# a sudoers: a service a telepítő felhasználóval indul, a lehúzás annak a
# kulcsával megy
sudo tee /etc/sudoers.d/ais-pull > /dev/null <<'EOF'
ais ALL=(miklos) NOPASSWD: /usr/local/bin/ais-pull-after-boot.sh
EOF
sudo chmod 440 /etc/sudoers.d/ais-pull
```

### A NAS oldalon (egyszer, a `hermesadmin` userrel)

```bash
sudo install -m 755 nas_receive_ais.sh /usr/local/bin/nas-receive-ais.sh

echo 'command="sudo -n /usr/local/bin/nas-receive-ais.sh",no-agent-forwarding,no-port-forwarding,no-pty,no-X11-forwarding ssh-ed25519 AAAA... ais-pull@bud01' \
  | sudo tee -a ~/.ssh/authorized_keys > /dev/null
sudo chmod 600 ~/.ssh/authorized_keys
```

### A teszt

```bash
# a Pi-ről
/usr/local/bin/ais-fetch-state.sh
# -> a NAS-on: /opt/data/martin/work/ais-data/state-YYYYMMDD-HHMM.csv

/usr/local/bin/ais-fetch-weekly.sh
# -> a NAS-on: /opt/data/martin/work/ais-data/ais-YYYYMMDD-HHMM.db
```

### A tipikus hibák

| A hiba | Az ok | A megoldás |
|---|---|---|
| `attempt to write a readonly database` | a `sudo`-val készített másolat root-tulajdonú lett | a cél a `~/.ais-pull/` mappa legyen, utána `chown` a felhasználóra |
| `unable to open database` | a `/var/lib/ais` könyvtár `0750 ais:ais` | az `sqlite3`-ot `sudo -n`-vel kell futtatni |
| a `/etc/cron.d/ais-fetch` soha nem futott | a Debian cron `run-parts` szűrése | a felhasználó saját crontabja (`crontab -`) |
| a `~/.ais-pull.log` nem jön létre | a `sudo -u` nem tartja meg a `HOME`-ot | a log útvonalát explicit módon kell megadni |
| `Pseudo-terminal will not be allocated` | nem hiba | a távoli SSH üzenete (a stdin nem terminál) |

## A jelerősség (`signalpower`)

Az AIS-catcher v0.71 a jelerősséget a stdout JSON-folyamában adja ki, de a
`DatabaseOutput` a `TAG.level` értéket a JSON-stream útvonalon nem kapja meg,
ezért az `ais_state.signalpower` és az `ais_message.signal_level` oszlop 0 marad.
A jelerősség ezért nincs a DB-ben, és a lefedettségi elemzés nem is épül rá.

A hibás dekódolások aránya a DB-ből egyáltalán nem mérhető, mert a v0.71 csak a
sikeresen dekódolt üzeneteket tárolja. Ha a jelerősség mégis kellene, a `-o 3`
(teljes stdout) mellett külön processz parse-olná a JSON sort — ez az
SD-kártyát és a WAL-t terheli.

## A fejlesztési irányok

- **A boot utáni lehúzás egységesítése** (a két `ais-pull-after-boot.sh` példány
  eltér) — a [fejlesztési irányok](../../docs/fejlesztesi-iranyok.md) 2.3 pontja.
- **A `nas_receive_ais.sh` integritás-ellenőrzése** kimarad, ha a `sqlite3` nincs
  a PATH-on; a fájl ilyenkor is éles névre kerül.
- **A `start_measurement.sh` beégetett felhasználóneve** (`User=miklos`,
  `MIKLOS_HOME=/home/miklos`): a script csak ezzel a felhasználóval telepíthető.
- **Az `ais-fetch.cron` elavult sablon**: csak a heti sort tartalmazza, a napi
  state sor nélkül, és a felhasználó-mező miatt a felhasználói crontabba nem
  illeszthető. A telepített crontabot a `start_measurement.sh` írja.
- **Az `ais-fetch-state.sh` üzenete** a napi CSV-nél is „a heti lemezhuzas kesz"
  szöveget ír.
- **A `check-pull.sh` nincs ütemezve** a NAS-on, így a lehúzás elmaradása nem
  riaszt.
- **A 162 MHz SAW szűrő** telepítése a túlterhelés és az LO-szivárgás ellen.
- **Valódi AIS-vevő** az SDR-dongle helyett (két csatorna, nagyobb érzékenység,
  nincs ppm-drift). A feltétel: a kimenet tartalmazza az Inland AIS FI 10 bináris
  üzeneteket, mert az ENI abban van.
- **A jelszó kivétele a dokumentumból és a scriptekből**: a telepítés jelszavát
  környezeti változóval vagy interaktív kéréssel kell megadni, nem a
  cloud-init-sablonba írva.
