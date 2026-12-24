import asyncio
import json
import socket
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from dragonstage.config import Config, Fixture, SmokeMachine, _check, load
from dragonstage.effects import Lightning
from dragonstage.outputs import infrared
from dragonstage.outputs.dmx import Dmx, encode
from dragonstage.outputs.hue import Hue, command
from dragonstage.outputs.wled import Wled
from dragonstage.scenes import Library, validate
from dragonstage.server import Server
from dragonstage.show import Show
from dragonstage.smoke import Smoke
from dragonstage.sounds import Speaker
from dragonstage.triggers.twitch import interpret
from dragonstage.triggers.voice import match, normalise

EXAMPLE = Path(__file__).parents[1] / "stage.example.toml"


@pytest.fixture
def config(tmp_path):
    config, _ = load(str(EXAMPLE))
    config.root = tmp_path
    return config


def make_show(config, **scenes):
    library = Library(config)
    for name, scene in scenes.items():
        library.save(name.replace("_", "-"), {"name": name, **scene})
    return Show(config, library, Speaker(False, 1, config.root))


RED = {"all": {"color": "#ff0000", "level": 1}}
BLUE = {"all": {"color": "#0000ff", "level": 1}}


# -- config and scenes ---------------------------------------------------------


def test_shipped_config_and_scenes_are_valid():
    config, _ = load(str(EXAMPLE))
    library = Library(config)
    assert len(library.scenes) == len(list((EXAMPLE.parent / "scenes").glob("*.json"))) >= 6
    assert len([f for f in config.fixtures if f.output == "dmx"]) == 9
    assert len([f for f in config.fixtures if f.output == "hue"]) == 8


def test_overlapping_dmx_addresses_are_refused():
    config = Config(fixtures=[Fixture("a", address=1), Fixture("b", address=3)])
    with pytest.raises(ValueError, match="both use DMX channel 3"):
        _check(config)


@pytest.mark.parametrize(
    "change, error",
    [
        ({"name": " "}, "name"),
        ({"lights": {"nope": {"color": "#ffffff"}}}, "unknown light"),
        ({"lights": {"all": {"color": "red"}}}, "bad colour"),
        ({"effects": [{"type": "disco"}]}, "unknown effect"),
        ({"screens": {"tv": {"media": "../secret.mp4"}}}, "bad media"),
        ({"smoke": [{"machine": "room", "on": -1}]}, "on must be"),
        ({"triggers": {"twitch": ["reward:"]}}, "Twitch trigger"),
        ({"transition": True}, "transition"),
        ({"lights": []}, "lights must be"),
    ],
)
def test_bad_scenes_are_refused(config, change, error):
    with pytest.raises(ValueError, match=error):
        validate({"name": "x", **change}, config)


def test_a_phrase_can_only_start_one_scene(config):
    library = Library(config)
    library.save("a", {"name": "A", "triggers": {"voice": ["Bonjour"]}})
    with pytest.raises(ValueError, match="already triggers A"):
        library.save("b", {"name": "B", "triggers": {"voice": ["bonjour"]}})


# -- show ------------------------------------------------------------------------


def test_scene_transition_and_specific_light(config):
    async def run():
        show = make_show(config, a={"lights": {**RED, "gm": {"color": "#00ff00", "level": 0.5}}, "transition": 0},
                         b={"lights": BLUE, "transition": 2})  # fmt: skip
        show.go("a")
        start = show.base.started
        show.tick(start + 0.1)
        assert show.frame["player-1"] == (1, 0, 0)
        assert show.frame["gm"] == (0, 0.5, 0)
        show.go("b")
        start = show.base.started
        show.tick(start + 1)
        assert show.frame["player-1"] == pytest.approx((0.5, 0, 0.5), abs=0.01)
        show.tick(start + 2.1)
        assert show.frame["player-1"] == (0, 0, 1)

    asyncio.run(run())


def test_moment_plays_on_top_then_leaves_the_scene(config):
    async def run():
        show = make_show(config, a={"lights": RED, "transition": 0, "screens": {"tv": {"color": "#111111"}}},
                         m={"kind": "moment", "duration": 3, "transition": 0, "lights": {"gm": {"color": "#0000ff", "level": 1}},
                            "screens": {"tv": {"color": "#222222"}}})  # fmt: skip
        show.go("a")
        show.go("m")
        start = show.base.started
        show.tick(start + 1)
        assert show.frame["gm"] == (0, 0, 1) and show.frame["player-1"] == (1, 0, 0)
        assert show.screen("tv")["color"] == "#222222"
        show.tick(start + 4)
        assert show.frame["gm"] == (1, 0, 0)
        assert show.screen("tv")["color"] == "#111111"

    asyncio.run(run())


