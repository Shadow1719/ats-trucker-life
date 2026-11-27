// 0.9.46 (the maintainer 2026-11-01: "a working shopping menu, so we do not have the shops for nothing"; his reference: the
// supermarket apps on Dribbble): the gas station shop, opened by [F] Shop at its door. Categories on the left, product
// cards in the middle (picture, name, price, - qty +), the basket on the right (lines, total, Pay, Close). The app owns
// the catalogue, the prices, the basket and the money (companion/shop_ui.py); this only draws and counts the clicks.
// Included by hud_overlay.hpp (inside the anonymous namespace, after inventory.hpp: rgba(), draw_inv_cursor()).
//
//   SHOP open | SHOP close
//   SHOP text  title<TAB>subtitle<TAB>basket<TAB>total<TAB>pay<TAB>close<TAB>empty<TAB>pause(0|1)
//   SHOP cats  id|label<TAB>...
//   SHOP items id|cat|label|price text|icon png or -|qty in the basket|note<TAB>...
//   SHOP sum   total text<TAB>message (a line under the basket: "No room for the water pack", "Paid $12.40")
// Every click is counted per key and the whole set goes back as the event "shop" {"seq":n,"c":{...}} - the app applies
// what grew:  add.<id>  sub.<id>  pay  close.  The category is chosen here (no round trip).

struct ShopItem { std::string id, cat, label, price, icon, note; int qty = 0; };
struct ShopCat { std::string id, label; };
struct ShopView {
  std::vector<ShopCat> cats;
  std::vector<ShopItem> items;
  std::string title = "Shop", subtitle, t_basket = "Basket", t_total = "Total", t_pay = "Pay", t_close = "Close",
              t_empty = "Your basket is empty", total = "$0.00", msg;
  bool pause = true;
  std::map<std::string, int> clicks;
  int seq = 0;
};
inline std::mutex g_shop_mutex;
inline ShopView g_shop;
inline std::atomic<bool> g_shop_open{false};
inline std::atomic<bool> g_shop_paused_by_us{false};
inline bool g_shop_shown = false;
inline SPF_Window_Handle* g_shop_win = nullptr;
inline std::string g_shop_cat;                          // render thread: the category shown
struct ShopTex { void* tex = nullptr; int w = 0, h = 0; };
inline std::map<std::string, ShopTex> g_shop_tex;       // render thread: png -> texture + size (tried once)

inline void handle_shop(const std::string& line) {      // network thread
  if (line == "SHOP open") { g_shop_open = true; return; }
  if (line == "SHOP close") { g_shop_open = false; return; }
  auto rows = [](const std::string& s) { return split(s, '\t'); };
  std::lock_guard<std::mutex> lk(g_shop_mutex);
  if (line.rfind("SHOP text ", 0) == 0) {
    auto f = rows(line.substr(10));
    std::string* dst[] = {&g_shop.title, &g_shop.subtitle, &g_shop.t_basket, &g_shop.t_total, &g_shop.t_pay,
                          &g_shop.t_close, &g_shop.t_empty};
    for (size_t i = 0; i < f.size() && i < 7; ++i) *dst[i] = f[i].substr(0, 80);
    if (f.size() > 7) g_shop.pause = f[7] == "1";
  } else if (line.rfind("SHOP cats ", 0) == 0) {
    g_shop.cats.clear();
    for (const auto& r : rows(line.substr(10))) {
      auto p = split(r, '|');
      if (p.size() >= 2) g_shop.cats.push_back({p[0], p[1].substr(0, 40)});
    }
  } else if (line.rfind("SHOP items ", 0) == 0) {
    g_shop.items.clear();
    for (const auto& r : rows(line.substr(11))) {
      auto p = split(r, '|');
      if (p.size() < 6) continue;
      ShopItem it{p[0], p[1], p[2].substr(0, 40), p[3].substr(0, 20), p[4] == "-" ? "" : p[4], p.size() > 6 ? p[6].substr(0, 40) : ""};
      it.qty = std::atoi(p[5].c_str());
      g_shop.items.push_back(it);
    }
  } else if (line.rfind("SHOP sum ", 0) == 0) {
    auto f = rows(line.substr(9));
    if (!f.empty()) g_shop.total = f[0].substr(0, 20);
    g_shop.msg = f.size() > 1 ? f[1].substr(0, 90) : "";
  }
}

