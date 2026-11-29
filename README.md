# LG Magic Remote Studio

A Linux desktop application for the LGE MR15RA. It reads HIDRAW reports, displays telemetry, and enables local button mapping and Air Mouse functionality. It uses existing BlueZ pairing. LAN control, microphone support, and writing to the remote are outside the scope of this release.

## 1. Compatibility and Installation

**LG Magic Remote MR15RA** has been verified on physical hardware running Kali Linux, BlueZ 5.88, and Wayland. Telemetry, Air Mouse, mouse mapping, and all eight radar targets were verified. Other LG Magic Remote models have not been tested on hardware and are not offered for registration in this beta. Multi-adapter detection, registration of a second remote, and separate profiles were verified through simulation. Physical testing covers one MR15RA, one adapter, and one computer. Instructions for other distributions are provided, but physical compatibility remains to be confirmed.

Linux with systemd udev and logind, Python 3.10 or newer, and BlueZ are required. PySide6 Essentials and python-evdev are installed in a dedicated Python virtual environment. For a standard desktop installation, use the commands for your distribution.

**Debian, Kali, Ubuntu, and Linux Mint**

    sudo apt update
    sudo apt install python3 python3-venv python3-dev build-essential linux-libc-dev bluez systemd udev kmod libegl1 libgl1 libdbus-1-3 libxcb-cursor0 libxkbcommon-x11-0 libwayland-client0 libwayland-cursor0 libwayland-egl1

