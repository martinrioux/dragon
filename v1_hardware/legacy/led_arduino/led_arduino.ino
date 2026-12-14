
#include <Wire.h>
#include <FastLED.h>

#define COLOR_ORDER GRB
#define NUM_LEDS  6
#define FASTLED_PIN 3
#define REMOTE_EYE_BRIGHTNESS_PIN 11
#define REMOTE_PUMP_SIGNAL_PIN 2
#define PUMP_RELAY_PIN 4
#define SPARE_RELAY_PIN 5
#define MAX_PUMP_DURATION 1000
#define REMOTE_PUMP_DURATION 20
#define SAMPLES_WANTED 5

CRGB led_target_colors[NUM_LEDS];
CRGB led_colors[NUM_LEDS];
CRGB leds[NUM_LEDS];
long last_debug_transmission = 0;
int debug_transmit_delay_ms = 5000;
unsigned long stop_pump_timer = 0;
unsigned long pump_duration = 0;
int last_remote_pump_pin_state = HIGH;
unsigned long brightness_rolling_average = 0;
unsigned long last_led_update = 0;
unsigned long last_smoke_time = 0;
unsigned long smoke_delay_light_off = 3000;
unsigned long smoke_delay_light_on = 200;
float target_brightness = 0;

uint8_t rx_pos = 0;
char serial_data[255];
char end_seq[] = "done\n";
char current_end_seq[5];
boolean serial_complete = false;


int change_rate(int current_val, int target_val, int max_change) {
  if (current_val == target_val) {
    return 0;
  }
  int change = abs(target_val - current_val);
  int direction = (target_val - current_val) / change;
  if (change > max_change) {
    change = max_change;
  }

  return change * direction;
}

void setup()
{
  memset(serial_data, 0, 255);
  Serial.begin(115200);

	pinMode(FASTLED_PIN, OUTPUT);
	FastLED.addLeds<WS2812, FASTLED_PIN, GRB>(leds, NUM_LEDS);

  for (int i=0; i< NUM_LEDS; i++) {
	  leds[i] = CRGB(0, 0, 0);
  }
  FastLED.show();

  pinMode(REMOTE_EYE_BRIGHTNESS_PIN, INPUT);
  pinMode(REMOTE_PUMP_SIGNAL_PIN, INPUT_PULLUP);
  pinMode(PUMP_RELAY_PIN, OUTPUT);
  digitalWrite(PUMP_RELAY_PIN, HIGH);

}

void check_pump() {
  int set_value = (millis() - stop_pump_timer > pump_duration);
  if (set_value == false) {
    last_smoke_time = millis();
  }
  if (digitalRead(PUMP_RELAY_PIN) != set_value) {
    digitalWrite(PUMP_RELAY_PIN, set_value);
  }
}

void transmit_debug_data() {
    // MQTT transmition of debug data
    if (millis() - last_debug_transmission < debug_transmit_delay_ms) {
      return;
    }
    last_debug_transmission = millis();

    char payload_buff[255] = {0};
    sprintf(payload_buff, "Pump: %d; eye_brightness: %3d\n", digitalRead(PUMP_RELAY_PIN), target_brightness);
    Serial.write(payload_buff);
}

void read_remote_pump_signal() {
  int new_state = digitalRead(REMOTE_PUMP_SIGNAL_PIN);
  if ( new_state == HIGH and last_remote_pump_pin_state == HIGH) {
    return;
  } else if (new_state == LOW and last_remote_pump_pin_state == LOW) {
    return;
  } else if (new_state == LOW and last_remote_pump_pin_state == HIGH) {
    delay(10);
    if (digitalRead(REMOTE_PUMP_SIGNAL_PIN) == HIGH) {
      return;
    }
    last_remote_pump_pin_state = new_state;
    pump_duration = REMOTE_PUMP_DURATION;
    stop_pump_timer = millis();
  } else if (new_state == HIGH and last_remote_pump_pin_state == LOW){
    delay(10);
    if (digitalRead(REMOTE_PUMP_SIGNAL_PIN) == LOW) {
      return;
    }
    last_remote_pump_pin_state = new_state;
  }
}

void change_color() {
  for (int i=0; i<NUM_LEDS; i++) {
    led_colors[i].r += change_rate(led_colors[i].r, led_target_colors[i].r, 1);
    led_colors[i].g += change_rate(led_colors[i].g, led_target_colors[i].g, 1);
    led_colors[i].b += change_rate(led_colors[i].b, led_target_colors[i].b, 1);
  }
}

