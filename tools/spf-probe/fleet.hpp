// 0.8.61: Fleet in game (the maintainer 2026-10-27: "the Fleet menu also from the game, as an overlay" - and "it must work
// TOGETHER with the vanilla menu"). The app reads the game's own fleet from the newest save (companion/fleet_snapshot.py)
// and sends the same snapshot its Fleet page draws; this window shows it next to / instead of opening the app. Read-only:
// hiring, dismissing, relocating stay in the game's Company menu. Included by hud_overlay.hpp (after inventory.hpp).
//   FLEET open | FLEET close
//   FLEET text    title<TAB>sub<TAB>money<TAB>footer<TAB>close<TAB>pause(0|1)
//   FLEET drivers id|name|truck|garage|xp|miles|per_mile|per_day|player(0|1)|s1,s2,s3,s4,s5,s6|policy<TAB>...
//   FLEET days    id|day|miles|revenue|wage|fuel|maint<TAB>...         the game's last entries per driver
//   FLEET garages city|trucks|drivers|per_day|productivity%<TAB>...
// Clicks: a row selects a driver (here only); Close -> the event "fleet" {"seq":n,"close":1}.

struct FleetDriver { std::string id, name, truck, garage, xp, miles, pm, pd, policy; bool player = false; int sk[6] = {0}; };
struct FleetDay { std::string id, day, miles, rev, wage, fuel, maint; };
struct FleetGarage { std::string city, trucks, drivers, pd, prod; };
struct Fleet {
  std::vector<FleetDriver> drivers;
  std::vector<FleetDay> days;
  std::vector<FleetGarage> garages;
  std::string title = "My fleet", sub, money, footer, t_close = "Close";
  bool pause = true;
  int seq = 0;
} g_fleet;
std::mutex g_fleet_mutex;
std::atomic<bool> g_fleet_open{false};
std::atomic<bool> g_fleet_paused_by_us{false};
SPF_Window_Handle* g_fleet_win = nullptr;
bool g_fleet_shown = false;                // render thread
std::string g_fleet_sel;                   // render thread: the selected driver id

void handle_fleet(const std::string& line) {           // network thread
  std::string a = line.substr(6);
  if (a == "open") { g_fleet_open = true; return; }
  if (a == "close") { g_fleet_open = false; return; }
  std::lock_guard<std::mutex> lk(g_fleet_mutex);
  auto rows = [&](size_t skip) { return a.size() > skip ? split(a.substr(skip), '\t') : std::vector<std::string>{}; };
  auto cut = [](const std::string& s, size_t n) { return s.substr(0, n); };
  if (a.rfind("drivers ", 0) == 0) {
    std::vector<FleetDriver> out;
    for (const auto& r : rows(8)) {
      auto p = split(r, '|');
      if (p.size() < 11 || p[0].empty() || out.size() >= 64) continue;
      FleetDriver d; d.id = cut(p[0], 24); d.name = cut(p[1], 40); d.truck = cut(p[2], 40); d.garage = cut(p[3], 32);
      d.xp = cut(p[4], 12); d.miles = cut(p[5], 12); d.pm = cut(p[6], 12); d.pd = cut(p[7], 12); d.player = p[8] == "1";
      auto s = split(p[9], ',');
      for (int i = 0; i < 6 && i < (int)s.size(); ++i) d.sk[i] = (std::max)(0, (std::min)(6, std::atoi(s[i].c_str())));
      d.policy = cut(p[10], 24);
      out.push_back(d);
    }
    g_fleet.drivers = out;
  } else if (a.rfind("days ", 0) == 0) {
    std::vector<FleetDay> out;
    for (const auto& r : rows(5)) {
      auto p = split(r, '|');
      if (p.size() < 7 || out.size() >= 640) continue;
      out.push_back({cut(p[0], 24), cut(p[1], 8), cut(p[2], 10), cut(p[3], 12), cut(p[4], 12), cut(p[5], 12), cut(p[6], 12)});
    }
    g_fleet.days = out;
  } else if (a.rfind("garages ", 0) == 0) {
    std::vector<FleetGarage> out;
    for (const auto& r : rows(8)) {
      auto p = split(r, '|');
      if (p.size() < 5 || out.size() >= 24) continue;
      out.push_back({cut(p[0], 32), cut(p[1], 6), cut(p[2], 6), cut(p[3], 12), cut(p[4], 6)});
    }
    g_fleet.garages = out;
  } else if (a.rfind("text ", 0) == 0) {
    auto p = rows(5);
    auto at = [&](size_t i, std::string& dst) { if (p.size() > i) dst = p[i].substr(0, 200); };
    at(0, g_fleet.title); at(1, g_fleet.sub); at(2, g_fleet.money); at(3, g_fleet.footer); at(4, g_fleet.t_close);
    if (p.size() > 5) g_fleet.pause = p[5] != "0";
  }
}

