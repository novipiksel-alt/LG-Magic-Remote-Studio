# LG Magic Remote Studio

Linux desktop aplikacija za LGE MR15RA. Čita HIDRAW izvještaje, prikazuje telemetriju i omogućava lokalno mapiranje tipki i Air Mouse. Koristi postojeće BlueZ uparivanje. LAN, mikrofon i pisanje prema daljinskom su izvan ove verzije.

## 1. Kompatibilnost i instalacija

**LG Magic Remote MR15RA** je potvrđen na fizičkom uređaju uz Kali Linux, BlueZ 5.88 i Wayland. Provjereni su telemetrija, Air Mouse, mapiranje miša i svih osam radarskih ciljeva. Ostali modeli LG Magic Remote su hardverski netestirani i beta ih ne nudi za registraciju. Detekcija više adaptera, registracija drugog primjerka i odvojeni profili provjereni su simulacijom. Fizički test obuhvata jedan MR15RA, jedan adapter i jedan računar. Upute za druge distribucije su pripremljene, a fizička kompatibilnost na njima tek treba biti potvrđena.

Potreban je Linux sa systemd udev-om i logind-om, Python 3.10 ili noviji i BlueZ. PySide6 Essentials i python-evdev instaliraju se u zaseban Python venv. Za uobičajenu desktop instalaciju koristi naredbe za svoju distribuciju.

**Debian, Kali, Ubuntu i Linux Mint**

    sudo apt update
    sudo apt install python3 python3-venv python3-dev build-essential linux-libc-dev bluez systemd udev kmod libegl1 libgl1 libdbus-1-3 libxcb-cursor0 libxkbcommon-x11-0 libwayland-client0 libwayland-cursor0 libwayland-egl1

