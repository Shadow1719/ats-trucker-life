// 0.8.23-0.8.24: the driver's inventory (key I) - the maintainer: "DayZ-like: every item an icon, every storage space a
// limited room; a pack of water takes several squares and does not fit everywhere; in game like the phone, clickable".
// Included by hud_overlay.hpp (inside the anonymous namespace, after split() / rgba()).
//
// The app owns the storage (companion/cab_storage.py + needs.py) and sends what to show:
//   INV open | INV close
//   INV text  title<TAB>hint<TAB>use<TAB>drop<TAB>close<TAB>pause(0|1)<TAB>min<TAB>max<TAB>have<TAB>reach<TAB>empty
//             <TAB>unpack<TAB>types<TAB>in hand<TAB>paused<TAB>restock<TAB>at hand<TAB>moves   (0.8.91: the rebuilt window)
//   INV spaces id|label|w|h|reach(0|1)|kind,kind,...<TAB>...      the grids of this cab (+ bag / cool box)
//   INV kinds  id|label|w|h|abbr|stock|pack|action<TAB>...        what an item is (footprint, short text, its button;
//                                                                  action "-" = nothing to use it for here)
//   INV items  uid|kind|space|x|y|turned|units<TAB>...            where everything is
//   INV stocks tag|label|have|reach|min|max<TAB>...              the side panel: per need stock, min / max
//   INV icon   kind|path                                        a PNG for an item (drawn instead of the short text)
//              kind@units|path                                  its picture with that many left (a part-used pack)
// Here: click an item = pick it up (it follows the mouse), click a square = put it there (green = fits, red = no),
// right click = turn it, click outside = put it back. Every click is counted per "action key" and the whole set of
// counters goes back as the event "inv" ({"seq":n,"c":{...}}): the app applies what grew (two quick clicks = two).
//   m.<uid>.<space>.<x>.<y>.<turned>  move   u.<uid> use one   d.<uid> throw away   <stock>.min+ / .min- / .max+ / .max-
//   all.close
// The pause is asked by the app (never in MP) and undone on close; nothing else of the game is changed.

struct InvSpace { std::string id, label; int w = 1, h = 1; bool reach = false; std::vector<std::string> accepts; };
struct InvKind { std::string id, label, abbr, stock, act; int w = 1, h = 1; bool pack = false; };
struct InvItem { int uid = 0; std::string kind, space; int x = 0, y = 0; bool turned = false; int units = 0; };
struct InvStock { std::string tag, label; int have = 0, reach = 0, mn = 0, mx = 0; };
struct Inv {
  std::vector<InvSpace> spaces;
  std::map<std::string, InvKind> kinds;
  std::vector<InvItem> items;
  std::vector<InvStock> stocks;
  std::map<std::string, std::string> icon_path;
  std::string title = "Inventory", hint, t_use = "Use one", t_drop = "Throw away", t_close = "Close (I)", t_min = "Min",
              t_max = "Max", t_have = "Have", t_reach = "at hand", t_empty = "Click an item to pick it up",
              t_unpack = "Open the pack", t_types = "item types", t_in_hand = "IN HAND", t_paused = "PAUSED",
              t_restock = "RESTOCK", t_at_hand = "AT HAND", t_moves = "Click to pick up, click a square to put down, right click turns it";
  bool pause = true;
  std::map<std::string, int> clicks;
  int seq = 0;
} g_inv;
std::mutex g_inv_mutex;
std::atomic<bool> g_inv_open{false};
std::atomic<bool> g_inv_paused_by_us{false};
SPF_Window_Handle* g_inv_win = nullptr;
bool g_inv_shown = false;                  // render thread: what the window / mouse were last set to
int g_inv_pick = -1, g_inv_sel = -1;       // render thread: the item in the hand / the one shown on the right
bool g_inv_pick_turned = false;
int g_inv_grab_x = 0, g_inv_grab_y = 0;    // 0.8.25: the square of the item it was grabbed by (it stays under the mouse)
std::map<std::string, void*> g_inv_tex;    // render thread: loaded icons, by file (another set = other files)

