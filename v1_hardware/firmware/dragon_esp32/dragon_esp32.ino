// Dragon head controller for an ESP32 (ESP32 Dev Module based boards).
// Replaces both the Bottango Arduino (servos) and the LED Arduino (eyes, flame, smoke pump).
//
// The PC (dragonvoice) streams target positions over USB serial ~50 times per
// second. This sketch only does the safe, dumb part: clamp every servo to its
// calibrated pulse range, limit how fast it may move, cap the pump time, and
// go back to a rest pose if the PC stops talking.
//
// Serial protocol, 115200 baud, one command per line:
//   P <rot> <sm1> <sm2> <jaw> <eyes>   targets, each 0..1000
//                                      servos: 0 = min pulse, 1000 = max pulse; eyes: brightness
//   C <r> <g> <b> <r> <g> <b>          eye colour, then flame colour (0..255 each)
//   S <ms>                             run the smoke pump for <ms> (1..MAX_PUMP_MS)
//   ?                                  identify -> "DRAGON v1" (which dragon this firmware drives)
//
// Requires the ESP32Servo and Adafruit NeoPixel libraries.

#include <ESP32Servo.h>
#include <Adafruit_NeoPixel.h>

// ---------------------------------------------------------------------------
// WIRING: set these to the GPIOs you actually use. The defaults are pins that
// are safe on any ESP32 Dev Module (no boot strapping, not input-only).
// ---------------------------------------------------------------------------
#define PIN_ROT   25  // ROT_MOTOR  - head roll (disc)     (was servo Arduino pin 3)
#define PIN_SM1   26  // SM1        - head differential 1  (was servo Arduino pin 5)
#define PIN_SM2   19  // SM2        - head differential 2  (was servo Arduino pin 6)
#define PIN_JAW   32  // JAW_MOTOR                         (was servo Arduino pin 10)
#define PIN_LEDS  33  // WS2812 data                       (was LED Arduino pin 3)
#define PIN_PUMP  23  // smoke pump relay                  (was LED Arduino pin 4)

#define PUMP_ON   LOW   // the relay was active-low on the LED Arduino
#define PUMP_OFF  HIGH

#define NUM_LEDS        6     // 0..3 = eyes, 4..5 = flame in the mouth
#define NUM_EYE_LEDS    4
#define LED_TYPE        (NEO_GRB + NEO_KHZ800)

#define BAUD_RATE        115200
#define LINK_TIMEOUT_MS  2500   // no command for this long -> rest pose, eyes off
#define MAX_PUMP_MS      1000
#define UPDATE_PERIOD_MS 5
#define LED_PERIOD_MS    20

// The flame lights up with the smoke, as on the old LED Arduino.
#define FLAME_FADE_IN_MS  200
#define FLAME_HOLD_MS     3000  // stays lit this long after the pump stops
#define FLAME_FADE_OUT_MS 500

struct Channel {
  int8_t pin;          // -1 = no servo (the eyes channel)
  uint16_t minUs;      // pulse at target 0     (MinPwm in the Bottango project)
  uint16_t maxUs;      // pulse at target 1000  (MaxPwm in the Bottango project)
  uint16_t restUs;     // pulse at boot and when the PC is silent
  float maxUsPerSec;   // speed limit
  Servo servo;
  float current;
  float target;
};

// Pulse ranges copied from twitch_dragon_v2_autosave4.btngo
Channel channels[] = {
  // pin       min   max   rest  speed
  {PIN_ROT,   1000, 2000, 1500,  2500},  // ROT_MOTOR, home 1500
  {PIN_SM1,    850, 1850, 1350,  4000},  // SM1, home 1350
  {PIN_SM2,   1100, 2050, 1575,  4000},  // SM2, home 1575
  {PIN_JAW,   1100, 1600, 1100,  8000},  // JAW_MOTOR, rest = closed
  {-1,           0, 1000,    0, 20000},  // eye brightness 0..1000, rest = off
};
const int NUM_CHANNELS = sizeof(channels) / sizeof(channels[0]);
const int EYES_CHANNEL = NUM_CHANNELS - 1;

Adafruit_NeoPixel leds(NUM_LEDS, PIN_LEDS, LED_TYPE);
uint8_t eyeColor[3] = {255, 110, 0};
uint8_t flameColor[3] = {255, 60, 0};

char line[64];
uint8_t lineLength = 0;
unsigned long lastCommandMs = 0;
unsigned long lastUpdateMs = 0;
unsigned long lastLedMs = 0;
bool linkAlive = false;

bool pumping = false;
bool hasPumped = false;
unsigned long pumpStartMs = 0;
unsigned long pumpStopMs = 0;   // while pumping: when to stop; afterwards: when it stopped

