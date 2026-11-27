// 0.8.29: the radial menu (GTA-like; the maintainer: "a radial that takes from the inventory"). The app holds the key:
// key down -> "RADIAL open", key up -> "RADIAL close". While open: a ring of wedges in the middle of the screen, the
// mouse picks one by its direction from where it was when the ring opened (the game does not get the mouse - no
// head turning); on close the picked wedge goes back as the event "radial" {"seq":n,"pick":id}.
// 0.8.46 (the maintainer: "the radial does NOT pause the game"): the game pauses while a ring is open, like the inventory -
// "RADIAL pause 0|1" from the app's setting; only a pause we made is lifted, never in multiplayer.
//   RADIAL items id|label|sub|on|icon<TAB>...    up to 16 wedges (0.8.36; was 14) (0.8.30: the actions ring on X has 12), clockwise from the top; on 0 = greyed out
//   0.8.60: two more fields  ...|parent|flags  (GPT REQ_087, approved): parent "" = the first ring, "cat:x" = inside
//   category x (its items open on an outer arc while the mouse is on the category); flags "c" = a category (never
//   picked), "f" = a favorite, "fn" = a favorite new this time (a soft pulse). Up to 40 rows.
//   RADIAL open / RADIAL close
// Included after inventory.hpp (its icon cache and cursor are reused). Nothing of the game is changed.

struct RadialItem { std::string id, label, sub, icon, parent, flags; bool on = true; };
std::vector<RadialItem> g_rad_items;
std::mutex g_rad_mutex;
std::atomic<bool> g_rad_open{false};
int g_rad_seq = 0;
bool g_rad_shown = false;                  // render thread
bool g_rad_click_closed = false;           // render thread: a click already queued the pick, so closing must not re-queue
int g_rad_hover = -1;
std::vector<float> g_rad_t;                 // render thread: per-wedge hover zoom (0..1), eased each frame for fluency
float g_rad_ox = 0, g_rad_oy = 0;
std::atomic<bool> g_rad_pause{true};          // 0.8.46: pause the game while a ring is open (the app's setting)
std::atomic<bool> g_rad_paused_by_us{false};

void handle_radial(const std::string& line) {          // network thread
  const std::string a = line.substr(7);
  if (a == "pause 1" || a == "pause 0") { g_rad_pause = a.back() == '1'; return; }
  if (a == "open") { g_rad_open = true; return; }
  if (a == "close") { g_rad_open = false; return; }
  if (a.rfind("items ", 0) == 0) {
    std::vector<RadialItem> out;
    for (const auto& r : split(a.substr(6), '\t')) {
      auto p = split(r, '|');
      if (p.size() < 5 || p[0].empty() || out.size() >= 40) continue;
      RadialItem it; it.id = p[0].substr(0, 24); it.label = p[1].substr(0, 40); it.sub = p[2].substr(0, 60);
      it.on = p[3] == "1"; it.icon = p[4] == "-" ? "" : p[4].substr(0, 400);
      if (p.size() > 5) it.parent = p[5].substr(0, 24);
      if (p.size() > 6) it.flags = p[6].substr(0, 4);
      out.push_back(it);
    }
    std::lock_guard<std::mutex> lk(g_rad_mutex);
    g_rad_items = out;
  }
}

void* rad_icon(SPF_UI_API* ui, const std::string& path) {
  if (path.empty()) return nullptr;
  auto t = g_inv_tex.find(path);
  if (t != g_inv_tex.end()) return t->second;
  void* tex = nullptr;
  if (ui->UI_CreateTextureFromFile) {
    int w = 0, h = 0;
    tex = ui->UI_CreateTextureFromFile(path.c_str(), &w, &h);
    log_line("radial", (tex ? "icon loaded: " : "icon NOT loaded: ") + path);
  }
  g_inv_tex[path] = tex;
  return tex;
}