void fleet_event(const std::string& body) {            // render thread
  int seq;
  { std::lock_guard<std::mutex> lk(g_fleet_mutex); seq = ++g_fleet.seq; }
  snapshot_and_queue("fleet", "{\"seq\":" + std::to_string(seq) + "," + body + "}");
}

void fleet_game_tick() {                                 // game thread: the pause the app asked for, undone on close
  if (!g_world || !g_world->GW_SetGamePaused) return;
  // 0.8.95: F1 toggled the pause we put on OFF -> our menu closes too (the maintainer: stuck with it open, the game running)
  if (g_fleet_open.load() && g_fleet_paused_by_us.load() && g_world->GW_IsGamePaused && !g_world->GW_IsGamePaused()) {
    g_fleet_paused_by_us = false; fleet_event("\"close\":1"); g_fleet_open = false;
    return;
  }
  bool want;
  { std::lock_guard<std::mutex> lk(g_fleet_mutex); want = g_fleet.pause; }
  if (g_fleet_open.load() && want && !g_fleet_paused_by_us.load()) {
    if (!(g_world->GW_IsGamePaused && g_world->GW_IsGamePaused())) {
      g_world->GW_SetGamePaused(true);
      g_fleet_paused_by_us = true;
    }
  } else if (!g_fleet_open.load() && g_fleet_paused_by_us.load()) {
    g_world->GW_SetGamePaused(false);
    g_fleet_paused_by_us = false;
  }
}

void fleet_frame(SPF_UI_API* ui) {                       // render thread, from the always-on overlay
  const bool open = g_fleet_open.load();
  if (!g_fleet_win && ui->UI_GetWindowHandle) g_fleet_win = ui->UI_GetWindowHandle(PLUGIN_NAME, "Fleet");
  if (open != g_fleet_shown) {
    g_fleet_shown = open;
    if (g_fleet_win && ui->UI_SetVisibility) ui->UI_SetVisibility(g_fleet_win, open);
    if (open && g_fleet_win && ui->UI_SetFocus) ui->UI_SetFocus(g_fleet_win);
    if (ui->UI_SetMouseBlockState) ui->UI_SetMouseBlockState(open, open, open);
    if (ui->UI_SetMouseOverride) ui->UI_SetMouseOverride(open);
    log_line("fleet", std::string("window ") + (open ? "shown" : "hidden") + (g_fleet_win ? "" : " (no window handle!)"));
  }
  if (open) draw_inv_cursor(ui);
}