def test_viewers_have_a_cooldown_and_can_be_disarmed(config):
    async def run():
        show = make_show(config, a={"triggers": {"twitch": ["reward:Orage"]}}, b={"triggers": {"twitch": ["raid"]}})
        show.arm("twitch", False)
        show.on_twitch("reward", "Bob", "orage")
        assert show.base.id is None
        show.arm("twitch", True)
        show.on_twitch("reward", "Bob", "orage")
        assert show.base.id == "a"
        show.on_twitch("raid", "Eve")
        assert show.base.id == "a"      # too soon

    asyncio.run(run())


def test_stop_cancels_smoke(config):
    async def run():
        show = make_show(config, a={"smoke": [{"machine": "room", "on": 3, "off": 1}]})
        show.go("a")
        start = show.base.started
        show.tick(start + 0.5)
        assert show.smoke["room"].on
        show.stop()
        show.tick(start + 0.6)
        assert not show.smoke["room"].on

    asyncio.run(run())


def test_lightning_stays_below_three_flashes_per_second():
    effect = Lightning({"color": "#ffffff", "amount": 1, "speed": 1}, ["a"])
    strikes = [t / 40 for t in range(40 * 300) if effect.apply({"a": (0, 0, 0)}, t / 40)]
    assert len(strikes) > 50
    assert min(b - a for a, b in zip(strikes, strikes[1:])) >= 1.5   # each strike is two flashes


# -- smoke -----------------------------------------------------------------------


def run_smoke(machine, puff, seconds):
    smoke = Smoke(machine)
    smoke.start("scene/0", puff, 0)
    return [smoke.tick(t / 10) for t in range(int(seconds * 10))]


def test_smoke_rhythm():
    states = run_smoke(SmokeMachine("m", max_on_s=5, min_off_s=1), {"delay": 1, "on": 2, "off": 3}, 11)
    assert [states[int(t * 10)] for t in (0.5, 1.5, 2.5, 3.5, 5.5, 6.5, 8.5)] == [False, True, True, False, False, True, False]


def test_smoke_limits_beat_the_scene():
    states = run_smoke(SmokeMachine("m", max_on_s=2, min_off_s=10), {"delay": 0, "on": 60, "off": 0}, 30)
    assert states[10] and not states[25] and not states[110] and states[125]
    assert sum(states) <= 3 * 21


# -- outputs ---------------------------------------------------------------------


def test_dmx_encoding():
    assert encode("rgb", (1, 0.5, 0)) == bytes([255, 128, 0])
    assert encode("drgb0f", (0.5, 0.25, 0)) == bytes([128, 255, 128, 0, 0, 255])
    assert encode("drgb", (0, 0, 0)) == bytes(4)
    assert encode("rgbw", (1, 0.5, 0.5)) == bytes([128, 0, 0, 128])


def test_dmx_universe_and_smoke_watchdog(config):
    dmx = Dmx(config, print)
    frame = {f.id: (1.0, 0.0, 0.0) for f in config.fixtures}
    dmx.update(frame, {"room": True, "mist": False})
    universe = dmx.current()
    assert universe[0:4] == bytes([255, 255, 0, 0]) and universe[80:84] == bytes([255, 255, 0, 0])
    assert universe[100] == 255
    dmx.updated -= 5                    # the show froze
    assert dmx.current()[100] == 0


def test_hue_command_and_priority(config):
    red = command((1, 0, 0), 0.4)
    assert red["color"]["xy"] == {"x": pytest.approx(0.64, abs=0.01), "y": pytest.approx(0.33, abs=0.01)}
    assert command((0, 0, 0), 1)["on"] == {"on": False}
    for fixture in config.fixtures:
        fixture.light = fixture.id
    hue = Hue(config, print)
    hue.sent = {name: (0, 0, 0) for name in hue.lights}
    hue.wanted = {**hue.sent, "hue-2": (0.1, 0, 0), "hue-5": (1, 0, 0), "hue-6": (0.01, 0, 0)}
    assert hue.pending() == ["hue-5", "hue-2"]


def test_hue_against_a_fake_bridge(config):
    async def run():
        received = {}

        async def put(request):
            assert request.headers["hue-application-key"] == "secret"
            received[request.match_info["id"]] = await request.json()
            return web.json_response({})

        app = web.Application()
        app.router.add_put("/clip/v2/resource/light/{id}", put)
        async with TestServer(app) as bridge:
            config.hue.bridge, config.hue.key = f"{bridge.host}:{bridge.port}", "secret"
            for fixture in config.fixtures:
                fixture.light = f"uuid-{fixture.id}"
            status = []
            hue = Hue(config, status.append, scheme="http")
            hue.update({f.id: (0, 0, 1) for f in config.fixtures}, {})
            task = asyncio.create_task(hue.run())
            await asyncio.sleep(1.3)
            task.cancel()
        assert set(received) == {f"uuid-hue-{n}" for n in range(1, 9)}
        assert set(status) == {"ok"}

    asyncio.run(run())


