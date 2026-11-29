from magic_remote.controls import Config
from magic_remote.i18n import LANGUAGES, detect, for_language


def test_system_languages_and_fallback():
    assert detect(["sr-Cyrl-RS"]) == "sr_Latn"
    assert detect(["de-AT", "fr"]) == "de"
    assert detect(["fr_CA"]) == "fr"
    assert detect(["bs", "en_US"]) == "en"
    assert detect(["it-IT", "hu"]) == "en"


def test_four_catalogs_translate_layout_labels_and_dynamic_radar_instruction():
    expected = {
        "sr_Latn": ("Radar kalibracija", "gornjoj tački"),
        "en": ("Radar calibration", "the top target"),
        "de": ("Radarkalibrierung", "dem oberen Ziel"),
        "fr": ("Calibrage radar", "la cible du haut"),
    }
    for code in LANGUAGES:
        assert for_language("Radar kalibracija", code) == expected[code][0]
        text = "SNIMAM – pomjeri kursor prema gornjoj tački. Zadrži ga 800 ms ili pritisni OK unutar cilja."
        assert expected[code][1] in for_language(text, code)
        assert "800" in for_language(text, code)
        assert for_language("Port user-Foo", code) == "Port user-Foo"


def test_language_persists_without_changing_active_profile(tmp_path):
    file = tmp_path / "config.json"
    config = Config()
    original = config.profile
    config.language = "fr"
    config.save(file)
    loaded = Config.load(file)
    assert loaded.language == "fr" and loaded.profile == original
