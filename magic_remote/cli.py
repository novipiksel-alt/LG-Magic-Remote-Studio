"""GUI entry point and headless tools."""
import argparse
import os
import signal
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from statistics import median
from threading import Event
from time import monotonic

from .capture import Capture, read_capture, summarize
from .controls import Config
from .hid import address, discover, parse_descriptor
from .motion import MAX_GAP, MAX_STEP, MOTION_GUIDE, PRESET_NAMES, MotionSettings, Pointer, identify_axes
from .session import Engine, descriptor_fixture, stream


def descriptor(mac, fixture):
    devices = discover(mac)
    if fixture:
        raw = descriptor_fixture()
    elif len(devices) == 1:
        print(f"{devices[0].node} · {devices[0].mac}")
        raw = devices[0].descriptor()
    else:
        raise OSError("Očekivan je jedan MR15RA. Probudite daljinski ili navedite --mac.")
    print(f"{len(raw)} B · {raw.hex(' ')}")
    for item in parse_descriptor(raw):
        identifier = "bez ID-a" if item.report_id is None else f"0x{item.report_id:02X}"
        print(f"{item.kind:7} {identifier:10} {item.bits:4} bita podataka · {item.size} B ukupno")


GUIDED = (
    ("Mirovanje", 4, "Položi daljinski i ne dodiruj ga."),
    ("OK pritisnuto 1", 4, "Drži fizičku tipku OK cijeli korak."),
    ("OK otpušteno 1", 4, "Otpusti OK i zadrži isti položaj."),
    ("OK pritisnuto 2", 4, "Ponovo drži fizičku tipku OK."),
    ("OK otpušteno 2", 4, "Otpusti OK i pripremi se za zamahe."),
    ("Lijevo/desno", 5, "Usmjeri daljinski lijevo i desno više puta, kao pokazivač."),
    ("Gore/dolje", 5, "Usmjeri daljinski gore i dolje više puta, bez pomjeranja lijevo/desno."),
)


def capture(mac, path, seconds, label, guided=False, motion_guide=False):
    from .hid import Reader
    options = discover(mac)
    if len(options) != 1:
        raise OSError("Očekivan je jedan MR15RA. Probudite daljinski ili navedite --mac.")
    device = options[0]
    layouts = parse_descriptor(device.descriptor())
    schedule = MOTION_GUIDE if motion_guide else GUIDED if guided else ((label, seconds, None),)
    with Reader(device) as reader, Capture(path, layouts) as log:
        try:
            for item, duration, prompt in schedule:
                start = monotonic()
                if prompt:
                    print(f"{duration} s · {prompt}", flush=True)
                while (remaining := start + duration - monotonic()) > 0:
                    report = reader.read(min(0.2, remaining))
                    if report:
                        mark = item if not guided or 0.75 <= report.at - start < duration - 0.2 else None
                        log.write(report, mark)
        except KeyboardInterrupt:
            pass
        finally:
            for (identifier, length), count in sorted(log.counts.items()):
                print(f"0x{identifier:02X} · {length} B · {count} paketa")
    if not log.counts:
        raise OSError(f"U datoteci {path} nema izvještaja.")


def analyze(path):
    groups, channels, sequence = summarize(path, parse_descriptor(descriptor_fixture()))
    for (identifier, length, classification), times in sorted(groups.items()):
        suffix = ""
        if len(times) > 1:
            intervals = [(right - left) * 1000 for left, right in zip(times, times[1:])]
            suffix = f" · interval medijan {median(intervals):.2f} ms · maksimum {max(intervals):.2f} ms"
        print(f"0x{identifier:02X} · {length} B · {classification} · {len(times)} paketa{suffix}")
    if sequence:
        deltas = ", ".join(f"+{step} × {count}" for step, count in sorted(sequence.items()))
        print(f"0xFD offset 2 · modulo 256 · {deltas}")
    for label, samples in channels.items():
        stats = [f"C{index} {min(values):+d} do {max(values):+d}"
                 for index, values in enumerate(zip(*samples), 1)]
        print(f"{label} · {len(samples)} uzoraka · " + " · ".join(stats))


PHASE_NAMES = {"rest": "Mirovanje", "right": "Desno", "left": "Lijevo", "down": "Dolje", "up": "Gore"}


