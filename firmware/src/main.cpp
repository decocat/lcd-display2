// Serial -> HD44780 bridge for a D1 Mini and a PCF8574 (I2C) 16x2 LCD.
//
// Everything about layout and icons lives on the PC. Each byte received is
// written to the LCD as character data, except:
//
//   0x10 n  send n as a raw HD44780 instruction (cursor, CGRAM address, ...)
//   0x11    backlight off
//   0x12    backlight on
//   0x13    re-initialise the LCD without clearing it
//   0x14    sync: answered with 0x06 once everything before it is on the LCD
//
// 'R' is sent after boot, so the PC knows it has to repaint.

#include <Arduino.h>
#include <Wire.h>

constexpr uint8_t LCD_ADDR = 0x27;  // some backpacks use 0x3F
constexpr uint8_t PIN_SDA = 4;      // D2
constexpr uint8_t PIN_SCL = 5;      // D1
constexpr uint32_t STALE_MS = 5000; // PC silent this long: backlight off

enum : uint8_t { CMD_INSN = 0x10, CMD_DARK, CMD_LIGHT, CMD_INIT, CMD_SYNC };
enum : uint8_t { RS = 0x01, EN = 0x04, BACKLIGHT = 0x08 }; // PCF8574 pins

static uint8_t light = 0;

static void expander(uint8_t bits) {
  Wire.beginTransmission(LCD_ADDR);
  Wire.write(bits | light);
  Wire.endTransmission();
}

static void nibble(uint8_t high) {
  expander(high);
  expander(high | EN);
  expander(high);
}

// One byte in 4-bit mode, as a single I2C transaction.
static void lcdWrite(uint8_t value, uint8_t rs) {
  const uint8_t hi = (value & 0xF0) | rs | light;
  const uint8_t lo = (value << 4) | rs | light;
  const uint8_t seq[] = {hi, uint8_t(hi | EN), hi, uint8_t(lo | EN), lo};
  Wire.beginTransmission(LCD_ADDR);
  Wire.write(seq, sizeof seq);
  Wire.endTransmission();
}

static void instruction(uint8_t value) {
  lcdWrite(value, 0);
  if (value < 4) delay(2); // clear and home are slow
}

// Works from any state, including after a glitch lost the nibble order.
static void lcdInit() {
  nibble(0x30);
  delay(5);
  nibble(0x30);
  delayMicroseconds(150);
  nibble(0x30);
  nibble(0x20);
  instruction(0x28); // 4-bit, 2 lines, 5x8
  instruction(0x0C); // display on, no cursor
  instruction(0x06); // move right after each character
}

void setup() {
  Serial.begin(115200);
  Wire.begin(PIN_SDA, PIN_SCL);
  Wire.setClock(100000); // the PCF8574 is not rated for more
  delay(50);
  lcdInit();
  instruction(0x01);
  Serial.write('R');
}

void loop() {
  static uint32_t lastByte = 0;
  static bool wantLight = false;
  static bool isArgument = false;

  const int c = Serial.read();
  if (c < 0) {
    if (light && millis() - lastByte > STALE_MS) {
      light = 0;
      expander(0);
    }
    delay(1);
    return;
  }
  lastByte = millis();

  if (isArgument) {
    isArgument = false;
    instruction(c);
    return;
  }
  switch (c) {
    case CMD_INSN:  isArgument = true; break;
    case CMD_DARK:  wantLight = false; break;
    case CMD_LIGHT: wantLight = true; break;
    case CMD_INIT:  lcdInit(); break;
    case CMD_SYNC:
      // Also re-asserts the backlight, in case the expander lost it.
      light = wantLight ? BACKLIGHT : 0;
      expander(0);
      Serial.write(0x06);
      break;
    default: lcdWrite(c, RS);
  }
}
