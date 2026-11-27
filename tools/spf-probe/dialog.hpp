// 0.8.75: the scene dialogue overlay (the maintainer: "an overlay with the police officer - a man or a woman by the voice").
// A visual-novel style box at the bottom of the screen - the speaker's name and the line - and the speaker's portrait
// standing on its right end (GPT REQ_093: 26 characters x neutral / stern / friendly, original art, the app's data
// folder). Our own drawing; nothing taken from the reference picture.
//   DIALOG show\t<portrait png path or ->\t<name>\t<line>\t<seconds>     shows / replaces the line, then fades out
//   DIALOG hide                                                         fades out now
// 0.8.76 (the maintainer: "a pay & skip button - no waiting through the whole talk"; "show the cursor while the police
// overlay is on - the head then stops turning"): an optional 6th field is a button's label; while it shows, the mouse
// is ours (cursor drawn, the game's look held) and a click queues the event "dialog" {seq, act:"skip"}.
// Only a picture: no game write (multiplayer is fine). The portraits load once per file (SPF texture from file).

struct DialogLine {
  std::string portrait, name, text, button;
  bool right = false;                                 // 0.9.44: he talks from the right (the scale) - its window
  double start = 0, until = 0, fade_from = 0;
  bool on = false;
};
inline std::mutex g_dlg_mutex;
inline DialogLine g_dlg;
inline std::map<std::string, std::tuple<void*, int, int>> g_dlg_tex;   // render thread: path -> (texture, w, h)
inline bool g_dlg_mouse = false;                     // render thread: the mouse handed to the button
// 0.9.44 (the maintainer: "during any dialogue the windows must be reachable - and no window without the ignition"; "only a
// Window button, the engine can be worked out"): Window on every dialogue - a click sets a bit here (1 the left
// window, 4 the right one), the game thread puts the ignition on when needed and works that window
inline std::atomic<int> g_cabctl_req{0};
inline int g_dlg_seq = 0;

inline void handle_dialog(const std::string& line) {     // network thread
  std::lock_guard<std::mutex> lk(g_dlg_mutex);
  const double now = lights_now();
  if (line == "DIALOG hide") {
    if (g_dlg.on && g_dlg.fade_from <= 0) g_dlg.fade_from = now;
    g_dlg.button.clear();
    return;
  }
  // DIALOG show\t...
  std::vector<std::string> f;
  size_t a = line.find('\t');
  while (a != std::string::npos) {
    size_t b = line.find('\t', a + 1);
    f.push_back(line.substr(a + 1, b == std::string::npos ? std::string::npos : b - a - 1));
    a = b;
  }
  if (f.size() < 4) return;
  const bool same = g_dlg.on && g_dlg.fade_from <= 0 && g_dlg.name == f[1];
  g_dlg.portrait = f[0] == "-" ? "" : f[0];
  g_dlg.name = f[1].substr(0, 60);
  g_dlg.text = f[2].substr(0, 400);
  const double secs = (std::max)(1.0, (std::min)(30.0, std::atof(f[3].c_str())));
  if (!same) g_dlg.start = now;                       // the same speaker goes on: no new slide-in
  g_dlg.until = now + secs;
  g_dlg.button = f.size() > 4 && f[4] != "-" ? f[4].substr(0, 40) : std::string();
  g_dlg.right = f.size() > 5 && f[5] == "R";          // 0.9.44: optional 6th field, the side (L / R)
  g_dlg.fade_from = 0;
  g_dlg.on = true;
}

inline void dialog_mouse(SPF_UI_API* ui, bool want) {  // render thread: the mouse to our button and back
  if (want == g_dlg_mouse) return;
  g_dlg_mouse = want;
  if (g_inv_open.load()) return;                       // the inventory owns it now
  if (ui->UI_SetMouseBlockState) ui->UI_SetMouseBlockState(want, want, want);
  if (ui->UI_SetMouseOverride) ui->UI_SetMouseOverride(want);
}