void setup() {
  digitalWrite(PIN_PUMP, PUMP_OFF);
  pinMode(PIN_PUMP, OUTPUT);
  digitalWrite(PIN_PUMP, PUMP_OFF);

  Serial.begin(BAUD_RATE);

  leds.begin();
  leds.clear();
  leds.show();

  for (int i = 0; i < 4; i++) {
    ESP32PWM::allocateTimer(i);
  }
  for (int i = 0; i < NUM_CHANNELS; i++) {
    Channel &c = channels[i];
    c.current = c.restUs;
    c.target = c.restUs;
    if (c.pin >= 0) {
      c.servo.setPeriodHertz(50);
      c.servo.attach(c.pin, 500, 2500);
      c.servo.writeMicroseconds(c.restUs);
    }
  }
  lastUpdateMs = millis();
  Serial.println("DRAGON v1");
}

void goToRest() {
  for (int i = 0; i < NUM_CHANNELS; i++) {
    channels[i].target = channels[i].restUs;
  }
}

// Reads `count` integers from `cursor`; false if there are not enough.
bool readNumbers(char *cursor, long *values, int count) {
  for (int i = 0; i < count; i++) {
    char *end;
    values[i] = strtol(cursor, &end, 10);
    if (end == cursor) {
      return false;
    }
    cursor = end;
  }
  return true;
}

void handleLine(char *text) {
  long values[6];
  switch (text[0]) {
    case '?':
      Serial.println("DRAGON v1");
      return;
    case 'P':
      if (!readNumbers(text + 1, values, NUM_CHANNELS)) {
        break;
      }
      for (int i = 0; i < NUM_CHANNELS; i++) {
        Channel &c = channels[i];
        long v = constrain(values[i], 0L, 1000L);
        c.target = c.minUs + (float)(c.maxUs - c.minUs) * v / 1000.0f;
      }
      lastCommandMs = millis();
      linkAlive = true;
      return;
    case 'C':
      if (!readNumbers(text + 1, values, 6)) {
        break;
      }
      for (int i = 0; i < 3; i++) {
        eyeColor[i] = constrain(values[i], 0L, 255L);
        flameColor[i] = constrain(values[i + 3], 0L, 255L);
      }
      return;
    case 'S':
      if (!readNumbers(text + 1, values, 1)) {
        break;
      }
      pumpStartMs = millis();
      pumpStopMs = pumpStartMs + constrain(values[0], 1L, (long)MAX_PUMP_MS);
      pumping = true;
      hasPumped = true;
      digitalWrite(PIN_PUMP, PUMP_ON);
      return;
  }
  Serial.println("ERR bad command");
}

void readSerial() {
  while (Serial.available()) {
    char ch = (char)Serial.read();
    if (ch == '\n' || ch == '\r') {
      if (lineLength > 0) {
        line[lineLength] = 0;
        handleLine(line);
        lineLength = 0;
      }
    } else if (lineLength < sizeof(line) - 1) {
      line[lineLength++] = ch;
    } else {
      lineLength = 0;  // overlong garbage, drop it
    }
  }
}

void updateChannels() {
  unsigned long now = millis();
  unsigned long elapsed = now - lastUpdateMs;
  if (elapsed < UPDATE_PERIOD_MS) {
    return;
  }
  lastUpdateMs = now;
  float dt = elapsed / 1000.0f;

  for (int i = 0; i < NUM_CHANNELS; i++) {
    Channel &c = channels[i];
    float maxStep = c.maxUsPerSec * dt;
    float delta = constrain(c.target - c.current, -maxStep, maxStep);
    if (delta != 0) {
      c.current += delta;
      if (c.pin >= 0) {
        c.servo.writeMicroseconds((int)(c.current + 0.5f));
      }
    }
  }
}

void updatePump() {
  // signed difference so it stays correct when millis() wraps
  if (pumping && (long)(millis() - pumpStopMs) >= 0) {
    digitalWrite(PIN_PUMP, PUMP_OFF);
    pumping = false;
    pumpStopMs = millis();
  }
}

float flameLevel() {
  if (!hasPumped) {
    return 0;
  }
  unsigned long now = millis();
  if (pumping) {
    return min(1.0f, (float)(now - pumpStartMs) / FLAME_FADE_IN_MS);
  }
  unsigned long since = now - pumpStopMs;
  if (since < FLAME_HOLD_MS) {
    return 1;
  }
  if (since < FLAME_HOLD_MS + FLAME_FADE_OUT_MS) {
    return 1.0f - (float)(since - FLAME_HOLD_MS) / FLAME_FADE_OUT_MS;
  }
  hasPumped = false;
  return 0;
}

void updateLeds() {
  unsigned long now = millis();
  if (now - lastLedMs < LED_PERIOD_MS) {
    return;
  }
  lastLedMs = now;

  float eyes = channels[EYES_CHANNEL].current / 1000.0f;
  float flame = flameLevel();
  for (int i = 0; i < NUM_LEDS; i++) {
    bool isEye = i < NUM_EYE_LEDS;
    const uint8_t *color = isEye ? eyeColor : flameColor;
    float level = isEye ? eyes : flame;
    leds.setPixelColor(i, (uint8_t)(color[0] * level), (uint8_t)(color[1] * level), (uint8_t)(color[2] * level));
  }
  leds.show();
}

void loop() {
  readSerial();
  if (linkAlive && millis() - lastCommandMs > LINK_TIMEOUT_MS) {
    linkAlive = false;
    goToRest();
  }
  updateChannels();
  updatePump();
  updateLeds();
}
