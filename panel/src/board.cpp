#include "board.h"

#include <Arduino.h>
#include <Wire.h>
#include <lvgl.h>

#include "esp_lcd_mipi_dsi.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_ops.h"
#include "esp_ldo_regulator.h"
#include "freertos/semphr.h"

// Pins are the same on every hardware version of this board (1.0 to 2.0).
static constexpr int PIN_LCD_RST = 41, PIN_BACKLIGHT = 31;
static constexpr int PIN_TOUCH_RST = 40, PIN_TOUCH_INT = 42, PIN_SDA = 45, PIN_SCL = 46;

static const char *s_error = "";
static esp_lcd_panel_handle_t s_panel;
static void *s_fb[2];
static const uint16_t *s_front;
static SemaphoreHandle_t s_frameDone;
static int s_touchAddr;
static volatile uint32_t s_fakeStart, s_fakeUntil;
static uint32_t s_frames, s_drawMs, s_drawStart;
static int s_fake[4];

const char *boardError() { return s_error; }
int boardTouchAddress() { return s_touchAddr; }
const uint16_t *boardFrontBuffer() { return s_front; }
uint32_t boardFrames() { return s_frames; }
uint32_t boardDrawMs() { return s_drawMs; }

// ---------- screen ----------
struct InitCmd { uint8_t cmd, data, len; uint16_t delayMs; };
// EK79007 start-up sequence from Espressif's esp_lcd_ek79007 driver (2 data lanes).
static const InitCmd INIT[] = {
  {0xB2, 0x10, 1, 0}, {0x80, 0x8B, 1, 0}, {0x81, 0x78, 1, 0}, {0x82, 0x84, 1, 0}, {0x83, 0x88, 1, 0},
  {0x84, 0xA8, 1, 0}, {0x85, 0xE3, 1, 0}, {0x86, 0x88, 1, 0}, {0x11, 0x00, 0, 120},
};

static bool IRAM_ATTR onFrameDone(esp_lcd_panel_handle_t, esp_lcd_dpi_panel_event_data_t *, void *) {
  BaseType_t woken = pdFALSE;
  xSemaphoreGiveFromISR(s_frameDone, &woken);
  return woken == pdTRUE;
}

#define TRY(call, what) do { esp_err_t e = (call); if (e != ESP_OK) { s_error = what; \
  Serial.printf("panel: %s: %s\n", what, esp_err_to_name(e)); return false; } } while (0)

static bool screenBegin() {
  // LDO3 powers the MIPI PHY; LDO4 is the 3.3 V pull-up rail for touch.
  static esp_ldo_channel_handle_t ldo3, ldo4;
  esp_ldo_channel_config_t phy = {};
  phy.chan_id = 3; phy.voltage_mv = 2500;
  TRY(esp_ldo_acquire_channel(&phy, &ldo3), "MIPI power");
  esp_ldo_channel_config_t io33 = {};
  io33.chan_id = 4; io33.voltage_mv = 3300;
  if (esp_ldo_acquire_channel(&io33, &ldo4) != ESP_OK) Serial.println("panel: LDO4 already in use");

  pinMode(PIN_LCD_RST, OUTPUT);
  digitalWrite(PIN_LCD_RST, LOW);
  delay(20);
  digitalWrite(PIN_LCD_RST, HIGH);
  delay(60);

  esp_lcd_dsi_bus_handle_t bus;
  esp_lcd_dsi_bus_config_t busCfg = {};
  busCfg.bus_id = 0;
  busCfg.num_data_lanes = 2;
  busCfg.lane_bit_rate_mbps = 900;
  TRY(esp_lcd_new_dsi_bus(&busCfg, &bus), "DSI bus");

  esp_lcd_panel_io_handle_t io;
  esp_lcd_dbi_io_config_t ioCfg = {};
  ioCfg.lcd_cmd_bits = 8;
  ioCfg.lcd_param_bits = 8;
  TRY(esp_lcd_new_panel_io_dbi(bus, &ioCfg, &io), "DSI commands");

  esp_lcd_dpi_panel_config_t dpi = {};
  dpi.dpi_clk_src = MIPI_DSI_DPI_CLK_SRC_DEFAULT;
  dpi.dpi_clock_freq_mhz = 51;
  dpi.in_color_format = LCD_COLOR_FMT_RGB565;
  dpi.out_color_format = LCD_COLOR_FMT_RGB565;
  dpi.num_fbs = 2;
  dpi.video_timing.h_size = SCREEN_W;
  dpi.video_timing.v_size = SCREEN_H;
  dpi.video_timing.hsync_pulse_width = 70;
  dpi.video_timing.hsync_back_porch = 160;
  dpi.video_timing.hsync_front_porch = 160;
  dpi.video_timing.vsync_pulse_width = 10;
  dpi.video_timing.vsync_back_porch = 23;
  dpi.video_timing.vsync_front_porch = 12;
  TRY(esp_lcd_new_panel_dpi(bus, &dpi, &s_panel), "DPI panel");

  for (const InitCmd &c : INIT) {
    TRY(esp_lcd_panel_io_tx_param(io, c.cmd, c.len ? &c.data : nullptr, c.len), "screen init command");
    if (c.delayMs) delay(c.delayMs);
  }
  TRY(esp_lcd_panel_init(s_panel), "video start");
  TRY(esp_lcd_dpi_panel_get_frame_buffer(s_panel, 2, &s_fb[0], &s_fb[1]), "frame buffers");
  memset(s_fb[0], 0, SCREEN_W * SCREEN_H * 2);
  memset(s_fb[1], 0, SCREEN_W * SCREEN_H * 2);
  s_front = (const uint16_t *)s_fb[0];

  s_frameDone = xSemaphoreCreateBinary();
  esp_lcd_dpi_panel_event_callbacks_t cbs = {};
  cbs.on_frame_buf_complete = onFrameDone;
  TRY(esp_lcd_dpi_panel_register_event_callbacks(s_panel, &cbs, nullptr), "frame callback");
  return true;
}