void handle_inv(const std::string& line) {             // network thread
  std::string a = line.substr(4);
  if (a == "open") { g_inv_open = true; return; }
  if (a == "close") { g_inv_open = false; return; }
  std::lock_guard<std::mutex> lk(g_inv_mutex);
  auto rows = [&](size_t skip) { return split(a.substr(skip), '\t'); };
  if (a.rfind("spaces ", 0) == 0) {
    std::vector<InvSpace> out;
    for (const auto& r : rows(7)) {
      auto p = split(r, '|');
      if (p.size() < 6 || p[0].empty()) continue;
      InvSpace s; s.id = p[0].substr(0, 24); s.label = p[1].substr(0, 40);
      s.w = (std::max)(1, (std::min)(16, std::atoi(p[2].c_str()))); s.h = (std::max)(1, (std::min)(16, std::atoi(p[3].c_str())));
      s.reach = p[4] == "1"; s.accepts = split(p[5], ',');
      if (out.size() < 24) out.push_back(s);
    }
    g_inv.spaces = out;
  } else if (a.rfind("kinds ", 0) == 0) {
    for (const auto& r : rows(6)) {
      auto p = split(r, '|');
      if (p.size() < 6 || p[0].empty()) continue;
      InvKind k; k.id = p[0].substr(0, 24); k.label = p[1].substr(0, 40);
      k.w = (std::max)(1, (std::min)(8, std::atoi(p[2].c_str()))); k.h = (std::max)(1, (std::min)(8, std::atoi(p[3].c_str())));
      k.abbr = p[4].substr(0, 12); k.stock = p[5].substr(0, 16); k.pack = p.size() > 6 && p[6] == "1";
      if (p.size() > 7) k.act = p[7].substr(0, 40);
      if (g_inv.kinds.size() < 64) g_inv.kinds[k.id] = k;
    }
  } else if (a.rfind("items ", 0) == 0) {
    std::vector<InvItem> out;
    for (const auto& r : rows(6)) {
      auto p = split(r, '|');
      if (p.size() < 7 || p[0].empty()) continue;
      InvItem it; it.uid = std::atoi(p[0].c_str()); it.kind = p[1].substr(0, 24); it.space = p[2].substr(0, 24);
      it.x = std::atoi(p[3].c_str()); it.y = std::atoi(p[4].c_str()); it.turned = p[5] == "1"; it.units = std::atoi(p[6].c_str());
      if (out.size() < 400) out.push_back(it);
    }
    g_inv.items = out;
  } else if (a.rfind("stocks ", 0) == 0) {
    std::vector<InvStock> out;
    for (const auto& r : rows(7)) {
      auto p = split(r, '|');
      if (p.size() < 6 || p[0].empty()) continue;
      InvStock s; s.tag = p[0].substr(0, 16); s.label = p[1].substr(0, 40);
      s.have = std::atoi(p[2].c_str()); s.reach = std::atoi(p[3].c_str()); s.mn = std::atoi(p[4].c_str()); s.mx = std::atoi(p[5].c_str());
      if (out.size() < 16) out.push_back(s);
    }
    g_inv.stocks = out;
  } else if (a.rfind("icon ", 0) == 0) {
    auto p = split(a.substr(5), '|');
    if (p.size() == 2 && !p[0].empty() && p[1].size() < 400) g_inv.icon_path[p[0].substr(0, 24)] = p[1];
  } else if (a.rfind("text ", 0) == 0) {
    auto p = rows(5);
    auto at = [&](size_t i, std::string& dst) { if (p.size() > i && !p[i].empty()) dst = p[i].substr(0, 160); };
    at(0, g_inv.title); at(1, g_inv.hint); at(2, g_inv.t_use); at(3, g_inv.t_drop); at(4, g_inv.t_close);
    if (p.size() > 5) g_inv.pause = p[5] != "0";
    at(6, g_inv.t_min); at(7, g_inv.t_max); at(8, g_inv.t_have); at(9, g_inv.t_reach); at(10, g_inv.t_empty);
    at(11, g_inv.t_unpack); at(12, g_inv.t_types); at(13, g_inv.t_in_hand); at(14, g_inv.t_paused);
    at(15, g_inv.t_restock); at(16, g_inv.t_at_hand); at(17, g_inv.t_moves);
  }
}

void inv_click(const std::string& key) {               // render thread
  std::string data;
  {
    std::lock_guard<std::mutex> lk(g_inv_mutex);
    ++g_inv.clicks[key];
    ++g_inv.seq;
    data = "{\"seq\":" + std::to_string(g_inv.seq) + ",\"c\":{";
    bool first = true;
    for (const auto& [k, n] : g_inv.clicks) {
      data += (first ? "\"" : ",\"") + k + "\":" + std::to_string(n);
      first = false;
    }
    data += "}}";
  }
  snapshot_and_queue("inv", data);
}

// game thread, every frame: the pause the app asked for, undone when the inventory closes
void inv_game_tick() {
  if (!g_world || !g_world->GW_SetGamePaused) return;
  // 0.8.95 (the maintainer: F1 with our menu open toggled the game's pause OFF - stuck with the menu on and the game running):
  // the game left the pause we put on -> our menu closes too, the pause is no longer ours
  if (g_inv_open.load() && g_inv_paused_by_us.load() && g_world->GW_IsGamePaused && !g_world->GW_IsGamePaused()) {
    g_inv_paused_by_us = false; inv_click("all.close"); g_inv_open = false;
    log_line("inv", "the game left the pause (F1?): inventory closed");
    return;
  }
  bool want;
  { std::lock_guard<std::mutex> lk(g_inv_mutex); want = g_inv.pause; }
  if (g_inv_open.load() && want && !g_inv_paused_by_us.load()) {
    if (!(g_world->GW_IsGamePaused && g_world->GW_IsGamePaused())) {
      g_world->GW_SetGamePaused(true);
      g_inv_paused_by_us = true;
      log_line("inv", "inventory open: game paused");
    }
  } else if (!g_inv_open.load() && g_inv_paused_by_us.load()) {
    g_world->GW_SetGamePaused(false);
    g_inv_paused_by_us = false;
    log_line("inv", "inventory closed: game resumed");
  }
}

