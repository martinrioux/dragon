#!/usr/bin/env python3
"""Dragon v1 simulator: a stand-in for the ESP32 that draws the dragon instead of moving it.

It listens on a TCP port and speaks exactly the serial protocol of hardware/dragon_v1/firmware/dragon_esp32/dragon_esp32.ino, with the
same pulse ranges, speed limits, link timeout, pump cap and flame fade. Point dragonvoice at it:

    python dragon_sim.py                 # opens the window, waits on localhost:7777
    dragon --sim run                     # or: [rig] port = "socket://localhost:7777"

Only needs pygame and numpy (both already installed with dragonvoice).
Mouse: drag to orbit, wheel to zoom. Keys: F front, S side, R reset view, D demo, Esc quit.
"""

from __future__ import annotations

import argparse
import math
import os
import random
import socket
import sys
import time

import numpy as np

# ---------------------------------------------------------------------------
# Firmware emulation. Keep in sync with hardware/dragon_v1/firmware/dragon_esp32/dragon_esp32.ino.
# ---------------------------------------------------------------------------
#            min    max  rest  speed (µs/s)
CHANNELS = [
    ("ROT", 1000, 2000, 1500, 2500),
    ("SM1", 850, 1850, 1350, 4000),
    ("SM2", 1100, 2050, 1575, 4000),
    ("JAW", 1100, 1600, 1100, 8000),
    ("EYES", 0, 1000, 0, 20000),
]
LINK_TIMEOUT_S = 2.5
MAX_PUMP_MS = 1000
FLAME_FADE_IN_S, FLAME_HOLD_S, FLAME_FADE_OUT_S = 0.2, 3.0, 0.5

# Joint ranges from hardware/dragon_v1/bottango/twitch_dragon_v2_autosave4.btngo (degrees at full travel)
# The head sticks out of a vertical back plate: ROT_MOTOR turns a disc that rolls the whole
# head; SM1/SM2 tilt it up/down (opposite) and turn it left/right (together).
ROLL_DEG = 45      # ROT_JOINT -45..45
PITCH_DEG = 20     # H_JOINT -20..20
YAW_DEG = 40       # V_JOINT -40..40
JAW_DEG = 17       # JAW_JOINT 7.1..-10


class Firmware:
    def __init__(self) -> None:
        self.current = [float(c[3]) for c in CHANNELS]
        self.target = list(self.current)
        self.eye_rgb = (255, 110, 0)
        self.flame_rgb = (255, 60, 0)
        self.last_command = 0.0
        self.link_alive = False
        self.pumping = False
        self.pump_start = self.pump_stop = -1e9
        self.has_pumped = False
        self.frames = 0

    def handle(self, line: str, now: float) -> str | None:
        words = line.split()
        if not words:
            return None
        try:
            if words[0] == "?":
                return "DRAGON v1"
            if words[0] == "P":
                values = [int(w) for w in words[1 : 1 + len(CHANNELS)]]
                if len(values) != len(CHANNELS):
                    raise ValueError
                for i, (_, low, high, _, _) in enumerate(CHANNELS):
                    self.target[i] = low + (high - low) * max(0, min(1000, values[i])) / 1000
                self.last_command = now
                self.link_alive = True
                self.frames += 1
                return None
            if words[0] == "C":
                values = [max(0, min(255, int(w))) for w in words[1:7]]
                if len(values) != 6:
                    raise ValueError
                self.eye_rgb, self.flame_rgb = tuple(values[:3]), tuple(values[3:])
                return None
            if words[0] == "S":
                duration = max(1, min(MAX_PUMP_MS, int(words[1]))) / 1000
                self.pump_start, self.pump_stop = now, now + duration
                self.pumping = self.has_pumped = True
                return None
        except (ValueError, IndexError):
            pass
        return "ERR bad command"

    def update(self, now: float, dt: float) -> None:
        if self.link_alive and now - self.last_command > LINK_TIMEOUT_S:
            self.link_alive = False
            self.target = [float(c[3]) for c in CHANNELS]
        for i, (_, _, _, _, speed) in enumerate(CHANNELS):
            step = speed * dt
            self.current[i] += max(-step, min(step, self.target[i] - self.current[i]))
        if self.pumping and now >= self.pump_stop:
            self.pumping = False

    def fraction(self, i: int) -> float:
        _, low, high, _, _ = CHANNELS[i]
        return (self.current[i] - low) / (high - low)

    def flame_level(self, now: float) -> float:
        if not self.has_pumped:
            return 0.0
        if self.pumping:
            return min(1.0, (now - self.pump_start) / FLAME_FADE_IN_S)
        since = now - self.pump_stop
        if since < FLAME_HOLD_S:
            return 1.0
        if since < FLAME_HOLD_S + FLAME_FADE_OUT_S:
            return 1.0 - (since - FLAME_HOLD_S) / FLAME_FADE_OUT_S
        self.has_pumped = False
        return 0.0

    def joints(self) -> tuple[float, float, float, float]:
        """Servo positions -> joint angles in radians (yaw, pitch, roll, jaw)."""
        sm1, sm2 = self.fraction(1), self.fraction(2)
        # SM1/SM2 are a differential pair: up = (0, 1), down = (1, 0), left = (0, 0), right = (1, 1)
        pitch = max(-1.0, min(1.0, sm2 - sm1))
        yaw = max(-1.0, min(1.0, sm1 + sm2 - 1))
        return (
            math.radians(YAW_DEG) * yaw,
            math.radians(PITCH_DEG) * pitch,
            math.radians(ROLL_DEG) * (2 * self.fraction(0) - 1),
            math.radians(JAW_DEG) * self.fraction(3),
        )


