# Bezbjednost

## Prijava ranjivosti

Na GitHubu koristi privatnu prijavu u kartici **Security** ako je dostupna. Ako privatna prijava nije uključena, kontaktiraj održavaoca privatnim kanalom navedenim na njegovom GitHub profilu. Za sigurnu reprodukciju dovoljno je navesti verziju aplikacije, distribuciju, model daljinskog, očekivano ponašanje i kratak zapis bez identifikatora.

## Lokalni pristup i podaci

- GUI i opcionalni servis pokreću se kao običan korisnik. Administratorski pristup služi za instaliranje udev pravila.
- HIDRAW pravilo je ograničeno na MR15RA. Opcija `--uinput` daje procesima aktivne lokalne sesije pristup interfejsu za kreiranje virtualnih ulaznih uređaja.
- Aplikacija komunicira s BlueZ-om preko lokalnog sistemskog D-Bus socketa. Konfiguracija i snimci ostaju na računaru. Pristup internetu može biti potreban za preuzimanje zavisnosti pri instalaciji.
- Prije dijeljenja snimka ukloni MAC adrese, korisnička imena, putanje, apsolutno vrijeme, proizvoljne oznake i neprovjerene izvještaje. Primjeri za regresiju koriste samo 20-bajtne MR15RA izvještaje `0xFD`.