def test_wled_packet(config):
    receiver = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    receiver.bind(("127.0.0.1", 0))
    receiver.settimeout(2)
    config.wled.host = "127.0.0.1"
    wled = Wled(config, receiver.getsockname()[1])
    frame = {f.id: (0, 0, 0) for f in config.fixtures} | {"strip-right": (0, 1, 0)}
    wled.update(frame, {})
    packet = receiver.recv(2000)
    assert packet[:4] == bytes([4, 2, 0, 0]) and len(packet) == 4 + 360
    assert packet[4 + 89 : 4 + 94] == bytes([0, 0, 255, 0, 0])


class FakeHub:
    model, is_locked = "RM4 mini", False

    def __init__(self):
        self.sent, self.fail, self.presses, self.logins = [], 0, [None, b"\x26\x01"], 0

    def auth(self):
        self.logins += 1

    def enter_learning(self):
        pass

    def check_data(self):
        packet = self.presses.pop(0)
        if packet is None:
            raise infrared.StorageError(-5, "nothing yet")
        return packet

    def send_data(self, data):
        if self.fail:
            self.fail -= 1
            raise infrared.BroadlinkException(-7, "hub restarted")
        self.sent.append(data)


def test_infrared_learns_and_follows_scenes_and_moments(config, monkeypatch):
    hub = FakeHub()
    monkeypatch.setattr(infrared.broadlink, "hello", lambda host, timeout: hub)
    monkeypatch.setattr(infrared, "GAP_S", 0.01)
    infrared.save_code(config.root, "candles-red", infrared.learn(infrared.connect("hub")))
    infrared.save_code(config.root, "candles-blue", b"\x26\x02")

    async def run():
        status = []
        show = make_show(config, night={"infrared": ["candles-blue"]},
                         roar={"kind": "moment", "duration": 1, "infrared": ["candles-red"]},
                         odd={"infrared": ["not-learned"]})  # fmt: skip
        show.infrared = infrared.Infrared("hub", config.root, status.append)
        task = asyncio.create_task(show.infrared.run())
        hub.fail = 1                    # recovers by itself from one failure
        show.go("night")
        await asyncio.sleep(0.1)
        show.go("roar")
        await asyncio.sleep(0.1)
        show.tick(show.base.started + 5)
        await asyncio.sleep(0.1)
        assert hub.sent == [b"\x26\x02", b"\x26\x01", b"\x26\x02"]
        assert status == ["ok"] * 3 and hub.logins == 3      # learning, first scene, after the failure
        show.go("odd")
        await asyncio.sleep(0.1)
        assert "ir-learn not-learned" in status[-1]
        task.cancel()

    asyncio.run(run())


def test_locked_hub_is_explained(monkeypatch):
    hub = FakeHub()
    hub.is_locked = True
    monkeypatch.setattr(infrared.broadlink, "hello", lambda host, timeout: hub)
    with pytest.raises(ValueError, match="Lock device"):
        infrared.connect("hub")


# -- triggers --------------------------------------------------------------------


def test_voice_matching():
    assert normalise("Que l’orage commence!") == "que l'orage commence"
    phrases = {normalise("que l'orage commence"): "que l'orage commence"}
    said = [{"word": w, "conf": 0.95} for w in "[unk] que l'orage commence [unk]".split()]
    assert match({"result": said}, phrases, 0.8) == "que l'orage commence"
    assert match({"result": said[:2]}, phrases, 0.8) is None
    assert match({"result": [{**w, "conf": 0.5} for w in said]}, phrases, 0.8) is None


def test_twitch_events():
    reward = {"user_name": "Bob", "reward": {"title": "Orage"}, "user_input": "boum"}
    kind = "channel.channel_points_custom_reward_redemption.add"
    assert interpret(kind, reward) == {"kind": "reward", "user": "Bob", "reward": "Orage", "text": "boum"}
    assert interpret("channel.subscribe", {"user_name": "Bob", "is_gift": True}) is None
    assert interpret("channel.raid", {"from_broadcaster_user_name": "Eve"}) == {"kind": "raid", "user": "Eve"}


