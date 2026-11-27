// 0.8.31: the pump card terminal after a refuel (the maintainer: "the card on screen with your points, like an ATM, and the
// options; an animation of inserting the card - go wild"). Drawn by us over the game, right side of the screen:
// the terminal slides in, the rewards card slides down into its reader, the screen reads it, then the chain, the tier,
// the points counting up, a shower credit, the progress to the next tier, and soft keys under the screen (clicked
// with the mouse: the truck is standing at a pump). Receipt = a paper strip comes out at the bottom.
//   PUMP show <secs>\t<chain>\t<tier>\t<member no>\t<earned>\t<total>\t<shower line>\t<next text>\t<next 0..1>
//             \t<id:label|id:label...>\t<receipt line|line...>\t<card png or ->\t<mode card|join>\t<reading text>
//             \t<pts word>\t<total word>\t<zip digits, typed by the terminal (0.8.32)>\t<"ENTER ZIP CODE">
//             \t<terminal png or -> (0.8.33)\t<perks: title|line|line...> (0.8.35: a sticker beside the terminal)
//   PUMP close
//   PUMP opt <id>\t<label>       (0.8.34: a toggle key "t_..." got its new label from the app)
// A click on a soft key goes back as the event "pump" {"seq":n,"pick":"<id>"}; the app decides what it does.
// Only a picture + clicks: no game write (multiplayer is fine). Included after inventory.hpp (cursor, rgba).

struct PumpView {
  std::string chain, tier, number, shower, next, receipt_png, mode = "card", reading = "READING CARD", pts = "PTS",
              total_w = "TOTAL", zip, zip_w = "ENTER ZIP CODE", term_png;
  std::vector<std::string> perks;            // [0] = the title
  std::vector<std::pair<std::string, std::string>> opts;
  std::vector<std::string> receipt;
  int earned = 0, total = 0;
  float next_frac = 0, secs = 12;
};
std::mutex g_pump_mutex;
PumpView g_pump;
std::atomic<int> g_pump_gen{0};            // bumps on every "show"
std::atomic<bool> g_pump_close{false};
int g_pump_seq = 0;
// render thread state
int g_pump_seen_gen = 0;
double g_pump_t0 = 0, g_pump_closing = 0, g_pump_print = 0;
bool g_pump_open = false, g_pump_mouse = false;
std::string g_pump_picked;
double g_pump_key_at[12] = {0};            // 0.8.32: when each keypad key was last pressed (the push animation)
double g_pump_soft_at[3] = {0};

double pump_now() {
  using namespace std::chrono;
  return duration<double>(steady_clock::now().time_since_epoch()).count();
}

void handle_pump(const std::string& line) {           // network thread
  if (line == "PUMP close") { g_pump_close = true; return; }
  if (line.rfind("PUMP opt ", 0) == 0) {
    auto f = split(line.substr(9), '\t');
    if (f.size() < 2) return;
    std::lock_guard<std::mutex> lk(g_pump_mutex);
    for (auto& o : g_pump.opts) if (o.first == f[0]) o.second = f[1].substr(0, 18);
    return;
  }
  if (line.rfind("PUMP show ", 0) != 0) return;
  auto f = split(line.substr(10), '\t');
  while (f.size() < 20) f.push_back("");
  PumpView v;
  v.secs = (float)(std::max)(4.0, (std::min)(60.0, std::atof(f[0].c_str())));
  v.chain = f[1].substr(0, 40); v.tier = f[2].substr(0, 12); v.number = f[3].substr(0, 24);
  v.earned = std::atoi(f[4].c_str()); v.total = std::atoi(f[5].c_str());
  v.shower = f[6].substr(0, 60); v.next = f[7].substr(0, 60);
  v.next_frac = (float)(std::max)(0.0, (std::min)(1.0, std::atof(f[8].c_str())));
  for (const auto& o : split(f[9], '|')) {
    const auto c = o.find(':');
    if (c != std::string::npos && v.opts.size() < 3) v.opts.push_back({o.substr(0, c).substr(0, 16), o.substr(c + 1).substr(0, 18)});
  }
  for (const auto& r : split(f[10], '|')) if (!r.empty() && v.receipt.size() < 9) v.receipt.push_back(r.substr(0, 34));
  v.receipt_png = f[11] == "-" ? "" : f[11].substr(0, 400);
  v.mode = f[12] == "join" ? "join" : "card";
  if (!f[13].empty()) v.reading = f[13].substr(0, 30);
  if (!f[14].empty()) v.pts = f[14].substr(0, 12);
  if (!f[15].empty()) v.total_w = f[15].substr(0, 16);
  for (char ch : f[16]) if (ch >= '0' && ch <= '9' && v.zip.size() < 5) v.zip += ch;     // 0.8.32: the ZIP it types
  if (!f[17].empty()) v.zip_w = f[17].substr(0, 24);
  v.term_png = f[18] == "-" ? "" : f[18].substr(0, 400);   // 0.8.33: GPT's terminal (REQ_065), else drawn
  for (const auto& r : split(f[19], '|')) if (!r.empty() && v.perks.size() < 8) v.perks.push_back(r.substr(0, 40));
  {
    std::lock_guard<std::mutex> lk(g_pump_mutex);
    g_pump = v;
  }
  g_pump_close = false;
  ++g_pump_gen;
}