void draw_fleet(SPF_UI_API* ui, void*) {                 // render thread, the "Fleet" window's content
  if (!g_fleet_open.load()) return;
  Fleet v;
  {
    std::lock_guard<std::mutex> lk(g_fleet_mutex);
    v.drivers = g_fleet.drivers; v.days = g_fleet.days; v.garages = g_fleet.garages;
    v.title = g_fleet.title; v.sub = g_fleet.sub; v.money = g_fleet.money; v.footer = g_fleet.footer; v.t_close = g_fleet.t_close;
  }
  float vw = 1920, vh = 1080;
  if (ui->UI_GetMainViewportSize) ui->UI_GetMainViewportSize(&vw, &vh);
  const float W = (std::min)(1500.0f, vw - 40), H = (std::min)(860.0f, vh - 40), X0 = (vw - W) / 2, Y0 = (vh - H) / 2;
  ui->UI_SetWindowPos(X0, Y0, SPF_COND_ALWAYS);
  ui->UI_SetWindowSize(W, H, SPF_COND_ALWAYS);
  SPF_DrawList_Handle dl = ui->UI_GetWindowDrawList();
  float mx = 0, my = 0;
  ui->UI_GetMousePos(&mx, &my);
  const bool click = ui->UI_IsMouseClicked(SPF_MOUSE_BUTTON_LEFT);
  const uint32_t amber = rgba(242, 173, 46), ink = rgba(235, 235, 235), mute = rgba(150, 156, 168), line = rgba(60, 64, 70);
  auto text = [&](float x, float y, uint32_t c, const std::string& s) { ui->UI_DrawList_AddText(dl, x, y, c, s.c_str()); };
  auto right = [&](float x, float y, uint32_t c, const std::string& s) {
    float tw = 0, th = 0;
    if (ui->UI_CalcTextSize) ui->UI_CalcTextSize(s.c_str(), &tw, &th);
    text(x - tw, y, c, s);
  };
  ui->UI_DrawList_AddRectFilled(dl, X0, Y0, X0 + W, Y0 + H, rgba(14, 16, 20, 238), 10, SPF_DRAW_FLAG_NONE);
  text(X0 + 20, Y0 + 14, amber, v.title);
  text(X0 + 20, Y0 + 36, mute, v.sub);
  right(X0 + W - 20, Y0 + 14, ink, v.money);
  if (v.drivers.empty()) { text(X0 + 20, Y0 + 80, mute, v.footer); }
  if (g_fleet_sel.empty() || std::none_of(v.drivers.begin(), v.drivers.end(), [](const FleetDriver& d) { return d.id == g_fleet_sel; })) {
    for (const auto& d : v.drivers) if (!d.player) { g_fleet_sel = d.id; break; }
    if (g_fleet_sel.empty() && !v.drivers.empty()) g_fleet_sel = v.drivers[0].id;
  }
  // -- the garages strip ------------------------------------------------------------------------------------------
  float gx = X0 + 20, gy = Y0 + 66;
  for (const auto& g : v.garages) {
    if (gx + 230 > X0 + W - 20) break;
    ui->UI_DrawList_AddRect(dl, gx, gy, gx + 220, gy + 54, line, 8, SPF_DRAW_FLAG_NONE, 1);
    text(gx + 10, gy + 6, ink, g.city);
    text(gx + 10, gy + 28, mute, g.trucks + " trucks  " + g.drivers + " drivers  " + g.prod + "%");
    right(gx + 210, gy + 6, amber, g.pd + "/day");
    gx += 232;
  }
  // -- the drivers table (the vanilla "My drivers" columns) -------------------------------------------------------
  const float panel = 430, tx = X0 + 20, tw = W - panel - 60, ty = Y0 + 136;
  const float col[] = {0, 34, 210, 420, 560, 640, 720, 820};
  const char* head[] = {"#", "Name", "Truck", "Garage", "XP", "Miles 7d", "$ / mile", "Profit 7d"};
  ui->UI_DrawList_AddRectFilled(dl, tx, ty, tx + tw, ty + 26, rgba(40, 42, 48, 240), 4, SPF_DRAW_FLAG_NONE);
  for (int i = 0; i < 8; ++i) text(tx + 8 + col[i] * tw / 900, ty + 5, amber, head[i]);
  float ry = ty + 30;
  int n = 0;
  for (const auto& d : v.drivers) {
    if (ry + 30 > Y0 + H - 60) break;
    const bool sel = d.id == g_fleet_sel, hover = mx >= tx && mx <= tx + tw && my >= ry && my < ry + 28;
    ui->UI_DrawList_AddRectFilled(dl, tx, ry, tx + tw, ry + 28, sel ? rgba(242, 173, 46, 200) : hover ? rgba(60, 64, 72, 230)
                                                                                         : rgba(28, 30, 36, 230), 3, SPF_DRAW_FLAG_NONE);
    const uint32_t c = sel ? rgba(20, 16, 6) : ink;
    const std::string cells[] = {std::to_string(++n), (d.player ? "* " : "") + d.name, d.truck, d.garage, d.xp, d.miles, d.pm, d.pd};
    for (int i = 0; i < 8; ++i) text(tx + 8 + col[i] * tw / 900, ry + 6, c, cells[i]);
    if (hover && click) g_fleet_sel = d.id;
    ry += 31;
  }
  // -- the selected driver ----------------------------------------------------------------------------------------
  const float px = X0 + W - panel - 20, py = Y0 + 136;
  ui->UI_DrawList_AddRectFilled(dl, px, py, px + panel, Y0 + H - 60, rgba(24, 26, 32, 240), 8, SPF_DRAW_FLAG_NONE);
  for (const auto& d : v.drivers) {
    if (d.id != g_fleet_sel) continue;
    text(px + 14, py + 12, amber, d.name);
    text(px + 14, py + 34, mute, d.garage + (d.truck.empty() ? "" : "  -  " + d.truck));
    text(px + 14, py + 56, mute, "Training: " + d.policy);
    const char* sk[] = {"ADR / hazmat", "Long distance", "Heavy cargo", "Fragile", "Just in time", "Ecodriving"};
    float sy = py + 84;
    for (int i = 0; i < 6; ++i) {
      text(px + 14, sy, ink, sk[i]);
      for (int b = 0; b < 6; ++b)
        ui->UI_DrawList_AddRectFilled(dl, px + 200 + b * 30, sy + 3, px + 226 + b * 30, sy + 13,
                                      b < d.sk[i] ? amber : rgba(70, 72, 80), 2, SPF_DRAW_FLAG_NONE);
      sy += 22;
    }
    sy += 10;
    text(px + 14, sy, amber, "The game's log");
    sy += 22;
    const float dc[] = {0, 50, 120, 210, 290, 360};
    const char* dh[] = {"Day", "Miles", "Revenue", "Wage", "Fuel", "Maint."};
    for (int i = 0; i < 6; ++i) text(px + 14 + dc[i], sy, mute, dh[i]);
    sy += 20;
    for (auto it = v.days.rbegin(); it != v.days.rend(); ++it) {
      if (it->id != d.id) continue;
      if (sy + 20 > Y0 + H - 70) break;
      const std::string cells[] = {it->day, it->miles, it->rev, it->wage, it->fuel, it->maint};
      for (int i = 0; i < 6; ++i) text(px + 14 + dc[i], sy, i == 2 ? rgba(79, 227, 166) : ink, cells[i]);
      sy += 19;
    }
  }
  text(X0 + 20, Y0 + H - 40, v.footer.rfind("NEEDS YOU", 0) == 0 ? rgba(255, 120, 90) : mute, v.footer);
  if (ui->UI_SetCursorPos) ui->UI_SetCursorPos(W - 180, H - 46);
  if (ui->UI_Button(v.t_close.c_str(), 160, 32)) { fleet_event("\"close\":1"); g_fleet_open = false; }
}