// LVGL draws straight into the hidden frame buffer; the last piece of a frame swaps it in, so no tearing.
static void flush(lv_display_t *disp, const lv_area_t *, uint8_t *) {
  if (lv_display_flush_is_last(disp)) {
    void *fb = lv_display_get_buf_active(disp)->data;
    s_frames++;
    s_drawMs += millis() - s_drawStart;
    xSemaphoreTake(s_frameDone, 0);
    esp_lcd_panel_draw_bitmap(s_panel, 0, 0, SCREEN_W, SCREEN_H, fb);
    xSemaphoreTake(s_frameDone, pdMS_TO_TICKS(100));
    s_front = (const uint16_t *)fb;
  }
  lv_display_flush_ready(disp);
}

// ---------- touch (GT911) ----------
static SemaphoreHandle_t s_bus;
void boardBus(bool take) {
  if (!s_bus) return;
  if (take) xSemaphoreTake(s_bus, portMAX_DELAY); else xSemaphoreGive(s_bus);
}

static bool gtRead(uint16_t reg, uint8_t *buf, size_t n) {
  Wire.beginTransmission(s_touchAddr);
  Wire.write(reg >> 8);
  Wire.write(reg & 0xFF);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(s_touchAddr, (int)n) != (int)n) return false;
  for (size_t i = 0; i < n; i++) buf[i] = Wire.read();
  return true;
}

static void touchBegin() {
  // INT held low while reset is released picks address 0x5D.
  pinMode(PIN_TOUCH_INT, OUTPUT);
  pinMode(PIN_TOUCH_RST, OUTPUT);
  digitalWrite(PIN_TOUCH_INT, LOW);
  digitalWrite(PIN_TOUCH_RST, LOW);
  delay(15);
  digitalWrite(PIN_TOUCH_RST, HIGH);
  delay(60);
  pinMode(PIN_TOUCH_INT, INPUT);
  delay(60);
  Wire.begin(PIN_SDA, PIN_SCL, 400000);
  for (int addr : {0x5D, 0x14}) {
    Wire.beginTransmission(addr);
    if (Wire.endTransmission() == 0) { s_touchAddr = addr; break; }
  }
}

// Drawing one picture can take a tenth of a second, longer than a quick tap. So the touches are read apart from it, on the
// other core, and wait in line: LVGL gets every press and every release, and of a movement at least the latest point.
struct Touch { int16_t x, y; bool down; };
static Touch s_touches[16];
static int s_waiting;
static SemaphoreHandle_t s_touchLock;