void read_remote_eye_brightness() {
  unsigned long high = pulseIn(REMOTE_EYE_BRIGHTNESS_PIN, HIGH, 4000);
  if (high == 0) return;

  if (high > 2000) high = 2000;
  if (high < 1000) high = 1000;

  brightness_rolling_average = brightness_rolling_average + high - (brightness_rolling_average / SAMPLES_WANTED);


  if (millis() - last_led_update < 15) {
    return;
  }
  last_led_update = millis();

  target_brightness = (float) ((brightness_rolling_average / SAMPLES_WANTED)-1000) / 1000;
	leds[0] = CRGB((int) ((float)led_colors[0].r * target_brightness), (int) ((float)led_colors[0].g * target_brightness), (int) ((float)led_colors[0].b * target_brightness));
	leds[1] = CRGB((int) ((float)led_colors[1].r * target_brightness), (int) ((float)led_colors[1].g * target_brightness), (int) ((float)led_colors[1].b * target_brightness));
	leds[2] = CRGB((int) ((float)led_colors[2].r * target_brightness), (int) ((float)led_colors[2].g * target_brightness), (int) ((float)led_colors[2].b * target_brightness));
	leds[3] = CRGB((int) ((float)led_colors[3].r * target_brightness), (int) ((float)led_colors[3].g * target_brightness), (int) ((float)led_colors[3].b * target_brightness));

  unsigned long done_time = millis() - last_smoke_time;
   if (millis() - stop_pump_timer < smoke_delay_light_on) {
    long delay = millis() - stop_pump_timer;
    float brightness = (float) delay / smoke_delay_light_on;
    leds[4] = CRGB((int) ((float)led_colors[4].r * brightness), (int) ((float)led_colors[4].g * brightness), (int) ((float)led_colors[4].b * brightness));
    leds[5] = CRGB((int) ((float)led_colors[5].r * brightness), (int) ((float)led_colors[5].g * brightness), (int) ((float)led_colors[5].b * brightness));
  } else if (done_time < smoke_delay_light_off) {
    leds[4] = led_colors[4];
    leds[5] = led_colors[5];
  } else if (done_time < smoke_delay_light_off + 500) {
    long delay = 500 - (done_time - smoke_delay_light_off);
    float brightness = (float) delay / 500;
    leds[4] = CRGB((int) ((float)led_colors[4].r * brightness), (int) ((float)led_colors[4].g * brightness), (int) ((float)led_colors[4].b * brightness));
    leds[5] = CRGB((int) ((float)led_colors[5].r * brightness), (int) ((float)led_colors[5].g * brightness), (int) ((float)led_colors[5].b * brightness));
  } else {
    leds[4] = CRGB(0,0,0);
    leds[5] = CRGB(0,0,0);
  }
  FastLED.show();
}

void loop()
{
  check_pump();
  read_remote_pump_signal();
  change_color();
  read_remote_eye_brightness();
  // transmit_debug_data();
  readSerial();
  checkSerialData();

}


void readSerial() {
  while (!serial_complete && Serial.available()) {
    char inChar = (char)Serial.read();
    for (int i=0; i<4; i++) {
      current_end_seq[i] = current_end_seq[i+1];
    }
    current_end_seq[4] = inChar;
    if (memcmp(current_end_seq, end_seq, 5) == 0) {
      serial_complete = true;
      serial_data[--rx_pos] = 0;
      serial_data[--rx_pos] = 0;
      serial_data[--rx_pos] = 0;
      serial_data[--rx_pos] = 0;
      memset(current_end_seq, 0, 5);
    } else {
      serial_data[rx_pos++] = inChar;
    }
  }
}

void checkSerialData() {
  //  Serial.print("useSerialData");
  if (serial_complete) {
    processSerialData();
    memset(serial_data, 0, 255);
    rx_pos = 0;
    serial_complete = false;
  }
}


void processSerialData(){
  if (memcmp(serial_data, "LEDS", 4) == 0) {
    if ((rx_pos - 4) / 3 != NUM_LEDS) {
      Serial.print("ERROR: Bad number of led requested (");
      Serial.print((rx_pos - 4) / 3);
      Serial.print("/");
      Serial.print(NUM_LEDS);
      Serial.println(")");
    } else {
      for (uint8_t i=0; i < rx_pos; i+=3) {
        led_target_colors[i/3] = CRGB(serial_data[i+4], serial_data[i+5], serial_data[i+6]);
      }
      Serial.println("OK");
    }
  } else if (memcmp(serial_data, "PUMP", 4) == 0) {
    unsigned long duration = (unsigned long) serial_data[4] << 8;
    duration += (uint8_t) serial_data[5];
    if (duration <= MAX_PUMP_DURATION) {
      pump_duration = duration;
      stop_pump_timer = millis();
      Serial.print("OK, pump for ");
      Serial.println(duration);
    } else {
      Serial.print("ERROR: maximum pump value exceeded: ");
      Serial.println(duration);
    }
  } else {
    Serial.print("ERROR: ");
    Serial.println(serial_data);
  }
}