inline void shop_click(const std::string& key) {        // render thread
  std::string data;
  {
    std::lock_guard<std::mutex> lk(g_shop_mutex);
    ++g_shop.clicks[key];
    ++g_shop.seq;
    data = "{\"seq\":" + std::to_string(g_shop.seq) + ",\"c\":{";
    bool first = true;
    for (const auto& [k, n] : g_shop.clicks) {
      data += (first ? "\"" : ",\"") + k + "\":" + std::to_string(n);
      first = false;
    }
    data += "}}";
  }
  snapshot_and_queue("shop", data);
}

// game thread, every frame: the pause the app asked for (single player), undone when the shop closes
inline void shop_game_tick() {
  if (!g_world || !g_world->GW_SetGamePaused) return;
  if (g_shop_open.load() && g_shop_paused_by_us.load() && g_world->GW_IsGamePaused && !g_world->GW_IsGamePaused()) {
    g_shop_paused_by_us = false; shop_click("close"); g_shop_open = false;     // the game left our pause (F1): closed
    log_line("shop", "the game left the pause: shop closed");
    return;
  }
  bool want;
  { std::lock_guard<std::mutex> lk(g_shop_mutex); want = g_shop.pause; }
  if (g_shop_open.load() && want && !g_shop_paused_by_us.load() && writes_allowed()) {
    if (!(g_world->GW_IsGamePaused && g_world->GW_IsGamePaused())) {
      g_world->GW_SetGamePaused(true);
      g_shop_paused_by_us = true;
      log_line("shop", "shop open: game paused");
    }
  } else if (!g_shop_open.load() && g_shop_paused_by_us.load()) {
    g_world->GW_SetGamePaused(false);
    g_shop_paused_by_us = false;
    log_line("shop", "shop closed: game resumed");
  }
}

// render thread, from the always-on overlay: show / hide the window, the mouse to it while open
inline void shop_frame(SPF_UI_API* ui) {
  const bool open = g_shop_open.load();
  if (!g_shop_win && ui->UI_GetWindowHandle) g_shop_win = ui->UI_GetWindowHandle(PLUGIN_NAME, "Shop");
  if (open != g_shop_shown) {
    g_shop_shown = open;
    if (g_shop_win && ui->UI_SetVisibility) ui->UI_SetVisibility(g_shop_win, open);
    if (open && g_shop_win && ui->UI_SetFocus) ui->UI_SetFocus(g_shop_win);
    if (!g_inv_open.load()) {                            // the inventory owns the mouse when it is open
      if (ui->UI_SetMouseBlockState) ui->UI_SetMouseBlockState(open, open, open);
      if (ui->UI_SetMouseOverride) ui->UI_SetMouseOverride(open);
    }
    log_line("shop", std::string("window ") + (open ? "shown" : "hidden"));
  }
  if (open) draw_inv_cursor(ui);
}

