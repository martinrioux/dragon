
import struct
import serial
import logging
import atexit


def map_value(value, leftMin, leftMax, rightMin, rightMax):
    # Figure out how 'wide' each range is
    leftSpan = leftMax - leftMin
    rightSpan = rightMax - rightMin

    # Convert the left range into a 0-1 range (float)
    valueScaled = float(value - leftMin) / float(leftSpan)

    # Convert the 0-1 range into a value in the right range.
    return rightMin + (valueScaled * rightSpan)


def coerce_range(value, min, max):
    if value < min:
        return min
    if value > max:
        return max
    return value


class LED:
    def __init__(self, R, G, B):
        self.R = R
        self.G = G
        self.B = B


class SHInterface:
    def __init__(self, port):
        self.port = port
        self.left_eye_1 = LED(0, 0, 0)
        self.left_eye_2 = LED(0, 0, 0)
        self.right_eye_1 = LED(0, 0, 0)
        self.right_eye_2 = LED(0, 0, 0)
        self.flame_color_1 = LED(0, 0, 0)
        self.flame_color_2 = LED(0, 0, 0)
        self.all_leds = [self.left_eye_1, self.left_eye_2, self.right_eye_1, self.right_eye_2, self.flame_color_1, self.flame_color_2]

        self.last_servos_payload = b''
        self.last_leds_payload = b''

        try:
            self.serial = serial.Serial(port=self.port, baudrate=115200, timeout=5)
        except serial.SerialException:
            logging.log(logging.DEBUG, f"Cannot open serial port {self.port}")
            raise

        atexit.register(self.close)

    def close(self):
        try:
            self.serial.close()
        except:
            pass

    def send_command(self, cmd):
        cmd += b'done\n'
        retries = 0
        for i in range(0, 3):
            self.serial.write(cmd)
            try:
                rx = self.serial.readline()
                if rx == b'':
                    logging.info(f"No return on command {cmd}")
                if b'OK' in rx:
                    logging.info(f"{cmd} -> {rx}")
                    return
                if b'ERROR' in rx:
                    logging.error(f"{cmd} -> {rx}")
                    return
            except TimeoutError:
                logging.error(f"No return on command {cmd}")

    def smoke(self, duration_ms):
        if duration_ms == 0:
            return
        duration_ms = int(coerce_range(duration_ms, 0, 1000))

        cmd = struct.pack(">4sH", b'PUMP', duration_ms)
        self.send_command(cmd)

    def update_leds(self):
        payload = bytearray()
        payload += struct.pack(">4s", b'LEDS')
        for led in self.all_leds:
            led: LED = led
            payload += struct.pack("<BBB", led.R, led.G, led.B)
        if self.last_leds_payload == payload:
            return
        self.last_leds_payload = payload.copy()
        self.send_command(payload)