class Link:
    """TCP server standing in for the USB serial port. A new connection replaces the old one."""

    def __init__(self, host: str, port: int):
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind((host, port))
        self.server.listen(1)
        self.server.setblocking(False)
        self.client: socket.socket | None = None
        self.peer = ""
        self.buffer = b""

    def poll(self, firmware: Firmware, now: float) -> None:
        try:
            client, address = self.server.accept()
            if self.client:
                self.client.close()
            client.setblocking(False)
            self.client, self.peer, self.buffer = client, f"{address[0]}:{address[1]}", b""
        except BlockingIOError:
            pass
        if not self.client:
            return
        try:
            data = self.client.recv(65536)
            if not data:
                raise ConnectionResetError
        except BlockingIOError:
            return
        except OSError:
            self.client.close()
            self.client = None
            return
        self.buffer += data
        *lines, self.buffer = self.buffer.replace(b"\r", b"\n").split(b"\n")
        for line in lines:
            reply = firmware.handle(line.decode(errors="replace"), now)
            if reply:
                try:
                    self.client.sendall(reply.encode() + b"\r\n")
                except OSError:
                    pass


# ---------------------------------------------------------------------------
# A tiny flat-shaded 3D renderer (painter's algorithm)
# ---------------------------------------------------------------------------


def rot_x(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0, 0], [0, c, -s, 0], [0, s, c, 0], [0, 0, 0, 1]])


def rot_y(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s, 0], [0, 1, 0, 0], [-s, 0, c, 0], [0, 0, 0, 1]])


def rot_z(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0, 0], [s, c, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]])


def translate(x: float, y: float, z: float) -> np.ndarray:
    m = np.eye(4)
    m[:3, 3] = (x, y, z)
    return m


class Mesh:
    def __init__(self, vertices, faces, color, group: str, emissive: str = ""):
        self.vertices = np.c_[np.array(vertices, dtype=float), np.ones(len(vertices))]
        center = self.vertices[:, :3].mean(axis=0)
        self.faces = []
        for face in faces:  # orient every face outwards so back faces can be culled
            points = self.vertices[face, :3]
            normal = np.cross(points[1] - points[0], points[2] - points[0])
            if np.dot(normal, points.mean(axis=0) - center) < 0:
                face = face[::-1]
            self.faces.append(face)
        self.color = np.array(color, dtype=float)
        self.group = group
        self.emissive = emissive  # "", "eyes" or "flame": colour comes from the LEDs