namespace shopui {
constexpr uint32_t BG = 0xF2181512u, PANEL = 0xFF221E1Au, CARD = 0xFF2C2722u, CARD_HOV = 0xFF37312Bu, EDGE = 0xFF3F3A33u,
                   AMBER = 0xFF2EADF2u, AMBER_HOV = 0xFF46BEFFu, TEXT = 0xFFF2F4EDu, DIM = 0xFFA9ADA4u, INK = 0xFF10141Au,
                   GREEN = 0xFF78DC50u, RED = 0xFF505AE6u;

inline ShopTex icon(SPF_UI_API* ui, const std::string& path) {
  if (path.empty()) return {};
  auto t = g_shop_tex.find(path);
  if (t != g_shop_tex.end()) return t->second;
  ShopTex st;
  if (ui->UI_CreateTextureFromFile) {
    st.tex = ui->UI_CreateTextureFromFile(path.c_str(), &st.w, &st.h);
    if (!st.tex) log_line("shop", "icon NOT loaded: " + path);
  }
  g_shop_tex[path] = st;
  return st;
}

inline void draw_shop(SPF_UI_API* ui, void*) {           // render thread, the "Shop" window's content
  if (!g_shop_open.load()) return;
  ShopView v;
  { std::lock_guard<std::mutex> lk(g_shop_mutex); v = g_shop; }
  if (g_shop_cat.empty() && !v.cats.empty()) g_shop_cat = v.cats[0].id;
  float vw = 1920, vh = 1080;
  if (ui->UI_GetMainViewportSize) ui->UI_GetMainViewportSize(&vw, &vh);
  const float s = (std::max)(0.7f, vh / 1080.0f);
  const float W = (std::min)(vw - 40, 1460 * s), H = (std::min)(vh - 40, 860 * s);
  const float X0 = (vw - W) / 2, Y0 = (vh - H) / 2, pad = 26 * s;
  ui->UI_SetWindowPos(X0, Y0, SPF_COND_ALWAYS);
  ui->UI_SetWindowSize(W, H, SPF_COND_ALWAYS);
  SPF_DrawList_Handle dl = ui->UI_GetWindowDrawList();
  if (ui->UI_GetBackgroundDrawList)
    ui->UI_DrawList_AddRectFilled(ui->UI_GetBackgroundDrawList(), 0, 0, vw, vh, rgba(4, 6, 8, 140), 0, SPF_DRAW_FLAG_NONE);
  float mx = 0, my = 0;
  ui->UI_GetMousePos(&mx, &my);
  const bool click = ui->UI_IsMouseClicked(SPF_MOUSE_BUTTON_LEFT);
  bool used = false;                                      // one click does one thing
  auto in = [&](float x0, float y0, float x1, float y1) { return mx >= x0 && mx <= x1 && my >= y0 && my <= y1; };
  auto txt = [&](SPF_Font f, float size, float x, float y, uint32_t c, const std::string& t, float wrap = 0) {
    if (ui->UI_DrawList_AddTextWithFont) ui->UI_DrawList_AddTextWithFont(dl, f, std::round(size), x, y, c, t.c_str(), wrap);
    else ui->UI_DrawList_AddText(dl, x, y, c, t.c_str());
  };
  auto width = [&](SPF_Font f, float size, const std::string& t) {
    float w = 0, h = 0;
    if (ui->UI_CalcTextSizeWithFont) ui->UI_CalcTextSizeWithFont(f, std::round(size), t.c_str(), &w, &h);
    return w > 0 ? w : 0.55f * size * (float)t.size();
  };
  auto button = [&](float x0, float y0, float x1, float y1, const std::string& label, bool primary, float fs) {
    const bool hov = in(x0, y0, x1, y1);
    ui->UI_DrawList_AddRectFilled(dl, x0, y0, x1, y1, primary ? (hov ? AMBER_HOV : AMBER) : (hov ? CARD_HOV : CARD), 10 * s, SPF_DRAW_FLAG_NONE);
    if (!primary) ui->UI_DrawList_AddRect(dl, x0, y0, x1, y1, EDGE, 10 * s, SPF_DRAW_FLAG_NONE, 1.5f * s);
    txt(SPF_FONT_BOLD, fs, x0 + ((x1 - x0) - width(SPF_FONT_BOLD, fs, label)) / 2, y0 + ((y1 - y0) - fs) / 2, primary ? INK : TEXT, label);
    const bool hit = hov && click && !used;
    if (hit) used = true;
    return hit;
  };
  // the panel and its header
  ui->UI_DrawList_AddRectFilled(dl, X0, Y0, X0 + W, Y0 + H, BG, 18 * s, SPF_DRAW_FLAG_NONE);
  ui->UI_DrawList_AddRect(dl, X0, Y0, X0 + W, Y0 + H, EDGE, 18 * s, SPF_DRAW_FLAG_NONE, 2 * s);
  txt(SPF_FONT_BOLD, 34 * s, X0 + pad, Y0 + pad, TEXT, v.title);
  if (!v.subtitle.empty()) txt(SPF_FONT_REGULAR, 20 * s, X0 + pad, Y0 + pad + 44 * s, DIM, v.subtitle);
  const float top = Y0 + pad + 84 * s, bottom = Y0 + H - pad;
  // the categories (left)
  const float cw = 230 * s, cx0 = X0 + pad;
  float cy = top;
  for (const auto& c : v.cats) {
    const bool sel = c.id == g_shop_cat, hov = in(cx0, cy, cx0 + cw, cy + 52 * s);
    ui->UI_DrawList_AddRectFilled(dl, cx0, cy, cx0 + cw, cy + 52 * s, sel ? AMBER : (hov ? CARD_HOV : PANEL), 12 * s, SPF_DRAW_FLAG_NONE);
    txt(SPF_FONT_BOLD, 21 * s, cx0 + 18 * s, cy + 15 * s, sel ? INK : TEXT, c.label);
    if (hov && click && !used) { g_shop_cat = c.id; used = true; }
    cy += 60 * s;
  }
  // the basket (right)
  const float bw = 360 * s, bx1 = X0 + W - pad, bx0 = bx1 - bw;
  ui->UI_DrawList_AddRectFilled(dl, bx0, top, bx1, bottom, PANEL, 14 * s, SPF_DRAW_FLAG_NONE);
  txt(SPF_FONT_BOLD, 26 * s, bx0 + 20 * s, top + 18 * s, TEXT, v.t_basket);
  float ly = top + 64 * s;
  int lines = 0;
  for (const auto& it : v.items) {
    if (it.qty <= 0 || ly > bottom - 230 * s) continue;
    txt(SPF_FONT_REGULAR, 20 * s, bx0 + 20 * s, ly, TEXT, std::to_string(it.qty) + " x " + it.label);
    ly += 30 * s; ++lines;
  }
  if (!lines) txt(SPF_FONT_REGULAR, 20 * s, bx0 + 20 * s, ly, DIM, v.t_empty);
  const float ty = bottom - 200 * s;
  ui->UI_DrawList_AddLine(dl, bx0 + 20 * s, ty, bx1 - 20 * s, ty, EDGE, 1.5f * s);
  txt(SPF_FONT_REGULAR, 22 * s, bx0 + 20 * s, ty + 16 * s, DIM, v.t_total);
  txt(SPF_FONT_BOLD, 30 * s, bx1 - 20 * s - width(SPF_FONT_BOLD, 30 * s, v.total), ty + 10 * s, TEXT, v.total);
  if (!v.msg.empty()) txt(SPF_FONT_REGULAR, 18 * s, bx0 + 20 * s, ty + 54 * s, AMBER, v.msg, bw - 40 * s);
  if (button(bx0 + 20 * s, bottom - 124 * s, bx1 - 20 * s, bottom - 70 * s, v.t_pay, true, 24 * s)) shop_click("pay");
  if (button(bx0 + 20 * s, bottom - 58 * s, bx1 - 20 * s, bottom - 14 * s, v.t_close, false, 20 * s)) shop_click("close");
  // the product cards (middle), three or four to a row by the room
  const float gx0 = cx0 + cw + pad, gx1 = bx0 - pad, gw = gx1 - gx0;
  const int cols = gw > 980 * s ? 4 : 3;
  const float gap = 18 * s, cardw = (gw - gap * (cols - 1)) / cols, cardh = 268 * s;
  int k = 0;
  for (const auto& it : v.items) {
    if (it.cat != g_shop_cat) continue;
    const float x0 = gx0 + (k % cols) * (cardw + gap), y0 = top + (k / cols) * (cardh + gap), x1 = x0 + cardw, y1 = y0 + cardh;
    ++k;
    if (y1 > bottom) continue;
    const bool hov = in(x0, y0, x1, y1);
    ui->UI_DrawList_AddRectFilled(dl, x0, y0, x1, y1, hov ? CARD_HOV : CARD, 14 * s, SPF_DRAW_FLAG_NONE);
    if (it.qty > 0) ui->UI_DrawList_AddRect(dl, x0, y0, x1, y1, AMBER, 14 * s, SPF_DRAW_FLAG_NONE, 2 * s);
    const float isz = 110 * s;
    if (ShopTex st = icon(ui, it.icon); st.tex && ui->UI_DrawList_AddImage) {
      // the maintainer 2026-11-02 ("the water looks a bit fat"): the picture keeps its own shape (the bottle is 64x128)
      const float a = (st.w > 0 && st.h > 0) ? (float)st.w / (float)st.h : 1.0f;
      const float iw = a >= 1 ? isz : isz * a, ih = a >= 1 ? isz / a : isz;
      const float ix = x0 + (cardw - iw) / 2, iy = y0 + 14 * s + (isz - ih) / 2;
      ui->UI_DrawList_AddImage(dl, st.tex, ix, iy, ix + iw, iy + ih, 0, 0, 1, 1, rgba(255, 255, 255, 255));
    }
    txt(SPF_FONT_BOLD, 20 * s, x0 + 16 * s, y0 + 134 * s, TEXT, it.label, cardw - 32 * s);
    txt(SPF_FONT_BOLD, 24 * s, x0 + 16 * s, y0 + 186 * s, AMBER, it.price);
    if (!it.note.empty()) txt(SPF_FONT_REGULAR, 16 * s, x0 + 16 * s, y0 + 164 * s, DIM, it.note, cardw - 32 * s);
    // - qty +
    const float qb = 40 * s, qy0 = y1 - qb - 14 * s, qy1 = y1 - 14 * s, px1 = x1 - 14 * s, px0 = px1 - qb, mx1 = px0 - 54 * s, mx0 = mx1 - qb;
    if (it.qty > 0 && button(mx0, qy0, mx1, qy1, "-", false, 26 * s)) shop_click("sub." + it.id);
    if (it.qty > 0) {
      const std::string q = std::to_string(it.qty);
      txt(SPF_FONT_BOLD, 24 * s, mx1 + (54 * s - width(SPF_FONT_BOLD, 24 * s, q)) / 2, qy0 + 8 * s, TEXT, q);
    }
    if (button(px0, qy0, px1, qy1, "+", true, 26 * s)) shop_click("add." + it.id);
  }
}
}  // namespace shopui