def replay(path, preset):
    phases = defaultdict(list)
    for report, label in read_capture(path):
        if label and report.channels is not None:
            phases[label].append(report)
    x, y, bias, noise = identify_axes(phases)
    settings = MotionSettings(horizontal=x.axis, vertical=y.axis, invert_x=x.invert,
                              invert_y=y.invert, bias=bias, noise=noise, calibrated=True,
                              preset=preset, guided=True)
    print(f"{PRESET_NAMES[preset]} · vodoravno C{x.axis + 1}, okomito C{y.axis + 1} "
          f"· smjerovi {'−' if x.invert else '+'}/{'−' if y.invert else '+'}")
    print(f"Nula {bias[x.axis]:.2f}/{bias[y.axis]:.2f} · šum {noise[x.axis]:.2f}/{noise[y.axis]:.2f} "
          "(sirove jedinice)")
    pointer = Pointer(settings)
    for phase, _, _ in MOTION_GUIDE:
        reports = phases[phase]
        pointer.reset()
        totals = [0, 0]
        peak = [0, 0]
        integral = [0., 0.]
        for report in reports:
            for index, pixels in enumerate(pointer.update(report)):
                totals[index] += pixels
                peak[index] = max(peak[index], abs(pixels))
        for before, after in zip(reports, reports[1:]):
            elapsed = after.at - before.at
            if 0 < elapsed <= MAX_GAP:
                for index, axis in enumerate(pointer.axes):
                    centered = (before.channels[axis] + after.channels[axis]) * .5 - bias[axis]
                    integral[index] += centered * min(elapsed, MAX_STEP)
        print(f"{PHASE_NAMES[phase]} · {len(reports)} paketa · izlaz {totals} px · vrh {peak} px "
              f"· sirovi integral {integral[0]:+.1f}/{integral[1]:+.1f} jedinica×s")
    print(f"Vremenski prekidi {pointer.gaps} · skokovi kandidata brojača {pointer.counter_gaps}")



def run(config, motion):
    engine = Engine(config)
    active = True
    stop = Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    try:
        engine.enable()
        for kind, value in stream(config.target_mac, config.reconnect, stop):
            if kind == "status":
                print(value[0], flush=True)
            engine.consume(kind, value, motion=motion and active, now=monotonic())
            if engine.take_air_toggle():
                active = not active
                if active:
                    engine.enable()
                    engine.motion.reset(check_rest=motion)
                else:
                    engine.close()
    finally:
        engine.close()


def main(argv=None):
    parser = argparse.ArgumentParser(prog="lg-magic-remote-studio")
    sub = parser.add_subparsers(dest="command")
    gui = sub.add_parser("gui", help="Pokreni desktop aplikaciju.")
    gui.add_argument("--demo", action="store_true", help="Generisana telemetrija bez lokalnog izlaza.")
    inspect = sub.add_parser("descriptor", help="Ispiši deskriptor iz sysfs-a.")
    inspect.add_argument("--fixture", action="store_true", help="Koristi snimljeni deskriptor MR15RA.")
    log = sub.add_parser("capture", help="Snimaj stvarne HIDRAW izvještaje.")
    log.add_argument("path", type=Path)
    log.add_argument("--seconds", type=int, default=30, choices=range(1, 3601), metavar="1–3600")
    mode = log.add_mutually_exclusive_group()
    mode.add_argument("--label")
    mode.add_argument("--motion-guide", action="store_true", help="Označi mirovanje i četiri pojedinačna smjera.")
    mode.add_argument("--guided", action="store_true", help="Označi mirovanje, OK i smjerove uz upute.")
    analysis = sub.add_parser("analyze", help="Grupiši JSONL po ID-u i dužini.")
    analysis.add_argument("path", type=Path)
    motion_replay = sub.add_parser("motion-replay", help="Analiziraj i reprodukuj označeni snimak pokreta.")
    motion_replay.add_argument("path", type=Path)
    motion_replay.add_argument("--preset", choices=PRESET_NAMES, default="balanced")
    service = sub.add_parser("run", help="Pokreni lokalne akcije bez GUI-ja.")
    service.add_argument("--air-mouse", action="store_true")
    for command in (gui, inspect, log, service):
        command.add_argument("--mac", type=address)
    args = parser.parse_args(argv)
    try:
        if args.command == "descriptor":
            descriptor(args.mac, args.fixture)
        elif args.command == "analyze":
            analyze(args.path)
        elif args.command == "motion-replay":
            replay(args.path, args.preset)
        elif args.command == "capture":
            capture(args.mac, args.path, args.seconds, args.label, args.guided, args.motion_guide)
        else:
            if os.geteuid() == 0:
                raise PermissionError("Pokrenite aplikaciju kao obični korisnik.")
            config = Config() if getattr(args, "demo", False) else Config.load()
            if getattr(args, "mac", None):
                config.runtime_mac = args.mac
            if args.command == "run":
                run(config, args.air_mouse)
            else:
                from .gui import launch
                return launch(config, getattr(args, "demo", False))
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, ImportError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        print(f"LG Magic Remote Studio · {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