static void touchPush(Touch t) {
  xSemaphoreTake(s_touchLock, portMAX_DELAY);
  bool moving = t.down && s_waiting > 1 && s_touches[s_waiting - 1].down && s_touches[s_waiting - 2].down;
  if (moving) s_touches[s_waiting - 1] = t;
  else if (s_waiting < 16) s_touches[s_waiting++] = t;
  else s_touches[15] = t;
  xSemaphoreGive(s_touchLock);
}

static Touch touchNow(Touch last) {
  if (s_fakeUntil) {
    float f = constrain((millis() - s_fakeStart) / (float)(s_fakeUntil - s_fakeStart), 0.0f, 1.0f);
    bool down = millis() < s_fakeUntil;
    if (!down) s_fakeUntil = 0;
    return {(int16_t)(s_fake[0] + (s_fake[2] - s_fake[0]) * f), (int16_t)(s_fake[1] + (s_fake[3] - s_fake[1]) * f), down};
  }
  uint8_t status, p[4];
  boardBus(true);
  if (s_touchAddr && gtRead(0x814E, &status, 1) && (status & 0x80)) {
    last.down = (status & 0x0F) > 0;
    if (last.down && gtRead(0x8150, p, 4)) {
      last.x = constrain(p[0] | p[1] << 8, 0, SCREEN_W - 1);
      last.y = constrain(p[2] | p[3] << 8, 0, SCREEN_H - 1);
    }
    Wire.beginTransmission(s_touchAddr);  // tell the chip we have read this point
    Wire.write(0x81); Wire.write(0x4E); Wire.write(0);
    Wire.endTransmission();
  }
  boardBus(false);
  return last;
}

static void touchTask(void *) {
  for (Touch last = {}, t;; last = t) {
    t = touchNow(last);
    if (t.down != last.down || (t.down && (t.x != last.x || t.y != last.y))) touchPush(t);
    delay(8);
  }
}

static void touchRead(lv_indev_t *, lv_indev_data_t *data) {
  static Touch t;
  xSemaphoreTake(s_touchLock, portMAX_DELAY);
  if (s_waiting) {
    t = s_touches[0];
    memmove(s_touches, s_touches + 1, --s_waiting * sizeof(Touch));
  }
  data->continue_reading = s_waiting > 0;
  xSemaphoreGive(s_touchLock);
  data->point.x = t.x; data->point.y = t.y;
  data->state = t.down ? LV_INDEV_STATE_PRESSED : LV_INDEV_STATE_RELEASED;
}

void boardFakeTouch(int x, int y, int x2, int y2, int ms) {
  s_fake[0] = x; s_fake[1] = y; s_fake[2] = x2; s_fake[3] = y2;
  s_fakeStart = millis();
  s_fakeUntil = s_fakeStart + ms;
}

// ---------- backlight ----------
void boardBacklight(int percent) {
  percent = constrain(percent, 0, 100);
  ledcWrite(PIN_BACKLIGHT, percent * 1023 / 100);
}

bool boardBegin() {
  ledcAttach(PIN_BACKLIGHT, 30000, 10);
  boardBacklight(0);
  if (!screenBegin()) return false;
  touchBegin();
  s_bus = xSemaphoreCreateMutex();
  s_touchLock = xSemaphoreCreateMutex();
  xTaskCreatePinnedToCore(touchTask, "touch", 4096, nullptr, 5, nullptr, 0);  // above the voice commands (4), or taps get lost while they listen

  lv_init();
  lv_tick_set_cb([]() -> uint32_t { return millis(); });
  lv_display_t *disp = lv_display_create(SCREEN_W, SCREEN_H);
  lv_display_set_color_format(disp, LV_COLOR_FORMAT_RGB565);
  // Start on the buffer the screen is not showing.
  lv_display_set_buffers(disp, s_fb[1], s_fb[0], SCREEN_W * SCREEN_H * 2, LV_DISPLAY_RENDER_MODE_DIRECT);
  lv_display_set_flush_cb(disp, flush);
  lv_display_add_event_cb(disp, [](lv_event_t *) { s_drawStart = millis(); }, LV_EVENT_RENDER_START, nullptr);
  lv_indev_t *indev = lv_indev_create();
  lv_indev_set_type(indev, LV_INDEV_TYPE_POINTER);
  lv_indev_set_read_cb(indev, touchRead);
  lv_timer_set_period(lv_indev_get_read_timer(indev), 15);
  return true;
}