void register_fleet(SPF_UI_API* ui) {
  int flags = SPF_WINDOW_FLAG_NO_TITLE_BAR | SPF_WINDOW_FLAG_NO_RESIZE | SPF_WINDOW_FLAG_NO_MOVE | SPF_WINDOW_FLAG_NO_COLLAPSE |
              SPF_WINDOW_FLAG_NO_SAVED_SETTINGS | SPF_WINDOW_FLAG_NO_DOCKING | SPF_WINDOW_FLAG_NO_SCROLLBAR |
              SPF_WINDOW_FLAG_NO_SCROLL_WITH_MOUSE | SPF_WINDOW_FLAG_NO_BACKGROUND;
  if (ui->UI_RegisterDrawCallbackWithFlags)
    ui->UI_RegisterDrawCallbackWithFlags(PLUGIN_NAME, "Fleet", draw_fleet, nullptr, (SPF_WindowFlags)flags);
  else
    ui->UI_RegisterDrawCallback(PLUGIN_NAME, "Fleet", draw_fleet, nullptr);
  g_fleet_win = ui->UI_GetWindowHandle ? ui->UI_GetWindowHandle(PLUGIN_NAME, "Fleet") : nullptr;
  if (g_fleet_win && ui->UI_SetVisibility) ui->UI_SetVisibility(g_fleet_win, false);
  g_fleet_shown = false;
}
