// 0.8.63: the sleep menu (the maintainer: "fix the menu that asks how many hours you want to sleep; with the vanilla menu
// would be perfect"). The game's own time-skip window (ui/time_skip.sii) opens only from a sleep spot's trigger - no
// console command, no SPF call opens it - so this is our window in its spirit: an hours dial, when you wake up, rested
// or not, the 10-hour reset, the delivery on time or late. The app computes every option and does the sleep (its
// SKIP steps, knocks, duty log); here it is only shown and picked. Included by hud_overlay.hpp (after fleet.hpp).
//   SLEEPM open | SLEEPM close
//   SLEEPM text  title<TAB>now<TAB>sleep button<TAB>cancel button<TAB>default hours<TAB>pause(0|1)<TAB>place<TAB>level
//                (0.8.64: where the truck stands - legal or not, bunk / seat / motel room - coloured by level 0/1/2)
//   SLEEPM opts  hours|wake|line1|line2|level(0 good,1 warn,2 bad)<TAB>...      one per hour (1..14)
// The pick goes back as the event "sleepm" {"seq":n,"h":hours} (0 = cancelled).

struct SleepOpt { int h = 0; std::string wake, l1, l2; int level = 0; };
struct SleepMenu {
  std::vector<SleepOpt> opts;
  std::string title = "Sleep", now, t_go = "Sleep", t_cancel = "Cancel", place;
  int def_h = 10, place_level = 0, legal = 0, now_min = 0;   // legal rest (min), 0.9.0: now as the minute of the day
  bool pause = true;
  int seq = 0;
} g_slp;
std::mutex g_slp_mutex;
std::atomic<bool> g_slp_open{false};
std::atomic<bool> g_slp_paused_by_us{false};
SPF_Window_Handle* g_slp_win = nullptr;
bool g_slp_shown = false;
int g_slp_h = 10;                          // render thread: the dial

void handle_sleepm(const std::string& line) {          // network thread
  std::string a = line.substr(7);
  if (a == "open") { g_slp_open = true; return; }
  if (a == "close") { g_slp_open = false; return; }
  std::lock_guard<std::mutex> lk(g_slp_mutex);
  if (a.rfind("opts ", 0) == 0) {
    std::vector<SleepOpt> out;
    for (const auto& r : split(a.substr(5), '\t')) {
      auto p = split(r, '|');
      if (p.size() < 5 || out.size() >= 100) continue;    // 0.9.0: 15 min .. 24 h every 15 min = 96 (24 stopped at 6 h 15)
      SleepOpt o; o.h = std::atoi(p[0].c_str()); o.wake = p[1].substr(0, 60); o.l1 = p[2].substr(0, 120);
      o.l2 = p[3].substr(0, 120); o.level = std::atoi(p[4].c_str());
      if (o.h > 0) out.push_back(o);
    }
    g_slp.opts = out;
  } else if (a.rfind("text ", 0) == 0) {
    auto p = split(a.substr(5), '\t');
    auto at = [&](size_t i, std::string& dst) { if (p.size() > i) dst = p[i].substr(0, 120); };
    at(0, g_slp.title); at(1, g_slp.now); at(2, g_slp.t_go); at(3, g_slp.t_cancel);
    if (p.size() > 4) g_slp.def_h = (std::max)(1, std::atoi(p[4].c_str()));
    if (p.size() > 5) g_slp.pause = p[5] != "0";
    g_slp.place = p.size() > 6 ? p[6].substr(0, 120) : std::string();
    g_slp.place_level = p.size() > 7 ? std::atoi(p[7].c_str()) : 0;
    g_slp.legal = p.size() > 8 ? std::atoi(p[8].c_str()) : 0;   // 0.8.99: the legal rest (minutes)
    g_slp.now_min = p.size() > 9 ? std::atoi(p[9].c_str()) : 0;  // 0.9.0: now, the minute of the day (the clock)
  }
}

void slp_pick(int h) {                                   // render thread
  int seq;
  { std::lock_guard<std::mutex> lk(g_slp_mutex); seq = ++g_slp.seq; }
  snapshot_and_queue("sleepm", "{\"seq\":" + std::to_string(seq) + ",\"h\":" + std::to_string(h) + "}");
  log_line("sleepm", h ? "picked " + std::to_string(h) + " min" : std::string("cancelled"));   // 0.9.44: minutes (the log said h)
  g_slp_open = false;
}