[Ubuntu Qt/XCB packages](https://packages.ubuntu.com/jammy/libxcb-cursor0), [Qt system dependencies](https://doc.qt.io/qt-6/linux-requirements.html)

**Arch Linux and CachyOS**

    sudo pacman -Syu --needed python python-pip base-devel linux-api-headers bluez bluez-utils systemd kmod glib2 libglvnd dbus xcb-util-cursor libxkbcommon-x11 wayland

[Arch BlueZ](https://archlinux.org/packages/extra/x86_64/bluez/), [Arch XCB cursor](https://archlinux.org/packages/extra/x86_64/xcb-util-cursor/)

From the extracted source package, run:

    ./install.sh
    ~/.local/bin/lg-magic-remote-studio gui --demo

For a physical remote, use existing Bluetooth pairing. If the BlueZ service is not running, start it with `sudo systemctl enable --now bluetooth.service`. Install the HIDRAW rule from the source package and add `--uinput` for virtual mouse and keyboard support.

    sudo ./install.sh --udev --uinput
    ~/.local/bin/lg-magic-remote-studio

The HIDRAW rule targets the MR15RA. The uinput rule grants access to the active local session. The GUI and optional service run as a regular user. **Connect Now** requests a connection to an already paired remote. **Remote** allows address selection when multiple devices are present; leaving the address empty enables automatic detection.

### Physical Testing on Another Computer

1. Transfer the source package, wheel, and SHA-256 checksum file. In the package directory, run `sha256sum -c v0.5.2-beta.1-SHA256SUMS`.
2. Extract the source package and run the installation as a regular user. For offline installation, prepare a wheelhouse in advance using the instructions below.
3. Run `lg-magic-remote-studio gui --demo`, then apply the udev rules from the source package and launch the regular GUI. Pair the MR15RA through the desktop Bluetooth settings if it is not already paired on that computer.
4. Verify telemetry, clicks, and radar calibration. If you have a second MR15RA, select it through **Radar Calibration → Register New Remote**, save a new profile, and verify that switching profiles restores the corresponding calibration and mapping.

### Offline Wheel Installation

On an internet-connected computer with the same architecture and compatible Python and Linux versions, prepare the wheel packages. Use the beta file `lg_magic_remote_studio-0.5.2b1-py3-none-any.whl` and its source package.

    python3 -m pip wheel --wheel-dir wheelhouse './lg_magic_remote_studio-0.5.2b1-py3-none-any.whl[desktop]'

Transfer the wheelhouse, source package, and beta wheel to the target computer. From the extracted source package, run the installer using absolute paths.

    PIP_NO_INDEX=1 PIP_FIND_LINKS=/path/to/wheelhouse ./install.sh --wheel /path/to/lg_magic_remote_studio-0.5.2b1-py3-none-any.whl

After installation, the application uses local BlueZ and Linux devices. The stable package has no audio dependencies. Apply the administrative udev steps as needed.

## 2. Buttons and Air Mouse

1. In the **Buttons** tab, select a button on the remote illustration and assign an action in the active profile.
2. For **Persistent State**, record two released/pressed cycles. Follow the instructions next to the button. The analyzer looks for bits that change consistently within reports of the same ID and length. **Short Pulse** looks for the same distinct packet across two brief presses and is useful when button state is not transmitted continuously. Learning stores only unambiguous signatures.
3. Press the physical button and verify its on-screen highlighting, then enable **Local Actions** for clicks, scrolling, keyboard input, and multimedia controls. Signatures belong to the remote configuration, while actions are stored per profile.
4. For **Air Mouse**, open **Guided Calibration** and first leave the remote stationary on a table. Then record one clean rotation each to the right, left, down, and up. Hold the position after each rotation. Calibration selects channels and signs, measures the zero point and noise, and rejects ambiguous results. **Calibrate Zero** remeasures the zero point and noise on the previously selected channels without changing direction.
5. Enable **Air Mouse** and select **Precision**, **Balanced**, or **Fast** mode. The dead zone uses measured noise and a configured lower bound. Diagnostics display the zero point, noise, effective dead zone, stationary state, and packet gaps. On X11, **Center Cursor** moves the cursor to the center of its current screen and resets the integrator. On Wayland, it resets the integrator and displays the session limitation. **Local Actions** independently controls mapped buttons.

If the GUI reports a permissions problem, `sudo ./install.sh --uinput` applies the virtual output rule.

Configuration is stored in `$XDG_CONFIG_HOME/lg-magic-remote-studio/config.json` or `~/.config/lg-magic-remote-studio/config.json`. Local output must be enabled in the GUI on each launch.

## 3. Complete Mouse Control

Enable **Local Actions** to activate the following default mapping. Cursor movement uses the motion engine and saved calibration introduced in 0.2.0.

| Button | Action |
|---|---|
| OK / Scroll | Left mouse button, from press to release |
| Left arrow | Previous page |
| Right arrow | Right-click |
| Wheel up / down | Vertical scrolling |
| VOL + / VOL − | Increase / decrease volume, repeating while held |
| P ↑ / P ↓ | Ctrl + plus / Ctrl + minus, repeating while held |
| MUTE | Toggle mute |
| Red | Master switch for Air Mouse and local actions |

To double-click, press and release OK twice within the desktop's configured double-click interval. To drag, hold OK, move the remote, and release OK at the destination. In the **Buttons** tab, select any button to change its action in the active profile. The built-in HID code or learned signature remains visible next to the action. [LG Magic Remote family HID report format and code reference](https://github.com/brainrom/lg-magic/blob/master/docs/hid-protocol.md)

## 4. Radar Calibration

1. Open **Radar Calibration**, wait for a compatible HID stream, and press **Start**. For a calibrated device, an internal cursor and the first target appear immediately at the center. For a new device, first aim the remote at the center and hold it steady.
2. During initial axis measurement, when **RECORDING** appears, rotate the remote smoothly in the indicated direction and hold the position. A clean movement toward the target is sufficient. After confirmation, return toward the center and wait for the next step.
3. When the internal cursor appears, hit all eight targets in sequence. Keep the cursor inside the circle for 800 ms or press the central OK button while it is inside the circle. After each confirmation, return the remote toward the center. Radar measures deviation, jitter, acquisition time, drift, and cross-axis motion.
4. **Save** creates a new profile associated with that device. You can select an existing calibration from the profile menu or restore it with **Restore Previous Profile**. After saving, you can launch guided **Program Buttons**.

**Pause** retains completed steps. Resuming repeats the active step, as does **Repeat Step**. **Cancel** discards the radar result. Clicks, shortcuts, and system mouse output are disabled during measurement and verification. After the final target or cancellation, the previous **Air Mouse** and **Local Actions** states are restored.

**Register New Remote** searches for recognizable devices across all enabled BlueZ adapters. If a device is not paired, selecting and confirming it initiates pairing. Calibration becomes available only after a supported HID descriptor and actual input reports have been confirmed. The current decoder supports the MR15RA protocol. [BlueZ Bluetooth discovery and pairing](https://github.com/bluez/bluez/blob/master/doc/bluetoothctl.rst)

## 5. Languages

The **Language** menu switches the interface between Serbian (Latin script), English, German, and French in the open window. The initial selection follows the system language, with English as the fallback. The selection is saved separately from calibration and mapping.

## Smart Control · v0.5.2

The **Master Switch** enables or disables Air Mouse and local actions together. In **Buttons → Activation Button**, select another learned button with press and release states. The MR15RA currently uses the red button in automatic mode. The switch works even when local output is disabled, while radar retains its internal cursor and output control during calibration.

In two recordings using the physical Power button, `0x803F` was observed in a 20-byte `0xFD` report, after which sensor values repeated. A distinct release event has not been confirmed. The application excludes these sensor samples from cursor movement, retains them in telemetry, and uses the red button until a Bluetooth signature for Power is confirmed. The reference protocol notes that some models share the Power and P ↑ code. [LG Magic Remote family HID documentation](https://raw.githubusercontent.com/brainrom/lg-magic/master/docs/hid-protocol.md#power-and-0x8000)

After activation, the application briefly checks for a stationary state. A confirmed zero-point correction applies only to the current session. The button does not send a computer shutdown command.

## 6. HIDRAW Analysis

```bash
python3 -m magic_remote descriptor
python3 -m magic_remote descriptor --fixture
python3 -m magic_remote capture mr15ra-rest.jsonl --seconds 10 --label Rest
python3 -m magic_remote analyze mr15ra-rest.jsonl
python3 -m magic_remote capture mr15ra-guided.jsonl --guided
python3 -m magic_remote capture mr15ra-motion.jsonl --motion-guide
python3 -m magic_remote motion-replay mr15ra-motion.jsonl --preset precision
```

The CLI and GUI store raw bytes, relative monotonic timestamps, observed IDs, lengths, and preliminary sensor values in JSONL. In the GUI, change the label during recording to distinguish stationary periods, physical button presses, and directions of movement. The frequency represents reports received by the process during the last second. Time intervals reflect host-side reads, including packet batching.

The captured Linux HID descriptor confirms the following declarations. Total length includes the ID byte. The supplied `0xFD` sample is 20 bytes long. The application retains the full raw report and flags length discrepancies. [Linux HIDRAW documentation](https://docs.kernel.org/hid/hidraw.html)

| Type | ID | Data | Total |
|---|---|---:|---:|
| Input | `0xFD` | 30 B | 31 B |
| Input | `0xF9` | 30 B | 31 B |
| Feature | `0xF9` | 200 B | 201 B |
| Input | `0xFE` | 124 B | 125 B |

Channels C1–C6 use the working hypothesis `struct.unpack(">6h", data[5:17])` for 20-byte `0xFD` reports. Guided hardware capture identified C3 for horizontal rotation and C1 for vertical rotation with the grip used during testing. Converting raw values into physical units requires measuring angular velocity or performing a precisely measured rotation. A summary of verified functionality is available in the [release notes](RELEASE_NOTES.md).

## 7. Motion Processing

The engine uses a One Euro filter with an adaptive cutoff, an acceleration curve, and subpixel accumulation. Displacement is calculated from monotonic timestamps. Shorter intervals are processed using trapezoidal integration with a maximum of 30 ms per step. After a gap exceeding 85 ms, the first step is discarded and the filter is reset. A candidate counter at offset 2 is used for diagnostics. Zero-point compensation is applied only when measurements remain within stationary thresholds for a sufficient duration, and the estimated offset is bounded relative to the saved calibration.

## 8. Optional Service and Tests

The service runs saved local actions in the background. Enable it after configuring a profile and verifying the buttons. It loads the active profile from disk at startup. Air Mouse in service mode requires `--air-mouse` in `ExecStart` and a calibrated profile. Only one instance per user session can acquire the virtual output.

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

## License

[GPL-3.0-or-later](LICENSE). References and licenses for individual dependencies are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