inline void dialog_frame(SPF_UI_API* ui, float vw, float vh) {   // render thread
  DialogLine d;
  {
    std::lock_guard<std::mutex> lk(g_dlg_mutex);
    d = g_dlg;
  }
  dialog_mouse(ui, d.on && d.fade_from <= 0);              // 0.9.44: Window / Engine on every line - the mouse is ours
  if (!d.on) return;
  const double now = lights_now();
  float k = 1.0f;
  if (d.fade_from <= 0 && now >= d.until) {
    std::lock_guard<std::mutex> lk(g_dlg_mutex);
    g_dlg.fade_from = d.fade_from = now;
  }
  if (d.fade_from > 0) {
    k = 1.0f - (float)((now - d.fade_from) / 0.5);
    if (k <= 0) { std::lock_guard<std::mutex> lk(g_dlg_mutex); g_dlg.on = false; return; }
  }
  const float in = (float)(std::min)(1.0, (now - d.start) / 0.35);
  k *= in;
  if (!ui->UI_GetForegroundDrawList) return;
  SPF_DrawList_Handle dl = ui->UI_GetForegroundDrawList();
  const float s = (std::max)(0.7f, vh / 1080.0f);
  auto col = [&](int r, int g, int b, float a) { return lights_rgba(r, g, b, a * k); };
  // the box: bottom, from the left gutter to past the portrait's middle
  const float bx0 = vw * 0.06f, bx1 = vw * 0.80f, by1 = vh * 0.955f, by0 = by1 - 150 * s;
  // the portrait: stands on the box's right end, slides in a little
  void* tex = nullptr; int tw = 0, th = 0;
  if (!d.portrait.empty() && ui->UI_CreateTextureFromFile) {
    auto it = g_dlg_tex.find(d.portrait);
    if (it == g_dlg_tex.end()) {
      int w = 0, h = 0;
      void* t = ui->UI_CreateTextureFromFile(d.portrait.c_str(), &w, &h);
      if (!t) log_line("dialog", "portrait not loaded: " + d.portrait);
      it = g_dlg_tex.emplace(d.portrait, std::make_tuple(t, w, h)).first;
    }
    tex = std::get<0>(it->second); tw = std::get<1>(it->second); th = std::get<2>(it->second);
  }
  if (tex && tw > 0 && th > 0 && ui->UI_DrawList_AddImage) {
    const float ph = vh * 0.60f, pw = ph * (float)tw / (float)th;
    const float px1 = vw * 0.955f + (1.0f - in) * 40 * s, px0 = px1 - pw, py1 = by1 + 6 * s, py0 = py1 - ph;
    ui->UI_DrawList_AddImage(dl, tex, px0, py0, px1, py1, 0, 0, 1, 1, lights_rgba(255, 255, 255, k));
  }
  ui->UI_DrawList_AddRectFilled(dl, bx0, by0, bx1, by1, col(10, 12, 16, 0.86f), 10 * s, SPF_DRAW_FLAG_NONE);
  ui->UI_DrawList_AddRectFilled(dl, bx0, by0, bx0 + 5 * s, by1, col(242, 173, 46, 0.95f), 0, SPF_DRAW_FLAG_NONE);   // our amber edge
  const float tx = bx0 + 26 * s, wrap = (bx1 - tx) - 30 * s;
  if (ui->UI_DrawList_AddTextWithFont) {
    ui->UI_DrawList_AddTextWithFont(dl, SPF_FONT_BOLD, 24 * s, tx, by0 + 16 * s, col(242, 173, 46, 1), d.name.c_str(), 0);
    ui->UI_DrawList_AddTextWithFont(dl, SPF_FONT_REGULAR, 26 * s, tx, by0 + 52 * s, col(236, 239, 244, 1), d.text.c_str(), wrap);
  } else {
    ui->UI_DrawList_AddText(dl, tx, by0 + 16 * s, col(242, 173, 46, 1), d.name.c_str());
    ui->UI_DrawList_AddText(dl, tx, by0 + 52 * s, col(236, 239, 244, 1), d.text.c_str());
  }
  // 0.9.44: Window, on the box's top right (before the portrait) - the window on his side
  if (d.fade_from <= 0) {
    const float fs = 20 * s, bw = 130 * s, bh = 40 * s, qy1 = by0 - 12 * s, qy0 = qy1 - bh, x1 = bx1, x0 = x1 - bw;
    float mx = -1, my = -1;
    if (ui->UI_GetMousePos) ui->UI_GetMousePos(&mx, &my);
    const bool hov = mx >= x0 && mx <= x1 && my >= qy0 && my <= qy1;
    ui->UI_DrawList_AddRectFilled(dl, x0, qy0, x1, qy1, hov ? col(70, 78, 92, 1) : col(34, 38, 46, 0.92f), 8 * s, SPF_DRAW_FLAG_NONE);
    ui->UI_DrawList_AddRect(dl, x0, qy0, x1, qy1, col(242, 173, 46, 0.8f), 8 * s, SPF_DRAW_FLAG_NONE, 1.5f * s);
    const char* label = "Window";
    float lw = 0, lh = 0;
    if (ui->UI_CalcTextSizeWithFont) ui->UI_CalcTextSizeWithFont(SPF_FONT_BOLD, fs, label, &lw, &lh);
    if (ui->UI_DrawList_AddTextWithFont)
      ui->UI_DrawList_AddTextWithFont(dl, SPF_FONT_BOLD, fs, x0 + (bw - lw) / 2, qy0 + (bh - fs) / 2, col(236, 239, 244, 1), label, 0);
    if (hov && ui->UI_IsMouseClicked && ui->UI_IsMouseClicked(SPF_MOUSE_BUTTON_LEFT)) g_cabctl_req.fetch_or(d.right ? 4 : 1);
    if (d.button.empty()) draw_inv_cursor(ui);
  }
  // 0.8.76: the button, on the box's top left (the portrait stands on its right)
  if (!d.button.empty() && d.fade_from <= 0) {
    const float fs = 22 * s;
    float lw = 0, lh = 0;
    if (ui->UI_CalcTextSizeWithFont) ui->UI_CalcTextSizeWithFont(SPF_FONT_BOLD, fs, d.button.c_str(), &lw, &lh);
    else if (ui->UI_CalcTextSize) ui->UI_CalcTextSize(d.button.c_str(), &lw, &lh);
    if (lw <= 0) lw = 9.0f * s * (float)d.button.size();
    const float qx0 = bx0, qx1 = bx0 + lw + 44 * s, qy1 = by0 - 12 * s, qy0 = qy1 - 46 * s;
    float mx = -1, my = -1;
    if (ui->UI_GetMousePos) ui->UI_GetMousePos(&mx, &my);
    const bool hov = mx >= qx0 && mx <= qx1 && my >= qy0 && my <= qy1;
    ui->UI_DrawList_AddRectFilled(dl, qx0, qy0, qx1, qy1, hov ? col(255, 190, 70, 1) : col(242, 173, 46, 0.95f), 8 * s,
                                  SPF_DRAW_FLAG_NONE);
    if (ui->UI_DrawList_AddTextWithFont)
      ui->UI_DrawList_AddTextWithFont(dl, SPF_FONT_BOLD, fs, qx0 + 22 * s, qy0 + (46 * s - fs) / 2, col(20, 16, 6, 1),
                                      d.button.c_str(), 0);
    else
      ui->UI_DrawList_AddText(dl, qx0 + 22 * s, qy0 + 14 * s, col(20, 16, 6, 1), d.button.c_str());
    if (hov && ui->UI_IsMouseClicked && ui->UI_IsMouseClicked(SPF_MOUSE_BUTTON_LEFT)) {
      int seq;
      {
        std::lock_guard<std::mutex> lk(g_dlg_mutex);
        seq = ++g_dlg_seq;
        g_dlg.button.clear();
        g_dlg.fade_from = lights_now();
      }
      snapshot_and_queue("dialog", "{\"seq\":" + std::to_string(seq) + ",\"act\":\"skip\"}");
      log_line("dialog", "skip clicked: " + d.button);
      dialog_mouse(ui, false);
    }
    draw_inv_cursor(ui);
  }
}