void slp_game_tick() {                                   // game thread: pause while open (asked by the app)
  if (!g_world || !g_world->GW_SetGamePaused) return;
  // 0.8.95: F1 toggled the pause we put on OFF -> our menu closes too (the maintainer: stuck with it open, the game running)
  if (g_slp_open.load() && g_slp_paused_by_us.load() && g_world->GW_IsGamePaused && !g_world->GW_IsGamePaused()) {
    g_slp_paused_by_us = false; slp_pick(0);
    return;
  }
  bool want;
  { std::lock_guard<std::mutex> lk(g_slp_mutex); want = g_slp.pause; }
  if (g_slp_open.load() && want && !g_slp_paused_by_us.load()) {
    if (!(g_world->GW_IsGamePaused && g_world->GW_IsGamePaused())) {
      g_world->GW_SetGamePaused(true);
      g_slp_paused_by_us = true;
    }
  } else if (!g_slp_open.load() && g_slp_paused_by_us.load()) {
    g_world->GW_SetGamePaused(false);
    g_slp_paused_by_us = false;
  }
}

void slp_frame(SPF_UI_API* ui) {                         // render thread, from the always-on overlay
  const bool open = g_slp_open.load();
  if (!g_slp_win && ui->UI_GetWindowHandle) g_slp_win = ui->UI_GetWindowHandle(PLUGIN_NAME, "Sleep");
  if (open != g_slp_shown) {
    g_slp_shown = open;
    if (open) { std::lock_guard<std::mutex> lk(g_slp_mutex); g_slp_h = g_slp.def_h; }
    if (g_slp_win && ui->UI_SetVisibility) ui->UI_SetVisibility(g_slp_win, open);
    if (open && g_slp_win && ui->UI_SetFocus) ui->UI_SetFocus(g_slp_win);
    if (ui->UI_SetMouseBlockState) ui->UI_SetMouseBlockState(open, open, open);
    if (ui->UI_SetMouseOverride) ui->UI_SetMouseOverride(open);
  }
  if (open) draw_inv_cursor(ui);
}