def frustum(back_z, front_z, w0, h0, w1, h1, y0=0.0, y1=0.0, x=0.0):
    """A box whose back and front faces can differ in size (tapered snout, jaw, horns)."""
    vertices = [
        (x - w0 / 2, y0 - h0 / 2, back_z), (x + w0 / 2, y0 - h0 / 2, back_z),
        (x + w0 / 2, y0 + h0 / 2, back_z), (x - w0 / 2, y0 + h0 / 2, back_z),
        (x - w1 / 2, y1 - h1 / 2, front_z), (x + w1 / 2, y1 - h1 / 2, front_z),
        (x + w1 / 2, y1 + h1 / 2, front_z), (x - w1 / 2, y1 + h1 / 2, front_z),
    ]
    faces = [[0, 1, 2, 3], [4, 5, 6, 7], [0, 1, 5, 4], [3, 2, 6, 7], [0, 3, 7, 4], [1, 2, 6, 5]]
    return vertices, faces


def prism(radius, y0, y1, sides=24):
    vertices = []
    for y in (y0, y1):
        for i in range(sides):
            a = 2 * math.pi * i / sides
            vertices.append((radius * math.cos(a), y, radius * math.sin(a)))
    faces = [list(range(sides)), list(range(sides, 2 * sides))]
    faces += [[i, (i + 1) % sides, sides + (i + 1) % sides, sides + i] for i in range(sides)]
    return vertices, faces


def vertical(height, w, d, y0=0.0):
    """Upright box from y0 to y0 + height."""
    vertices, faces = frustum(-d / 2, d / 2, w, height, w, height, y0 + height / 2, y0 + height / 2)
    return vertices, faces


SCALE_GREEN = (70, 140, 80)
DARK_GREEN = (45, 100, 60)
HORN = (220, 210, 180)
AXIS_Y = 0.95      # height of the roll axis
NECK_LEN = 0.6     # from the back plate to the head pivot


def disc_z(radius, z0, z1, y, sides=24):
    """Cylinder along Z (the roll disc)."""
    vertices = [(radius * math.cos(2 * math.pi * i / sides), y + radius * math.sin(2 * math.pi * i / sides), z)
                for z in (z0, z1) for i in range(sides)]
    faces = [list(range(sides)), list(range(sides, 2 * sides))]
    faces += [[i, (i + 1) % sides, sides + (i + 1) % sides, sides + i] for i in range(sides)]
    return vertices, faces
JAW_HINGE = (0.0, -0.13, -0.12)


