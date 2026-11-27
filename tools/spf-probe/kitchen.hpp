// 0.8.92: the cab kitchen (the maintainer: "the fridge and the microwave interactive, in the cab, on foot - a pop-up of 2-3
// options each"; "the button visible / usable ONLY when you look at it and stand next to it, like the pre-trip";
// "inspect all the cabs - a daycab has none, some big cabs have no microwave: do it right").
// Where they are comes from the game's own interior models (tools/research/cab_kitchen: drawn, found, measured), never
// guessed: the app sends the points of THIS cab in the interior model's space (the driver's head = 0,0,0; x right,
// y up, z back) and the game thread (kitchen_tick in probe_plugin.cpp) puts the eye there with the cabin's and the
// head's place the game reports (SCS telemetry: cabin position + head position). Included by hud_overlay.hpp.
//   KITCHEN points id|label|x|y|z|near|drive|cone<TAB>...   this cab's points ("KITCHEN points" alone = none here);
//                      drive 1 = also while the truck moves, cone = its own look cone in degrees (0.8.93: the CB radio -
//                      seated, the right mirror is 10-15 degrees from it: a narrow cone, F stays the game's there)
//   KITCHEN cfg key<TAB>yaw sign (1|-1)<TAB>look degrees  the key's label, the interior camera's yaw sense, the cone
//   KITCHEN menu title<TAB>line<TAB>pause(0|1)<TAB>label|on(0|1)<TAB>...   the pop-up: 2-3 options + Close
//   KITCHEN close                                       closes the pop-up
//   KITCHEN mark                                        0.9.26: where the eye is and where it looks, once (Settings >
//                      Debug > CAB POINTS: the maintainer marks a cab's fridge / microwave / table / bunk by looking at it)
// Events: "kitchen" {"seq":n,"at":"<id>"|""} when what you stand at and look at changes;
//         "kitchen_pick" {"seq":n,"i":k} (k = the option, -1 = closed). Only pictures; the pause as the inventory's.
//         "kitchen_mark" {"eye":[x,y,z],"look":[x,y,z],"cam":n} - the answer to KITCHEN mark (the interior's space).

struct KitPoint { std::string id, label; float x = 0, y = 0, z = 0, near_m = 0.85f, cone_deg = 0; bool drive = false; };
struct KitOpt { std::string label; bool on = true; };
struct Kitchen {
  std::vector<KitPoint> pts;
  std::string key = "F";
  float yaw_sign = 1.0f, look_deg = 35.0f;
  std::string title, line;
  std::vector<KitOpt> opts;
  bool pause = true;
  std::string at;                          // game thread: the point you stand at and look at ("" = none)
  int seq = 0, pick_seq = 0;
  bool mark_req = false;                   // 0.9.26: KITCHEN mark asked - the game thread answers once
} g_kit;
std::mutex g_kit_mutex;
std::atomic<bool> g_kit_open{false};
std::atomic<bool> g_kit_paused_by_us{false};
SPF_Window_Handle* g_kit_win = nullptr;
bool g_kit_shown = false;

void handle_kitchen(const std::string& line) {         // network thread
  std::string a = line.substr(8);
  if (a == "close") { g_kit_open = false; return; }
  std::lock_guard<std::mutex> lk(g_kit_mutex);
  if (a == "mark") { g_kit.mark_req = true; return; }
  if (a == "points" || a.rfind("points ", 0) == 0) {
    std::vector<KitPoint> out;
    for (const auto& r : split(a.size() > 7 ? a.substr(7) : std::string(), '\t')) {
      auto p = split(r, '|');
      if (p.size() < 5 || p[0].empty() || out.size() >= 12) continue;
      KitPoint k; k.id = p[0].substr(0, 24); k.label = p[1].substr(0, 40);
      k.x = (float)std::atof(p[2].c_str()); k.y = (float)std::atof(p[3].c_str()); k.z = (float)std::atof(p[4].c_str());
      if (p.size() > 5) k.near_m = (std::max)(0.3f, (std::min)(2.0f, (float)std::atof(p[5].c_str())));
      k.drive = p.size() > 6 && p[6] == "1";
      if (p.size() > 7) k.cone_deg = (std::max)(0.0f, (std::min)(80.0f, (float)std::atof(p[7].c_str())));
      if (std::isfinite(k.x) && std::isfinite(k.y) && std::isfinite(k.z)) out.push_back(k);
    }
    g_kit.pts = out;
    log_line("kitchen", "points: " + std::to_string(out.size()));
  } else if (a.rfind("cfg ", 0) == 0) {
    auto p = split(a.substr(4), '\t');
    if (p.size() > 0 && !p[0].empty()) g_kit.key = p[0].substr(0, 12);
    if (p.size() > 1) g_kit.yaw_sign = std::atof(p[1].c_str()) < 0 ? -1.0f : 1.0f;
    if (p.size() > 2) g_kit.look_deg = (std::max)(10.0f, (std::min)(80.0f, (float)std::atof(p[2].c_str())));
  } else if (a.rfind("menu ", 0) == 0) {
    auto p = split(a.substr(5), '\t');
    g_kit.title = p.size() > 0 ? p[0].substr(0, 60) : "";
    g_kit.line = p.size() > 1 ? p[1].substr(0, 160) : "";
    g_kit.pause = p.size() > 2 ? p[2] != "0" : true;
    g_kit.opts.clear();
    for (size_t i = 3; i < p.size() && g_kit.opts.size() < 5; ++i) {
      auto o = split(p[i], '|');
      if (o.empty() || o[0].empty()) continue;
      g_kit.opts.push_back({o[0].substr(0, 60), o.size() < 2 || o[1] != "0"});
    }
    g_kit_open = true;
  }
}