static void pump_text(SPF_UI_API* ui, SPF_DrawList_Handle dl, float size, float x, float y, uint32_t col, const std::string& s,
                      bool center = false, float cw = 0, SPF_Font font = SPF_FONT_REGULAR) {
  if (center) {
    float tw = 0, th = 0;
    if (ui->UI_CalcTextSizeWithFont) ui->UI_CalcTextSizeWithFont(font, size, s.c_str(), &tw, &th);
    else if (ui->UI_CalcTextSize) { ui->UI_CalcTextSize(s.c_str(), &tw, &th); tw *= size / 13.0f; }
    x += (cw - tw) / 2;
  }
  if (ui->UI_DrawList_AddTextWithFont) ui->UI_DrawList_AddTextWithFont(dl, font, size, x, y, col, s.c_str(), 0);
  else ui->UI_DrawList_AddText(dl, x, y, col, s.c_str());
}
// the LCD lines: the monospace font
static void pump_lcd(SPF_UI_API* ui, SPF_DrawList_Handle dl, float size, float x, float y, uint32_t col, const std::string& s,
                     bool center = false, float cw = 0) {
  pump_text(ui, dl, size, x, y, col, s, center, cw, SPF_FONT_MONOSPACE);
}

static uint32_t pump_tier_col(const std::string& t, int a = 255) {
  if (t == "gold") return rgba(242, 196, 70, a);
  if (t == "silver") return rgba(200, 204, 212, a);
  if (t == "bronze") return rgba(196, 128, 70, a);
  return rgba(120, 160, 200, a);
}

static float pump_ease(float x) { x = (std::max)(0.0f, (std::min)(1.0f, x)); return x * x * (3 - 2 * x); }

static std::string pump_num(int n) {                     // 3410 -> "3,410"
  std::string s = std::to_string(n < 0 ? -n : n), out;
  for (size_t i = 0; i < s.size(); ++i) { if (i && (s.size() - i) % 3 == 0) out += ','; out += s[i]; }
  return (n < 0 ? "-" : "") + out;
}

void pump_pick(const std::string& id) {
  ++g_pump_seq;
  snapshot_and_queue("pump", "{\"seq\":" + std::to_string(g_pump_seq) + ",\"pick\":\"" + id + "\"}");
  log_line("pump", "picked " + id);
}