void draw_sleepm(SPF_UI_API* ui, void*) {               // render thread, the "Sleep" window's content
  if (!g_slp_open.load()) return;
  SleepMenu v;
  {
    std::lock_guard<std::mutex> lk(g_slp_mutex);
    v.opts = g_slp.opts; v.title = g_slp.title; v.now = g_slp.now; v.t_go = g_slp.t_go; v.t_cancel = g_slp.t_cancel;
    v.place = g_slp.place; v.place_level = g_slp.place_level; v.legal = g_slp.legal; v.now_min = g_slp.now_min;
  }
  float vw = 1920, vh = 1080;
  if (ui->UI_GetMainViewportSize) ui->UI_GetMainViewportSize(&vw, &vh);
  const float W = 640, H = 400, X0 = (vw - W) / 2, Y0 = (vh - H) / 2;   // 0.9.0: room for the clock
  ui->UI_SetWindowPos(X0, Y0, SPF_COND_ALWAYS);
  ui->UI_SetWindowSize(W, H, SPF_COND_ALWAYS);
  SPF_DrawList_Handle dl = ui->UI_GetWindowDrawList();
  float mx = 0, my = 0;
  ui->UI_GetMousePos(&mx, &my);
  const bool click = ui->UI_IsMouseClicked(SPF_MOUSE_BUTTON_LEFT);
  const uint32_t amber = rgba(242, 173, 46), ink = rgba(235, 235, 235), mute = rgba(150, 156, 168);
  auto center = [&](float y, uint32_t c, const std::string& s, float cx) {
    float tw = 0, th = 0;
    if (ui->UI_CalcTextSize) ui->UI_CalcTextSize(s.c_str(), &tw, &th);
    ui->UI_DrawList_AddText(dl, cx - tw / 2, y, c, s.c_str());
  };
  ui->UI_DrawList_AddRectFilled(dl, X0, Y0, X0 + W, Y0 + H, rgba(16, 18, 22, 242), 12, SPF_DRAW_FLAG_NONE);
  center(Y0 + 16, amber, v.title, X0 + W / 2);
  center(Y0 + 40, mute, v.now, X0 + W / 2);
  if (!v.place.empty())
    center(Y0 + 62, v.place_level == 2 ? rgba(255, 110, 90) : v.place_level == 1 ? amber : rgba(79, 227, 166), v.place,
           X0 + W / 2);
  if (v.opts.empty()) { center(Y0 + 120, mute, "...", X0 + W / 2); return; }
  // 0.9.0 (the maintainer: "put a clock - set the wake-up time and it works out how long you sleep; arrows up / down", with his
  // mock-up: HH : MM, an up and a down button over / under each): the dial is the wake-up time now. g_slp_h stays the
  // sleep in minutes (what the app gets back); the clock shows now + it. Hours +-1 h, minutes +-15 min.
  const int lo = v.opts.front().h, hi = v.opts.back().h;
  auto snap = [&](int m) { m = (std::max)(lo, (std::min)(hi, m)); int best = lo, bd = 1 << 30;
                           for (const auto& x : v.opts) { const int dd = std::abs(x.h - m); if (dd < bd) { bd = dd; best = x.h; } }
                           return best; };
  g_slp_h = snap(g_slp_h);
  const float cx = X0 + W / 2;
  auto box_btn = [&](float x, float y, float w, float h, bool up) {
    const bool hov = mx > x && mx < x + w && my > y && my < y + h;
    ui->UI_DrawList_AddRectFilled(dl, x, y, x + w, y + h, hov ? rgba(70, 76, 88) : rgba(44, 48, 56), 8, SPF_DRAW_FLAG_NONE);
    const float tx = x + w / 2, ty = y + h / 2, d = up ? -1.0f : 1.0f;
    ui->UI_DrawList_AddTriangleFilled(dl, tx - 9, ty - 5 * d, tx + 9, ty - 5 * d, tx, ty + 6 * d, ink);
    return hov && click;
  };
  const int wake = ((v.now_min + g_slp_h) % 1440 + 1440) % 1440;
  char hh[4], mm[4];
  std::snprintf(hh, sizeof(hh), "%02d", wake / 60);
  std::snprintf(mm, sizeof(mm), "%02d", wake % 60);
  const float bw = 110, bh = 34, gap = 70, yU = Y0 + 92, yD = Y0 + 196, xh = cx - gap / 2 - bw, xm = cx + gap / 2;
  if (box_btn(xh, yU, bw, bh, true)) g_slp_h = snap(g_slp_h + 60);
  if (box_btn(xh, yD, bw, bh, false)) g_slp_h = snap(g_slp_h - 60);
  if (box_btn(xm, yU, bw, bh, true)) g_slp_h = snap(g_slp_h + 15);
  if (box_btn(xm, yD, bw, bh, false)) g_slp_h = snap(g_slp_h - 15);
  auto big = [&](float x, const char* s) {
    const float fs = 58;
    float tw = 0, th = 0;
    if (ui->UI_CalcTextSizeWithFont) ui->UI_CalcTextSizeWithFont(SPF_FONT_BOLD, fs, s, &tw, &th);
    if (ui->UI_DrawList_AddTextWithFont) ui->UI_DrawList_AddTextWithFont(dl, SPF_FONT_BOLD, fs, x - tw / 2, Y0 + 162 - th / 2, ink, s, 0);
    else ui->UI_DrawList_AddText(dl, x - tw / 2, Y0 + 150, ink, s);
  };
  big(xh + bw / 2, hh);
  big(cx, ":");
  big(xm + bw / 2, mm);
  if (ui->UI_GetMouseWheel) {
    const float wh = ui->UI_GetMouseWheel();
    if (wh > 0) g_slp_h = snap(g_slp_h + 15);
    if (wh < 0) g_slp_h = snap(g_slp_h - 15);
  }
  // keys: A / D (or the arrows) 15 min, W / S an hour, Enter sleeps, Esc cancels - on the press, never on a key held as it
  // opens (the Enter that opened it at a sleep spot)
  static bool k_prev[6] = {true, true, true, true, true, true};
  static double k_seen = 0;
  const double k_now = GetTickCount64() / 1000.0;
  auto down = [](int vk) { return (GetAsyncKeyState(vk) & 0x8000) != 0; };
  const bool k[6] = {down('A') || down(VK_LEFT), down('D') || down(VK_RIGHT), down(VK_RETURN), down(VK_ESCAPE),
                     down('W') || down(VK_UP), down('S') || down(VK_DOWN)};
  if (k_now - k_seen > 0.5) for (int i = 0; i < 6; ++i) k_prev[i] = k[i];
  k_seen = k_now;
  bool press[6];
  for (int i = 0; i < 6; ++i) { press[i] = k[i] && !k_prev[i]; k_prev[i] = k[i]; }
  if (press[0]) g_slp_h = snap(g_slp_h - 15);
  if (press[1]) g_slp_h = snap(g_slp_h + 15);
  if (press[4]) g_slp_h = snap(g_slp_h + 60);
  if (press[5]) g_slp_h = snap(g_slp_h - 60);
  // what it means: how long, rested, the law, the delivery
  const SleepOpt* o = nullptr;
  for (const auto& x : v.opts) if (x.h == g_slp_h) o = &x;
  const std::string len = "Sleep " + std::to_string(g_slp_h / 60) + " h" +
                          (g_slp_h % 60 ? " " + std::string(g_slp_h % 60 < 10 ? "0" : "") + std::to_string(g_slp_h % 60) : std::string());
  center(Y0 + 240, amber, len, cx);
  if (o) {
    const uint32_t c = o->level == 2 ? rgba(255, 110, 90) : o->level == 1 ? amber : rgba(79, 227, 166);
    center(Y0 + 264, c, o->l1, cx);
    center(Y0 + 286, mute, o->l2, cx);
  }
  // the buttons
  auto button = [&](float x, const std::string& tx, bool main) {
    const float w2 = 200, by = Y0 + H - 70;
    const bool hov = mx > x && mx < x + w2 && my > by && my < by + 40;
    ui->UI_DrawList_AddRectFilled(dl, x, by, x + w2, by + 40, main ? (hov ? rgba(255, 190, 70) : amber)
                                                                      : (hov ? rgba(70, 74, 84) : rgba(44, 48, 56)), 8, SPF_DRAW_FLAG_NONE);
    center(by + 12, main ? rgba(20, 16, 6) : ink, tx, x + w2 / 2);
    return hov && click;
  };
  center(Y0 + H - 24, mute, "Wake-up time: arrows, W / S hours, A / D 15 min, wheel    Enter: sleep    Esc: cancel", cx);
  if (button(cx - 210, v.t_cancel, false) || press[3]) slp_pick(0);
  else if (button(cx + 10, v.t_go, true) || press[2]) slp_pick(g_slp_h);
}

