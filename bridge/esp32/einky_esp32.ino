// Einky ESP-32 receiver: HTTP POST /frame -> Waveshare 7.5" (800x480) B/W.
//
// Libraries (Arduino Library Manager):
//   - GxEPD2 (by Jean-Marc Zingg)
//   - ESP Async WebServer (by ESP32Async)
//   - Async TCP (by ESP32Async)
//
// Wiring (default; adjust to your board):
//   EPD PWR  -> GPIO 13  (active HIGH; Waveshare HAT gates panel power off this)
//   EPD BUSY -> GPIO 4
//   EPD RST  -> GPIO 16
//   EPD DC   -> GPIO 17
//   EPD CS   -> GPIO 5
//   EPD CLK  -> GPIO 18
//   EPD DIN  -> GPIO 23
//   EPD GND  -> GND
//   EPD VCC  -> 3V3

#include <WiFi.h>
#include <ESPAsyncWebServer.h>
#include <GxEPD2_BW.h>

static const char* WIFI_SSID = "rpi";
static const char* WIFI_PASS = "toulouse";

#define EPD_CS    5
#define EPD_DC   17
#define EPD_RST  16
#define EPD_BUSY  4
#define EPD_PWR  13

#define BTN_LEFT  25
#define BTN_UP    32
#define BTN_DOWN  33
#define BTN_RIGHT 26
#define BTN_ENTER 12  // strapping pin: must read LOW at boot. Button-to-GND wiring satisfies this.
#define BTN_ESC   14

// 7.5" V2 (T7): GxEPD2_750_T7. For older V1 use GxEPD2_750.
GxEPD2_BW<GxEPD2_750_T7, GxEPD2_750_T7::HEIGHT / 4> display(
    GxEPD2_750_T7(EPD_CS, EPD_DC, EPD_RST, EPD_BUSY));

static const size_t FRAME_BYTES = 800UL * 480UL / 8UL;  // 48000
static uint8_t frame[FRAME_BYTES];  // reused for full and partial payloads
static volatile size_t received = 0;
static volatile size_t expected_bytes = 0;
static volatile bool frame_complete = false;
static volatile bool pending = false;
static volatile bool partial_mode = false;
static volatile uint16_t region_x = 0, region_y = 0, region_w = 0, region_h = 0;

AsyncWebServer server(80);

struct Button {
  uint8_t pin;
  const char* name;
  bool stable;
  bool lastReading;
  uint32_t lastChange;
};
static Button buttons[] = {
    {BTN_LEFT,  "left",  HIGH, HIGH, 0},
    {BTN_UP,    "up",    HIGH, HIGH, 0},
    {BTN_DOWN,  "down",  HIGH, HIGH, 0},
    {BTN_RIGHT, "right", HIGH, HIGH, 0},
    {BTN_ENTER, "enter", HIGH, HIGH, 0},
    {BTN_ESC,   "esc",   HIGH, HIGH, 0},
};
static const uint32_t DEBOUNCE_MS = 30;

static portMUX_TYPE eventMux = portMUX_INITIALIZER_UNLOCKED;
static String pendingEvents;

void pushEvent(const char* name) {
  portENTER_CRITICAL(&eventMux);
  pendingEvents += name;
  pendingEvents += '\n';
  portEXIT_CRITICAL(&eventMux);
}

String drainEvents() {
  String out;
  portENTER_CRITICAL(&eventMux);
  out = pendingEvents;
  pendingEvents = "";
  portEXIT_CRITICAL(&eventMux);
  return out;
}

void scanButtons() {
  uint32_t now = millis();
  for (auto& b : buttons) {
    bool reading = digitalRead(b.pin);
    if (reading != b.lastReading) {
      b.lastChange = now;
      b.lastReading = reading;
    }
    if ((now - b.lastChange) >= DEBOUNCE_MS && reading != b.stable) {
      b.stable = reading;
      if (reading == LOW) {
        Serial.printf("btn: %s\n", b.name);
        pushEvent(b.name);
      }
    }
  }
}

void renderFrame() {
  Serial.printf("render: start, BUSY=%d\n", digitalRead(EPD_BUSY));
  uint32_t t0 = millis();
  display.setFullWindow();
  display.firstPage();
  do {
    display.fillScreen(GxEPD_WHITE);
    display.drawBitmap(0, 0, frame, 800, 480, GxEPD_BLACK);
  } while (display.nextPage());
  Serial.printf("render: done in %lu ms, BUSY=%d\n",
                (unsigned long)(millis() - t0), digitalRead(EPD_BUSY));
}

void renderPartial() {
  Serial.printf("partial: x=%u y=%u w=%u h=%u (%uB)\n",
                region_x, region_y, region_w, region_h,
                (unsigned)((uint32_t)region_w * region_h / 8));
  uint32_t t0 = millis();
  display.setPartialWindow(region_x, region_y, region_w, region_h);
  display.firstPage();
  do {
    display.fillScreen(GxEPD_WHITE);
    display.drawBitmap(region_x, region_y, frame, region_w, region_h, GxEPD_BLACK);
  } while (display.nextPage());
  Serial.printf("partial: done in %lu ms\n", (unsigned long)(millis() - t0));
}

// Self-test pattern: bypasses HTTP/buffer path entirely.
// If you don't see this, the panel/wiring/driver is the problem.
void renderTestPattern() {
  Serial.println("test pattern: start");
  display.setFullWindow();
  display.firstPage();
  do {
    display.fillScreen(GxEPD_WHITE);
    display.fillRect(0, 0, 400, 240, GxEPD_BLACK);
    display.fillRect(400, 240, 400, 240, GxEPD_BLACK);
  } while (display.nextPage());
  Serial.println("test pattern: done");
}

