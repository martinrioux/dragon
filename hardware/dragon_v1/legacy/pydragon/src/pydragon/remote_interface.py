
from pydragon.config import GlobalConfig
import string
import time
import random
import queue
from paho.mqtt import client as mqtt_client
import logging


CONNECTION_TIMEOUT = 5


def gen_client_id():
    """Generate a random client id for MQTT."""
    char_list = string.ascii_lowercase
    char_list += string.digits
    c_id = (
        f"{str(int(time.time() * 1000))[-4:]}"
        f"{''.join(random.choice(char_list) for i in range(4))}"
    )
    return c_id


class SHInterface:
    def __init__(self):
        self.msg_queue = queue.Queue()
        self.connected = False

        self.mqtt = mqtt_client.Client(client_id=gen_client_id())
        self.mqtt.username_pw_set(GlobalConfig.MQTT_USER, GlobalConfig.MQTT_PASSWORD)
        self.mqtt.on_connect = self._on_connect
        self.mqtt.on_message = self._on_message
        self.mqtt.connect_async(GlobalConfig.MQTT_HOST, GlobalConfig.MQTT_PORT)
        self.mqtt.loop_start()
        # Validate connection
        timer = time.time()
        while not self.connected:
            time.sleep(0.1)
            if time.time() - timer >= CONNECTION_TIMEOUT:
                log = f"Could not connect to mqtt server at '{GlobalConfig.MQTT_USER}:{GlobalConfig.MQTT_PASSWORD}'"
                logging.log(logging.ERROR, log)
                raise Exception(log)

        logging.log(logging.DEBUG, "Connected to MQTT server")
        self.mqtt.subscribe("onstarttuca/dragon/#", qos=0)
        nbr = 5
        leds = bytearray([0 for i in range(0, nbr*3)])
        while True:
            for color in range(0,3):
                for led in range(0,nbr):
                    leds[led*3 + 0] = 0
                    leds[led*3 + 1] = 0
                    leds[led*3 + 2] = 0
                    leds[led*3 + color] = 255
                    print(leds)
                    self.mqtt.publish("onstarttuca/dragon/set/leds", leds, qos=0)
                    time.sleep(0.1)


    def _on_message(self, client, userdata, message):
        self.msg_queue.put(message)

    def _on_connect(self, client, userdata, flags, rc):
        # pylint: disable=invalid-name, unused-argument
        self.connected = True