def build_dragon() -> list[Mesh]:
    meshes = [
        # back plate on a foot
        Mesh(*frustum(-0.5, 0.3, 0.9, 0.06, 0.9, 0.06, -0.03, -0.03), (90, 90, 100), "static"),
        Mesh(*frustum(-0.08, 0.0, 1.1, 1.55, 1.1, 1.55, 0.775, 0.775), (90, 90, 100), "static"),
        # roll disc and neck (ROT_MOTOR)
        Mesh(*disc_z(0.25, 0.0, 0.05, AXIS_Y), (120, 120, 135), "roll"),
        Mesh(*frustum(0.05, NECK_LEN, 0.09, 0.09, 0.09, 0.09, AXIS_Y, AXIS_Y), DARK_GREEN, "roll"),
        # head (skull + upper jaw), pivoting at the top of the neck, nose towards +z
        Mesh(*frustum(-0.25, 0.10, 0.46, 0.42, 0.40, 0.34, 0.02, 0.0), SCALE_GREEN, "head"),
        Mesh(*frustum(0.10, 0.46, 0.38, 0.22, 0.24, 0.13, -0.04, -0.06), SCALE_GREEN, "head"),
        # brow ridges over the eyes
        Mesh(*frustum(0.02, 0.16, 0.10, 0.05, 0.08, 0.04, 0.17, 0.15, x=0.15), DARK_GREEN, "head"),
        Mesh(*frustum(0.02, 0.16, 0.10, 0.05, 0.08, 0.04, 0.17, 0.15, x=-0.15), DARK_GREEN, "head"),
        # horns sweeping back
        Mesh(*frustum(-0.12, -0.55, 0.08, 0.08, 0.015, 0.015, 0.20, 0.38, x=0.14), HORN, "head"),
        Mesh(*frustum(-0.12, -0.55, 0.08, 0.08, 0.015, 0.015, 0.20, 0.38, x=-0.14), HORN, "head"),
        # eyes (lit by the eye LEDs)
        Mesh(*frustum(0.10, 0.16, 0.07, 0.06, 0.06, 0.05, 0.10, 0.10, x=0.19), (0, 0, 0), "head", "eyes"),
        Mesh(*frustum(0.10, 0.16, 0.07, 0.06, 0.06, 0.05, 0.10, 0.10, x=-0.19), (0, 0, 0), "head", "eyes"),
        # nostrils
        Mesh(*frustum(0.44, 0.47, 0.04, 0.03, 0.04, 0.03, -0.02, -0.02, x=0.06), (20, 30, 20), "head"),
        Mesh(*frustum(0.44, 0.47, 0.04, 0.03, 0.04, 0.03, -0.02, -0.02, x=-0.06), (20, 30, 20), "head"),
        # upper teeth
        *[
            Mesh(*frustum(z, z + 0.04, 0.025, 0.05, 0.005, 0.01, -0.145, -0.16, x=x), (240, 240, 225), "head")
            for z in (0.18, 0.30) for x in (-0.10, 0.10)
        ],
        # flame LEDs inside the mouth
        Mesh(*frustum(-0.02, 0.14, 0.16, 0.04, 0.12, 0.03, -0.12, -0.13), (0, 0, 0), "head", "flame"),
        # lower jaw, hinged at the back of the mouth
        Mesh(*frustum(0.0, 0.56, 0.36, 0.09, 0.22, 0.06, -0.03, -0.02), DARK_GREEN, "jaw"),
    ]
    return meshes


class Camera:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.yaw, self.elevation, self.distance = 0.55, 0.22, 2.7

    def basis(self):
        target = np.array([0.0, 0.9, 0.0])
        position = target + self.distance * np.array(
            [math.cos(self.elevation) * math.sin(self.yaw), math.sin(self.elevation), math.cos(self.elevation) * math.cos(self.yaw)]
        )
        forward = target - position
        forward /= np.linalg.norm(forward)
        right = np.cross(forward, [0, 1, 0])
        right /= np.linalg.norm(right)
        up = np.cross(right, forward)
        return position, right, up, forward


LIGHT = np.array([0.45, 0.8, 0.55]) / np.linalg.norm([0.45, 0.8, 0.55])