void register_sleepm(SPF_UI_API* ui) {
  int flags = SPF_WINDOW_FLAG_NO_TITLE_BAR | SPF_WINDOW_FLAG_NO_RESIZE | SPF_WINDOW_FLAG_NO_MOVE | SPF_WINDOW_FLAG_NO_COLLAPSE |
              SPF_WINDOW_FLAG_NO_SAVED_SETTINGS | SPF_WINDOW_FLAG_NO_DOCKING | SPF_WINDOW_FLAG_NO_SCROLLBAR |
              SPF_WINDOW_FLAG_NO_SCROLL_WITH_MOUSE | SPF_WINDOW_FLAG_NO_BACKGROUND;
  if (ui->UI_RegisterDrawCallbackWithFlags)
    ui->UI_RegisterDrawCallbackWithFlags(PLUGIN_NAME, "Sleep", draw_sleepm, nullptr, (SPF_WindowFlags)flags);
  else
    ui->UI_RegisterDrawCallback(PLUGIN_NAME, "Sleep", draw_sleepm, nullptr);
  g_slp_win = ui->UI_GetWindowHandle ? ui->UI_GetWindowHandle(PLUGIN_NAME, "Sleep") : nullptr;
  if (g_slp_win && ui->UI_SetVisibility) ui->UI_SetVisibility(g_slp_win, false);
  g_slp_shown = false;
}