[Ubuntu paketi za Qt/XCB](https://packages.ubuntu.com/jammy/libxcb-cursor0), [Sistemske Qt zavisnosti](https://doc.qt.io/qt-6/linux-requirements.html)

**Arch Linux i CachyOS**

    sudo pacman -Syu --needed python python-pip base-devel linux-api-headers bluez bluez-utils systemd kmod glib2 libglvnd dbus xcb-util-cursor libxkbcommon-x11 wayland

[Arch BlueZ](https://archlinux.org/packages/extra/x86_64/bluez/), [Arch XCB cursor](https://archlinux.org/packages/extra/x86_64/xcb-util-cursor/)

Iz raspakovanog izvornog paketa pokreni:

    ./install.sh
    ~/.local/bin/lg-magic-remote-studio gui --demo

Za fizički daljinski koristi postojeće Bluetooth uparivanje. Ako BlueZ servis nije pokrenut, pokreni ga pomoću `sudo systemctl enable --now bluetooth.service`. Instaliraj HIDRAW pravilo iz izvornog paketa, a `--uinput` dodaj za virtualni miš i tastaturu.

    sudo ./install.sh --udev --uinput
    ~/.local/bin/lg-magic-remote-studio

HIDRAW pravilo cilja MR15RA. Pravilo za uinput daje pristup aktivnoj lokalnoj sesiji. GUI i opcionalni servis rade kao obični korisnik. **Poveži sada** traži povezivanje već uparenog daljinskog. **Daljinski** omogućava odabir adrese ako ima više uređaja, a prazna adresa uključuje autodetekciju.

### Fizički test na drugom računaru

1. Prenesi izvorni paket, wheel i datoteku SHA-256. U direktorijumu s paketima pokreni `sha256sum -c v0.5.2-beta.1-SHA256SUMS`.
2. Raspakuj izvorni paket i pokreni instalaciju kao obični korisnik. Za instalaciju bez interneta unaprijed pripremi wheelhouse prema uputama ispod.
3. Pokreni `lg-magic-remote-studio gui --demo`, zatim primijeni udev pravila iz izvornog paketa i pokreni redovni GUI. Upari MR15RA kroz desktop Bluetooth postavke ako uparivanje na tom računaru još ne postoji.
4. Provjeri telemetriju, klikove i radar. Ako imaš drugi MR15RA, kroz **Radar kalibracija → Registruj novi daljinski** izaberi drugi uređaj, sačuvaj novi profil i provjeri da prebacivanje profila vraća odgovarajuću kalibraciju i mapiranje.

### Instalacija iz wheel paketa bez interneta

Na računaru s internetom, istom arhitekturom i kompatibilnom verzijom Pythona i Linuxa pripremi wheel pakete. Koristi beta datoteku `lg_magic_remote_studio-0.5.2b1-py3-none-any.whl` i njen izvorni paket.

    python3 -m pip wheel --wheel-dir wheelhouse './lg_magic_remote_studio-0.5.2b1-py3-none-any.whl[desktop]'

Na ciljni računar prenesi wheelhouse, izvorni paket i beta wheel. Iz raspakovanog izvornog paketa pokreni instalaciju s apsolutnim putanjama.

    PIP_NO_INDEX=1 PIP_FIND_LINKS=/putanja/wheelhouse ./install.sh --wheel /putanja/lg_magic_remote_studio-0.5.2b1-py3-none-any.whl

Nakon instalacije rad aplikacije koristi lokalni BlueZ i Linux uređaje. Stabilni paket nema audio zavisnosti. Administratorske korake za udev primijeni prema potrebi.

## 2. Tipke i Air Mouse

1. U kartici **Tipke** odaberite tipku na prikazu daljinskog i dodijelite akciju u aktivnom profilu.
2. Za **Stalno stanje** snimite dva ciklusa otpušteno/pritisnuto. Pratite upute uz dugme. Analizator traži bitove koji se ponovljivo mijenjaju u istom ID-u i dužini. **Kratki impuls** traži isti zaseban paket u dva kratka pritiska i koristan je kada se stanje ne prenosi kontinuirano. Učenje sprema samo jednoznačne potpise.
3. Pritisnite fizičku tipku i provjerite označavanje na ekranu, zatim uključite **Lokalne akcije** za klikove, scroll, tastaturu i multimediju. Potpisi pripadaju konfiguraciji daljinskog, dok se akcije spremaju po profilu.
4. Za **Air Mouse** otvorite **Vođena kalibracija** i prvo ostavite daljinski na stolu. Zatim snimite po jedan čist zakret desno, lijevo, dolje i gore. Poslije svakog zakreta zadržite položaj. Kalibracija bira kanale i predznak, mjeri nulu i šum, te odbija dvosmislen rezultat. **Kalibriši nulu** ponovo mjeri nulu i šum na već izabranim kanalima bez promjene smjera.
5. Uključite **Air Mouse** i izaberite **Precizni**, **Balansirani** ili **Brzi** režim. Mrtva zona koristi izmjereni šum i postavljenu donju granicu. Dijagnostika pokazuje nulu, šum, efektivnu mrtvu zonu, stanje mirovanja i prekide paketa. **Centriraj kursor** na X11 pomjera ga u sredinu ekrana na kojem se nalazi i resetuje integrator. Na Waylandu resetuje integrator i prikazuje ograničenje sesije. **Lokalne akcije** zasebno upravljaju mapiranim tipkama.

Ako GUI prijavi problem s dozvolama, `sudo ./install.sh --uinput` primjenjuje pravilo za virtualni izlaz.

Konfiguracija se sprema u `$XDG_CONFIG_HOME/lg-magic-remote-studio/config.json` ili `~/.config/lg-magic-remote-studio/config.json`. Lokalni izlaz se u GUI-ju uključuje za svako pokretanje.

## 3. Kompletna kontrola miša

Uključite **Lokalne akcije** da aktivirate sljedeće zadano mapiranje. Kretanje kursora koristi motor i sačuvanu kalibraciju iz 0.2.0.

| Tipka | Akcija |
|---|---|
| OK / Scroll | Lijeva tipka miša, od pritiska do otpuštanja |
| Lijeva strelica | Prethodna stranica |
| Desna strelica | Desni klik |
| Točkić gore / dolje | Vertikalno skrolovanje |
| VOL + / VOL − | Pojačavanje / smanjivanje glasnoće, uz ponavljanje dok je tipka pritisnuta |
| P ↑ / P ↓ | Ctrl + plus / Ctrl + minus, uz ponavljanje dok je tipka pritisnuta |
| MUTE | Isključivanje / uključivanje zvuka |
| Crvena | Glavni prekidač za Air Mouse i lokalne akcije |

Za dvostruki klik pritisnite i otpustite OK dva puta prema podešavanju brzine dvostrukog klika na desktopu. Za povlačenje držite OK, pomjerite daljinski i otpustite OK na odredištu. U kartici **Tipke** odaberite bilo koju tipku za izmjenu akcije u aktivnom profilu. Ugrađeni HID kod ili naučeni potpis ostaje vidljiv uz akciju. [Referenca za format HID izvještaja i kodove porodice LG Magic Remote](https://github.com/brainrom/lg-magic/blob/master/docs/hid-protocol.md)

## 4. Radar kalibracija

1. Otvori **Radar kalibracija**, sačekaj kompatibilni HID tok i pritisni **Pokreni**. Za kalibrisan uređaj odmah se pojavljuje interni kursor u centru i prvi cilj. Za novi uređaj prvo usmjeri daljinski prema centru i zadrži ga mirno.
2. Pri prvom mjerenju osa, kad se pojavi **SNIMAM**, ravnomjerno zakreni daljinski u prikazanom smjeru i zadrži položaj. Dovoljan je čist pokret u smjeru cilja. Poslije potvrde vrati prema centru i sačekaj naredni korak.
3. Kad se pojavi interni kursor, pogodi svih osam ciljeva redom. Zadrži ga u krugu 800 ms ili pritisni centralni OK dok je kursor u krugu. Nakon svake potvrde vrati daljinski prema centru. Radar mjeri odstupanje, podrhtavanje, vrijeme pogađanja, drift i prelaz pokreta između osa.
4. **Sačuvaj** kreira novi profil vezan za taj uređaj. Postojeću kalibraciju možeš izabrati u meniju profila ili vratiti dugmetom **Vrati prethodni profil**. Poslije čuvanja možeš pokrenuti vođeno **Programiraj tipke**.

**Pauziraj** zadržava završene korake. Nastavak ponavlja aktivni korak, kao i **Ponovi korak**. **Otkaži** odbacuje radarski rezultat. Klikovi, prečice i izlaz sistemskog miša isključeni su tokom mjerenja i verifikacije. Nakon posljednjeg cilja ili otkazivanja vraća se prethodno stanje **Air Mouse** i **Lokalne akcije**.

**Registruj novi daljinski** traži prepoznatljive uređaje preko svih uključenih BlueZ adaptera. Ako uređaj nije uparen, odabir i potvrda pokreću uparivanje. Kalibracija je dostupna tek kad se potvrde podržani HID deskriptor i stvarni ulazni izvještaji. Trenutni dekoder podržava MR15RA protokol. [BlueZ Bluetooth pretraga i uparivanje](https://github.com/bluez/bluez/blob/master/doc/bluetoothctl.rst)

## 5. Jezici

Meni **Jezik** mijenja interfejs između srpskog na latinici, engleskog, njemačkog i francuskog u otvorenom prozoru. Prvi izbor prati sistemski jezik, uz engleski kao rezervu. Izbor se pamti odvojeno od kalibracije i mapiranja.

## Smart Control · v0.5.2

Dugme **Glavni prekidač** zajedno uključuje ili isključuje Air Mouse i lokalne akcije. U kartici **Tipke → Aktivaciona tipka** izaberi drugu naučenu tipku sa stanjem pritiska i otpuštanja. MR15RA trenutno koristi crvenu tipku u automatskom režimu. Prekidač radi i kada je lokalni izlaz isključen, a radar zadržava svoj interni kursor i kontrolu izlaza tokom kalibracije.

U dva snimka sa fizičkom Power tipkom zabilježen je `0x803F` u izvještaju `0xFD` od 20 bajtova, nakon čega su se senzorske vrijednosti ponavljale. Zaseban događaj otpuštanja nije potvrđen. Aplikacija odbacuje te senzorske uzorke za kretanje kursora, zadržava ih u telemetriji i koristi crvenu tipku dok nema potvrđenog Bluetooth potpisa za Power. Referentni protokol bilježi da neki modeli dijele kod Power i P ↑. [HID dokumentacija za porodicu LG Magic Remote](https://raw.githubusercontent.com/brainrom/lg-magic/master/docs/hid-protocol.md#power-and-0x8000)

Nakon uključivanja aplikacija kratko provjerava mirovanje. Potvrđena korekcija nulte tačke važi samo za trenutnu sesiju. Dugme ne šalje komandu za gašenje računara.

## 6. HIDRAW analiza

```bash
python3 -m magic_remote descriptor
python3 -m magic_remote descriptor --fixture
python3 -m magic_remote capture mr15ra-rest.jsonl --seconds 10 --label Mirovanje
python3 -m magic_remote analyze mr15ra-rest.jsonl
python3 -m magic_remote capture mr15ra-guided.jsonl --guided
python3 -m magic_remote capture mr15ra-motion.jsonl --motion-guide
python3 -m magic_remote motion-replay mr15ra-motion.jsonl --preset precision
```

CLI i GUI spremaju RAW bajtove, relativno monotono vrijeme, opaženi ID, dužinu i preliminarne senzorske vrijednosti u JSONL. U GUI-ju mijenjajte oznaku tokom snimanja kako biste razdvojili mirovanje, fizičke tipke i smjerove pomjeranja. Frekvencija predstavlja izvještaje koje je proces primio u posljednjoj sekundi. Vremenski razmaci odražavaju čitanje na hostu, uključujući grupisanje paketa.

Snimljeni Linux HID deskriptor potvrđuje sljedeće deklaracije. Ukupna dužina uključuje bajt ID-a. Dostavljeni uzorak `0xFD` ima 20 bajtova. Aplikacija zadržava pun RAW izvještaj i obilježava odstupanja u dužini. [Linux HIDRAW dokumentacija](https://docs.kernel.org/hid/hidraw.html)

| Vrsta | ID | Podaci | Ukupno |
|---|---|---:|---:|
| Input | `0xFD` | 30 B | 31 B |
| Input | `0xF9` | 30 B | 31 B |
| Feature | `0xF9` | 200 B | 201 B |
| Input | `0xFE` | 124 B | 125 B |

Kanali C1–C6 koriste radnu hipotezu `struct.unpack(">6h", data[5:17])` za 20-bajtne `0xFD` izvještaje. Vođeni hardverski snimak je za korišteni hvat izdvojio C3 za vodoravni i C1 za okomiti zakret. Pretvaranje sirovih vrijednosti u fizičke jedinice traži mjerenje ugaone brzine ili tačno odmjeren zakret. Sažetak potvrđenih funkcija je u [bilješkama izdanja](RELEASE_NOTES.md).

## 7. Obrada pokreta

Motor koristi One Euro filter s adaptivnim odsjekom, krivu ubrzanja i podpikselnu akumulaciju. Pomak računa iz monotono zabilježenih vremena. Kraće razmake obrađuje trapeznom integracijom do 30 ms po koraku, a poslije razmaka dužeg od 85 ms odbacuje prvi korak i resetuje filter. Kandidat za brojač sa offseta 2 služi dijagnostici. Kompenzacija nule radi tek kad mjerenja dovoljno dugo ostanu u granicama mirovanja, a pomak procjene ograničen je u odnosu na sačuvanu kalibraciju.

## 8. Opcionalni servis i testovi

Servis pokreće spremljene lokalne akcije u pozadini. Uključite ga nakon što ste podesili profil i provjerili tipke. Koristi aktivni profil sa diska pri pokretanju. Za Air Mouse u servisu potreban je `--air-mouse` u `ExecStart` i kalibrisan profil. Samo jedna instanca po korisničkoj sesiji može preuzeti virtualni izlaz.

```bash
systemctl --user daemon-reload
systemctl --user enable --now lg-magic-remote-studio.service
systemctl --user restart lg-magic-remote-studio.service
systemctl --user disable --now lg-magic-remote-studio.service
```

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[desktop,test]'
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
udevadm verify packaging/*.rules
```

## Licenca

[GPL-3.0-or-later](LICENSE). Reference i licence zasebnih zavisnosti navedene su u [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