void pump_frame(SPF_UI_API* ui, float vw, float vh) {   // render thread, every frame from draw_overlay
  const double now = pump_now();
  const int gen = g_pump_gen.load();
  if (gen != g_pump_seen_gen) {                         // a new refuel: start over
    g_pump_seen_gen = gen; g_pump_t0 = now; g_pump_closing = 0; g_pump_print = 0; g_pump_open = true; g_pump_picked.clear();
    for (auto& k : g_pump_key_at) k = 0;
    for (auto& k : g_pump_soft_at) k = 0;
    log_line("pump", "terminal shown");
  }
  PumpView v;
  {
    std::lock_guard<std::mutex> lk(g_pump_mutex);
    v = g_pump;
  }
  const float t = (float)(now - g_pump_t0);
  if (g_pump_open && g_pump_closing == 0 && (g_pump_close.load() || t > v.secs)) g_pump_closing = now;
  const float tc = g_pump_closing > 0 ? (float)(now - g_pump_closing) : 0.0f;
  if (g_pump_open && g_pump_closing > 0 && tc > 1.3f) { g_pump_open = false; log_line("pump", "terminal hidden"); }
  const float zip_end = (!v.zip.empty() && v.mode == "card") ? 2.4f + 0.3f * (float)v.zip.size() + 0.5f : 2.2f;
  const bool interactive = g_pump_open && g_pump_closing == 0 && t > zip_end + 0.2f;
  if (interactive != g_pump_mouse) {
    g_pump_mouse = interactive;
    if (!g_inv_open.load()) {
      if (ui->UI_SetMouseBlockState) ui->UI_SetMouseBlockState(interactive, interactive, interactive);
      if (ui->UI_SetMouseOverride) ui->UI_SetMouseOverride(interactive);
    }
  }
  if (!g_pump_open || !ui->UI_GetForegroundDrawList) return;

  SPF_DrawList_Handle dl = ui->UI_GetForegroundDrawList();
  const float s = (std::max)(0.7f, vh / 1080.0f);
  void* term = v.term_png.empty() ? nullptr : rad_icon(ui, v.term_png);
  const float W = (term ? 400 : 300) * s, H = term ? W * 900 / 640 : 470 * s, k = W / 640;   // k: art px -> screen
  // in from the right, out the same way after the card came out
  const float slide_in = pump_ease(t / 0.45f), slide_out = pump_ease((tc - 0.7f) / 0.55f);
  const float x = vw - (W + 60 * s) * slide_in + (W + 80 * s) * slide_out, y = vh * 0.5f - H / 2 + 30 * s;
  // 2026-11-10 (the maintainer: "cardul de bonus intra in POS pe latura lunga. ar trebui pe latura scurta"): the card stands up and
  // goes in by its short side - cw = the short side across, chh = the long side down (the art's slot narrowed to match)
  const float slot_y = term ? y + 92 * k : y + 18 * s, cw = term ? 220 * k : 136 * s, chh = cw * 856 / 540, cx = x + (W - cw) / 2;
  // the card: down into the reader (70 % in), out again on close
  float ins = pump_ease((t - 0.5f) / 0.7f) * 0.55f;
  if (g_pump_closing > 0) ins *= 1 - pump_ease(tc / 0.6f);
  const float card_y = slot_y - chh + chh * ins;
  const bool have_card = v.mode == "card";

  // body
  ui->UI_DrawList_AddRectFilled(dl, x + 6 * s, y + 8 * s, x + W + 6 * s, y + H + 8 * s, rgba(0, 0, 0, 90), 18 * s, SPF_DRAW_FLAG_NONE);
  if (term) ui->UI_DrawList_AddImage(dl, term, x, y, x + W, y + H, 0, 0, 1, 1, rgba(255, 255, 255));
  else if (ui->UI_DrawList_AddRectFilledMultiColor)
    ui->UI_DrawList_AddRectFilledMultiColor(dl, x, y, x + W, y + H, rgba(58, 62, 70), rgba(46, 49, 56), rgba(28, 30, 35), rgba(36, 38, 44));
  else ui->UI_DrawList_AddRectFilled(dl, x, y, x + W, y + H, rgba(40, 43, 50), 16 * s, SPF_DRAW_FLAG_NONE);
  if (!term) ui->UI_DrawList_AddRect(dl, x, y, x + W, y + H, rgba(90, 95, 105), 16 * s, SPF_DRAW_FLAG_NONE, 2 * s);

  // the card above the slot (clipped at the slot: the part inside the reader is hidden)
  if (have_card) {
    if (ui->UI_DrawList_PushClipRect) ui->UI_DrawList_PushClipRect(dl, 0, 0, vw, slot_y + 3 * s, false);
    void* tex = v.receipt_png.empty() ? nullptr : rad_icon(ui, v.receipt_png);
    if (tex && ui->UI_DrawList_AddImageQuad) {             // the landscape card art turned a quarter: its short edge leads
      const float x0 = cx, x1 = cx + cw, y0 = card_y, y1 = card_y + chh;
      ui->UI_DrawList_AddImageQuad(dl, tex, x0, y0, x1, y0, x1, y1, x0, y1, 0, 1, 0, 0, 1, 0, 1, 1, rgba(255, 255, 255));
    } else if (tex) {
      ui->UI_DrawList_AddImage(dl, tex, cx, card_y, cx + cw, card_y + chh, 0, 0, 1, 1, rgba(255, 255, 255));
    } else {                                               // our own card until the textures come
      if (ui->UI_DrawList_AddRectFilledMultiColor)
        ui->UI_DrawList_AddRectFilledMultiColor(dl, cx, card_y, cx + cw, card_y + chh, pump_tier_col(v.tier), pump_tier_col(v.tier, 200),
                                                rgba(30, 34, 44), rgba(52, 58, 72));
      ui->UI_DrawList_AddRect(dl, cx, card_y, cx + cw, card_y + chh, rgba(255, 255, 255, 90), 10 * s, SPF_DRAW_FLAG_NONE, 1.5f * s);
      pump_text(ui, dl, 17 * s, cx + 14 * s, card_y + 12 * s, rgba(255, 255, 255), v.chain, false, 0, SPF_FONT_BOLD);
      pump_text(ui, dl, 11 * s, cx + 14 * s, card_y + 34 * s, rgba(255, 255, 255, 200), "REWARDS");
      ui->UI_DrawList_AddRectFilled(dl, cx + 14 * s, card_y + 58 * s, cx + 46 * s, card_y + 82 * s, rgba(214, 180, 90), 4 * s, SPF_DRAW_FLAG_NONE);
      pump_text(ui, dl, 12 * s, cx + 14 * s, card_y + 96 * s, rgba(255, 255, 255, 220), v.number);
      std::string tw = v.tier; for (auto& ch : tw) ch = (char)std::toupper((unsigned char)ch);
      pump_text(ui, dl, 12 * s, cx + cw - 70 * s, card_y + 110 * s, rgba(255, 255, 255), tw);
    }
    if (ui->UI_DrawList_PopClipRect) ui->UI_DrawList_PopClipRect(dl);
  }
  // the reader slot over the card's edge
  if (term) ui->UI_DrawList_AddRectFilled(dl, x + 204 * k, slot_y - 1 * s, x + 436 * k, slot_y + 4 * s, rgba(6, 6, 8, 230), 2 * s, SPF_DRAW_FLAG_NONE);
  else ui->UI_DrawList_AddRectFilled(dl, cx - 10 * s, slot_y - 2 * s, cx + cw + 10 * s, slot_y + 6 * s, rgba(8, 8, 10), 3 * s, SPF_DRAW_FLAG_NONE);
  const bool reading = t > 1.0f && t < 2.2f;
  const float zip_end_led = (!v.zip.empty() && have_card) ? 2.4f + 0.3f * (float)v.zip.size() + 0.5f : 2.2f;
  ui->UI_DrawList_AddCircleFilled(dl, term ? x + 540 * k : x + W - 22 * s, slot_y + 2 * s, 4 * s,
                                  (reading || (t >= 2.2f && t < zip_end_led)) && (int)(t * 6) % 2 ? rgba(255, 190, 60)
                                  : t >= zip_end_led ? rgba(80, 220, 120) : rgba(70, 70, 70), 12);

  // the screen
  const float sx = term ? x + 110 * k : x + 20 * s, sy = term ? y + 151 * k : y + 40 * s, sw = term ? 420 * k : W - 40 * s,
              sh = term ? 252 * k : 196 * s;
  const float s_outer = s;
  if (!term) ui->UI_DrawList_AddRectFilled(dl, sx - 3 * s, sy - 3 * s, sx + sw + 3 * s, sy + sh + 3 * s, rgba(12, 12, 14), 8 * s, SPF_DRAW_FLAG_NONE);
  ui->UI_DrawList_AddRectFilled(dl, sx, sy, sx + sw, sy + sh, rgba(10, 32, 46), 6 * s, SPF_DRAW_FLAG_NONE);
  {
  const float s = (std::min)(sw / 260.0f, sh / 196.0f) * 1.0f;      // the screen's own scale (layout made for 260 x 196)
  const uint32_t lcd = rgba(130, 236, 210), dim = rgba(90, 160, 150);
  if (t < 1.0f) {
    pump_lcd(ui, dl, 15 * s, sx, sy + 80 * s, dim, have_card ? "INSERT CARD" : v.chain, true, sw);
  } else if (reading) {
    std::string dots(1 + (int)(t * 3) % 3, '.');
    pump_lcd(ui, dl, 15 * s, sx, sy + 70 * s, lcd, v.reading + dots, true, sw);
    const float p = (t - 1.0f) / 1.2f;
    ui->UI_DrawList_AddRect(dl, sx + 40 * s, sy + 104 * s, sx + sw - 40 * s, sy + 116 * s, dim, 3 * s, SPF_DRAW_FLAG_NONE, 1);
    ui->UI_DrawList_AddRectFilled(dl, sx + 42 * s, sy + 106 * s, sx + 42 * s + (sw - 84 * s) * p, sy + 114 * s, lcd, 2 * s, SPF_DRAW_FLAG_NONE);
  } else if (have_card && t < zip_end) {                // 0.8.32: the ZIP code, typed key by key
    pump_lcd(ui, dl, 14 * s, sx, sy + 56 * s, dim, v.zip_w, true, sw);
    const int typed = (std::min)((int)v.zip.size(), (int)((t - 2.4f) / 0.3f) + (t >= 2.4f ? 1 : 0));
    std::string shown;
    for (int i = 0; i < (int)v.zip.size(); ++i) shown += i < typed ? "* " : "_ ";
    pump_lcd(ui, dl, 24 * s, sx, sy + 92 * s, lcd, shown, true, sw);
  } else if (!have_card) {                               // join offer
    pump_lcd(ui, dl, 18 * s, sx, sy + 40 * s, lcd, v.chain, true, sw);
    pump_lcd(ui, dl, 13 * s, sx, sy + 82 * s, lcd, v.shower, true, sw);
    pump_lcd(ui, dl, 12 * s, sx, sy + 110 * s, dim, v.next, true, sw);
  } else {
    pump_lcd(ui, dl, 18 * s, sx + 12 * s, sy + 12 * s, lcd, v.chain);
    std::string tw = v.tier; for (auto& ch : tw) ch = (char)std::toupper((unsigned char)ch);
    float bw = 0, bh = 0;
    if (ui->UI_CalcTextSizeWithFont) ui->UI_CalcTextSizeWithFont(SPF_FONT_MONOSPACE, 12 * s, tw.c_str(), &bw, &bh);
    bw += 16 * s;
    ui->UI_DrawList_AddRectFilled(dl, sx + sw - bw - 12 * s, sy + 14 * s, sx + sw - 12 * s, sy + 34 * s, pump_tier_col(v.tier), 10 * s, SPF_DRAW_FLAG_NONE);
    pump_lcd(ui, dl, 12 * s, sx + sw - bw - 4 * s, sy + 17 * s, rgba(20, 20, 24), tw);
    const float up = pump_ease((t - zip_end - 0.2f) / 1.4f);   // the numbers count up
    pump_lcd(ui, dl, 28 * s, sx + 12 * s, sy + 48 * s, lcd, "+" + pump_num((int)(v.earned * up)) + " " + v.pts);
    pump_lcd(ui, dl, 14 * s, sx + 12 * s, sy + 88 * s, dim, v.total_w + "  " + pump_num(v.total - v.earned + (int)(v.earned * up)));
    if (!v.shower.empty() && t > zip_end + 1.4f) pump_lcd(ui, dl, 13 * s, sx + 12 * s, sy + 112 * s, rgba(255, 210, 110), v.shower);
    if (!v.next.empty()) {
      pump_lcd(ui, dl, 11.5f * s, sx + 12 * s, sy + 140 * s, dim, v.next);
      ui->UI_DrawList_AddRect(dl, sx + 12 * s, sy + 160 * s, sx + sw - 12 * s, sy + 172 * s, dim, 4 * s, SPF_DRAW_FLAG_NONE, 1);
      ui->UI_DrawList_AddRectFilled(dl, sx + 14 * s, sy + 162 * s, sx + 14 * s + (sw - 28 * s) * v.next_frac * up, sy + 170 * s,
                                    pump_tier_col(v.tier), 3 * s, SPF_DRAW_FLAG_NONE);
    }
  }
  // closing message
  if (g_pump_closing > 0) {
    ui->UI_DrawList_AddRectFilled(dl, sx, sy + sh - 34 * s, sx + sw, sy + sh, rgba(10, 32, 46), 6 * s, SPF_DRAW_FLAG_NONE);
    pump_lcd(ui, dl, 13 * s, sx, sy + sh - 28 * s, lcd, have_card ? "TAKE YOUR CARD" : "THANK YOU", true, sw);
  }
  }
  (void)s_outer;

  // soft keys under the screen (clickable once the card is read)
  float mx = 0, my = 0;
  if (ui->UI_GetMousePos) ui->UI_GetMousePos(&mx, &my);
  const bool click = interactive && ui->UI_IsMouseClicked && ui->UI_IsMouseClicked(SPF_MOUSE_BUTTON_LEFT);
  const int n = (int)v.opts.size();
  const float ky = term ? y + 432 * k : sy + sh + 16 * s, kh = term ? 39 * k : 34 * s, gap = 8 * s, depth = term ? 2 * s : 3 * s;
  const float soft_x[3] = {132, 265, 399};
  const bool mouse_down = interactive && ui->UI_IsMouseDown && ui->UI_IsMouseDown(SPF_MOUSE_BUTTON_LEFT);
  for (int i = 0; i < n; ++i) {
    const int slot = term && n == 2 ? i * 2 : i;
    const float kw = term ? 109 * k : (sw - gap * (n - 1)) / n, kx = term ? x + soft_x[slot] * k : sx + i * (kw + gap);
    const bool hov = interactive && mx >= kx && mx < kx + kw && my >= ky && my < ky + kh;
    const bool toggle = v.opts[i].first.rfind("t_", 0) == 0;
    const bool picked = !toggle && g_pump_picked == v.opts[i].first;
    const bool down = (hov && mouse_down) || now - g_pump_soft_at[i] < 0.16;
    const float dy = down ? depth : 0;
    if (term) {                                         // the art's key: light it, darken it while pushed
      if (picked) ui->UI_DrawList_AddRectFilled(dl, kx, ky, kx + kw, ky + kh, rgba(242, 173, 46, 210), 6 * s, SPF_DRAW_FLAG_NONE);
      else if (hov) ui->UI_DrawList_AddRectFilled(dl, kx, ky, kx + kw, ky + kh, rgba(255, 255, 255, 40), 6 * s, SPF_DRAW_FLAG_NONE);
      if (down) ui->UI_DrawList_AddRectFilled(dl, kx, ky, kx + kw, ky + kh, rgba(0, 0, 0, 110), 6 * s, SPF_DRAW_FLAG_NONE);
    } else {
      ui->UI_DrawList_AddRectFilled(dl, kx, ky + depth, kx + kw, ky + kh + depth, rgba(24, 26, 30), 8 * s, SPF_DRAW_FLAG_NONE);
      ui->UI_DrawList_AddRectFilled(dl, kx, ky + dy, kx + kw, ky + kh + dy,
                                    picked ? rgba(242, 173, 46) : hov ? rgba(86, 92, 104) : rgba(66, 70, 80), 8 * s, SPF_DRAW_FLAG_NONE);
      ui->UI_DrawList_AddRect(dl, kx, ky + dy, kx + kw, ky + kh + dy, rgba(110, 116, 128), 8 * s, SPF_DRAW_FLAG_NONE, 1);
    }
    pump_text(ui, dl, 12 * s, kx, ky + (kh - 14 * s) / 2 + dy, interactive ? (picked ? rgba(20, 20, 24) : rgba(240, 240, 240)) : rgba(150, 150, 150),
              v.opts[i].second, true, kw);
    if (hov && click && toggle) {                      // flips something, the terminal stays up
      g_pump_soft_at[i] = now;
      pump_pick(v.opts[i].first);
      g_pump_t0 = now - (std::min)(t, v.secs - 5.0f);
    } else if (hov && click && g_pump_picked.empty()) {
      g_pump_soft_at[i] = now;
      g_pump_picked = v.opts[i].first;
      pump_pick(g_pump_picked);
      if (g_pump_picked == "receipt") g_pump_print = now;
      if (g_pump_picked == "done" || g_pump_picked == "no") g_pump_closing = now;
      else g_pump_t0 = now - (std::min)(t, v.secs - 4.0f); // a few seconds more to see what it did
    }
  }
  // the keypad: the terminal presses the ZIP digits itself (then #); afterwards the keys can be clicked for fun
  const char* keys[] = {"1", "2", "3", "4", "5", "6", "7", "8", "9", "*", "0", "#"};
  if (have_card && !v.zip.empty()) {
    for (int d = 0; d <= (int)v.zip.size(); ++d) {
      const float at = 2.4f + 0.3f * (float)d;
      if (t >= at && t < at + 0.05f) {
        const int idx = d == (int)v.zip.size() ? 11 : (v.zip[d] == '0' ? 10 : v.zip[d] - '1');
        if (now - g_pump_key_at[idx] > 0.2) g_pump_key_at[idx] = now;
      }
    }
  }
  const float kpy = ky + kh + 18 * s, kpw = term ? 88 * k : 58 * s, kph = term ? 51 * k : 30 * s, kpx = x + (W - 3 * kpw - 2 * 12 * s) / 2;
  const float col_x[3] = {166, 276, 386}, row_y[4] = {517, 583, 649, 715};
  for (int i = 0; i < 12; ++i) {
    const float bx = term ? x + col_x[i % 3] * k : kpx + (i % 3) * (kpw + 12 * s), by = term ? y + row_y[i / 3] * k : kpy + (i / 3) * (kph + 8 * s);
    const bool hov = interactive && mx >= bx && mx < bx + kpw && my >= by && my < by + kph;
    if (hov && click) { g_pump_key_at[i] = now; pump_pick(std::string("key") + keys[i]); }
    const bool down = (hov && mouse_down) || now - g_pump_key_at[i] < 0.14;
    const float dy = down ? depth : 0;
    if (term) {
      if (hov) ui->UI_DrawList_AddRectFilled(dl, bx, by, bx + kpw, by + kph, rgba(255, 255, 255, 30), 8 * s, SPF_DRAW_FLAG_NONE);
      if (down) {
        ui->UI_DrawList_AddRectFilled(dl, bx, by, bx + kpw, by + kph, rgba(0, 0, 0, 120), 8 * s, SPF_DRAW_FLAG_NONE);
        ui->UI_DrawList_AddRect(dl, bx + 1, by + 1, bx + kpw - 1, by + kph - 1, rgba(0, 0, 0, 160), 8 * s, SPF_DRAW_FLAG_NONE, 2 * s);
      }
      continue;
    }
    ui->UI_DrawList_AddRectFilled(dl, bx, by + depth, bx + kpw, by + kph + depth, rgba(22, 24, 28), 6 * s, SPF_DRAW_FLAG_NONE);
    ui->UI_DrawList_AddRectFilled(dl, bx, by + dy, bx + kpw, by + kph + dy, down ? rgba(96, 102, 114) : hov ? rgba(84, 88, 98) : rgba(74, 78, 88),
                                  6 * s, SPF_DRAW_FLAG_NONE);
    pump_text(ui, dl, 13 * s, bx, by + 7 * s + dy, rgba(220, 220, 220), keys[i], true, kpw);
  }
  // 0.8.35: the program's perks, a sticker on the pump beside the terminal (fades in once the card is in)
  if (v.perks.size() > 1) {
    const float a = pump_ease((t - 1.0f) / 0.6f) * (g_pump_closing > 0 ? 1 - pump_ease(tc / 0.5f) : 1.0f);
    if (a > 0.01f) {
      const int al = (int)(255 * a);
      const float pw = 230 * s, lh = 19 * s, ph = (40 + lh / s * (float)(v.perks.size() - 1) + 10) * s;
      const float px = x - pw - 18 * s, py = y + H - ph - 40 * s;
      ui->UI_DrawList_AddRectFilled(dl, px + 4 * s, py + 5 * s, px + pw + 4 * s, py + ph + 5 * s, rgba(0, 0, 0, (int)(90 * a)), 10 * s, SPF_DRAW_FLAG_NONE);
      ui->UI_DrawList_AddRectFilled(dl, px, py, px + pw, py + ph, rgba(246, 244, 238, al), 10 * s, SPF_DRAW_FLAG_NONE);
      ui->UI_DrawList_AddRectFilled(dl, px, py, px + pw, py + 30 * s, rgba(214, 48, 49, al), 10 * s, SPF_DRAW_FLAG_ROUND_CORNERS_TOP);
      pump_text(ui, dl, 13 * s, px, py + 7 * s, rgba(255, 255, 255, al), v.perks[0], true, pw, SPF_FONT_BOLD);
      for (size_t i = 1; i < v.perks.size(); ++i) {
        const float ly = py + 38 * s + lh * (float)(i - 1);
        ui->UI_DrawList_AddCircleFilled(dl, px + 14 * s, ly + 8 * s, 3 * s, rgba(214, 48, 49, al), 10);
        pump_text(ui, dl, 12 * s, px + 24 * s, ly, rgba(36, 36, 40, al), v.perks[i]);
      }
    }
  }
  // the receipt: out of the bottom, line by line
  if (g_pump_print > 0 && !v.receipt.empty()) {
    const float pt = (float)(now - g_pump_print), grow = pump_ease(pt / 1.6f);
    const float pw = 170 * s, px = x + (W - pw) / 2, py = y + H - 6 * s, ph = (24 + 16 * (float)v.receipt.size()) * s * grow;
    ui->UI_DrawList_AddRectFilled(dl, px, py, px + pw, py + ph, rgba(244, 242, 236), 2 * s, SPF_DRAW_FLAG_NONE);
    if (ui->UI_DrawList_PushClipRect) ui->UI_DrawList_PushClipRect(dl, px, py, px + pw, py + ph, true);
    for (size_t i = 0; i < v.receipt.size(); ++i)
      pump_text(ui, dl, 11 * s, px + 10 * s, py + ph - (24 + 16 * (float)v.receipt.size()) * s + (10 + 16 * (float)i) * s,
                rgba(40, 40, 40), v.receipt[i]);
    if (ui->UI_DrawList_PopClipRect) ui->UI_DrawList_PopClipRect(dl);
    ui->UI_DrawList_AddRectFilled(dl, x + (W - 190 * s) / 2, y + H - 10 * s, x + (W + 190 * s) / 2, y + H - 2 * s, rgba(8, 8, 10), 3 * s, SPF_DRAW_FLAG_NONE);
  }
  if (interactive) draw_inv_cursor(ui);
}