def test_twitch_session(config, tmp_path, monkeypatch):
    """Expired token, subscriptions, a redemption (sent twice), then a move to another server."""
    from dragonstage.triggers import twitch

    def envelope(kind, payload, message_id="1", **metadata):
        return {"metadata": {"message_type": kind, "message_id": message_id, **metadata}, "payload": payload}

    def redemption(message_id, title):
        event = {"user_name": "Bob", "reward": {"title": title}, "user_input": "Salut dragon"}
        kind = "channel.channel_points_custom_reward_redemption.add"
        return envelope("notification", {"event": event}, message_id, subscription_type=kind)

    async def run():
        subscribed, spoken = [], []

        async def users(request):
            if request.headers["Authorization"] != "Bearer new":
                return web.json_response({"message": "expired"}, status=401)
            return web.json_response({"data": [{"id": "42"}]})

        async def token(request):
            assert (await request.post())["refresh_token"] == "r1"
            return web.json_response({"access_token": "new", "refresh_token": "r2"})

        async def subscribe(request):
            subscribed.append(await request.json())
            return web.json_response({}, status=202)

        async def first(request):
            ws = web.WebSocketResponse()
            await ws.prepare(request)
            await ws.send_json(envelope("session_welcome", {"session": {"id": "s1", "keepalive_timeout_seconds": 10}}))
            while len(subscribed) < len(twitch.SUBSCRIPTIONS):
                await asyncio.sleep(0.01)
            await ws.send_json(redemption("m1", "Faire parler le dragon"))
            await ws.send_json(redemption("m1", "Faire parler le dragon"))
            await ws.send_json(envelope("session_reconnect", {"session": {"reconnect_url": f"{base}/second"}}))
            await ws.receive()
            return ws

        async def second(request):
            ws = web.WebSocketResponse()
            await ws.prepare(request)
            await ws.send_json(envelope("session_welcome", {"session": {"id": "s1", "keepalive_timeout_seconds": 10}}))
            await ws.send_json(redemption("m2", "Orage"))
            await ws.receive()
            return ws

        app = web.Application()
        app.add_routes([web.get("/users", users), web.post("/token", token), web.post("/eventsub/subscriptions", subscribe),
                        web.get("/first", first), web.get("/second", second)])  # fmt: skip
        async with TestServer(app) as server:
            base = f"http://{server.host}:{server.port}"
            token_file = tmp_path / "twitch.json"
            token_file.write_text('{"access_token": "old", "refresh_token": "r1"}')
            for name, value in {"AUTH": base, "API": base, "SOCKET": f"{base}/first", "TOKEN_FILE": token_file}.items():
                monkeypatch.setattr(twitch, name, value)
            show = make_show(config, storm={"triggers": {"twitch": ["reward:Orage"]}})
            show.dragon_event = lambda template, **words: spoken.append((template, words))
            status = []
            task = asyncio.create_task(twitch.Twitch(config.twitch, show, status.append).run())
            for _ in range(300):
                if show.base.id == "storm":
                    break
                await asyncio.sleep(0.01)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        assert show.base.id == "storm"
        assert spoken == [("chat", {"user": "Bob", "message": "Salut dragon"})]
        assert len(subscribed) == len(twitch.SUBSCRIPTIONS)      # not subscribed again after moving
        assert status == ["ok"]
        assert json.loads(token_file.read_text()) == {"access_token": "new", "refresh_token": "r2"}
        assert token_file.stat().st_mode & 0o777 == 0o600

    asyncio.run(run())


# -- server ----------------------------------------------------------------------


def test_http_api(config):
    async def run():
        show = make_show(config)
        server = Server(config, show, show.library)
        async with TestClient(TestServer(server.app)) as client:
            reply = await client.put("/api/scenes/storm", json={"name": "Storm", "screens": {"tv": {"overlays": ["rain"]}}})
            assert reply.status == 200
            assert json.loads((config.root / "scenes/storm.json").read_text())["name"] == "Storm"
            screen = await client.ws_connect("/ws/screen/tv")
            assert (await screen.receive_json(timeout=2))["overlays"] == []
            assert (await client.post("/api/go/storm")).status == 200
            assert (await screen.receive_json(timeout=2))["overlays"] == ["rain"]
            assert (await client.post("/api/go/nope")).status == 400
            assert (await client.put("/api/scenes/..%2Fevil", json={"name": "x"})).status in (400, 404)
            assert (await client.post("/api/stop", headers={"Origin": "https://evil.example"})).status == 403
            assert (await client.get("/screen/nope")).status == 404
            for page in ("/", "/screen/tv"):
                assert (await client.get(page)).status == 200
            assert (await client.delete("/api/scenes/storm")).status == 200
            assert not (config.root / "scenes/storm.json").exists()

    asyncio.run(run())