void kit_pick(int i) {                                   // render thread
  int seq;
  { std::lock_guard<std::mutex> lk(g_kit_mutex); seq = ++g_kit.pick_seq; }
  snapshot_and_queue("kitchen_pick", "{\"seq\":" + std::to_string(seq) + ",\"i\":" + std::to_string(i) + "}");
  g_kit_open = false;
}

void kit_game_tick() {                                   // game thread: the pause the app asked for, while open
  if (!g_world || !g_world->GW_SetGamePaused) return;
  // 0.8.95 (the maintainer: F1 with our menu open toggled the game's pause OFF - stuck with the menu on and the game running):
  // the game left the pause we put on -> our menu closes too, the pause is no longer ours
  if (g_kit_open.load() && g_kit_paused_by_us.load() && g_world->GW_IsGamePaused && !g_world->GW_IsGamePaused()) {
    g_kit_paused_by_us = false; kit_pick(-1);
    return;
  }
  bool want;
  { std::lock_guard<std::mutex> lk(g_kit_mutex); want = g_kit.pause; }
  if (g_kit_open.load() && want && !g_kit_paused_by_us.load()) {
    if (!(g_world->GW_IsGamePaused && g_world->GW_IsGamePaused())) {
      g_world->GW_SetGamePaused(true);
      g_kit_paused_by_us = true;
    }
  } else if (!g_kit_open.load() && g_kit_paused_by_us.load()) {
    g_world->GW_SetGamePaused(false);
    g_kit_paused_by_us = false;
  }
}

void kit_frame(SPF_UI_API* ui) {                         // render thread, from the always-on overlay
  const bool open = g_kit_open.load();
  if (!g_kit_win && ui->UI_GetWindowHandle) g_kit_win = ui->UI_GetWindowHandle(PLUGIN_NAME, "Kitchen");
  if (open != g_kit_shown) {
    g_kit_shown = open;
    if (g_kit_win && ui->UI_SetVisibility) ui->UI_SetVisibility(g_kit_win, open);
    if (open && g_kit_win && ui->UI_SetFocus) ui->UI_SetFocus(g_kit_win);
    if (ui->UI_SetMouseBlockState) ui->UI_SetMouseBlockState(open, open, open);
    if (ui->UI_SetMouseOverride) ui->UI_SetMouseOverride(open);
  }
  if (open) draw_inv_cursor(ui);
}

// the prompt while you stand at a point and look at it: "[F]  Microwave", where the pre-trip shows its own
void kitchen_prompt_frame(SPF_UI_API* ui, float vw, float vh) {
  if (g_kit_open.load()) return;
  std::string at, label, key;
  {
    std::lock_guard<std::mutex> lk(g_kit_mutex);
    at = g_kit.at; key = g_kit.key;
    for (const auto& p : g_kit.pts) if (p.id == at) label = p.label;
  }
  if (at.empty() || label.empty()) return;
  tlprompt::draw(ui, vw, vh, key, label);           // 0.8.98: the same prompt as every other of ours
}

