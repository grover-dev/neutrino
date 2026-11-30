#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml", "python-osc", "matplotlib"]
# ///
"""Drive by keyboard (WASD) or OSC joystick + background watchdog pet.

Struct/field hashes come from generated/schema/*.yaml. Every command is one
JSON CommandRequest datagram sent to the vehicle's command socket:
    {"command_id": u16, "struct_hash": u32, "field_hash": u32, "value": u64}
f32 values are sent as their IEEE-754 bit pattern (main.rs: f32::from_bits).

Controls (hold to drive; release ramps back to the latched values, else 0):
    w  both motors  -> +max        s  both motors -> -max
    a  steer: A +max, B -max       d  steer: A -max, B +max
    (--invert flips every sign above)
    l  latch current A/B duty      c  clear latch (ramps back to 0)
    space  stop now (duty 0, clears latch, back to keyboard mode)
    j  toggle keyboard / joystick mode
    q  quit (duty 0, motors disabled); closing the plot window does the same

A terminal only reports key presses (via autorepeat), not releases, so a key
counts as held until --hold-timeout passes without another repeat.

Joystick mode: the right stick from an OSC sender (e.g. the Data OSC iPhone
app) sets the targets -- up/down drives both motors, left/right steers like
a/d. Axes arrive on /gameController/stick/right/x and .../y (--osc-addr to
change the prefix). The app only sends stick changes, so link health comes
from a stream that updates constantly: /data/motion/accelerometer
(--osc-heartbeat). If that goes silent for JOY_TIMEOUT_S the joystick targets
are zeroed. Duty still ramps at --ramp in both modes.

Usage:
    uv run scripts/drive.py [--host 100.110.162.38] [--max 0.5] [--ramp 0.5]
                            [--osc-port 8000]
"""

import argparse
import json
import select
import socket
import struct
import sys
import termios
import threading
import time
import tty
from pathlib import Path

import matplotlib.pyplot as plt
import yaml
from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_server import ThreadingOSCUDPServer

RATE_HZ = 10.0
JOY_TIMEOUT_S = 2.0
REPO = Path(__file__).resolve().parent.parent


def load_schema(schema_dir):
    """{struct_name: {"hash": int, "fields": {field_name: (hash, type)}}}"""
    out = {}
    for path in sorted(Path(schema_dir).glob("*.yaml")):
        doc = yaml.safe_load(path.read_text())
        out[doc["name"]] = {
            "hash": int(str(doc["hash"]), 0),
            "fields": {
                f["name"]: (int(str(f["hash"]), 0), f["type"]) for f in doc["fields"]
            },
        }
    return out


def encode(value, ty):
    """Pack a value into the u64 that schema::FromRaw64 expects for `ty`."""
    if ty == "f32":
        return struct.unpack("<I", struct.pack("<f", float(value)))[0]
    if ty == "f64":
        return struct.unpack("<Q", struct.pack("<d", float(value)))[0]
    if ty == "bool":
        return 1 if value else 0
    if ty.startswith("i"):
        return int(value) & 0xFFFF_FFFF_FFFF_FFFF  # Rust side: raw as i64
    return int(value)


class Commander:
    def __init__(self, schema, addr):
        self.schema = schema
        self.addr = addr
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.lock = threading.Lock()
        self.next_id = 0
        self.sent = 0

    def send(self, struct_name, field_name, value):
        s = self.schema[struct_name]
        field_hash, ty = s["fields"][field_name]
        with self.lock:
            cmd_id = self.next_id
            self.next_id = (self.next_id + 1) & 0xFFFF
            self.sent += 1
        msg = {
            "command_id": cmd_id,
            "struct_hash": s["hash"],
            "field_hash": field_hash,
            "value": encode(value, ty),
        }
        try:
            self.sock.sendto(json.dumps(msg).encode(), self.addr)
        except OSError:
            pass  # vehicle unreachable; keep trying next tick


def pet_loop(cmd, stop):
    period = 1.0 / RATE_HZ
    next_t = time.monotonic()
    while not stop.is_set():
        cmd.send("VehicleWatchdog", "keep_alive", 1)
        next_t += period
        stop.wait(max(0.0, next_t - time.monotonic()))


