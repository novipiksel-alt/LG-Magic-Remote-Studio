# Doprinos projektu

Za prijavu greške navedi izdanje, distribuciju, verziju Pythona, vrstu desktop sesije, model daljinskog i korake za reprodukciju. Za ranjivosti koristi [SECURITY.md](SECURITY.md).

## Lokalna provjera

    python3 -m venv .venv
    .venv/bin/python -m pip install -e '.[desktop,test]'
    QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
    bash -n install.sh

Za grešku u aktivaciji kursora ili radaru dodaj regresijski test koji koristi postojeći snimak ili sintetičke izvještaje. Oznaku fizičkog testa koristi tek poslije provjere na uređaju. Testni snimak treba imati relativno vrijeme, unaprijed odabranu oznaku i minimalan broj neophodnih sirovih paketa. Koristi sintetičke lokalno administrirane MAC adrese u testovima za uparivanje.

## Provjera paketa

    .venv/bin/python -m pip install build twine
    .venv/bin/python -m build
    .venv/bin/python -m twine check --strict dist/lg_magic_remote_studio-0.5.2b1*

GitHub Actions izvršava testove i provjerava pakete. Održavalac zasebno odobrava GitHub objavu i binarne priloge.
