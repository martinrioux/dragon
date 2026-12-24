"""Command line: `stage run`, and the one-time setup of Hue and Twitch."""

from __future__ import annotations

import argparse
import asyncio
import logging
import signal

from aiohttp import web

from . import config as config_module
from .scenes import Library
from .show import Show
from .sounds import Speaker

log = logging.getLogger("dragonstage")


async def run(config) -> None:
    from .server import Server

    loop = asyncio.get_running_loop()
    library = Library(config)
    speaker = Speaker(config.sound.enabled, config.sound.volume, config.root / "media")
    show = Show(config, library, speaker)
    server = Server(config, show, library)
    jobs = []
    closing = [speaker.close]

    def status(name: str, from_thread: bool = False):
        if from_thread:
            return lambda text: loop.call_soon_threadsafe(show.set_status, name, text)
        return lambda text: show.set_status(name, text)

    if config.dmx.driver != "off":
        from .outputs.dmx import Dmx

        dmx = Dmx(config, status("dmx", from_thread=True))
        show.on_frame.append(dmx.update)
        dmx.start()
        closing.append(dmx.close)
    if config.hue.bridge:
        from .outputs.hue import Hue

        hue = Hue(config, status("hue"))
        show.on_frame.append(hue.update)
        jobs.append(hue.run())
    if config.wled.host:
        from .outputs.wled import Wled

        wled = Wled(config)
        show.on_frame.append(wled.update)
        closing.append(wled.close)
    if config.infrared.host:
        from .outputs.infrared import Infrared

        show.infrared = Infrared(config.infrared.host, config.root, status("infrared"))
        jobs.append(show.infrared.run())
    if config.dragon.url:
        from .outputs.dragon import Dragon

        show.dragon = Dragon(config.dragon.url, status("dragon"))
    if config.mqtt.host:
        from .triggers.mqtt import Mqtt

        mqtt = Mqtt(config, show, status("mqtt"))
        show.on_frame.append(mqtt.update)
        show.on_change.append(mqtt.changed)
        jobs.append(mqtt.run())
    if config.twitch.client_id:
        from .triggers.twitch import Twitch

        jobs.append(Twitch(config.twitch, show, status("twitch")).run())
    if config.voice.model:
        from .triggers.voice import VoiceCues

        voice = VoiceCues(
            config.voice, lambda: list(library.phrases()),
            lambda phrase: loop.call_soon_threadsafe(show.on_phrase, phrase), status("voice", from_thread=True),
        )  # fmt: skip
        voice.start()
        closing.append(voice.close)

    runner = web.AppRunner(server.app, access_log=None, shutdown_timeout=1)
    await runner.setup()
    done = asyncio.Event()
    for name in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(name, done.set)
    tasks = [asyncio.create_task(job) for job in (show.run(), *jobs)]
    try:
        await web.TCPSite(runner, config.http.host, config.http.port).start()
        address = f"http://{'localhost' if config.http.host in ('0.0.0.0', '127.0.0.1') else config.http.host}:{config.http.port}"
        log.info("scene builder: %s", address)
        for screen in config.screens:
            log.info("screen %s: %s/screen/%s", screen, address, screen)
        await done.wait()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for close in closing:
            await asyncio.to_thread(close)
        await runner.cleanup()


async def hue_pair(bridge: str) -> None:
    from .outputs.hue import list_lights, pair

    key = await pair(bridge)
    print(f'Paired. Put this in stage.toml:\n\n[hue]\nbridge = "{bridge}"\nkey = "{key}"\n\nLights:')
    for light, name in await list_lights(bridge, key):
        print(f'  light = "{light}"   # {name}')


async def hue_lights(config) -> None:
    from .outputs.hue import list_lights

    for light, name in await list_lights(config.hue.bridge, config.hue.key):
        print(f'light = "{light}"   # {name}')


def ir_find() -> None:
    import broadlink

    devices = broadlink.discover(timeout=5)
    for device in devices:
        print(f'host = "{device.host[0]}"   # {device.model}, {device.name}{", LOCKED" if device.is_locked else ""}')
    if not devices:
        raise ValueError("no Broadlink hub found on this network; try its IP from the router")


def ir_command(config, buttons: list[str], learning: bool) -> None:
    from broadlink.exceptions import BroadlinkException

    from .outputs import infrared

    if not config.infrared.host:
        raise ValueError("set [infrared] host in stage.toml first (stage ir-find)")
    codes = infrared.load_codes(config.root)
    for button in buttons:
        if not config_module.ID_RE.fullmatch(button):
            raise ValueError(f"bad button name {button!r}: use lower case letters, digits and dashes")
        if not learning and button not in codes:
            raise ValueError(f"unknown button {button!r}; learned: {', '.join(codes) or 'none'}")
    try:
        device = infrared.connect(config.infrared.host)
        for button in buttons:
            if learning:
                print(f"Point the remote at the hub and press: {button}")
                infrared.save_code(config.root, button, infrared.learn(device))
                print("  learned")
            else:
                device.send_data(bytes.fromhex(codes[button]))
    except BroadlinkException as error:
        raise ValueError(f"hub: {error}") from error


def main() -> None:
    parser = argparse.ArgumentParser(prog="stage", description="Scenes for the D&D table.")
    parser.add_argument("-c", "--config", help="config file (default: stage.toml, else the demo stage.example.toml)")
    parser.add_argument("-v", "--verbose", action="store_true")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run", help="run the show and the scene builder")
    commands.add_parser("check", help="check the config and all scenes")
    pairing = commands.add_parser("hue-pair", help="get a key from the Hue bridge (press its button first)")
    pairing.add_argument("bridge", help="IP address of the bridge")
    commands.add_parser("hue-lights", help="list the Hue lights and their ids")
    commands.add_parser("twitch-login", help="connect the streamer's Twitch account")
    commands.add_parser("ir-find", help="find the Broadlink infrared hub on the network")
    for name, text in (("ir-learn", "learn buttons from a remote"), ("ir-press", "press learned buttons, to test")):
        infrared = commands.add_parser(name, help=text)
        infrared.add_argument("buttons", nargs="+", metavar="button", help="for example candles-red")
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S"
    )
    try:
        if args.command == "hue-pair":
            asyncio.run(hue_pair(args.bridge))
            return
        if args.command == "ir-find":
            ir_find()
            return
        config, source = config_module.load(args.config)
        log.info("config: %s", source)
        if args.command == "run":
            asyncio.run(run(config))
        elif args.command == "check":
            library = Library(config)
            found = len(list(library.folder.glob("*.json")))
            print(f"{len(config.fixtures)} lights, {len(config.smoke)} smoke machines, {len(library.scenes)}/{found} scenes valid")
            raise SystemExit(0 if len(library.scenes) == found else 1)
        elif args.command in ("ir-learn", "ir-press"):
            ir_command(config, args.buttons, args.command == "ir-learn")
        elif args.command == "hue-lights":
            asyncio.run(hue_lights(config))
        elif args.command == "twitch-login":
            from .triggers.twitch import login

            if not config.twitch.client_id:
                raise ValueError("set [twitch] client_id in stage.toml first (see stage/README.md)")
            asyncio.run(login(config.twitch.client_id))
    except KeyboardInterrupt:
        pass
    except (ValueError, OSError) as error:
        raise SystemExit(f"error: {error}")


if __name__ == "__main__":
    main()
