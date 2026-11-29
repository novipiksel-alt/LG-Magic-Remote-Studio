# LG Magic Remote Studio v0.5.2-beta.1

This is the public beta candidate of Smart Control, based on the tested v0.5.2 release. It focuses on packaging, installation and regression coverage.

## Hardware and compatibility

- **LG Magic Remote MR15RA** was tested on Kali Linux with BlueZ and a Wayland desktop. Verified features include HIDRAW telemetry, Air Mouse, mouse button mapping and all eight radar targets.
- Other LG Magic Remote models are untested. Multi-adapter discovery, registering a second unit and per-device profiles were covered by simulated tests. Hardware validation used one MR15RA, one adapter and one computer. Installation instructions cover Debian, Kali, Ubuntu, Linux Mint, Arch Linux and CachyOS.
- The red button is the default switch for Air Mouse and local actions. The physical Power button produces a stream change on the tested remote, and a distinct Bluetooth press and release pair has yet to be confirmed.

## Installation and privacy

- Use the wheel for installation or the source archive for the installer, optional udev rules and regression tests. The GitHub tag is `v0.5.2-beta.1` and the Python package version is `0.5.2b1`.
- The app runs offline after dependencies have been installed. It has no microphone module or audio-library dependency.
- The interface is available in Serbian (Latin), English, German and French.