void draw_inv_cursor(SPF_UI_API* ui) {                  // our own arrow: the game hides its cursor while driving
  if (!ui->UI_GetMousePos || !ui->UI_GetForegroundDrawList || !ui->UI_DrawList_AddTriangleFilled) return;
  float x = 0, y = 0;
  ui->UI_GetMousePos(&x, &y);
  SPF_DrawList_Handle dl = ui->UI_GetForegroundDrawList();
  ui->UI_DrawList_AddTriangleFilled(dl, x, y, x, y + 18, x + 12, y + 13, rgba(0, 0, 0, 200));
  ui->UI_DrawList_AddTriangleFilled(dl, x + 1, y + 2, x + 1, y + 15, x + 10, y + 12, rgba(255, 255, 255, 255));
}

// render thread, from the always-on overlay: show / hide the window, hand the mouse to it while open
void inv_frame(SPF_UI_API* ui) {
  const bool open = g_inv_open.load();
  if (!g_inv_win && ui->UI_GetWindowHandle) g_inv_win = ui->UI_GetWindowHandle(PLUGIN_NAME, "Inventory");
  if (open != g_inv_shown) {
    g_inv_shown = open;
    if (!open) g_inv_pick = -1;
    if (g_inv_win && ui->UI_SetVisibility) ui->UI_SetVisibility(g_inv_win, open);
    if (open && g_inv_win && ui->UI_SetFocus) ui->UI_SetFocus(g_inv_win);
    if (ui->UI_SetMouseBlockState) ui->UI_SetMouseBlockState(open, open, open);
    if (ui->UI_SetMouseOverride) ui->UI_SetMouseOverride(open);
    log_line("inv", std::string("window ") + (open ? "shown, mouse to the inventory" : "hidden, mouse back to the game") +
                    (g_inv_win ? "" : " (no window handle!)"));
  }
  if (open) draw_inv_cursor(ui);
}

// does kind fit space at (x, y) - bounds, what the space takes, the squares the other items use
bool inv_fits(const Inv& v, const InvItem& it, const InvSpace& s, int x, int y, bool turned) {
  auto k = v.kinds.find(it.kind);
  if (k == v.kinds.end()) return false;
  if (std::find(s.accepts.begin(), s.accepts.end(), it.kind) == s.accepts.end()) return false;
  const int w = turned ? k->second.h : k->second.w, h = turned ? k->second.w : k->second.h;
  if (x < 0 || y < 0 || x + w > s.w || y + h > s.h) return false;
  for (const auto& o : v.items) {
    if (o.uid == it.uid || o.space != s.id) continue;
    auto ok = v.kinds.find(o.kind);
    if (ok == v.kinds.end()) continue;
    const int ow = o.turned ? ok->second.h : ok->second.w, oh = o.turned ? ok->second.w : ok->second.h;
    if (x < o.x + ow && o.x < x + w && y < o.y + oh && o.y < y + h) return false;
  }
  return true;
}

void* inv_icon(SPF_UI_API* ui, const Inv& v, const std::string& kind, int units = 0) {
  auto p = v.icon_path.find(kind + "@" + std::to_string(units));      // 0.8.27: a part-used pack's own picture
  if (p == v.icon_path.end()) p = v.icon_path.find(kind);
  if (p == v.icon_path.end() || p->second == "-") return nullptr;      // no icon ("-" = the short text on purpose)
  auto t = g_inv_tex.find(p->second);
  if (t != g_inv_tex.end()) return t->second;
  void* tex = nullptr;
  if (ui->UI_CreateTextureFromFile) {
    int w = 0, h = 0;
    tex = ui->UI_CreateTextureFromFile(p->second.c_str(), &w, &h);
    log_line("inv", (tex ? "icon loaded: " : "icon NOT loaded: ") + p->second);
  }
  g_inv_tex[p->second] = tex;                              // tried once per file
  return tex;
}

// 0.8.91: rebuilt (the maintainer: "it looks bad and the picture does not turn" -> "rebuild the inventory, the DayZ grid kept"):
// GPT's REQ_071 style A (supply locker) on our grids - a dark panel, every storage space a rounded card of squares,
// the item tiles with their picture (turned with the item), an "In hand" pane with the action, Restock, Close.
namespace invui {
constexpr uint32_t IV_BG = 0xF0261F10u, IV_EDGE = 0xFF4B513Au, IV_CARD = 0xFF322D19u, IV_CARD_EDGE = 0xFF495035u,
                   IV_SEL = 0xFF3E4824u, IV_MINT = 0xFFC6E69Bu, IV_TEXT = 0xFFF2F4EDu, IV_DIM = 0xFFB5B8A7u, IV_CELL = 0xFF2D2714u,
                   IV_INK = 0xFF222C12u, IV_RED = 0xFF505AE6u, IV_AMBER = 0xFF2EADF2u, IV_OK = 0xFF78DC50u;
inline uint32_t alpha(uint32_t c, float a) { return (c & 0x00FFFFFFu) | ((uint32_t)(255 * (std::max)(0.0f, (std::min)(1.0f, a))) << 24); }
inline uint32_t mix(uint32_t a, uint32_t b, float t) {
  auto ch = [&](int sh) { return (uint32_t)(((a >> sh) & 255) * (1 - t) + ((b >> sh) & 255) * t) << sh; };
  return ch(0) | ch(8) | ch(16) | 0xFF000000u;
}
}  // namespace invui

