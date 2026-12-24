
from pydragon.softhard_interface import SHInterface
from pydragon.dragon_sound import dragonSound


class DragonController:
    def __init__(self, port):
        self.sh_interface = None
        self.port = port

        self._start()

    def set_eyes_color(self, R, G, B, brightness=1):
        R *= brightness
        G *= brightness
        B *= brightness
        self.sh_interface.left_eye_1.R = R
        self.sh_interface.left_eye_1.G = G
        self.sh_interface.left_eye_1.B = B
        self.sh_interface.left_eye_2.R = R
        self.sh_interface.left_eye_2.G = G
        self.sh_interface.left_eye_2.B = B
        self.sh_interface.right_eye_1.R = R
        self.sh_interface.right_eye_1.G = G
        self.sh_interface.right_eye_1.B = B
        self.sh_interface.right_eye_2.R = R
        self.sh_interface.right_eye_2.G = G
        self.sh_interface.right_eye_2.B = B
        self.sh_interface.update_leds()

    def smoke(self, time):
        self.sh_interface.smoke(time)

    def set_flame_color(self, R, G, B, brightness=1):
        R *= brightness
        G *= brightness
        B *= brightness
        self.sh_interface.flame_color_1.R = R
        self.sh_interface.flame_color_1.G = G
        self.sh_interface.flame_color_1.B = B
        self.sh_interface.flame_color_2.R = R
        self.sh_interface.flame_color_2.G = G
        self.sh_interface.flame_color_2.B = B
        self.sh_interface.update_leds()

    def _start(self):
        self.sound = dragonSound()
        self.sh_interface = SHInterface(self.port)
