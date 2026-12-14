"""Command line entry point: `dragon run`, `dragon say ...`, `dragon calibrate`..."""

from __future__ import annotations

import argparse
import logging
import sys
import threading
import time

from . import config as config_module
from .pose import Pose
from .robots import make_robot

log = logging.getLogger("dragonvoice")


def _fields(pairs: list[str]) -> dict[str, str]:
    fields = {}
    for pair in pairs:
        key, separator, value = pair.partition("=")
        if not separator:
            raise SystemExit(f"expected key=value, got {pair!r}")
        fields[key] = value
    return fields


def _make_rig(args, config):
    return make_robot(config.rig, dry_run=args.dry_run, trace=args.trace)


def _make_app(args, config):
    from .app import App
    from .director import Director
    from .tts import Voice

    rig = _make_rig(args, config)
    director = Director(config, rig, Voice(config.voice))
    return App(config, director), director, rig


def _repl(app, director) -> None:
    print(
        "Type a sentence to say it. Commands: /ask <question>, /event <template> key=value..., "
        "/act <gesture>, /mood <mood>, /skip, /quit"
    )
    for line in sys.stdin:
        line = line.strip()
        try:
            if line in ("/quit", "/q"):
                return
            if line.startswith("/ask "):
                app.ask("Martin", line[5:])
            elif line.startswith("/event "):
                name, *pairs = line[7:].split()
                app.event(name, **_fields(pairs))
            elif line.startswith("/act "):
                director.act(line[5:].strip())
            elif line.startswith("/mood "):
                director.set_mood(line[6:].strip())
            elif line == "/skip":
                director.skip()
            elif line:
                app.say(line)
        except (ValueError, SystemExit) as error:
            print(f"error: {error}")
    # stdin closed (running as a service): keep serving Twitch / HTTP
    threading.Event().wait()


def cmd_run(args, config) -> None:
    app, director, rig = _make_app(args, config)
    try:
        if config.twitch.channel:
            from .twitch import TwitchChat

            TwitchChat(config.twitch.channel, app.on_chat, app.on_twitch_event).start()
        if config.http.port:
            app.serve_http()
        if config.gamepad.enabled:
            from .gamepad import Gamepad

            Gamepad(config.gamepad, app).start()
        _repl(app, director)
    except KeyboardInterrupt:
        pass
    finally:
        director.stop()
        rig.close()


def cmd_once(args, config) -> None:
    """say / ask / event / act: perform one thing, then exit."""
    app, director, rig = _make_app(args, config)
    try:
        if args.command == "say":
            app.say(" ".join(args.text))
        elif args.command == "ask":
            app.ask(args.user, " ".join(args.text))
        elif args.command == "event":
            app.event(args.template, **_fields(args.fields))
        elif args.command == "act":
            director.act(args.name)
        app.wait()
        time.sleep(args.linger)
    except KeyboardInterrupt:
        pass
    finally:
        director.stop()
        rig.close()


def cmd_calibrate(args, config) -> None:
    """Move one axis at a time to check wiring, directions and limits."""
    robot = _make_rig(args, config)
    pose = Pose(eyes=0.5)
    state = {"raw": None, "running": True}

    def keep_alive() -> None:  # the firmware returns to rest if it hears nothing for 2.5 s
        while state["running"]:
            if state["raw"]:
                robot.send_raw(state["raw"])
            else:
                robot.send(pose)
            time.sleep(0.1)

    threading.Thread(target=keep_alive, daemon=True).start()
    axes = "  ".join(f"{name} ({low:g}..{high:g})" for name, (low, high) in robot.axes.items())
    print(
        f"Dragon {robot.model}. Axes: {axes}   e.g. 'pitch 0.5'\n"
        "'raw ...' drives the actuators directly, bypassing calibration.\n"
        "'center' resets, 'smoke' puffs, 'q' quits."
    )
    try:
        for line in sys.stdin:
            words = line.split()
            if not words:
                continue
            try:
                if words[0] == "q":
                    break
                if words[0] == "center":
                    pose = Pose(eyes=0.5)
                    state["raw"] = None
                elif words[0] == "smoke":
                    robot.smoke(200)
                    continue
                elif words[0] == "raw":
                    print(robot.send_raw(words[1:]))
                    state["raw"] = words[1:]
                    continue
                elif words[0] in robot.axes:
                    low, high = robot.axes[words[0]]
                    setattr(pose, words[0], max(low, min(high, float(words[1]))))
                    state["raw"] = None
                else:
                    raise ValueError("unknown command")
                print(pose, "->", robot.describe(pose))
            except (ValueError, IndexError) as error:
                print(f"? {error}")
    except KeyboardInterrupt:
        pass
    finally:
        state["running"] = False
        robot.close()


def main() -> None:
    parser = argparse.ArgumentParser(prog="dragon", description="Make the animatronic dragon talk.")
    parser.add_argument("-c", "--config", help="TOML config file (default: ./dragon.toml)")
    parser.add_argument("-n", "--dry-run", action="store_true", help="no hardware: audio only, servos simulated")
    parser.add_argument("-s", "--sim", action="store_true", help="drive the simulator (simulator/dragon_sim.py) instead of the ESP32")
    parser.add_argument("--sim-at", default="localhost:7777", metavar="HOST:PORT", help="where the simulator listens")
    parser.add_argument("--trace", help="with --dry-run, write every servo frame to this CSV file")
    parser.add_argument("-v", "--verbose", action="store_true")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("run", help="stay running: Twitch chat, HTTP control and an interactive prompt")
    say = commands.add_parser("say", help="say a sentence (tags like [nod] allowed)")
    say.add_argument("text", nargs="+")
    ask = commands.add_parser("ask", help="ask the LLM and speak its answer")
    ask.add_argument("text", nargs="+")
    ask.add_argument("--user", default="Martin")
    event = commands.add_parser("event", help="say a template: dragon event follow user=Bob")
    event.add_argument("template")
    event.add_argument("fields", nargs="*", metavar="key=value")
    act = commands.add_parser("act", help="perform a gesture: nod, shake, roar, laugh, sleep, wake...")
    act.add_argument("name")
    commands.add_parser("calibrate", help="move single axes by hand")
    commands.add_parser("pad", help="show what the game controller sends (no dragon needed)")
    for sub in (say, ask, event, act):
        sub.add_argument("--linger", type=float, default=0.6, help="seconds to keep moving after the last word")

    args = parser.parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S"
    )
    try:
        config = config_module.load(args.config)
        if args.sim:
            config.rig.port = f"socket://{args.sim_at}"
        if args.command == "run":
            cmd_run(args, config)
        elif args.command == "calibrate":
            cmd_calibrate(args, config)
        elif args.command == "pad":
            from .gamepad import monitor

            try:
                monitor()
            except KeyboardInterrupt:
                print()
        else:
            cmd_once(args, config)
    except (FileNotFoundError, ConnectionError, ValueError) as error:
        raise SystemExit(f"error: {error}")
    except OSError as error:
        raise SystemExit(f"error: {error}\n(use --dry-run to try without the dragon connected)")


if __name__ == "__main__":
    main()
