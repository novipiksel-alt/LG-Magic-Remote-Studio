# Licence zavisnosti i izvori

Izvorni kod LG Magic Remote Studio distribuira se pod GPL-3.0-or-later. Wheel i izvorni paket sadrže kod projekta, njegove prevode i potrebne testne ili instalacione datoteke. Zavisnosti se instaliraju zasebno.

| Komponenta | Licenca i upotreba |
|---|---|
| PySide6 Essentials i Shiboken6 | The Qt Company i saradnici. Qt for Python nudi LGPLv3/GPLv3 ili komercijalnu licencu. Aplikacija koristi QtCore, QtDBus, QtGui i QtWidgets iz zasebne instalacije. [Qt for Python](https://doc.qt.io/qtforpython-6/), [Qt licence i obavještenja](https://doc.qt.io/qtforpython-6/licenses.html) |
| python-evdev | Georgi Valkov i saradnici. BSD-3-Clause. Odvojena zavisnost za Linux uinput. [Licenca python-evdev](https://github.com/gvalkov/python-evdev/blob/main/LICENSE) |
| BlueZ | BlueZ Project i saradnici. Koristi se kao zaseban sistemski proces preko D-Bus-a. BlueZ se distribuira zasebno, uz svoje licence. [BlueZ GPLv2](https://github.com/bluez/bluez/blob/master/COPYING), [BlueZ LGPLv2.1](https://github.com/bluez/bluez/blob/master/COPYING.LIB) |
| brainrom/lg-magic | brainrom i saradnici. Referenca za format protokola. Njegov GPLv2 kernel driver i voice kod nisu dio ovog paketa. GPL-2.0-only kod nije kompatibilan s preuzimanjem u GPL-3.0-or-later izdanje. [Licenca referentnog drivera](https://github.com/brainrom/lg-magic/blob/master/COPYING) |
| LG webOS TV Developer | LG Electronics. Referenca za značenje senzorskih podataka na webOS-u. Primjeri koda i ilustracije nisu uključeni. [LG dokumentacija senzora](https://webostv.developer.lge.com/develop/guides/motion-sensor-sensor-data) |

GPL-3.0-or-later pokriva sadržaj ovog projekta. Ako zasebno redistribuiraš zavisnosti, primijeni licence i obavještenja njihovih izvornih paketa.