uint32_t inv_color(const std::string& stock) {
  if (stock == "water") return rgba(60, 125, 180);
  if (stock == "soda") return rgba(170, 70, 70);
  if (stock == "meal") return rgba(80, 145, 90);
  if (stock == "snacks") return rgba(170, 120, 65);
  if (stock == "coffee") return rgba(125, 88, 60);
  if (stock == "first_aid") return rgba(175, 60, 60);
  return rgba(110, 112, 122);
}

void draw_inventory(SPF_UI_API* ui, void*) {           // render thread, the "Inventory" window's content
  using namespace invui;
  if (!g_inv_open.load()) return;
  Inv v;
  {
    std::lock_guard<std::mutex> lk(g_inv_mutex);
    v = g_inv;
  }
  float vw = 1920, vh = 1080;
  if (ui->UI_GetMainViewportSize) ui->UI_GetMainViewportSize(&vw, &vh);
  const float s = (std::max)(0.7f, vh / 1080.0f);
  const float W = (std::min)(vw - 40, 1640 * s), H = (std::min)(vh - 40, 940 * s);
  const float X0 = (vw - W) / 2, Y0 = (vh - H) / 2, pad = 28 * s;
  ui->UI_SetWindowPos(X0, Y0, SPF_COND_ALWAYS);
  ui->UI_SetWindowSize(W, H, SPF_COND_ALWAYS);
  SPF_DrawList_Handle dl = ui->UI_GetWindowDrawList();
  if (ui->UI_GetBackgroundDrawList)                       // the game behind it a little darker: the inventory has the focus
    ui->UI_DrawList_AddRectFilled(ui->UI_GetBackgroundDrawList(), 0, 0, vw, vh, rgba(4, 9, 11, 130), 0, SPF_DRAW_FLAG_NONE);
  float mx = 0, my = 0;
  ui->UI_GetMousePos(&mx, &my);
  const bool lclick = ui->UI_IsMouseClicked(SPF_MOUSE_BUTTON_LEFT), rclick = ui->UI_IsMouseClicked(SPF_MOUSE_BUTTON_RIGHT);
  bool clicked = false;                                    // one click does one thing

  // -- text at a size (the framework's fonts); its width at that size ----------------------------------------------
  float base_h = 16;
  if (ui->UI_GetTextLineHeight) base_h = (std::max)(8.0f, ui->UI_GetTextLineHeight());
  auto text_w = [&](const std::string& t, float size) {
    float w = 0, h = 0;
    if (ui->UI_CalcTextSize) ui->UI_CalcTextSize(t.c_str(), &w, &h);
    return w * size / base_h;
  };
  auto txt = [&](SPF_Font f, float size, float x, float y, uint32_t c, const std::string& t, float wrap = 0) {
    if (ui->UI_DrawList_AddTextWithFont) ui->UI_DrawList_AddTextWithFont(dl, f, size, x, y, c, t.c_str(), wrap);
    else ui->UI_DrawList_AddText(dl, x, y, c, t.c_str());
  };
  auto fit = [&](std::string t, float size, float maxw) {   // cut to the width, "..." at the end (whole UTF-8 letters)
    if (text_w(t, size) <= maxw) return t;
    while (!t.empty() && text_w(t + "...", size) > maxw) {
      while (!t.empty() && (static_cast<unsigned char>(t.back()) & 0xC0) == 0x80) t.pop_back();
      if (!t.empty()) t.pop_back();
    }
    while (!t.empty() && t.back() == ' ') t.pop_back();
    return t + "...";
  };
  auto hover = [&](float x0, float y0, float x1, float y1) { return mx >= x0 && my >= y0 && mx < x1 && my < y1; };
  // a flat button: true when clicked (primary = mint with dark ink, else an outline)
  auto button = [&](float x0, float y0, float x1, float y1, const std::string& label, bool primary, bool enabled = true) {
    const bool h = enabled && hover(x0, y0, x1, y1);
    const float r = 8 * s;
    if (primary) {
      ui->UI_DrawList_AddRectFilled(dl, x0, y0, x1, y1, enabled ? (h ? mix(IV_MINT, 0xFFFFFFFFu, 0.2f) : IV_MINT) : alpha(IV_MINT, 0.25f), r,
                                    SPF_DRAW_FLAG_NONE);
    } else {
      ui->UI_DrawList_AddRectFilled(dl, x0, y0, x1, y1, h ? mix(IV_CARD, IV_MINT, 0.12f) : mix(IV_CARD, IV_BG, 0.3f), r, SPF_DRAW_FLAG_NONE);
      ui->UI_DrawList_AddRect(dl, x0, y0, x1, y1, enabled ? IV_CARD_EDGE : alpha(IV_CARD_EDGE, 0.4f), r, SPF_DRAW_FLAG_NONE, 1.5f * s);
    }
    const float fs = (std::min)(20 * s, (y1 - y0) * 0.45f);
    txt(SPF_FONT_BOLD, fs, (x0 + x1) / 2 - text_w(label, fs) / 2, (y0 + y1) / 2 - fs * 0.55f,
        primary ? (enabled ? IV_INK : alpha(IV_INK, 0.6f)) : (enabled ? IV_TEXT : alpha(IV_DIM, 0.5f)), label);
    if (h && lclick && !clicked) { clicked = true; return true; }
    return false;
  };
  auto pill = [&](float x, float y, const std::string& t, float size, uint32_t fill, uint32_t ink) {
    const float w = text_w(t, size) + size * 1.2f, h = size * 1.6f;
    ui->UI_DrawList_AddRectFilled(dl, x, y, x + w, y + h, fill, h / 2, SPF_DRAW_FLAG_NONE);
    txt(SPF_FONT_BOLD, size, x + size * 0.6f, y + size * 0.28f, ink, t);
    return w;
  };
  // an item's picture in a box, turned a quarter clockwise with the item (the picture is drawn for its untouched shape)
  auto picture = [&](void* tex, float x0, float y0, float x1, float y1, bool turned, uint32_t tint) {
    if (!turned || !ui->UI_DrawList_AddImageQuad) {
      ui->UI_DrawList_AddImage(dl, tex, x0, y0, x1, y1, 0, 0, 1, 1, tint);
      return;
    }
    ui->UI_DrawList_AddImageQuad(dl, tex, x0, y0, x1, y0, x1, y1, x0, y1, 0, 1, 0, 0, 1, 0, 1, 1, tint);
  };

  // -- the panel and its head --------------------------------------------------------------------------------------
  ui->UI_DrawList_AddRectFilled(dl, X0, Y0, X0 + W, Y0 + H, IV_BG, 22 * s, SPF_DRAW_FLAG_NONE);
  ui->UI_DrawList_AddRect(dl, X0, Y0, X0 + W, Y0 + H, IV_EDGE, 22 * s, SPF_DRAW_FLAG_NONE, 1.2f * s);
  txt(SPF_FONT_BOLD, 32 * s, X0 + pad, Y0 + pad - 4 * s, IV_TEXT, v.title);
  txt(SPF_FONT_REGULAR, 17 * s, X0 + pad, Y0 + pad + 36 * s, IV_DIM, v.hint);
  {
    std::set<std::string> kinds_here;
    for (const auto& it : v.items) kinds_here.insert(it.kind);
    const std::string t = std::to_string(kinds_here.size()) + " " + v.t_types;
    pill(X0 + W - pad - text_w(t, 15 * s) - 18 * s, Y0 + pad, t, 15 * s, mix(IV_CARD, IV_MINT, 0.18f), IV_MINT);
  }
  const float FH = 70 * s, CY = Y0 + pad + 76 * s, CB = Y0 + H - FH - 6 * s;
  const float PW = 400 * s, PX = X0 + W - pad - PW;
  const float GX0 = X0 + pad, GX1 = PX - 24 * s;

  // -- the spaces: cards of squares, wrapped left to right; the squares as big as still fits ----------------------
  struct Box { const InvSpace* s; float x, y; };          // x, y = the first square
  std::vector<Box> boxes;
  const float cp = 12 * s, head = 30 * s, gap = 16 * s;
  float cell = 46 * s;
  for (; cell >= 16; cell -= 1) {
    boxes.clear();
    float cx = GX0, cy = CY, row_h = 0;
    bool fits = true;
    for (const auto& sp : v.spaces) {
      const float lw = text_w(sp.label, 16 * s) + (sp.reach ? text_w(v.t_at_hand, 12 * s) + 30 * s : 0);
      const float cw = (std::max)(sp.w * cell, lw) + 2 * cp, ch = head + sp.h * cell + cp;
      if (cx + cw > GX1 && cx > GX0) { cx = GX0; cy += row_h + gap; row_h = 0; }
      if (cx + cw > GX1 + 1) fits = false;
      boxes.push_back({&sp, cx + cp, cy + head});
      cx += cw + gap;
      row_h = (std::max)(row_h, ch);
    }
    if (fits && cy + row_h <= CB) break;
  }
  for (const auto& b : boxes) {
    const auto& sp = *b.s;
    const float lw = text_w(sp.label, 16 * s) + (sp.reach ? text_w(v.t_at_hand, 12 * s) + 30 * s : 0);
    const float cw = (std::max)(sp.w * cell, lw) + 2 * cp;
    const float x0 = b.x - cp, y0 = b.y - head;
    ui->UI_DrawList_AddRectFilled(dl, x0, y0, x0 + cw, b.y + sp.h * cell + cp, IV_CARD, 14 * s, SPF_DRAW_FLAG_NONE);
    ui->UI_DrawList_AddRect(dl, x0, y0, x0 + cw, b.y + sp.h * cell + cp, IV_CARD_EDGE, 14 * s, SPF_DRAW_FLAG_NONE, 1.2f * s);
    txt(SPF_FONT_BOLD, 16 * s, x0 + cp, y0 + 7 * s, IV_TEXT, sp.label);
    if (sp.reach) pill(x0 + cp + text_w(sp.label, 16 * s) + 10 * s, y0 + 7 * s, v.t_at_hand, 12 * s, alpha(IV_MINT, 0.18f), IV_MINT);
    for (int gy = 0; gy < sp.h; ++gy)
      for (int gx = 0; gx < sp.w; ++gx)
        ui->UI_DrawList_AddRectFilled(dl, b.x + gx * cell + 1.5f, b.y + gy * cell + 1.5f, b.x + (gx + 1) * cell - 1.5f,
                                      b.y + (gy + 1) * cell - 1.5f, IV_CELL, 4 * s, SPF_DRAW_FLAG_NONE);
  }
  auto box_of = [&](const std::string& id) -> const Box* {
    for (const auto& b : boxes) if (b.s->id == id) return &b;
    return nullptr;
  };
  auto draw_item = [&](const InvItem& it, float x, float y, bool turned, uint32_t edge, float edge_w, float a = 1.0f) {
    auto k = v.kinds.find(it.kind);
    if (k == v.kinds.end()) return;
    const int w = turned ? k->second.h : k->second.w, h = turned ? k->second.w : k->second.h;
    const float x0 = x + 2.5f, y0 = y + 2.5f, x1 = x + w * cell - 2.5f, y1 = y + h * cell - 2.5f;
    void* tex = inv_icon(ui, v, it.kind, it.units);
    const uint32_t c = inv_color(k->second.stock);
    ui->UI_DrawList_AddRectFilled(dl, x0, y0, x1, y1, alpha(mix(IV_CARD, c, tex ? 0.35f : 0.75f), a), 7 * s, SPF_DRAW_FLAG_NONE);
    if (tex) {
      const float ip = (std::min)(5 * s, cell * 0.1f);
      picture(tex, x0 + ip, y0 + ip, x1 - ip, y1 - ip, turned, alpha(0xFFFFFFFFu, a));
    } else {
      txt(SPF_FONT_BOLD, (std::min)(15 * s, cell * 0.36f), x0 + 5 * s, y0 + 4 * s, alpha(IV_TEXT, a), k->second.abbr);
    }
    if (it.units > 1) {
      const std::string n = "x" + std::to_string(it.units);
      const float fs = (std::min)(13 * s, cell * 0.32f), bw = text_w(n, fs) + 8 * s;
      ui->UI_DrawList_AddRectFilled(dl, x1 - bw - 3 * s, y1 - fs * 1.5f - 3 * s, x1 - 3 * s, y1 - 3 * s, alpha(0xFF000000u, 0.6f * a),
                                    5 * s, SPF_DRAW_FLAG_NONE);
      txt(SPF_FONT_BOLD, fs, x1 - bw + 1 * s, y1 - fs * 1.5f - 1 * s, alpha(IV_TEXT, a), n);
    }
    ui->UI_DrawList_AddRect(dl, x0, y0, x1, y1, edge, 7 * s, SPF_DRAW_FLAG_NONE, edge_w);
  };

  // the square under the mouse
  const Box* hb = nullptr; int hx = -1, hy = -1;
  for (const auto& b : boxes)
    if (hover(b.x, b.y, b.x + b.s->w * cell, b.y + b.s->h * cell)) {
      hb = &b; hx = (int)((mx - b.x) / cell); hy = (int)((my - b.y) / cell);
    }
  auto item_at = [&](const Box* b, int x, int y) -> const InvItem* {
    if (!b) return nullptr;
    for (const auto& it : v.items) {
      auto k = v.kinds.find(it.kind);
      if (k == v.kinds.end() || it.space != b->s->id) continue;
      const int w = it.turned ? k->second.h : k->second.w, h = it.turned ? k->second.w : k->second.h;
      if (x >= it.x && x < it.x + w && y >= it.y && y < it.y + h) return &it;
    }
    return nullptr;
  };
  const InvItem* picked = nullptr;
  for (const auto& it : v.items) if (it.uid == g_inv_pick) picked = &it;
  if (g_inv_pick >= 0 && !picked) g_inv_pick = -1;            // used up / gone meanwhile
  const InvItem* under = picked ? nullptr : item_at(hb, hx, hy);
  for (const auto& it : v.items) {
    if (picked && it.uid == picked->uid) continue;
    const Box* b = box_of(it.space);
    if (!b) continue;
    const bool sel = it.uid == g_inv_sel, hov = under && under->uid == it.uid;
    draw_item(it, b->x + it.x * cell, b->y + it.y * cell, it.turned,
              sel ? IV_MINT : hov ? mix(IV_CARD_EDGE, 0xFFFFFFFFu, 0.45f) : alpha(0xFF000000u, 0.35f), sel ? 2.5f * s : 1.2f * s);
  }
  const bool in_grid_area = mx < GX1 + 12 * s;
  if (picked) {
    if (rclick) { g_inv_pick_turned = !g_inv_pick_turned; std::swap(g_inv_grab_x, g_inv_grab_y); }
    const int tx = hx - g_inv_grab_x, ty = hy - g_inv_grab_y;   // snapped to whole squares, held where it was grabbed
    const bool ok = hb && inv_fits(v, *picked, *hb->s, tx, ty, g_inv_pick_turned);
    auto k = v.kinds.find(picked->kind);
    if (hb && k != v.kinds.end()) {                          // the squares it would take: green = fits, red = no
      const int w = g_inv_pick_turned ? k->second.h : k->second.w, h = g_inv_pick_turned ? k->second.w : k->second.h;
      for (int gy = (std::max)(0, ty); gy < (std::min)(hb->s->h, ty + h); ++gy)
        for (int gx = (std::max)(0, tx); gx < (std::min)(hb->s->w, tx + w); ++gx)
          ui->UI_DrawList_AddRectFilled(dl, hb->x + gx * cell + 1.5f, hb->y + gy * cell + 1.5f, hb->x + (gx + 1) * cell - 1.5f,
                                        hb->y + (gy + 1) * cell - 1.5f, alpha(ok ? IV_OK : IV_RED, 0.35f), 4 * s, SPF_DRAW_FLAG_NONE);
    }
    const float gx = hb ? hb->x + tx * cell : mx - (g_inv_grab_x + 0.5f) * cell,
                gy = hb ? hb->y + ty * cell : my - (g_inv_grab_y + 0.5f) * cell;
    draw_item(*picked, gx, gy, g_inv_pick_turned, ok ? IV_OK : IV_RED, 2.5f * s, 0.9f);
    if (lclick) {
      clicked = true;
      if (ok && in_grid_area) {
        inv_click("m." + std::to_string(picked->uid) + "." + hb->s->id + "." + std::to_string(tx) + "." + std::to_string(ty) +
                  "." + (g_inv_pick_turned ? "1" : "0"));
        std::lock_guard<std::mutex> lk(g_inv_mutex);      // shown there at once; the app's next rows confirm it
        for (auto& it : g_inv.items)
          if (it.uid == picked->uid) { it.space = hb->s->id; it.x = tx; it.y = ty; it.turned = g_inv_pick_turned; }
      }
      g_inv_pick = -1;                                    // a miss puts it back where it was
    }
  } else if (lclick && under) {
    clicked = true;
    g_inv_pick = g_inv_sel = under->uid; g_inv_pick_turned = under->turned;
    g_inv_grab_x = hx - under->x; g_inv_grab_y = hy - under->y;
  }

  // -- in hand: the chosen item and what can be done with it -------------------------------------------------------
  const float PY1 = CB;
  ui->UI_DrawList_AddRectFilled(dl, PX, CY, PX + PW, PY1, IV_CARD, 16 * s, SPF_DRAW_FLAG_NONE);
  ui->UI_DrawList_AddRect(dl, PX, CY, PX + PW, PY1, IV_CARD_EDGE, 16 * s, SPF_DRAW_FLAG_NONE, 1.2f * s);
  const float ip = 22 * s;
  txt(SPF_FONT_BOLD, 13 * s, PX + ip, CY + 18 * s, IV_MINT, v.t_in_hand);
  const InvItem* sel = nullptr;
  for (const auto& it : v.items) if (it.uid == g_inv_sel) sel = &it;
  float y = CY + 46 * s;
  if (sel) {
    auto k = v.kinds.find(sel->kind);
    const InvKind* kd = k != v.kinds.end() ? &k->second : nullptr;
    void* tex = inv_icon(ui, v, sel->kind, sel->units);
    const float bh = 120 * s, kw = kd ? (float)kd->w : 1, kh = kd ? (float)kd->h : 1;
    const float iw = (std::min)(PW - 2 * ip, bh * kw / kh), ih = iw * kh / kw, ix = PX + PW / 2 - iw / 2, iy = y + (bh - ih) / 2;
    if (tex) picture(tex, ix, iy, ix + iw, iy + ih, false, 0xFFFFFFFFu);
    else ui->UI_DrawList_AddRectFilled(dl, ix, iy, ix + iw, iy + ih, inv_color(kd ? kd->stock : ""), 10 * s, SPF_DRAW_FLAG_NONE);
    y += bh + 14 * s;
    const std::string name = kd ? kd->label : sel->kind;
    txt(SPF_FONT_BOLD, 26 * s, PX + PW / 2 - text_w(name, 26 * s) / 2, y, IV_TEXT, name);
    y += 34 * s;
    std::string where;
    for (const auto& sp : v.spaces) if (sp.id == sel->space) where = sp.label + (sp.reach ? "  -  " + v.t_at_hand : "");
    const std::string sub = (sel->units > 1 ? "x" + std::to_string(sel->units) + "   " : "") + where;
    txt(SPF_FONT_REGULAR, 16 * s, PX + PW / 2 - text_w(sub, 16 * s) / 2, y, IV_DIM, sub);
    y += 34 * s;
    const std::string act = kd && !kd->act.empty() ? kd->act : v.t_use;
    const bool usable = sel->units > 0 && !(kd && kd->act == "-");
    if (usable && button(PX + ip, y, PX + PW - ip, y + 50 * s, act, true)) inv_click("u." + std::to_string(sel->uid));
    if (usable) y += 62 * s;
    const bool pack = kd && kd->pack && sel->units > 0;
    const float half = (PW - 2 * ip - 10 * s) / 2;
    if (button(PX + ip, y, pack ? PX + ip + half : PX + PW - ip, y + 40 * s, v.t_drop, false)) {
      inv_click("d." + std::to_string(sel->uid)); g_inv_sel = -1;
    }
    if (pack && button(PX + ip + half + 10 * s, y, PX + PW - ip, y + 40 * s, v.t_unpack, false)) {
      inv_click("x." + std::to_string(sel->uid)); g_inv_sel = -1;    // 0.8.26: open the pack into loose pieces
    }
    y += 54 * s;
  } else {
    txt(SPF_FONT_REGULAR, 17 * s, PX + ip, y + 40 * s, IV_DIM, v.t_empty, PW - 2 * ip);
    y += 120 * s;
  }

  // -- restock: per need, what is there and the min / max the shop and the refuel keep -----------------------------
  ui->UI_DrawList_AddLine(dl, PX + ip, y, PX + PW - ip, y, IV_CARD_EDGE, 1.0f);
  y += 12 * s;
  txt(SPF_FONT_BOLD, 13 * s, PX + ip, y, IV_MINT, v.t_restock);
  const float mm_w = 26 * s;
  txt(SPF_FONT_REGULAR, 12 * s, PX + PW - ip - 4 * mm_w - 50 * s, y, IV_DIM, v.t_min);
  txt(SPF_FONT_REGULAR, 12 * s, PX + PW - ip - 2 * mm_w - 22 * s, y, IV_DIM, v.t_max);
  y += 22 * s;
  const float row = (std::min)(34 * s, (PY1 - 12 * s - y) / (float)(std::max)((size_t)1, v.stocks.size()));
  for (const auto& st : v.stocks) {
    if (y + row > PY1 - 6 * s) break;
    const uint32_t c = st.have <= st.mn ? (st.have == 0 ? IV_RED : IV_AMBER) : IV_TEXT;
    const float fs = (std::min)(16 * s, row * 0.5f);
    // what is there, right next to the min stepper; the need's name gets the rest (cut with "..." when long)
    const std::string have = std::to_string(st.have);
    const float have_x = PX + PW - ip - 4 * mm_w - 58 * s - 12 * s - text_w(have, fs);
    txt(SPF_FONT_MEDIUM, fs, PX + ip, y + (row - fs) / 2 - 2 * s, IV_TEXT, fit(st.label, fs, have_x - 10 * s - (PX + ip)));
    txt(SPF_FONT_BOLD, fs, have_x, y + (row - fs) / 2 - 2 * s, c, have);
    auto stepper = [&](float x, int value, const std::string& key) {
      const float bh2 = row - 8 * s;
      if (button(x, y + 4 * s, x + mm_w, y + 4 * s + bh2, "-", false)) inv_click(key + "-");
      const std::string t = std::to_string(value);
      txt(SPF_FONT_BOLD, fs, x + mm_w + 12 * s - text_w(t, fs) / 2, y + (row - fs) / 2 - 2 * s, IV_TEXT, t);
      if (button(x + mm_w + 24 * s, y + 4 * s, x + 2 * mm_w + 24 * s, y + 4 * s + bh2, "+", false)) inv_click(key + "+");
    };
    stepper(PX + PW - ip - 4 * mm_w - 58 * s, st.mn, st.tag + ".min");
    stepper(PX + PW - ip - 2 * mm_w - 24 * s, st.mx, st.tag + ".max");
    y += row;
  }

  // -- the foot: paused, how to move things, close ------------------------------------------------------------------
  const float fy = Y0 + H - FH;
  ui->UI_DrawList_AddLine(dl, X0 + pad, fy, X0 + W - pad, fy, IV_CARD_EDGE, 1.0f);
  float fx = X0 + pad;
  if (g_inv_paused_by_us.load()) fx += pill(fx, fy + 20 * s, v.t_paused, 13 * s, alpha(IV_MINT, 0.18f), IV_MINT) + 14 * s;
  txt(SPF_FONT_REGULAR, 15 * s, fx, fy + 22 * s, IV_DIM, v.t_moves);
  const float cw = (std::max)(170 * s, text_w(v.t_close, 18 * s) + 40 * s);
  if (button(X0 + W - pad - cw, fy + 14 * s, X0 + W - pad, fy + 14 * s + 44 * s, v.t_close, false)) {
    inv_click("all.close"); g_inv_open = false;
  }
  if (lclick && !clicked && !hb && mx < GX1) g_inv_sel = -1;    // a click on nothing: nothing in hand
}