void rad_game_tick() {                                    // game thread, every frame (next to inv_game_tick)
  if (!g_world || !g_world->GW_SetGamePaused) return;
  // 0.8.95: F1 toggled the pause we put on OFF -> our menu closes too (the maintainer: stuck with it open, the game running)
  if (g_rad_open.load() && g_rad_paused_by_us.load() && g_world->GW_IsGamePaused && !g_world->GW_IsGamePaused()) {
    g_rad_paused_by_us = false; g_rad_open = false; ++g_rad_seq;
    snapshot_and_queue("radial", "{\"seq\":" + std::to_string(g_rad_seq) + ",\"pick\":\"\"}");
    return;
  }
  const bool open = g_rad_open.load();
  if (open && g_rad_pause.load() && !g_rad_paused_by_us.load() && writes_allowed()) {
    if (!(g_world->GW_IsGamePaused && g_world->GW_IsGamePaused())) {      // already paused by the player: leave it
      g_world->GW_SetGamePaused(true);
      g_rad_paused_by_us = true;
      log_line("radial", "open: game paused");
    }
  } else if (!open && g_rad_paused_by_us.load()) {
    g_world->GW_SetGamePaused(false);
    g_rad_paused_by_us = false;
    log_line("radial", "closed: game resumed");
  }
}

// one wedge of a ring: an annulus sector with its icon (or label), zoomed outward by t (the hover ease)
static void rad_wedge(SPF_UI_API* ui, SPF_DrawList_Handle dl, float cx, float cy, float ri, float ro, float a0, float a1,
                      float t, const RadialItem& it, float icon_max) {
  auto lc = [](int a, int b, float u) { return (int)(a + (b - a) * u); };
  const bool cat = it.flags.find('c') != std::string::npos;
  const uint32_t fill = !it.on ? rgba(30, 30, 32, 170)
                               : cat ? rgba(lc(30, 242, t), lc(34, 173, t), lc(40, 46, t), lc(220, 205, t))
                                     : rgba(lc(22, 242, t), lc(24, 173, t), lc(28, 46, t), lc(210, 205, t));
  const float roW = ro + 22.0f * t;
  const int segs = 10;
  for (int s = 0; s < segs; ++s) {
    const float b0 = a0 + (a1 - a0) * s / segs, b1 = a0 + (a1 - a0) * (s + 1) / segs;
    ui->UI_DrawList_AddQuadFilled(dl, cx + ri * std::cos(b0), cy + ri * std::sin(b0), cx + roW * std::cos(b0), cy + roW * std::sin(b0),
                                  cx + roW * std::cos(b1), cy + roW * std::sin(b1), cx + ri * std::cos(b1), cy + ri * std::sin(b1), fill);
  }
  const float am = (a0 + a1) / 2, rm = (ri + roW) / 2, ix = cx + rm * std::cos(am), iy = cy + rm * std::sin(am);
  const float sz = (std::min)(ro - ri - 24, icon_max) * (1.0f + 0.24f * t);
  void* tex = rad_icon(ui, it.icon);
  const uint32_t tint = it.on ? rgba(255, 255, 255) : rgba(255, 255, 255, 70);
  if (tex) ui->UI_DrawList_AddImage(dl, tex, ix - sz / 2, iy - sz / 2, ix + sz / 2, iy + sz / 2, 0, 0, 1, 1, tint);
  else {
    float tw = 0, th = 0;
    if (ui->UI_CalcTextSize) ui->UI_CalcTextSize(it.label.c_str(), &tw, &th);
    ui->UI_DrawList_AddText(dl, ix - tw / 2, iy - th / 2, it.on ? rgba(235, 235, 235) : rgba(120, 120, 120), it.label.c_str());
  }
  if (it.flags.find('f') != std::string::npos) {          // a favorite: a small amber dot at the wedge's outer edge
    const bool fresh = it.flags.find('n') != std::string::npos;
    const float pulse = fresh ? 1.0f + 0.35f * (float)std::sin(6.0 * std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count()) : 1.0f;
    ui->UI_DrawList_AddCircleFilled(dl, cx + (roW - 10) * std::cos(am), cy + (roW - 10) * std::sin(am), 4.0f * pulse,
                                    rgba(242, 173, 46), 12);
  }
  if (cat) {                                               // a category: a small chevron outward (it opens)
    const float rr = roW + 8, d = 0.035f;
    ui->UI_DrawList_AddLine(dl, cx + (rr - 5) * std::cos(am - d), cy + (rr - 5) * std::sin(am - d), cx + rr * std::cos(am),
                            cy + rr * std::sin(am), rgba(200, 200, 200, 160), 2.0f);
    ui->UI_DrawList_AddLine(dl, cx + (rr - 5) * std::cos(am + d), cy + (rr - 5) * std::sin(am + d), cx + rr * std::cos(am),
                            cy + rr * std::sin(am), rgba(200, 200, 200, 160), 2.0f);
  }
}

