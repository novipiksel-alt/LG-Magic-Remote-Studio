#!/usr/bin/env bash
set -euo pipefail

project="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ "${1:-}" == "--udev" || "${1:-}" == "--uinput" ]]; then
    if [[ "${EUID}" != 0 || "$#" -gt 2 || ( "$#" == 2 && ( "$1" != "--udev" || "$2" != "--uinput" ) ) ]]; then
        printf '%s\n' 'Upotreba: sudo ./install.sh --udev [--uinput] ili sudo ./install.sh --uinput' >&2
        exit 2
    fi
    rules=/etc/udev/rules.d
    hid_rule=71-lg-magic-remote-studio-hidraw.rules
    if [[ "$1" == "--udev" ]]; then
        install -m 0644 "$project/packaging/$hid_rule" "$rules/$hid_rule"
    fi
    if [[ "$1" == "--uinput" || "${2:-}" == "--uinput" ]]; then
        input_rule=71-lg-magic-remote-studio-uinput.rules
        install -m 0644 "$project/packaging/$input_rule" "$rules/$input_rule"
        [[ -c /dev/uinput ]] || modprobe uinput
        install -d -m 0755 /etc/modules-load.d
        printf 'uinput\n' | install -m 0644 /dev/stdin /etc/modules-load.d/lg-magic-remote-studio.conf
    fi
    udevadm control --reload-rules
    if [[ "$1" == "--udev" ]]; then
        for node in /sys/class/hidraw/hidraw*; do
            [[ -r "$node/device/uevent" ]] || continue
            while IFS= read -r property; do
                case "$property" in
                    HID_ID=0005:0000000F:00003412|"HID_NAME=LGE MR15RA")
                        udevadm trigger --settle --action=change "$node"
                        break
                        ;;
                esac
            done < "$node/device/uevent"
        done
    fi
    if [[ "$1" == "--uinput" || "${2:-}" == "--uinput" ]]; then
        udevadm trigger --settle --action=change --subsystem-match=misc --sysname-match=uinput
    fi
    exit 0
fi

if [[ "${EUID}" == 0 || ( "$#" != 0 && ( "$#" != 2 || "${1:-}" != "--wheel" ) ) ]]; then
    printf '%s\n' 'Kao obični korisnik: ./install.sh [--wheel PUTANJA]' >&2
    exit 2
fi
package="$project"
if [[ "${1:-}" == "--wheel" ]]; then
    if [[ ! -f "$2" || "$2" != *.whl ]]; then
        printf '%s\n' 'Izaberi postojeću .whl datoteku.' >&2
        exit 2
    fi
    package="$(realpath -- "$2")"
fi
venv="$HOME/.local/share/lg-magic-remote-studio/venv"
bin="$HOME/.local/bin"
units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
entries="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
if [[ -e "$bin/lg-magic-remote-studio" && ! -L "$bin/lg-magic-remote-studio" ]] ||
   [[ -L "$bin/lg-magic-remote-studio" && "$(readlink "$bin/lg-magic-remote-studio")" != "$venv/bin/lg-magic-remote-studio" ]]; then
    printf '%s\n' "Postojeći pokretač ostavljen je na $bin/lg-magic-remote-studio." >&2
    exit 1
fi
python3 -m venv "$venv"
"$venv/bin/python" -m pip install "$package[desktop]"
install -d -m 0755 "$bin" "$units" "$entries"
ln -sfn "$venv/bin/lg-magic-remote-studio" "$bin/lg-magic-remote-studio"
launcher="$bin/lg-magic-remote-studio"
launcher="${launcher//\\/\\\\\\\\}"
launcher="${launcher//\"/\\\\\"}"
launcher="${launcher//\$/\\\\\$}"
launcher="${launcher//\`/\\\\\`}"
launcher="${launcher//%/%%}"
{
    sed '/^Exec=/d' "$project/packaging/lg-magic-remote-studio.desktop"
    printf 'Exec="%s"\n' "$launcher"
} > "$entries/lg-magic-remote-studio.desktop"
install -m 0644 "$project/packaging/lg-magic-remote-studio.service" "$units/"
printf '%s\n' "Pokretanje: $bin/lg-magic-remote-studio" 'Za HIDRAW pristup: sudo ./install.sh --udev' 'Za Air Mouse: sudo ./install.sh --uinput'