void register_inventory(SPF_UI_API* ui) {
  int flags = SPF_WINDOW_FLAG_NO_TITLE_BAR | SPF_WINDOW_FLAG_NO_RESIZE | SPF_WINDOW_FLAG_NO_MOVE | SPF_WINDOW_FLAG_NO_COLLAPSE |
              SPF_WINDOW_FLAG_NO_SAVED_SETTINGS | SPF_WINDOW_FLAG_NO_DOCKING | SPF_WINDOW_FLAG_NO_SCROLLBAR |
              SPF_WINDOW_FLAG_NO_SCROLL_WITH_MOUSE | SPF_WINDOW_FLAG_NO_BACKGROUND;   // 0.8.91: the panel draws its own
  if (ui->UI_RegisterDrawCallbackWithFlags)
    ui->UI_RegisterDrawCallbackWithFlags(PLUGIN_NAME, "Inventory", draw_inventory, nullptr, (SPF_WindowFlags)flags);
  else
    ui->UI_RegisterDrawCallback(PLUGIN_NAME, "Inventory", draw_inventory, nullptr);
  g_inv_win = ui->UI_GetWindowHandle ? ui->UI_GetWindowHandle(PLUGIN_NAME, "Inventory") : nullptr;
  if (g_inv_win && ui->UI_SetVisibility) ui->UI_SetVisibility(g_inv_win, false);
  g_inv_shown = false;
}