class Scene:
    def __init__(self, pygame, width: int, height: int):
        self.pg = pygame
        self.width, self.height = width, height
        self.meshes = build_dragon()
        self.camera = Camera()
        self.smoke: list[list] = []  # [x, y, z, vx, vy, vz, age, life]
        self.font = pygame.font.Font(None, 22)
        self.small = pygame.font.Font(None, 18)
        self.glow = pygame.Surface((width, height), pygame.SRCALPHA)

    def transforms(self, firmware: Firmware) -> dict[str, np.ndarray]:
        yaw, pitch, roll, jaw = firmware.joints()
        m_roll = translate(0, AXIS_Y, 0) @ rot_z(-roll) @ translate(0, -AXIS_Y, 0)
        m_head = translate(0, AXIS_Y, 0) @ rot_z(-roll) @ translate(0, 0, NECK_LEN) @ rot_x(-pitch) @ rot_y(yaw)
        m_jaw = m_head @ translate(*JAW_HINGE) @ rot_x(jaw)
        return {"static": np.eye(4), "roll": m_roll, "head": m_head, "jaw": m_jaw}

    def project(self, points: np.ndarray, basis):
        position, right, up, forward = basis
        relative = points - position
        x, y, z = relative @ right, relative @ up, relative @ forward
        focal = 0.9 * min(self.width, self.height)
        cx, cy = self.width * 0.42, self.height * 0.55
        with np.errstate(divide="ignore", invalid="ignore"):
            sx, sy = cx + focal * x / z, cy - focal * y / z
        return np.c_[sx, sy], z

    def update_smoke(self, firmware: Firmware, matrices, now: float, dt: float) -> None:
        if firmware.pumping:
            mouth = (matrices["head"] @ np.array([0, -0.12, 0.5, 1]))[:3]
            forward = matrices["head"][:3, 2]
            for _ in range(2):
                velocity = forward * random.uniform(0.25, 0.5) + np.array([random.uniform(-0.05, 0.05), random.uniform(0.15, 0.3), random.uniform(-0.05, 0.05)])
                self.smoke.append([*mouth, *velocity, 0.0, random.uniform(2.0, 3.5)])
        for puff in self.smoke:
            puff[0] += puff[3] * dt
            puff[1] += puff[4] * dt
            puff[2] += puff[5] * dt
            puff[3] *= 1 - 0.8 * dt
            puff[5] *= 1 - 0.8 * dt
            puff[6] += dt
        self.smoke = [p for p in self.smoke if p[6] < p[7]]

    def draw(self, screen, firmware: Firmware, link: Link, now: float, demo: bool) -> None:
        pg = self.pg
        screen.fill((28, 30, 38))
        basis = self.camera.basis()
        matrices = self.transforms(firmware)

        # floor grid
        for i in range(-6, 7):
            for a, b in (((i * 0.25, -0.06, -1.5), (i * 0.25, -0.06, 1.5)), ((-1.5, -0.06, i * 0.25), (1.5, -0.06, i * 0.25))):
                points, depth = self.project(np.array([a, b]), basis)
                if (depth > 0.1).all():
                    pg.draw.line(screen, (45, 48, 58), points[0], points[1])

        eyes = firmware.fraction(4)
        eye_light = np.array(firmware.eye_rgb) * eyes
        flame_light = np.array(firmware.flame_rgb) * firmware.flame_level(now)
        position = basis[0]

        polygons = []
        glows = []
        for mesh in self.meshes:
            world = (matrices[mesh.group] @ mesh.vertices.T).T[:, :3]
            screen_points, depth = self.project(world, basis)
            for face in mesh.faces:
                if (depth[face] < 0.1).any():
                    continue
                points = world[face]
                normal = np.cross(points[1] - points[0], points[2] - points[0])
                length = np.linalg.norm(normal)
                if length == 0:
                    continue
                normal /= length
                center = points.mean(axis=0)
                if np.dot(normal, position - center) <= 0:
                    continue
                if mesh.emissive:
                    light = eye_light if mesh.emissive == "eyes" else flame_light
                    color = np.clip(np.array([25, 20, 20]) + light, 0, 255)
                    if light.max() > 10:
                        glows.append((center, light))
                else:
                    color = mesh.color * (0.35 + 0.65 * max(0.0, float(np.dot(normal, LIGHT))))
                polygons.append((depth[face].mean(), screen_points[face], color))

        polygons.sort(key=lambda p: -p[0])
        for _, points, color in polygons:
            pg.draw.polygon(screen, color.astype(int), points)
            pg.draw.polygon(screen, (color * 0.6).astype(int), points, 1)

        # LED glow and smoke
        self.glow.fill((0, 0, 0, 0))
        for center, light in glows:
            point, depth = self.project(center[None, :], basis)
            if depth[0] > 0.1:
                radius = max(3, int(0.05 * min(self.width, self.height) / depth[0]))
                for r, alpha in ((radius, 25), (radius * 2 // 3, 45), (radius // 3, 80)):
                    pg.draw.circle(self.glow, (*np.clip(light, 0, 255).astype(int), alpha), point[0], r)
        screen.blit(self.glow, (0, 0), special_flags=pg.BLEND_ADD)
        smoke_surface = pg.Surface((self.width, self.height), pg.SRCALPHA)
        for puff in sorted(self.smoke, key=lambda p: -float(np.dot(np.array(p[:3]) - position, basis[3]))):
            point, depth = self.project(np.array([puff[:3]]), basis)
            if depth[0] > 0.1:
                life = puff[6] / puff[7]
                radius = int((0.03 + 0.12 * life) * 0.9 * min(self.width, self.height) / depth[0])
                pg.draw.circle(smoke_surface, (225, 225, 230, int(70 * (1 - life) ** 1.5)), point[0], max(2, radius))
        screen.blit(smoke_surface, (0, 0))

        self.draw_panel(screen, firmware, link, now, demo)

    def draw_panel(self, screen, firmware: Firmware, link: Link, now: float, demo: bool) -> None:
        pg = self.pg
        x0 = int(self.width * 0.74)
        pg.draw.rect(screen, (22, 23, 30), (x0, 0, self.width - x0, self.height))
        y = 16

        def text(value, color=(220, 220, 230), font=None):
            nonlocal y
            screen.blit((font or self.font).render(value, True, color), (x0 + 14, y))
            y += 22 if font is None else 18

        if demo:
            text("DEMO (press D to stop)", (255, 200, 80))
        elif link.client:
            text(f"connected  {link.peer}", (120, 230, 140))
            text("streaming" if firmware.link_alive else "silent -> rest pose", (180, 180, 190), self.small)
        else:
            sockname = link.server.getsockname()
            text("waiting for dragonvoice", (240, 190, 90))
            text(f"dragon --sim run   ({sockname[0]}:{sockname[1]})", (160, 160, 170), self.small)
        y += 10

        yaw, pitch, roll, jaw = (math.degrees(a) for a in firmware.joints())
        labels = [f"roll {roll:+.0f}°", f"up/down {pitch:+.0f}°", f"left/right {yaw:+.0f}°", f"jaw {jaw:.0f}°", ""]
        width = self.width - x0 - 28
        for i, (name, low, high, rest, _) in enumerate(CHANNELS):
            value = firmware.current[i]
            unit = f"{value:.0f} µs" if name != "EYES" else f"{value / 10:.0f} %"
            text(f"{name:<5} {unit:>8}   {labels[i]}", font=self.small)
            fraction = firmware.fraction(i)
            pg.draw.rect(screen, (50, 52, 64), (x0 + 14, y, width, 8))
            pg.draw.rect(screen, (110, 170, 255), (x0 + 14, y, int(width * fraction), 8))
            target = (firmware.target[i] - low) / (high - low)
            pg.draw.line(screen, (255, 255, 255), (x0 + 14 + int(width * target), y - 2), (x0 + 14 + int(width * target), y + 10))
            y += 18

        y += 6
        for label, rgb, level in (("eyes", firmware.eye_rgb, firmware.fraction(4)), ("flame", firmware.flame_rgb, firmware.flame_level(now))):
            pg.draw.rect(screen, rgb, (x0 + 14, y, 16, 16))
            pg.draw.rect(screen, tuple(int(c * level) for c in rgb), (x0 + 34, y, 16, 16))
            text(f"         {label} colour / lit", font=self.small)
        text(f"pump {'ON' if firmware.pumping else 'off'}", (255, 120, 80) if firmware.pumping else (160, 160, 170), self.small)
        text(f"frames received {firmware.frames}", (130, 130, 140), self.small)

        y = self.height - 60
        for hint in ("drag: orbit   wheel: zoom", "F front  S side  R reset", "D demo   Esc quit"):
            text(hint, (120, 120, 135), self.small)


def demo_frame(firmware: Firmware, now: float, state: dict) -> None:
    """Move by itself, to look at the model without dragonvoice."""
    t = now - state.setdefault("start", now)
    channels = [
        500 + 400 * math.sin(t * 0.5),
        500 - 350 * math.sin(t * 0.8) + 150 * math.sin(t * 0.33),
        500 + 350 * math.sin(t * 0.8) + 150 * math.sin(t * 0.33),
        max(0, 1000 * math.sin(t * 7)) if (t % 6) < 3 else 0,
        600 + 400 * math.sin(t * 0.7),
    ]
    firmware.handle("P " + " ".join(str(int(c)) for c in channels), now)
    if t - state.get("smoke", -10) > 6:
        state["smoke"] = t
        firmware.handle("S 400", now)
        firmware.handle(f"C {random.randint(0, 255)} {random.randint(0, 255)} 0 255 60 0", now)


def main() -> None:
    parser = argparse.ArgumentParser(description="Dragon simulator (stands in for the ESP32).")
    parser.add_argument("--host", default="127.0.0.1", help="use 0.0.0.0 to accept other machines")
    parser.add_argument("--port", type=int, default=7777)
    parser.add_argument("--size", default="1100x700")
    parser.add_argument("--demo", action="store_true", help="move by itself")
    parser.add_argument("--snapshot", metavar="PNG", help="save one frame after --after seconds and quit (no window)")
    parser.add_argument("--after", type=float, default=2.0)
    parser.add_argument("--view", choices=["default", "front", "side"], default="default")
    args = parser.parse_args()

    if args.snapshot:
        os.environ["SDL_VIDEODRIVER"] = "dummy"
    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    os.environ.setdefault("SDL_NO_SIGNAL_HANDLERS", "1")
    import pygame

    width, height = (int(v) for v in args.size.lower().split("x"))
    pygame.display.init()
    pygame.font.init()
    screen = pygame.display.set_mode((width, height), pygame.RESIZABLE)
    pygame.display.set_caption("Dragon simulator")

    try:
        link = Link(args.host, args.port)
    except OSError as error:
        sys.exit(f"cannot listen on {args.host}:{args.port}: {error}")
    print(f"dragon simulator listening on {args.host}:{args.port}  (dragon --sim run)", flush=True)

    firmware = Firmware()
    scene = Scene(pygame, width, height)
    if args.view == "front":
        scene.camera.yaw, scene.camera.elevation = 0.0, 0.1
    elif args.view == "side":
        scene.camera.yaw, scene.camera.elevation = math.pi / 2, 0.1
    clock = pygame.time.Clock()
    demo, demo_state = args.demo, {}
    dragging = False
    started = previous = time.monotonic()

    try:
        while True:
            for event in pygame.event.get():
                if event.type == pygame.QUIT or (event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
                    return
                if event.type == pygame.VIDEORESIZE:
                    screen = pygame.display.set_mode(event.size, pygame.RESIZABLE)
                    scene.width, scene.height = event.size
                    scene.glow = pygame.Surface(event.size, pygame.SRCALPHA)
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    dragging = True
                elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                    dragging = False
                elif event.type == pygame.MOUSEMOTION and dragging:
                    scene.camera.yaw -= event.rel[0] * 0.01
                    scene.camera.elevation = max(-0.3, min(1.3, scene.camera.elevation + event.rel[1] * 0.01))
                elif event.type == pygame.MOUSEWHEEL:
                    scene.camera.distance = max(1.5, min(8.0, scene.camera.distance * (0.9 if event.y > 0 else 1.1)))
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_r:
                        scene.camera.reset()
                    elif event.key == pygame.K_f:
                        scene.camera.yaw, scene.camera.elevation = 0.0, 0.1
                    elif event.key == pygame.K_s:
                        scene.camera.yaw, scene.camera.elevation = math.pi / 2, 0.1
                    elif event.key == pygame.K_d:
                        demo, demo_state = not demo, {}

            now = time.monotonic()
            dt = min(0.1, now - previous)
            previous = now
            link.poll(firmware, now)
            if demo:
                demo_frame(firmware, now, demo_state)
            firmware.update(now, dt)
            scene.update_smoke(firmware, scene.transforms(firmware), now, dt)
            scene.draw(screen, firmware, link, now, demo)
            pygame.display.flip()

            if args.snapshot and now - started >= args.after:
                pygame.image.save(screen, args.snapshot)
                print(f"saved {args.snapshot}", flush=True)
                return
            clock.tick(60)
    except KeyboardInterrupt:
        pass
    finally:
        pygame.quit()


if __name__ == "__main__":
    main()
