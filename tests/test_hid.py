import pytest

from magic_remote.cli import main
from magic_remote.hid import Layout, Report, discover, parse_descriptor
from magic_remote.session import descriptor_fixture

SAMPLE = bytes.fromhex("fd ae 8a fd 19 ff f5 00 03 00 07 02 77 fd 31 ef 75 00 00 00")


def test_actual_descriptor_and_provided_sample():
    layouts = parse_descriptor(descriptor_fixture())
    assert layouts == [
        Layout("Input", 0xFD, 240), Layout("Input", 0xF9, 240),
        Layout("Feature", 0xF9, 1600), Layout("Input", 0xFE, 992),
    ]
    assert [item.size for item in layouts] == [31, 31, 201, 125]
    report = Report(1, SAMPLE)
    assert report.channels == (-11, 3, 7, 631, -719, -4235)
    assert report.classification(layouts) == "deskriptor 31 B"
    assert Report(1, b"\xf9" * 31).classification(layouts) == "dužina odgovara"
    assert Report(1, b"\xf9" * 31).channels is None
    assert Report(1, b"\xff").classification(layouts) == "nepoznat ID"
    assert Report(1, b"\xfd").channels is None


def test_descriptor_multiple_fields_and_push_pop():
    raw = bytes.fromhex("75 03 95 02 81 00 a4 75 01 95 03 81 01 b4 81 00")
    assert parse_descriptor(raw) == [Layout("Input", None, 15)]
    assert parse_descriptor(raw)[0].size == 2


@pytest.mark.parametrize("raw", ["85", "8500", "b4", "c0", "a101", "a4", "fe03abcd"])
def test_malformed_descriptors(raw):
    with pytest.raises(ValueError):
        parse_descriptor(bytes.fromhex(raw))


def test_discovery_rejects_usb_and_tracks_renumber(tmp_path):
    sysfs = tmp_path / "sys"
    sysfs.mkdir()
    dev = tmp_path / "dev"
    mac = "02:00:00:00:00:04"
    for index, bus in ((2, "0003"), (7, "0005"), (9, "0005")):
        device = sysfs / f"hidraw{index}" / "device"
        device.mkdir(parents=True)
        unique = mac if index != 9 else "02:00:00:00:00:05"
        (device / "uevent").write_text(
            f"HID_ID={bus}:0000000F:00003412\nHID_NAME=LGE MR15RA\nHID_UNIQ={unique}\n"
        )
    assert [item.node.name for item in discover(mac, sysfs, dev)] == ["hidraw7"]
    (sysfs / "hidraw7").rename(sysfs / "hidraw5")
    assert [item.node.name for item in discover(mac, sysfs, dev)] == ["hidraw5"]
    assert len(discover(None, sysfs, dev)) == 2


def test_fixture_cli(capsys):
    assert main(["descriptor", "--fixture"]) == 0
    assert "0xFE" in capsys.readouterr().out