def ack_loop(port, stats, stop):
    """Count CommandResponses if they are routed to this machine."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.bind(("0.0.0.0", port))
    except OSError:
        stats["acks"] = "n/a"
        return
    sock.settimeout(0.2)
    while not stop.is_set():
        try:
            data, _ = sock.recvfrom(4096)
            resp = json.loads(data).get("response")
        except (socket.timeout, ValueError):
            continue
        key = "ok" if resp == "Success" else "fail"
        stats[key] += 1


class Joystick:
    """Latest right-stick (x, y) from OSC, +y up, and when the heartbeat last arrived."""

    def __init__(self, port, addr, heartbeat):
        self.addr = addr
        self.heartbeat = heartbeat
        self.x = self.y = 0.0
        self.t = None
        disp = Dispatcher()
        disp.set_default_handler(self.on_message)
        self.server = ThreadingOSCUDPServer(("0.0.0.0", port), disp)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def on_message(self, address, *args):
        if address.startswith(self.heartbeat):  # covers .../x, .../y, .../z too
            self.t = time.monotonic()
        try:  # endswith: tolerate an app-added prefix such as /data
            if address.endswith(self.addr + "/x"):
                self.x = float(args[0])
            elif address.endswith(self.addr + "/y"):
                self.y = float(args[0])
        except (IndexError, TypeError, ValueError):
            pass

    def age(self):
        return float("inf") if self.t is None else time.monotonic() - self.t

    def alive(self):
        return self.age() <= JOY_TIMEOUT_S

    def status(self):
        """'phone LIVE | watchdog ok' style summary of link and watchdog state."""
        if self.alive():
            return f"phone LIVE ({self.age():.1f}s) | watchdog ok"
        if self.t is None:
            return "phone NOT SEEN | watchdog TRIPPED"
        return f"phone LOST ({self.age():.0f}s) | watchdog TRIPPED"


class Plot:
    """One panel: the right stick, titled with the active mode."""

    def __init__(self):
        plt.ion()
        self.fig, ax = plt.subplots(figsize=(4, 4.6), layout="constrained")
        ax.set(xlim=(-1.05, 1.05), ylim=(-1.05, 1.05), aspect="equal")
        ax.axhline(0, color="0.85", lw=0.8)
        ax.axvline(0, color="0.85", lw=0.8)
        self.dot = ax.plot([0], [0], "o", ms=14, color="#2a78d6")[0]
        self.title = ax.set_title("")
        self.fig.show()

    def update(self, joy, mode):
        self.dot.set_data([joy.x], [joy.y])
        self.dot.set_color("#2a78d6" if joy.alive() else "0.6")
        self.title.set_text(f"mode: {mode.upper()}   [j] toggles\n"
                            f"{joy.status()}\n"
                            f"right stick {joy.x:+.2f} {joy.y:+.2f}")
        self.title.set_color("black" if joy.alive() else "#c0392b")
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()

    def closed(self):
        return not plt.fignum_exists(self.fig.number)


def approach(cur, target, step):
    if cur < target:
        return min(cur + step, target)
    return max(cur - step, target)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default="100.110.162.38", help="vehicle address")
    ap.add_argument("--port", type=int, default=34255, help="vehicle command port")
    ap.add_argument("--ack-port", type=int, default=34256, help="local port for responses")
    ap.add_argument("--osc-port", type=int, default=8000, help="local UDP port for OSC")
    ap.add_argument("--osc-addr", default="/gameController/stick/right",
                    help="right-stick OSC prefix; x and y arrive on <prefix>/x and <prefix>/y")
    ap.add_argument("--osc-heartbeat", default="/data/motion/accelerometer",
                    help="OSC address prefix that streams constantly; silence = link lost")
    ap.add_argument("--max", type=float, default=0.5, help="duty-cycle magnitude limit")
    ap.add_argument("--ramp", type=float, default=0.5, help="ramp rate, duty per second")
    ap.add_argument("--hold-timeout", type=float, default=0.6,
                    help="seconds without a key repeat before a key counts as released")
    ap.add_argument("--invert", action="store_true",
                    help="flip the sign of every motor target")
    ap.add_argument("--schema-dir", default=REPO / "generated" / "schema")
    args = ap.parse_args()

    if not 0.0 < args.max <= 1.0:
        sys.exit("--max must be in (0, 1]")

    schema = load_schema(args.schema_dir)
    for s, f in [("MotorControllerCommand", "motor_a_duty_cycle"),
                 ("MotorControllerCommand", "motor_b_duty_cycle"),
                 ("MotorControllerCommand", "enable_motors_bool"),
                 ("VehicleWatchdog", "keep_alive")]:
        if f not in schema.get(s, {}).get("fields", {}):
            sys.exit(f"{s}.{f} not found in {args.schema_dir}")

    cmd = Commander(schema, (args.host, args.port))
    stop = threading.Event()
    stats = {"ok": 0, "fail": 0}
    threading.Thread(target=pet_loop, args=(cmd, stop), daemon=True).start()
    threading.Thread(target=ack_loop, args=(args.ack_port, stats, stop), daemon=True).start()
    joy = Joystick(args.osc_port, args.osc_addr, args.osc_heartbeat)
    plot = Plot()
    mode = "keyboard"

    m = -args.max if args.invert else args.max
    targets = {"w": (m, m), "s": (-m, -m), "a": (m, -m), "d": (-m, m)}
    step = args.ramp / RATE_HZ
    duty_a = duty_b = 0.0
    held, held_at = None, 0.0
    latched = None  # (a, b) to rest at when no key is held

    fd = sys.stdin.fileno()
    old_tty = termios.tcgetattr(fd)
    tty.setcbreak(fd)  # keeps Ctrl-C working
    print(f"driving {args.host}:{args.port}  max={args.max}  ramp={args.ramp}/s  "
          f"OSC on :{args.osc_port}  {'INVERTED  ' if args.invert else ''}"
          "[wasd] drive  [l] latch  [c] clear  [j] joystick  [space] stop  [q] quit")
    try:
        period = 1.0 / RATE_HZ
        next_t = time.monotonic()
        drawn = False  # status block printed yet (for the cursor-up redraw)
        while True:
            # Drain all pending keys until this tick is due
            while (timeout := next_t - time.monotonic()) > 0:
                ready, _, _ = select.select([sys.stdin], [], [], timeout)
                if not ready:
                    break
                key = sys.stdin.read(1).lower()
                if key == "q":
                    return
                if key == " ":
                    held, latched, duty_a, duty_b = None, None, 0.0, 0.0
                    mode = "keyboard"
                elif key == "j":
                    held, latched = None, None
                    mode = "joystick" if mode == "keyboard" else "keyboard"
                elif key == "l":
                    held, latched = None, (duty_a, duty_b)
                elif key == "c":
                    latched = None
                elif key in targets:
                    held, held_at = key, time.monotonic()
            next_t += period

            if plot.closed():
                return
            if held and time.monotonic() - held_at > args.hold_timeout:
                held = None
            if mode == "joystick":
                # Arcade mix, same signs as w/s and a/d; zero if the phone went silent
                x, y = (joy.x, joy.y) if joy.alive() else (0.0, 0.0)
                ta = max(-1.0, min(1.0, y - x)) * m
                tb = max(-1.0, min(1.0, y + x)) * m
            else:
                ta, tb = targets[held] if held else (latched or (0.0, 0.0))
            duty_a = approach(duty_a, ta, step)
            duty_b = approach(duty_b, tb, step)

            # Resend everything each tick: a watchdog lockout zeroes motor_command
            cmd.send("MotorControllerCommand", "enable_motors_bool", 1)
            cmd.send("MotorControllerCommand", "motor_a_duty_cycle", duty_a)
            cmd.send("MotorControllerCommand", "motor_b_duty_cycle", duty_b)
            plot.update(joy, mode)

            acks = stats.get("acks") or f"ok {stats['ok']} fail {stats['fail']}"
            latch = f"{latched[0]:+.2f}/{latched[1]:+.2f}" if latched else "off"
            if mode == "joystick":
                src = f"JOYSTICK  stick {joy.x:+.2f} {joy.y:+.2f}"
            else:
                src = f"KEYBOARD  key {held or '-'}  latch {latch}"
            # Two lines redrawn in place: \x1b[1A = cursor up, \x1b[2K = clear line
            sys.stdout.write(
                ("\x1b[1A" if drawn else "")
                + f"\r\x1b[2K DUTY  A {duty_a:+.2f}  B {duty_b:+.2f}   <- {src}\n"
                + f"\r\x1b[2K sent {cmd.sent}  acks {acks}  {joy.status()}"
            )
            sys.stdout.flush()
            drawn = True
    except KeyboardInterrupt:
        pass
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_tty)
        stop.set()
        joy.server.shutdown()
        plt.close("all")
        for _ in range(3):  # UDP: repeat the stop a few times
            cmd.send("MotorControllerCommand", "motor_a_duty_cycle", 0.0)
            cmd.send("MotorControllerCommand", "motor_b_duty_cycle", 0.0)
            cmd.send("MotorControllerCommand", "enable_motors_bool", 0)
            time.sleep(0.05)
        print("\nstopped: duty 0, motors disabled, watchdog pet stopped")


if __name__ == "__main__":
    main()