void draw_kitchen(SPF_UI_API* ui, void*) {               // render thread, the "Kitchen" window's content
  using namespace invui;
  if (!g_kit_open.load()) return;
  Kitchen v;
  { std::lock_guard<std::mutex> lk(g_kit_mutex); v.title = g_kit.title; v.line = g_kit.line; v.opts = g_kit.opts; v.key = g_kit.key; }
  float vw = 1920, vh = 1080;
  if (ui->UI_GetMainViewportSize) ui->UI_GetMainViewportSize(&vw, &vh);
  const float s = (std::max)(0.7f, vh / 1080.0f);
  const float W = 480 * s, bh = 50 * s, gap = 10 * s, pad = 24 * s;
  const float H = pad + 34 * s + (v.line.empty() ? 0 : 30 * s) + 14 * s + v.opts.size() * (bh + gap) + 46 * s + pad;
  const float X0 = (vw - W) / 2, Y0 = (vh - H) / 2;
  ui->UI_SetWindowPos(X0, Y0, SPF_COND_ALWAYS);
  ui->UI_SetWindowSize(W, H, SPF_COND_ALWAYS);
  SPF_DrawList_Handle dl = ui->UI_GetWindowDrawList();
  float mx = 0, my = 0;
  ui->UI_GetMousePos(&mx, &my);
  const bool click = ui->UI_IsMouseClicked(SPF_MOUSE_BUTTON_LEFT);
  auto text = [&](SPF_Font f, float size, float x, float y, uint32_t c, const std::string& t, bool centre) {
    float tw = 0, th = 0;
    if (centre && ui->UI_CalcTextSizeWithFont) ui->UI_CalcTextSizeWithFont(f, size, t.c_str(), &tw, &th);
    if (ui->UI_DrawList_AddTextWithFont) ui->UI_DrawList_AddTextWithFont(dl, f, size, centre ? x - tw / 2 : x, y, c, t.c_str(), 0);
    else ui->UI_DrawList_AddText(dl, centre ? x - tw / 2 : x, y, c, t.c_str());
  };
  ui->UI_DrawList_AddRectFilled(dl, X0, Y0, X0 + W, Y0 + H, IV_BG, 18 * s, SPF_DRAW_FLAG_NONE);
  ui->UI_DrawList_AddRect(dl, X0, Y0, X0 + W, Y0 + H, IV_EDGE, 18 * s, SPF_DRAW_FLAG_NONE, 1.2f * s);
  float y = Y0 + pad;
  text(SPF_FONT_BOLD, 26 * s, X0 + pad, y, IV_TEXT, v.title, false);
  y += 34 * s;
  if (!v.line.empty()) { text(SPF_FONT_REGULAR, 16 * s, X0 + pad, y, IV_DIM, v.line, false); y += 30 * s; }
  y += 14 * s;
  bool used = false;
  for (size_t i = 0; i < v.opts.size(); ++i) {
    const auto& o = v.opts[i];
    const float x0 = X0 + pad, x1 = X0 + W - pad, y1 = y + bh;
    const bool hov = o.on && mx >= x0 && mx < x1 && my >= y && my < y1;
    const uint32_t fill = !o.on ? alpha(IV_CARD, 0.5f) : i == 0 ? (hov ? mix(IV_MINT, 0xFFFFFFFFu, 0.2f) : IV_MINT)
                                                                : (hov ? mix(IV_CARD, IV_MINT, 0.15f) : IV_CARD);
    ui->UI_DrawList_AddRectFilled(dl, x0, y, x1, y1, fill, 9 * s, SPF_DRAW_FLAG_NONE);
    if (i != 0 || !o.on) ui->UI_DrawList_AddRect(dl, x0, y, x1, y1, alpha(IV_CARD_EDGE, o.on ? 1.0f : 0.5f), 9 * s,
                                                 SPF_DRAW_FLAG_NONE, 1.2f * s);
    text(SPF_FONT_BOLD, 18 * s, (x0 + x1) / 2, y + bh / 2 - 11 * s,
         !o.on ? alpha(IV_DIM, 0.6f) : i == 0 ? IV_INK : IV_TEXT, o.label, true);
    if (hov && click && !used) { used = true; kit_pick((int)i); }
    y = y1 + gap;
  }
  // close: a quiet link under the options; a click outside the panel closes it too
  const std::string close = "Close  (" + v.key + ")";
  const float cy = Y0 + H - pad - 26 * s;
  const bool hov_c = my >= cy && my < cy + 28 * s && mx > X0 + W / 2 - 80 * s && mx < X0 + W / 2 + 80 * s;
  text(SPF_FONT_BOLD, 16 * s, X0 + W / 2, cy + 4 * s, hov_c ? IV_TEXT : IV_DIM, close, true);
  if (!used && click && (hov_c || mx < X0 || mx > X0 + W || my < Y0 || my > Y0 + H)) kit_pick(-1);
}

void register_kitchen(SPF_UI_API* ui) {
  int flags = SPF_WINDOW_FLAG_NO_TITLE_BAR | SPF_WINDOW_FLAG_NO_RESIZE | SPF_WINDOW_FLAG_NO_MOVE | SPF_WINDOW_FLAG_NO_COLLAPSE |
              SPF_WINDOW_FLAG_NO_SAVED_SETTINGS | SPF_WINDOW_FLAG_NO_DOCKING | SPF_WINDOW_FLAG_NO_SCROLLBAR |
              SPF_WINDOW_FLAG_NO_SCROLL_WITH_MOUSE | SPF_WINDOW_FLAG_NO_BACKGROUND;
  if (ui->UI_RegisterDrawCallbackWithFlags)
    ui->UI_RegisterDrawCallbackWithFlags(PLUGIN_NAME, "Kitchen", draw_kitchen, nullptr, (SPF_WindowFlags)flags);
  else
    ui->UI_RegisterDrawCallback(PLUGIN_NAME, "Kitchen", draw_kitchen, nullptr);
  g_kit_win = ui->UI_GetWindowHandle ? ui->UI_GetWindowHandle(PLUGIN_NAME, "Kitchen") : nullptr;
  if (g_kit_win && ui->UI_SetVisibility) ui->UI_SetVisibility(g_kit_win, false);
  g_kit_shown = false;
}