inline void register_shop(SPF_UI_API* ui) {
  int flags = SPF_WINDOW_FLAG_NO_TITLE_BAR | SPF_WINDOW_FLAG_NO_RESIZE | SPF_WINDOW_FLAG_NO_MOVE | SPF_WINDOW_FLAG_NO_COLLAPSE |
              SPF_WINDOW_FLAG_NO_SAVED_SETTINGS | SPF_WINDOW_FLAG_NO_DOCKING | SPF_WINDOW_FLAG_NO_SCROLLBAR |
              SPF_WINDOW_FLAG_NO_SCROLL_WITH_MOUSE | SPF_WINDOW_FLAG_NO_BACKGROUND;
  if (ui->UI_RegisterDrawCallbackWithFlags)
    ui->UI_RegisterDrawCallbackWithFlags(PLUGIN_NAME, "Shop", shopui::draw_shop, nullptr, (SPF_WindowFlags)flags);
  else
    ui->UI_RegisterDrawCallback(PLUGIN_NAME, "Shop", shopui::draw_shop, nullptr);
  g_shop_win = ui->UI_GetWindowHandle ? ui->UI_GetWindowHandle(PLUGIN_NAME, "Shop") : nullptr;
  if (g_shop_win && ui->UI_SetVisibility) ui->UI_SetVisibility(g_shop_win, false);
  g_shop_shown = false;
}