void setup() {
  Serial.begin(115200);
  delay(200);
  Serial.println("\n== einky boot ==");

  // Drive PWR HIGH BEFORE display.init so the panel rail is live during reset.
  pinMode(EPD_PWR, OUTPUT);
  digitalWrite(EPD_PWR, HIGH);
  delay(100);
  Serial.println("PWR HIGH");

  pinMode(EPD_BUSY, INPUT);
  Serial.printf("BUSY at boot = %d (expect 0 = idle/HIGH on some panels)\n",
                digitalRead(EPD_BUSY));

  for (auto& b : buttons) {
    pinMode(b.pin, INPUT_PULLUP);
    b.lastReading = digitalRead(b.pin);
    b.stable = b.lastReading;
  }
  Serial.println("buttons: configured INPUT_PULLUP");

  display.init(115200, true, 2, false);
  Serial.println("display.init ok");

  // Draw test pattern BEFORE WiFi so we know the panel works first.
  renderTestPattern();

  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("WiFi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(250);
    Serial.print(".");
  }
  Serial.println();
  Serial.print("IP: ");
  Serial.println(WiFi.localIP());

  server.on(
      "/frame", HTTP_POST,
      [](AsyncWebServerRequest* req) {
        Serial.printf("POST /frame: complete=%d received=%u\n",
                      (int)frame_complete, (unsigned)received);
        if (!frame_complete) {
          req->send(400, "text/plain", "incomplete");
          return;
        }
        frame_complete = false;
        pending = true;
        req->send(200, "text/plain", "ok");
      },
      nullptr,
      [](AsyncWebServerRequest* req, uint8_t* data, size_t len,
         size_t index, size_t total) {
        if (index == 0) {
          Serial.printf("body start: total=%u\n", (unsigned)total);
          received = 0;
          frame_complete = false;
          partial_mode = false;
          expected_bytes = FRAME_BYTES;
          if (total != FRAME_BYTES) {
            Serial.printf("  reject: bad total %u (expected %u)\n",
                          (unsigned)total, (unsigned)FRAME_BYTES);
            expected_bytes = 0;
            return;
          }
        }
        if (expected_bytes == 0) return;
        if (index + len > FRAME_BYTES) return;
        memcpy(frame + index, data, len);
        received = index + len;
        if (received == FRAME_BYTES) {
          frame_complete = true;
          Serial.println("body: 48000B received");
        }
      });

  server.on(
      "/partial", HTTP_POST,
      [](AsyncWebServerRequest* req) {
        Serial.printf("POST /partial: complete=%d received=%u\n",
                      (int)frame_complete, (unsigned)received);
        if (!frame_complete) {
          req->send(400, "text/plain", "incomplete");
          return;
        }
        frame_complete = false;
        pending = true;
        req->send(200, "text/plain", "ok");
      },
      nullptr,
      [](AsyncWebServerRequest* req, uint8_t* data, size_t len,
         size_t index, size_t total) {
        if (index == 0) {
          received = 0;
          frame_complete = false;
          partial_mode = false;
          expected_bytes = 0;
          const AsyncWebHeader* h = req->getHeader("X-Region");
          if (!h) {
            Serial.println("partial: missing X-Region");
            return;
          }
          int x, y, w, hgt;
          if (sscanf(h->value().c_str(), "%d,%d,%d,%d", &x, &y, &w, &hgt) != 4) {
            Serial.printf("partial: bad X-Region: %s\n", h->value().c_str());
            return;
          }
          if (x < 0 || y < 0 || w <= 0 || hgt <= 0 ||
              x + w > 800 || y + hgt > 480 ||
              (x % 8) != 0 || (w % 8) != 0) {
            Serial.printf("partial: bad region %d,%d,%d,%d\n", x, y, w, hgt);
            return;
          }
          size_t need = (size_t)w * hgt / 8;
          if (total != need || need > FRAME_BYTES) {
            Serial.printf("partial: size mismatch total=%u expected=%u\n",
                          (unsigned)total, (unsigned)need);
            return;
          }
          region_x = x; region_y = y; region_w = w; region_h = hgt;
          partial_mode = true;
          expected_bytes = need;
          Serial.printf("partial body start: %d,%d,%d,%d (%uB)\n",
                        x, y, w, hgt, (unsigned)need);
        }
        if (expected_bytes == 0) return;
        if (index + len > expected_bytes) return;
        memcpy(frame + index, data, len);
        received = index + len;
        if (received == expected_bytes) {
          frame_complete = true;
          Serial.printf("partial body: %uB received\n", (unsigned)received);
        }
      });

  // Manual trigger: GET /test -> re-draw the boot test pattern.
  server.on("/test", HTTP_GET, [](AsyncWebServerRequest* req) {
    req->send(200, "text/plain", "ok");
    renderTestPattern();
  });

  // Drain queued button events. One name per line, "" if nothing pending.
  server.on("/input", HTTP_GET, [](AsyncWebServerRequest* req) {
    req->send(200, "text/plain", drainEvents());
  });

  server.begin();
  Serial.println("server up");
}

void loop() {
  scanButtons();
  if (pending) {
    pending = false;
    if (partial_mode) renderPartial();
    else renderFrame();
  }
  delay(5);
}
