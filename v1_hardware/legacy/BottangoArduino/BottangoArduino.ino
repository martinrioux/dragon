#include "src/BottangoCore.h"
#include "src/BasicCommands.h"

int smoke_pin = 12;

unsigned long smoke_timer;
unsigned long smoke_time = 100;

void setup()
{
  BottangoCore::bottangoSetup();
  smoke_timer = 0;
  pinMode(smoke_pin, OUTPUT);
  digitalWrite(smoke_pin, HIGH);
}

void loop()
{
  BottangoCore::bottangoLoop();
  if (millis() - smoke_timer > smoke_time) {
    digitalWrite(smoke_pin, HIGH);
  }
}
