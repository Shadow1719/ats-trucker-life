// 0.9.31: the app as a page over the game (the cab laptop; the maintainer: "you must reach the app from the cab / the game").
// Included by hud_overlay.hpp after inventory.hpp (its arrow cursor is reused). Written from scratch.
//
// The app renders its own page in a hidden Edge and writes a JPEG of it into the shared memory block
// "TruckerLifeScreen" whenever the page changes: a 16-byte header (b"TLSC", seq, length, width, height) and two
// slots (seq odd / even), so a frame is never read while it is written. Here, on the render thread: the newest frame
// becomes a texture (SPF decodes it), drawn over the game - dimmed around, faded in - with our arrow; the mouse is
// ours while it is open and every move / press / release / wheel goes back to the app as "screen_input" (numbered,
// the last 40 resent each time, so a dropped event loses nothing). Esc closes it. "SCREEN open" / "SCREEN close".
// 0.9.33 (the maintainer: "it works, BUT I cannot close it with anything"): also the [X] in its corner, F, a right click.
#ifdef _WIN32
namespace scr {

constexpr size_t SLOT = 4u * 1024u * 1024u, HEAD = 64;
std::atomic<bool> g_open{false};
bool g_shown = false;                          // render thread: the mouse handed over or not
float g_fade = 0.0f;
double g_last_t = 0.0;
HANDLE g_map = nullptr;
const uint8_t* g_view = nullptr;
uint32_t g_seq = 0;
void* g_tex = nullptr;
int g_tw = 0, g_th = 0;
std::vector<std::string> g_acts;               // "[id,\"k\",x,y,v]" - the last 40 kept
int g_act_id = 0;
int g_sent_id = 0;
double g_move_t = 0.0;
float g_lx = -1, g_ly = -1;
bool g_esc_was = false, g_ldown = false, g_f_was = false, g_rdown = false;
double g_opened_t = 0.0;                       // the F that opened it (Sit > Use) must not close it at once

void act(const char* kind, float x, float y, float v = 0) {
  char b[96];
  std::snprintf(b, sizeof b, "[%d,\"%s\",%.4f,%.4f,%.2f]", ++g_act_id, kind, x, y, v);
  g_acts.emplace_back(b);
  if (g_acts.size() > 40) g_acts.erase(g_acts.begin());
}

void flush() {
  if (g_sent_id == g_act_id) return;
  std::string j = "{\"last\":" + std::to_string(g_act_id) + ",\"acts\":[";
  for (size_t i = 0; i < g_acts.size(); ++i) j += (i ? "," : "") + g_acts[i];
  snapshot_and_queue("screen_input", j + "]}");
  g_sent_id = g_act_id;
}

bool map_open() {
  if (g_view) return true;
  g_map = OpenFileMappingW(FILE_MAP_READ, FALSE, L"TruckerLifeScreen");
  if (!g_map) return false;
  g_view = static_cast<const uint8_t*>(MapViewOfFile(g_map, FILE_MAP_READ, 0, 0, 0));
  if (!g_view) { CloseHandle(g_map); g_map = nullptr; }
  return g_view != nullptr;
}

void pull(SPF_UI_API* ui) {                    // the newest frame -> our texture
  if (!ui->UI_CreateTextureFromMemory || !map_open()) return;
  uint32_t seq = 0, len = 0;
  memcpy(&seq, g_view + 4, 4);
  memcpy(&len, g_view + 8, 4);
  if (memcmp(g_view, "TLSC", 4) != 0 || seq == g_seq || len == 0 || len > SLOT) return;
  std::vector<uint8_t> jpg(g_view + HEAD + (seq & 1u) * SLOT, g_view + HEAD + (seq & 1u) * SLOT + len);
  int w = 0, h = 0;
  void* t = ui->UI_CreateTextureFromMemory(jpg.data(), jpg.size(), &w, &h);
  if (!t) return;
  if (g_tex && ui->UI_DestroyTexture) ui->UI_DestroyTexture(g_tex);
  g_tex = t; g_tw = w; g_th = h; g_seq = seq;
}

void frame(SPF_UI_API* ui) {                   // render thread, every frame (from draw_overlay)
  const bool open = g_open.load();
  if (open != g_shown) {
    g_shown = open;
    if (ui->UI_SetMouseBlockState) ui->UI_SetMouseBlockState(open, open, open);
    if (ui->UI_SetMouseOverride) ui->UI_SetMouseOverride(open);
    log_line("screen", open ? "the app page shown, mouse to it" : "the app page closed, mouse back to the game");
  }
  const double now = lights_now();
  const float dt = (float)(std::min)(0.1, (std::max)(0.0, now - g_last_t));
  g_last_t = now;
  g_fade = open ? (std::min)(1.0f, g_fade + dt / 0.25f) : (std::max)(0.0f, g_fade - dt / 0.2f);
  if (g_fade <= 0.001f) return;
  pull(ui);
  float vw = 0, vh = 0;
  ui->UI_GetMainViewportSize(&vw, &vh);
  if (vw < 10 || vh < 10) return;
  const float a = g_fade * g_fade * (3 - 2 * g_fade);
  SPF_DrawList_Handle dl = ui->UI_GetForegroundDrawList();
  ui->UI_DrawList_AddRectFilled(dl, 0, 0, vw, vh, rgba(0, 0, 0, (int)(165 * a)), 0, SPF_DRAW_FLAG_NONE);
  const float ar = (g_tw > 0 && g_th > 0) ? (float)g_tw / (float)g_th : 16.0f / 9.0f;
  float w = vw * 0.92f, h = w / ar;
  if (h > vh * 0.9f) { h = vh * 0.9f; w = h * ar; }
  const float x0 = (vw - w) / 2 + (1 - a) * 0.0f, y0 = (vh - h) / 2 + (1 - a) * 24.0f;   // rises into place as it fades in
  if (g_tex && ui->UI_DrawList_AddImage)
    ui->UI_DrawList_AddImage(dl, g_tex, x0, y0, x0 + w, y0 + h, 0, 0, 1, 1, rgba(255, 255, 255, (int)(255 * a)));
  else if (ui->UI_DrawList_AddText)
    ui->UI_DrawList_AddText(dl, x0 + 24, y0 + 24, rgba(220, 225, 235, (int)(255 * a)), "Starting Trucker Life...");
  // 0.9.33: the close button, top right of the page
  float mx = 0, my = 0;
  if (ui->UI_GetMousePos) ui->UI_GetMousePos(&mx, &my);
  const float bs = (std::max)(34.0f, h * 0.045f), bx1 = x0 + w - bs * 0.35f, bx0 = bx1 - bs, by0 = y0 + bs * 0.35f,
              by1 = by0 + bs;
  const bool on_x = open && mx >= bx0 && mx <= bx1 && my >= by0 && my <= by1;
  ui->UI_DrawList_AddRectFilled(dl, bx0, by0, bx1, by1, on_x ? rgba(200, 50, 50, (int)(235 * a)) : rgba(20, 22, 28, (int)(215 * a)),
                                bs * 0.22f, SPF_DRAW_FLAG_NONE);
  if (ui->UI_DrawList_AddLine) {
    const float m = bs * 0.3f;
    ui->UI_DrawList_AddLine(dl, bx0 + m, by0 + m, bx1 - m, by1 - m, rgba(235, 238, 245, (int)(255 * a)), 2.5f);
    ui->UI_DrawList_AddLine(dl, bx1 - m, by0 + m, bx0 + m, by1 - m, rgba(235, 238, 245, (int)(255 * a)), 2.5f);
  }
  if (!open) return;
  // the mouse, as a share of the page (0..1); outside the page = nothing is sent
  const float px = (mx - x0) / w, py = (my - y0) / h;
  const bool inside = !on_x && px >= 0 && px <= 1 && py >= 0 && py <= 1;
  if (inside && (px != g_lx || py != g_ly) && now - g_move_t > 0.033) { act("m", px, py); g_lx = px; g_ly = py; g_move_t = now; }
  const bool ld = ui->UI_IsMouseDown && ui->UI_IsMouseDown(SPF_MOUSE_BUTTON_LEFT);
  bool close = false;
  if (ld != g_ldown) {
    g_ldown = ld;
    if (ld && on_x) close = true;                                  // the [X]
    else if (inside || !ld) act(ld ? "d" : "u", px, py);
  }
  const bool rd = ui->UI_IsMouseDown && ui->UI_IsMouseDown(SPF_MOUSE_BUTTON_RIGHT);
  if (rd && !g_rdown) close = true;                                // a right click
  g_rdown = rd;
  const bool fk = (GetAsyncKeyState('F') & 0x8000) != 0;
  if (fk && !g_f_was && now - g_opened_t > 0.6) close = true;      // F, as at the fridge
  g_f_was = fk;
  const float wh = ui->UI_GetMouseWheel ? ui->UI_GetMouseWheel() : 0.0f;
  if (inside && wh != 0.0f) act("w", px, py, -wh * 120.0f);
  const bool esc = (GetAsyncKeyState(VK_ESCAPE) & 0x8000) != 0;
  if (esc && !g_esc_was) close = true;
  g_esc_was = esc;
  if (close) { g_open = false; act("x", 0, 0); log_line("screen", "the app page closed by the player"); }
  flush();
  draw_inv_cursor(ui);
}

void handle(const std::string& rest) {         // "open" / "close" (from the app)
  if (rest.rfind("open", 0) == 0) {
    g_open = true; g_opened_t = lights_now();
    g_esc_was = (GetAsyncKeyState(VK_ESCAPE) & 0x8000) != 0;
    g_f_was = (GetAsyncKeyState('F') & 0x8000) != 0;
  }
  else if (rest.rfind("close", 0) == 0) g_open = false;
}

}  // namespace scr
#endif