int g_rad_cat = -1, g_rad_child = -1;      // render thread: the open category (its first-ring index) and the hovered item in it
std::vector<float> g_rad_ct;               // render thread: the outer arc's hover ease

void radial_frame(SPF_UI_API* ui, float vw, float vh) {   // render thread, every frame from draw_overlay
  const bool open = g_rad_open.load() && !g_inv_open.load() && !g_fleet_open.load() && !g_slp_open.load();
  std::vector<RadialItem> all;
  {
    std::lock_guard<std::mutex> lk(g_rad_mutex);
    all = g_rad_items;
  }
  std::vector<RadialItem> items;                           // the first ring (0.8.60: children live on the outer arc)
  for (const auto& it : all) if (it.parent.empty()) items.push_back(it);
  float mx = 0, my = 0;
  if (ui->UI_GetMousePos) ui->UI_GetMousePos(&mx, &my);
  if (open != g_rad_shown) {
    g_rad_shown = open;
    if (ui->UI_SetMouseBlockState) ui->UI_SetMouseBlockState(open, open, open);
    if (ui->UI_SetMouseOverride) ui->UI_SetMouseOverride(open);
    if (open) {
      g_rad_ox = mx; g_rad_oy = my; g_rad_hover = -1; g_rad_t.clear(); g_rad_cat = -1; g_rad_child = -1; g_rad_ct.clear();
      log_line("radial", "open, " + std::to_string(items.size()) + " wedges, " + std::to_string(all.size() - items.size()) + " inside");
    } else if (g_rad_click_closed) {
      g_rad_click_closed = false;          // a click already queued the pick; releasing the key must not queue again
    } else {
      // the maintainer 2026-10-26: selection is ONLY by click. Releasing the key closes with no pick, so hovering a
      // wedge and simply letting go selects nothing - you always have the option to pick nothing.
      ++g_rad_seq;
      snapshot_and_queue("radial", "{\"seq\":" + std::to_string(g_rad_seq) + ",\"pick\":\"\"}");
      log_line("radial", "closed, pick none (release = no select)");
    }
  }
  if (!open || items.empty() || !ui->UI_DrawList_AddQuadFilled) return;
  const int n = (int)items.size();
  const float pi = 3.14159265f, step = 2 * pi / n;
  const float ro = n > 8 ? (std::min)(360.0f, vh * 0.34f) : (std::min)(300.0f, vh * 0.28f), ri = ro * (n > 8 ? 0.36f : 0.40f);
  // the outer arc of the open category: its items side by side, centred on the category
  auto kids_of = [&](int top) {
    std::vector<RadialItem> k;
    if (top < 0 || top >= n || items[top].flags.find('c') == std::string::npos) return k;
    for (const auto& it : all) if (it.parent == items[top].id) k.push_back(it);
    return k;
  };
  const float ko_i = ro + 34.0f, ko_o = ro + 34.0f + (ro - ri) * 0.82f, kstep = 0.42f;   // the arc's radii, one item's angle
  const float dx = mx - g_rad_ox, dy = my - g_rad_oy, dist = std::sqrt(dx * dx + dy * dy);
  std::vector<RadialItem> kids;
  if (dist > 30.0f) {                                    // out of the dead zone: the direction picks; inside it keeps
    float ang = std::atan2(dx, -dy);                     // 0 = up, clockwise
    if (ang < 0) ang += 2 * pi;
    const int top = (int)((ang + step / 2) / step) % n;
    kids = kids_of(g_rad_cat);
    bool on_arc = false;
    if (!kids.empty() && dist > ro * 0.85f) {            // further out: the open category's arc (it stays open there)
      const float span = kstep * kids.size(), first = g_rad_cat * step - span / 2;
      float rel = ang - first;
      while (rel < -pi) rel += 2 * pi;
      while (rel > pi) rel -= 2 * pi;
      if (rel >= -0.15f && rel <= span + 0.15f) {
        on_arc = true;
        g_rad_child = (std::max)(0, (std::min)((int)kids.size() - 1, (int)(rel / kstep)));
        g_rad_hover = g_rad_cat;
      }
    }
    if (!on_arc) {
      g_rad_child = -1;
      g_rad_hover = top;
      if (items[top].flags.find('c') != std::string::npos) g_rad_cat = top;     // resting on a category opens it
      else if (dist <= ro * 0.85f) g_rad_cat = -1;
    }
  }
  kids = kids_of(g_rad_cat);
  // the maintainer 2026-10-26: selection is ONLY by a left click; a category is never picked (it only opens)
  if (ui->UI_IsMouseClicked && ui->UI_IsMouseClicked(SPF_MOUSE_BUTTON_LEFT)) {
    const RadialItem* pick = nullptr;
    if (g_rad_child >= 0 && g_rad_child < (int)kids.size()) pick = &kids[g_rad_child];
    else if (g_rad_hover >= 0 && g_rad_hover < n && items[g_rad_hover].flags.find('c') == std::string::npos) pick = &items[g_rad_hover];
    if (pick && pick->on) {
      ++g_rad_seq;
      snapshot_and_queue("radial", "{\"seq\":" + std::to_string(g_rad_seq) + ",\"pick\":\"" + pick->id + "\"}");
      log_line("radial", "clicked, pick " + pick->id);
      g_rad_open = false;                                 // close at once so it feels like a click-to-apply
      g_rad_click_closed = true;
      return;
    }
  }
  SPF_DrawList_Handle dl = ui->UI_GetForegroundDrawList();
  const float cx = vw / 2, cy = vh / 2;
  ui->UI_DrawList_AddCircleFilled(dl, cx, cy, ro + 6, rgba(0, 0, 0, 110), 96);
  if ((int)g_rad_t.size() != n) g_rad_t.assign(n, 0.0f);     // the maintainer 2026-10-26: per-wedge hover zoom + animation
  for (int i = 0; i < n; ++i) {
    const float a0 = i * step - step / 2 - pi / 2 + 0.012f, a1 = a0 + step - 0.024f;
    g_rad_t[i] += ((i == g_rad_hover ? 1.0f : 0.0f) - g_rad_t[i]) * 0.22f;   // ease toward / away from highlighted
    rad_wedge(ui, dl, cx, cy, ri, ro, a0, a1, g_rad_t[i], items[i], 72.0f);
  }
  if (!kids.empty()) {                                   // the open category's items on the outer arc
    const int k = (int)kids.size();
    if ((int)g_rad_ct.size() != k) g_rad_ct.assign(k, 0.0f);
    const float start = g_rad_cat * step - pi / 2 - kstep * k / 2;
    ui->UI_DrawList_AddCircle(dl, cx, cy, ko_i - 6, rgba(242, 173, 46, 60), 96, 1.5f);
    for (int j = 0; j < k; ++j) {
      g_rad_ct[j] += ((j == g_rad_child ? 1.0f : 0.0f) - g_rad_ct[j]) * 0.25f;
      const float a0 = start + j * kstep + 0.01f, a1 = a0 + kstep - 0.02f;
      rad_wedge(ui, dl, cx, cy, ko_i, ko_o, a0, a1, g_rad_ct[j], kids[j], 56.0f);
    }
  } else if (!g_rad_ct.empty()) {
    g_rad_ct.clear();
  }
  // the middle: the hovered one's name and what it says (how many at hand, or why not now)
  ui->UI_DrawList_AddCircleFilled(dl, cx, cy, ri - 4, rgba(12, 12, 14, 230), 64);
  const RadialItem* h = (g_rad_child >= 0 && g_rad_child < (int)kids.size()) ? &kids[g_rad_child]
                       : (g_rad_hover >= 0 && g_rad_hover < n) ? &items[g_rad_hover] : nullptr;
  if (h) {
    float tw = 0, th = 0;
    if (ui->UI_CalcTextSize) ui->UI_CalcTextSize(h->label.c_str(), &tw, &th);
    ui->UI_DrawList_AddText(dl, cx - tw / 2, cy - th - 2, rgba(242, 173, 46), h->label.c_str());
    if (ui->UI_CalcTextSize) ui->UI_CalcTextSize(h->sub.c_str(), &tw, &th);
    ui->UI_DrawList_AddText(dl, cx - tw / 2, cy + 4, rgba(200, 200, 200), h->sub.c_str());
  }
  if (g_rad_hover >= 0 && g_rad_hover < n) {
    const float am = g_rad_hover * step - pi / 2;        // a small marker on the rim
    ui->UI_DrawList_AddCircleFilled(dl, cx + (ro + 12) * std::cos(am), cy + (ro + 12) * std::sin(am), 5, rgba(242, 173, 46), 16);
  }
}
