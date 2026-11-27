// 0.5.4: the trucker's phone and notifications, drawn over the game (SPF UI / ImGui).
// Included by probe_plugin.cpp inside its anonymous namespace, after log_line() and the command globals.
//
// The companion sends what to show (it knows the needs, the tachograph, the CB, the money):
//   HUD k=v<TAB>k=v...                       fields of the phone (merged, see draw_page_*)
//   TOAST icon<TAB>title<TAB>text<TAB>sec<TAB>style   one notification (style: info good warn bad money cb sms)
//   HUDCFG <on> <phone corner 0-3> <toast corner 0-3> <scale> <toasts on>
//   PHONE open|close|toggle|next
//   PHONESCREEN 0|1|2 <bright>               0.8.8: draw the phone on the cab accessory's screen (screen_stream.hpp);
//                                            0.8.56: 2 = mirror it there and keep the drawn phone (no blue stand-in)
// Keys (SPF keybinds, rebindable): 0 = phone on/off, - = next screen.
// Nothing here talks to the game; it only draws.

struct HudToast { std::string icon, title, text, style; float dur = 6; double born = -1; };
struct Hud {
  std::map<std::string, std::string> kv;
  std::deque<HudToast> toasts;           // waiting + showing
  bool on = true, toasts_on = true;
  int phone_corner = 3, toast_corner = 1;
  float scale = 1.0f;
} g_hud;
std::mutex g_hud_mutex;
std::atomic<bool> g_phone_open{false};
// 0.9.1 (the maintainer's F1 screenshot: "the drawn phone can no longer be closed with Tab"): in the game's menus, on its pause
// and in the main menu our keys are the game's, so Tab could not reach the phone and it stayed over the menu - there
// the drawn phone steps aside by itself and comes back as it was once the game runs again (set by keys_live_tick)
std::atomic<bool> g_phone_away{false};
std::atomic<int> g_phone_page{0};
std::atomic<int> g_phone_screen{0};       // 0.8.8: PHONESCREEN 1 = the phone on the cab accessory's screen;
                                          // 0.8.56: 2 = mirrored there AND drawn as before (screen / cab modes)
std::atomic<float> g_phone_bright{0.65f};  // 0.8.10: its brightness slider (the material emits 600 / 120 nits at 1.0)
// 0.9.2 (the maintainer 2026-10-30: "our phone (.scs) is still black; the drawn one works"): SCREENTEST - 24 s on the cab
// phone's screen, three pictures in turn (screen_stream.hpp), so his eyes say which part fails; -1 = no test running
std::atomic<double> g_screen_test_t0{-1.0};
inline double screen_test_now() {
  return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}
SPF_UI_API* g_ui = nullptr;
struct View {
  bool ok = false, interior = false;
  float ex = 0, ey = 0, ez = 0;         // eye in the cab (meters; x right, y up, z back)
  float bx = 0, by = 0, bz = 0;         // the player's own seat (eye) position, without our movements
  float yaw = 0, pitch = 0, roll = 0;   // head (radians), roll (degrees)
  float hfov = 0, vfov = 0;             // radians
} g_view;
struct Phone3D { bool on = false, flip = false, head = true; float gain = 1.0f, ox = -0.30f, oy = -0.12f, oz = -0.60f, yaw = 0, pitch = 0, height = 0.15f; } g_phone3d;
std::mutex g_view_mutex;
float g_phone_anim = 0.0f;               // 0 hidden .. 1 shown (render thread)
const int PHONE_PAGES = 5;

inline uint32_t rgba(int r, int g, int b, int a = 255) {
  return (uint32_t(a) << 24) | (uint32_t(b) << 16) | (uint32_t(g) << 8) | uint32_t(r);
}
inline uint32_t fade(uint32_t c, float a) {
  float k = a < 0 ? 0 : (a > 1 ? 1 : a);
  return (c & 0x00FFFFFFu) | (uint32_t(((c >> 24) & 0xFF) * k) << 24);
}

const char* hud_icon(const std::string& n) {
  static const std::map<std::string, const char*> icons = {
      {"coffee", ICON_FA_MUG_HOT}, {"water", ICON_FA_DROPLET}, {"food", ICON_FA_BURGER}, {"stretch", ICON_FA_PERSON_WALKING},
      {"sleep", ICON_FA_BED}, {"clock", ICON_FA_CLOCK}, {"sun", ICON_FA_SUN}, {"rain", ICON_FA_CLOUD_RAIN},
      {"snow", ICON_FA_SNOWFLAKE}, {"night", ICON_FA_MOON}, {"money", ICON_FA_COINS}, {"cb", ICON_FA_TOWER_BROADCAST},
      {"fuel", ICON_FA_GAS_PUMP}, {"place", ICON_FA_LOCATION_DOT}, {"route", ICON_FA_ROUTE}, {"scale", ICON_FA_SCALE_BALANCED},
      {"warn", ICON_FA_TRIANGLE_EXCLAMATION}, {"sms", ICON_FA_MESSAGE}, {"mail", ICON_FA_ENVELOPE}, {"truck", ICON_FA_TRUCK},
      {"temp", ICON_FA_TEMPERATURE_HALF}, {"wallet", ICON_FA_WALLET}, {"user", ICON_FA_USER}, {"bolt", ICON_FA_BOLT},
      {"flag", ICON_FA_FLAG_CHECKERED}, {"map", ICON_FA_MAP}, {"chat", ICON_FA_COMMENT}};
  auto it = icons.find(n);
  return it != icons.end() ? it->second : ICON_FA_BOLT;
}

uint32_t style_color(const std::string& s) {
  if (s == "good") return rgba(46, 204, 113);
  if (s == "warn") return rgba(243, 156, 18);
  if (s == "bad") return rgba(231, 76, 60);
  if (s == "money") return rgba(241, 196, 15);
  if (s == "cb") return rgba(230, 126, 34);
  if (s == "sms") return rgba(52, 199, 89);
  return rgba(52, 152, 219);
}

std::vector<std::string> split(const std::string& s, char sep) {
  std::vector<std::string> out; std::string cur;
  for (char c : s) { if (c == sep) { out.push_back(cur); cur.clear(); } else cur += c; }
  out.push_back(cur);
  return out;
}

void handle_hud(const std::string& line) {            // network thread
  std::lock_guard<std::mutex> lk(g_hud_mutex);
  if (line.rfind("HUD ", 0) == 0) {
    for (const auto& kv : split(line.substr(4), '\t')) {
      size_t eq = kv.find('=');
      if (eq != std::string::npos && eq > 0 && kv.size() < 600) g_hud.kv[kv.substr(0, eq)] = kv.substr(eq + 1);
    }
    if (g_hud.kv.size() > 200) g_hud.kv.clear();
  } else if (line.rfind("TOAST ", 0) == 0) {
    auto p = split(line.substr(6), '\t');
    HudToast t;
    t.icon = p.size() > 0 ? p[0] : ""; t.title = p.size() > 1 ? p[1] : ""; t.text = p.size() > 2 ? p[2] : "";
    t.dur = p.size() > 3 ? (std::max)(2.0f, (std::min)(30.0f, (float)std::atof(p[3].c_str()))) : 6.0f;
    t.style = p.size() > 4 ? p[4] : "info";
    if (g_hud.toasts.size() < 12) g_hud.toasts.push_back(t);
  } else if (line.rfind("HUDCFG ", 0) == 0) {
    std::istringstream in(line.substr(7));
    int on = 1, pc = 3, tc = 1, ton = 1; float sc = 1;
    in >> on >> pc >> tc >> sc >> ton;
    if (!in.fail()) {
      g_hud.on = on != 0; g_hud.phone_corner = pc & 3; g_hud.toast_corner = tc & 3;
      g_hud.scale = (std::max)(0.5f, (std::min)(2.0f, sc)); g_hud.toasts_on = ton != 0;
    }
  } else if (line.rfind("PHONE3D ", 0) == 0) {          // 0.5.6: <on> ox oy oz yaw pitch height flip
    std::istringstream in(line.substr(8));
    int on = 0, flip = 0; Phone3D p;
    in >> on >> p.ox >> p.oy >> p.oz >> p.yaw >> p.pitch >> p.height >> flip;
    if (!in.fail()) {
      int head = 1;                                       // 0.6.3: optional 9th value, follow the head sway (default on)
      if (in >> head) p.head = head != 0;
      float gain = 1.0f;                                  // 0.6.6: optional 10th value, sway compensation (1 = 100 %)
      if (in >> gain) p.gain = (std::max)(0.0f, (std::min)(4.0f, gain));
      auto c = [](float v, float m) { return v < -m ? -m : (v > m ? m : v); };
      p.on = on != 0; p.flip = flip != 0;
      p.ox = c(p.ox, 1.5f); p.oy = c(p.oy, 1.0f); p.oz = c(p.oz, 1.5f); p.yaw = c(p.yaw, 90); p.pitch = c(p.pitch, 90);
      p.height = (std::max)(0.05f, (std::min)(0.6f, p.height));
      std::lock_guard<std::mutex> lk2(g_view_mutex);
      g_phone3d = p;
    }
  } else if (line.rfind("PHONESCREEN ", 0) == 0) {     // 0.8.8: <on> - the phone on our cab accessory (REQ_052)
    std::istringstream in(line.substr(12));
    int on = 0, bright = 65;
    in >> on;
    if (in >> bright) g_phone_bright = (std::max)(0.1f, (std::min)(1.0f, bright / 100.0f));   // 0.8.10: the brightness slider
    g_phone_screen = (std::max)(0, (std::min)(2, on));
  } else if (line == "SCREENTEST") {                    // 0.9.2: the cab phone's screen test (24 s)
    g_screen_test_t0 = screen_test_now();
    log_line("screen", "screen test started: 1 pink (ours, swapped in) / 2 the game's own / 3 the phone - 4 s each, twice");
  } else if (line.rfind("PHONE ", 0) == 0) {
    std::string a = line.substr(6);
    if (a == "open") g_phone_open = true;
    else if (a == "close") g_phone_open = false;
    else if (a == "toggle") g_phone_open = !g_phone_open.load();
#ifdef TL_BASE
    else if (a == "next" || a == "prev") g_phone_page = g_phone_page.load() == 0 ? 4 : 0;   // home <-> the map (page 4)
#else
    else if (a == "next") g_phone_page = (g_phone_page.load() + 1) % PHONE_PAGES;
    else if (a == "prev") g_phone_page = (g_phone_page.load() + PHONE_PAGES - 1) % PHONE_PAGES;
#endif
  }
}

void on_phone_key(const char* action_id, void*) {
  std::string id = action_id ? action_id : "";
  auto ends = [&](const std::string& t) { size_t n = t.size(); return id.size() >= n && id.compare(id.size() - n, n, t) == 0; };
  if (ends("toggle")) g_phone_open = !g_phone_open.load();
  else if (ends("next") || ends("prev")) {             // 0.6.3: "<" back, ">" next
#ifdef TL_BASE
    g_phone_page = g_phone_page.load() == 0 ? 4 : 0;
#else
    g_phone_page = (g_phone_page.load() + (ends("next") ? 1 : PHONE_PAGES - 1)) % PHONE_PAGES;
#endif
    g_phone_open = true;
  }
}

// ---- drawing helpers (render thread) ----------------------------------------------------------
// 0.5.6: the phone as an object in the cab. The camera (game thread) is copied here every frame;
// the phone is a 300 x 600 "phone units" rectangle placed in the cab, and every point of it is projected
// to the screen like the game would (head position, head rotation, FOV). Text cannot be skewed: it is
// placed and sized by the projection, which looks right while the phone roughly faces the driver.

void capture_view(const SPF_TruckData* td = nullptr) {   // game thread, every truck-data frame
  View v;
  if (g_cam && g_cam->Cam_GetCurrentCamera && g_cam->Cam_GetInteriorSeatPos && g_cam->Cam_GetInteriorHeadRot) {
    v.interior = cab_camera_active();
    // 0.8.45: the cab camera's seat / head only while it is the active camera (the 23:05 crash: read every frame while
    // out on foot)
    bool ok = v.interior && g_cam->Cam_GetInteriorSeatPos(&v.ex, &v.ey, &v.ez) &&
              g_cam->Cam_GetInteriorHeadRot(&v.yaw, &v.pitch);
    v.bx = v.ex; v.by = v.ey; v.bz = v.ez;
    // 0.6.5: TruckerLifeCore.log (0.6.4) showed the "seat position" is NOT the setting: it already holds the body's sway
    // (3-4 cm back when accelerating, forward when braking), and head_offset = that sway + the lean when looking
    // aside. The phone hung on the seat position, so it swung with the head. Now: the phone hangs on the seat's
    // resting point (a slow average, tau 4 s - the sway is gone, a new seat setting is followed); the eye is the
    // real head (head_offset). The switch off = the old behaviour.
    bool follow, ph_on;
    float gain;
    { std::lock_guard<std::mutex> lk(g_view_mutex); follow = g_phone3d.head; ph_on = g_phone3d.on; gain = g_phone3d.gain; }
    static float ax = 0, ay = 0, az = 0;
    static bool have_anchor = false;
    static auto anchor_t = std::chrono::steady_clock::now();
    const float sx = v.ex, sy = v.ey, sz = v.ez;              // the seat position as the game reports it
    if (follow && ok) {
      auto tn = std::chrono::steady_clock::now();
      float dt = std::chrono::duration<float>(tn - anchor_t).count();
      anchor_t = tn;
      if (!have_anchor || !v.interior || std::fabs(sx - ax) + std::fabs(sy - ay) + std::fabs(sz - az) > 0.25f || dt > 1.0f) {
        ax = sx; ay = sy; az = sz; have_anchor = v.interior;   // first frame, another camera, a seat jump, a pause
      } else {
        const float a = dt / (4.0f + dt);
        ax += (sx - ax) * a; ay += (sy - ay) * a; az += (sz - az) * a;
      }
      v.bx = ax; v.by = ay; v.bz = az;
    } else {
      have_anchor = false;
    }
    // 0.6.7: the eye is the real head in BOTH cases (camera moves on or off): the game leans the head forward / aside
    // when looking down or out of the window (~13 cm), on top of the seat position we or the game set
    if (follow && ok && td) {
      const auto& o = td->head_offset.position;
      if (std::fabs(o.x - sx) < 0.6f && std::fabs(o.y - sy) < 0.6f && std::fabs(o.z - sz) < 0.6f) { v.ex = o.x; v.ey = o.y; v.ez = o.z; }
    }
    // 0.6.6/0.6.7: the game's own seat physics (physics_interior_camera, stronger with the air seat) moves the view
    // more than any reported value; the player scales ONLY the short sway (seat minus its 1 s average: braking,
    // accelerating, bumps) - not the slow moves (seat setting, the bunk camera) and not the look-around lean
    static float wx = 0, wy = 0, wz = 0;
    static bool have_w = false;
    static auto w_t = std::chrono::steady_clock::now();
    if (follow && ok) {
      auto tn = std::chrono::steady_clock::now();
      float dt = std::chrono::duration<float>(tn - w_t).count();
      w_t = tn;
      if (!have_w || dt > 1.0f || std::fabs(sx - wx) + std::fabs(sy - wy) + std::fabs(sz - wz) > 0.25f) {
        wx = sx; wy = sy; wz = sz; have_w = true;
      } else {
        const float a = dt / (1.0f + dt);
        wx += (sx - wx) * a; wy += (sy - wy) * a; wz += (sz - wz) * a;
      }
      if (gain != 1.0f) {
        const float k = gain - 1.0f;
        v.ex += (sx - wx) * k; v.ey += (sy - wy) * k; v.ez += (sz - wz) * k;
      }
    } else {
      have_w = false;
    }
    if (v.interior && g_cam->Cam_GetInteriorRoll) g_cam->Cam_GetInteriorRoll(&v.roll);
    float h = 0, vv = 0;
    if (v.interior && g_cam->Cam_GetInteriorFinalFov && g_cam->Cam_GetInteriorFinalFov(&h, &vv) && h > 0) {
      if (h > 3.2f) { h *= 0.0174533f; vv *= 0.0174533f; }        // degrees -> radians
      v.hfov = h; v.vfov = vv;
    }
    v.ok = ok && v.hfov > 0.1f;
  }
  std::lock_guard<std::mutex> lk(g_view_mutex);
  g_view = v;
}

// The draw list SPF hands out is Dear ImGui's ImDrawList. Its first members (CmdBuffer, IdxBuffer,
// VtxBuffer, each an ImVector {int Size; int Capacity; T* Data}) and ImDrawVert {pos, uv, col} have been
// the same for years: enough to move vertices after drawing, so text gets real perspective too.
struct ImVecRaw { int Size; int Capacity; void* Data; };
struct ImDrawListRaw { ImVecRaw CmdBuffer, IdxBuffer, VtxBuffer; };
struct ImDrawVertRaw { float x, y, u, v; uint32_t col; };

struct Proj {                            // phone units (u 0..300, v 0..600) -> screen pixels
  float C[3], A[3], B[3], E[3], R[3], U[3], F[3];
  float th = 1, tv = 1, vw = 0, vh = 0, cr = 1, sr = 0;
  mutable bool behind = false;
  bool setup(const View& v, const Phone3D& ph, float w, float h) {
    if (!v.ok) return false;
    vw = w; vh = h;
    C[0] = v.bx + ph.ox; C[1] = v.by + ph.oy; C[2] = v.bz + ph.oz;
    E[0] = v.ex; E[1] = v.ey; E[2] = v.ez;
    float n[3] = {v.bx - C[0], v.by - C[1], v.bz - C[2]};          // facing the driver's seat...
    float nl = std::sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
    if (nl < 1e-4f) return false;
    float fy = std::atan2(n[0], n[2]) + ph.yaw * 0.0174533f;          // ...then turned by the player
    float fp = std::asin(n[1] / nl) + ph.pitch * 0.0174533f;
    float N[3] = {std::sin(fy) * std::cos(fp), std::sin(fp), std::cos(fy) * std::cos(fp)};
    float a[3] = {N[2], 0, -N[0]};                                    // right = up x normal
    float al = std::sqrt(a[0] * a[0] + a[2] * a[2]);
    if (al < 1e-4f) return false;
    a[0] /= al; a[2] /= al;
    float b[3] = {N[1] * a[2] - N[2] * a[1], N[2] * a[0] - N[0] * a[2], N[0] * a[1] - N[1] * a[0]};   // up = normal x right
    float hh = ph.height, ww = hh * 0.5f;
    for (int k = 0; k < 3; ++k) { A[k] = a[k] * ww; B[k] = b[k] * hh; }
    float yaw = ph.flip ? -v.yaw : v.yaw, cp = std::cos(v.pitch), sp = std::sin(v.pitch), cy = std::cos(yaw), sy = std::sin(yaw);
    F[0] = sy * cp; F[1] = sp; F[2] = -cy * cp;                        // where the head looks
    R[0] = cy; R[1] = 0; R[2] = sy;
    U[0] = -sy * sp; U[1] = cp; U[2] = cy * sp;
    th = std::tan(v.hfov / 2); tv = v.vfov > 0.1f ? std::tan(v.vfov / 2) : th * h / w;
    cr = std::cos(-v.roll * 0.0174533f); sr = std::sin(-v.roll * 0.0174533f);
    return true;
  }
  void map(float u, float v, float& x, float& y) const {
    float fu = u / 300.0f - 0.5f, fv = 0.5f - v / 600.0f, d[3];
    for (int k = 0; k < 3; ++k) d[k] = C[k] + A[k] * fu + B[k] * fv - E[k];
    float xc = d[0] * R[0] + d[1] * R[1] + d[2] * R[2], yc = d[0] * U[0] + d[1] * U[1] + d[2] * U[2];
    float zc = d[0] * F[0] + d[1] * F[1] + d[2] * F[2];
    if (zc < 0.03f) { behind = true; zc = 0.03f; }
    float nx = xc / zc / th, ny = yc / zc / tv;
    float rx = nx * cr - ny * sr, ry = nx * sr + ny * cr;
    x = vw / 2 + rx * vw / 2; y = vh / 2 - ry * vh / 2;
  }
  float scale(float u, float v) const {        // screen pixels per phone unit around (u, v)
    float x0, y0, x1, y1, x2, y2;
    map(u, v, x0, y0); map(u + 10, v, x1, y1); map(u, v + 10, x2, y2);
    return 0.05f * (std::hypot(x1 - x0, y1 - y0) + std::hypot(x2 - x0, y2 - y0));
  }
};

struct Pen {
  SPF_UI_API* ui; SPF_DrawList_Handle dl; float s; float a;   // scale, alpha
  const Proj* pj = nullptr;                                   // set: draw in the cab, through the projection
  void poly(const std::vector<float>& px, const std::vector<float>& py, uint32_t c) {
    std::vector<float> X(px.size()), Y(py.size());
    for (size_t i = 0; i < px.size(); ++i) pj->map(px[i], py[i], X[i], Y[i]);
    ui->UI_DrawList_AddConvexPolyFilled(dl, X.data(), Y.data(), (int)X.size(), fade(c, a));
  }
  static void rounded(float x0, float y0, float x1, float y1, float r, std::vector<float>& px, std::vector<float>& py) {
    r = (std::min)(r, (std::min)((x1 - x0) / 2, (y1 - y0) / 2));
    const float cx[4] = {x1 - r, x1 - r, x0 + r, x0 + r}, cy[4] = {y0 + r, y1 - r, y1 - r, y0 + r};
    const float start[4] = {-1.5707963f, 0, 1.5707963f, 3.1415926f};
    for (int k = 0; k < 4; ++k)
      for (int i = 0; i <= 5; ++i) {
        float t = start[k] + 1.5707963f * i / 5;
        px.push_back(cx[k] + r * std::cos(t)); py.push_back(cy[k] + r * std::sin(t));
      }
  }
  void rect(float x0, float y0, float x1, float y1, uint32_t c, float r = 0) {
    if (!pj) { ui->UI_DrawList_AddRectFilled(dl, x0, y0, x1, y1, fade(c, a), r * s, SPF_DRAW_FLAG_NONE); return; }
    std::vector<float> px, py; rounded(x0, y0, x1, y1, r * s, px, py); poly(px, py, c);
  }
  void frame(float x0, float y0, float x1, float y1, uint32_t c, float r, float th) {
    if (!pj) { ui->UI_DrawList_AddRect(dl, x0, y0, x1, y1, fade(c, a), r * s, SPF_DRAW_FLAG_NONE, th * s); return; }
    std::vector<float> px, py; rounded(x0, y0, x1, y1, r * s, px, py);
    std::vector<float> X(px.size()), Y(py.size());
    for (size_t i = 0; i < px.size(); ++i) pj->map(px[i], py[i], X[i], Y[i]);
    ui->UI_DrawList_AddPolyline(dl, X.data(), Y.data(), (int)X.size(), fade(c, a), SPF_DRAW_FLAG_CLOSED, th * pj->scale(x0, y0));
  }
  void circle(float x, float y, float r, uint32_t c) {
    if (!pj) { ui->UI_DrawList_AddCircleFilled(dl, x, y, r, fade(c, a), 32); return; }
    std::vector<float> px, py;
    for (int i = 0; i < 20; ++i) { px.push_back(x + r * std::cos(i * 0.3141593f)); py.push_back(y + r * std::sin(i * 0.3141593f)); }
    poly(px, py, c);
  }
  float width(SPF_Font f, float size, const std::string& t) { float w = 0, h = 0; ui->UI_CalcTextSizeWithFont(f, size * s, t.c_str(), &w, &h); return w; }
  void text(SPF_Font f, float size, float x, float y, uint32_t c, const std::string& t) {
    if (!pj) { ui->UI_DrawList_AddTextWithFont(dl, f, size * s, x, y, fade(c, a), t.c_str(), 0); return; }
    float sx, sy, k = pj->scale(x, y);
    pj->map(x, y, sx, sy);
    if (size * k >= 4) ui->UI_DrawList_AddTextWithFont(dl, f, size * k, sx, sy, fade(c, a), t.c_str(), 0);
  }
  void center(SPF_Font f, float size, float cx, float y, uint32_t c, const std::string& t) { text(f, size, cx - width(f, size, t) / 2, y, c, t); }
  void right(SPF_Font f, float size, float rx, float y, uint32_t c, const std::string& t) { text(f, size, rx - width(f, size, t), y, c, t); }
  std::vector<std::string> wrap(SPF_Font f, float size, const std::string& t, float maxw) {
    std::vector<std::string> lines; std::string cur;
    for (const auto& w : split(t, ' ')) {
      std::string next = cur.empty() ? w : cur + " " + w;
      if (!cur.empty() && width(f, size, next) > maxw) { lines.push_back(cur); cur = w; } else cur = next;
    }
    if (!cur.empty()) lines.push_back(cur);
    return lines;
  }
  void arc(float cx, float cy, float r, float a0, float a1, uint32_t c, float th) {
    if (!pj) {
      ui->UI_DrawList_PathClear(dl);
      ui->UI_DrawList_PathArcTo(dl, cx, cy, r, a0, a1, 48);
      ui->UI_DrawList_PathStroke(dl, fade(c, a), SPF_DRAW_FLAG_NONE, th * s);
      return;
    }
    std::vector<float> X, Y;
    for (int i = 0; i <= 40; ++i) {
      float t = a0 + (a1 - a0) * i / 40, sx, sy;
      pj->map(cx + r * std::cos(t), cy + r * std::sin(t), sx, sy);
      X.push_back(sx); Y.push_back(sy);
    }
    ui->UI_DrawList_AddPolyline(dl, X.data(), Y.data(), (int)X.size(), fade(c, a), SPF_DRAW_FLAG_NONE, th * pj->scale(cx, cy));
  }
};

std::string kv(const std::map<std::string, std::string>& m, const char* k, const char* def = "") {
  auto it = m.find(k); return it != m.end() ? it->second : def;
}
float kvf(const std::map<std::string, std::string>& m, const char* k, float def = 0) {
  auto it = m.find(k); return it != m.end() && !it->second.empty() ? (float)std::atof(it->second.c_str()) : def;
}

const uint32_t INK = rgba(236, 240, 245), MUTED = rgba(150, 160, 175), CARD = rgba(255, 255, 255, 18);

void bar(Pen& p, float x, float y, float w, float frac, uint32_t c) {
  p.rect(x, y, x + w, y + 6 * p.s, rgba(255, 255, 255, 30), 3);
  frac = frac < 0 ? 0 : (frac > 1 ? 1 : frac);
  if (frac > 0.01f) p.rect(x, y, x + w * frac, y + 6 * p.s, c, 3);
}
uint32_t need_color(float v) { return v >= 90 ? rgba(231, 76, 60) : v >= 70 ? rgba(243, 156, 18) : rgba(46, 204, 113); }

#include "radio_line.hpp"

void page_home(Pen& p, const std::map<std::string, std::string>& m, float x, float y, float w) {
  float s = p.s, cx = x + w / 2;
  p.center(SPF_FONT_H1_LARGE_BOLD, 58, cx, y + 6 * s, INK, kv(m, "time", "--:--"));
  std::string wx = kv(m, "wx", "sun");
  p.center(SPF_FONT_REGULAR, 15, cx, y + 76 * s, MUTED,
           std::string(hud_icon(wx)) + "  " + kv(m, "temp") + "   " + kv(m, "day"));
  p.center(SPF_FONT_MEDIUM, 15, cx, y + 98 * s, INK, std::string(ICON_FA_LOCATION_DOT) + "  " + kv(m, "where", "on the road"));
  float cy = y + 130 * s;                                       // the job card
  p.rect(x, cy, x + w, cy + 92 * s, CARD, 14);
  if (kv(m, "job_on") == "1") {
    p.text(SPF_FONT_BOLD, 15, x + 12 * s, cy + 10 * s, INK, std::string(ICON_FA_TRUCK) + "  " + kv(m, "cargo", "Cargo"));
    p.text(SPF_FONT_REGULAR, 14, x + 12 * s, cy + 34 * s, MUTED, kv(m, "from") + "  " + ICON_FA_ROUTE + "  " + kv(m, "to"));
    p.text(SPF_FONT_MEDIUM, 14, x + 12 * s, cy + 60 * s, rgba(241, 196, 15), kv(m, "pay"));
    p.right(SPF_FONT_REGULAR, 14, x + w - 12 * s, cy + 60 * s, MUTED, kv(m, "km"));
  } else {
    p.center(SPF_FONT_BOLD, 17, cx, cy + 24 * s, INK, "Free as a wind");
    p.center(SPF_FONT_REGULAR, 13, cx, cy + 52 * s, MUTED, "no job right now");
  }
  const float radio_h = radio_line(p, m, x, cy + 100 * s, w);        // 0.8.3: the app's radio, when it plays
  float ry = cy + 110 * s + (radio_h > 0 ? radio_h - 2 * s : 0), rr = (radio_h > 0 ? 46 : 54) * s, rcx = cx,
        rcy = ry + rr + 6 * s;                                       // drive-time ring
  float frac = kvf(m, "drive_frac", 0);
  p.arc(rcx, rcy, rr, 0, 6.2831853f, rgba(255, 255, 255, 35), 9);
  if (frac > 0.005f)
    p.arc(rcx, rcy, rr, -1.5707963f, -1.5707963f + 6.2831853f * (frac > 1 ? 1 : frac),
          frac < 0.1f ? rgba(231, 76, 60) : frac < 0.25f ? rgba(243, 156, 18) : rgba(52, 152, 219), 9);
  p.center(SPF_FONT_H2, 26, rcx, rcy - 20 * s, INK, kv(m, "drive_left", "--:--"));
  p.center(SPF_FONT_REGULAR, 12, rcx, rcy + 10 * s, MUTED, "drive left");
  p.center(SPF_FONT_REGULAR, 13, cx, rcy + rr + 16 * s, MUTED, kv(m, "rest_note"));
}

#ifndef TL_BASE    // 0.9.47: the Base phone has the home page and the map only (the addons bring the others)
void page_driver(Pen& p, const std::map<std::string, std::string>& m, float x, float y, float w) {
  float s = p.s, yy = y + 4 * s;
  p.text(SPF_FONT_BOLD, 18, x, yy, INK, "Driver"); yy += 34 * s;
  const char* keys[] = {"n_fatigue", "n_thirst", "n_hunger", "n_stretch"};
  const char* icons[] = {"coffee", "water", "food", "stretch"};
  const char* names[] = {"Sleepy", "Thirsty", "Hungry", "Stiff"};
  for (int i = 0; i < 4; ++i) {
    float v = kvf(m, keys[i], 0);
    p.text(SPF_FONT_REGULAR, 15, x, yy, need_color(v), hud_icon(icons[i]));
    p.text(SPF_FONT_REGULAR, 14, x + 28 * s, yy, INK, names[i]);
    p.right(SPF_FONT_MEDIUM, 14, x + w, yy, INK, std::to_string((int)(v + 0.5f)) + "%");
    bar(p, x + 28 * s, yy + 22 * s, w - 28 * s, v / 100, need_color(v));
    yy += 44 * s;
  }
  std::string carry = kv(m, "carry");
  if (!carry.empty()) {
    p.rect(x, yy, x + w, yy + 34 * s, CARD, 10);
    p.text(SPF_FONT_REGULAR, 13, x + 10 * s, yy + 9 * s, MUTED, "In the cab:  " + carry);
    yy += 46 * s;
  }
  p.text(SPF_FONT_BOLD, 16, x, yy, INK, std::string(ICON_FA_CLOCK) + "  Logbook"); yy += 28 * s;
  const char* tk[] = {"tacho_day", "tacho_week", "tacho_2w"};
  const char* tf[] = {"tacho_day_f", "tacho_week_f", "tacho_2w_f"};
  const char* tn[] = {"Today", "This week", "Two weeks"};
  for (int i = 0; i < 3; ++i) {
    float f = kvf(m, tf[i], 0);
    p.text(SPF_FONT_REGULAR, 13, x, yy, MUTED, tn[i]);
    p.right(SPF_FONT_MEDIUM, 13, x + w, yy, INK, kv(m, tk[i], "-"));
    bar(p, x, yy + 20 * s, w, f, f >= 0.95f ? rgba(231, 76, 60) : f >= 0.8f ? rgba(243, 156, 18) : rgba(52, 152, 219));
    yy += 38 * s;
  }
}

void page_cb(Pen& p, const std::map<std::string, std::string>& m, float x, float y, float w, float h) {
  float s = p.s;
  p.text(SPF_FONT_BOLD, 18, x, y + 4 * s, INK, std::string(ICON_FA_TOWER_BROADCAST) + "  Channel 19");
  struct Msg { std::string who, text; bool me; };
  std::vector<Msg> msgs;
  for (int i = 1; i <= 8; ++i) {
    std::string v = kv(m, ("cb" + std::to_string(i)).c_str());
    if (v.empty()) continue;
    size_t bar_ = v.find('|');
    std::string who = bar_ == std::string::npos ? "" : v.substr(0, bar_);
    msgs.push_back({who, bar_ == std::string::npos ? v : v.substr(bar_ + 1), who == "You"});
  }
  if (msgs.empty()) { p.center(SPF_FONT_REGULAR, 14, x + w / 2, y + h / 2, MUTED, "Quiet on the channel..."); return; }
  float bottom = y + h, top = y + 40 * s, bw = w * 0.82f;
  for (int i = (int)msgs.size() - 1; i >= 0 && bottom > top; --i) {   // newest at the bottom, like a chat
    auto lines = p.wrap(SPF_FONT_REGULAR, 13, msgs[i].text, bw - 20 * s);
    float bh = (22 + 17 * (float)lines.size()) * s + 8 * s;
    if (bottom - bh < top) break;
    float bx = msgs[i].me ? x + w - bw : x, by = bottom - bh;
    p.rect(bx, by, bx + bw, bottom - 4 * s, msgs[i].me ? rgba(10, 132, 255, 200) : rgba(255, 255, 255, 28), 12);
    p.text(SPF_FONT_BOLD, 12, bx + 10 * s, by + 5 * s, msgs[i].me ? INK : rgba(230, 126, 34), msgs[i].who);
    for (size_t k = 0; k < lines.size(); ++k) p.text(SPF_FONT_REGULAR, 13, bx + 10 * s, by + (22 + 17 * k) * s, INK, lines[k]);
    bottom = by - 4 * s;
  }
}

void page_wallet(Pen& p, const std::map<std::string, std::string>& m, float x, float y, float w) {
  float s = p.s, yy = y + 4 * s;
  p.text(SPF_FONT_BOLD, 18, x, yy, INK, std::string(ICON_FA_WALLET) + "  Wallet"); yy += 36 * s;
  p.rect(x, yy, x + w, yy + 74 * s, CARD, 14);
  p.text(SPF_FONT_REGULAR, 13, x + 12 * s, yy + 10 * s, MUTED, "Pending (charged at the next stop)");
  p.text(SPF_FONT_H2, 26, x + 12 * s, yy + 32 * s, rgba(241, 196, 15), kv(m, "pending", "$0"));
  yy += 88 * s;
  std::string money = kv(m, "money");
  if (!money.empty()) { p.text(SPF_FONT_REGULAR, 13, x, yy, MUTED, "Bank"); p.right(SPF_FONT_MEDIUM, 14, x + w, yy, INK, money); yy += 30 * s; }
  int cards = 0;                                          // 0.8.35: the rewards cards (lc1..lc3)
  for (int i = 1; i <= 3; ++i) if (!kv(m, ("lc" + std::to_string(i)).c_str()).empty()) ++cards;
  p.text(SPF_FONT_BOLD, 14, x, yy, INK, "Recent"); yy += 24 * s;
  for (int i = 1; i <= (cards ? 3 : 6); ++i) {
    std::string v = kv(m, ("w" + std::to_string(i)).c_str());
    if (v.empty()) continue;
    size_t b = v.find('|');
    std::string what = b == std::string::npos ? v : v.substr(0, b), sum = b == std::string::npos ? "" : v.substr(b + 1);
    if (what.size() > 26) what = what.substr(0, 25) + "...";
    p.text(SPF_FONT_REGULAR, 13, x, yy, INK, what);
    p.right(SPF_FONT_MEDIUM, 13, x + w, yy, rgba(231, 120, 100), sum);
    yy += 24 * s;
  }
  if (!cards) return;
  yy += 6 * s;
  p.text(SPF_FONT_BOLD, 14, x, yy, INK, "Rewards cards"); yy += 24 * s;
  for (int i = 1; i <= 3; ++i) {                          // chain|tier|points|worth|line 2
    auto f = split(kv(m, ("lc" + std::to_string(i)).c_str()), '|');
    if (f.size() < 5) continue;
    const uint32_t medal = f[1] == "gold" ? rgba(241, 196, 15) : f[1] == "silver" ? rgba(200, 205, 215) : rgba(205, 127, 50);
    p.rect(x, yy, x + w, yy + 44 * s, CARD, 10);
    p.circle(x + 14 * s, yy + 14 * s, 5 * s, medal);
    p.text(SPF_FONT_MEDIUM, 13, x + 26 * s, yy + 6 * s, INK, f[0]);
    p.right(SPF_FONT_MEDIUM, 13, x + w - 10 * s, yy + 6 * s, rgba(120, 220, 140), f[2] + " pts  " + f[3]);
    p.text(SPF_FONT_REGULAR, 11, x + 26 * s, yy + 25 * s, MUTED, f[4]);
    yy += 50 * s;
  }
}

#endif
#include "phone_map.hpp"

void draw_phone_at(Pen& p, const Hud& h, float x, float y, float s) {
  SPF_UI_API* ui = p.ui;
  float pw = 300 * s, ph = 600 * s;
  p.rect(x - 2 * s, y - 2 * s, x + pw + 2 * s, y + ph + 2 * s, rgba(90, 90, 98), 40);   // body
  p.rect(x, y, x + pw, y + ph, rgba(14, 14, 16), 38);
  float sx = x + 9 * s, sy = y + 9 * s, sw = pw - 18 * s, sh = ph - 18 * s;
  p.rect(sx, sy, sx + sw, sy + sh, rgba(18, 24, 38), 30);                                // screen
  if (!p.pj)
    ui->UI_DrawList_AddRectFilledMultiColor(p.dl, sx, sy + 40 * s, sx + sw, sy + sh * 0.55f, fade(rgba(40, 70, 120, 90), p.a),
                                            fade(rgba(90, 50, 120, 70), p.a), fade(rgba(18, 24, 38, 0), p.a), fade(rgba(18, 24, 38, 0), p.a));
  else
    p.rect(sx, sy + 40 * s, sx + sw, sy + sh * 0.45f, rgba(45, 55, 95, 60), 0);
  p.rect(x + pw / 2 - 46 * s, sy + 6 * s, x + pw / 2 + 46 * s, sy + 26 * s, rgba(0, 0, 0), 10);  // the island
  const auto& m = h.kv;
  p.text(SPF_FONT_BOLD, 13, sx + 22 * s, sy + 8 * s, INK, kv(m, "time", "--:--"));      // status bar
  float bat = kvf(m, "battery", 100), bx = sx + sw - 46 * s, by = sy + 10 * s;
  p.frame(bx, by, bx + 26 * s, by + 13 * s, INK, 3, 1.2f);
  p.rect(bx + 26 * s, by + 4 * s, bx + 28 * s, by + 9 * s, INK, 1);
  p.rect(bx + 2 * s, by + 2 * s, bx + 2 * s + 22 * s * (std::max)(0.05f, (std::min)(1.0f, bat / 100)), by + 11 * s,
         bat < 20 ? rgba(231, 76, 60) : bat < 40 ? rgba(243, 156, 18) : rgba(52, 199, 89), 2);
  int sig = (int)kvf(m, "signal", 0);
  for (int i = 0; i < 4; ++i) {
    float bh = (4 + 3 * i) * s, bxx = bx - 30 * s + i * 5 * s;
    p.rect(bxx, by + 13 * s - bh, bxx + 3 * s, by + 13 * s, i < sig ? INK : rgba(255, 255, 255, 50), 1);
  }
  float cx0 = sx + 16 * s, cw = sw - 32 * s, cy0 = sy + 44 * s, ch = sh - 84 * s;
#ifdef TL_BASE
  (void)ch;
  const int page = g_phone_page.load() == 4 ? 4 : 0;          // the Base phone: home (0) and the map (4, as in dev)
  if (page == 0) page_home(p, m, cx0, cy0, cw);
  else page_map(p, m, sx, sy + 36*s, sw, sh - 65*s);
  for (int i = 0; i < 2; ++i)                                                              // page dots
    p.circle(x + pw / 2 + (i - 0.5f) * 14 * s, sy + sh - 22 * s, 3.5f * s, i == (page == 4 ? 1 : 0) ? INK : rgba(255, 255, 255, 60));
#else
  int page = g_phone_page.load() % PHONE_PAGES;
  if (page == 0) page_home(p, m, cx0, cy0, cw);
  else if (page == 1) page_driver(p, m, cx0, cy0, cw);
  else if (page == 2) page_cb(p, m, cx0, cy0, cw, ch);
  else if (page == 3) page_wallet(p, m, cx0, cy0, cw);
  else page_map(p, m, sx, sy + 36*s, sw, sh - 65*s);
  for (int i = 0; i < PHONE_PAGES; ++i)                                                    // page dots
    p.circle(x + pw / 2 + (i - (PHONE_PAGES - 1) / 2.0f) * 14 * s, sy + sh - 22 * s, 3.5f * s, i == page ? INK : rgba(255, 255, 255, 60));
#endif
  p.text(SPF_FONT_BOLD, 15, x + pw / 2 - 56 * s, sy + sh - 32 * s, rgba(255, 255, 255, 150), "<");   // 0.6.3: back / next
  p.text(SPF_FONT_BOLD, 15, x + pw / 2 + 48 * s, sy + sh - 32 * s, rgba(255, 255, 255, 150), ">");
  p.rect(x + pw / 2 - 50 * s, sy + sh - 10 * s, x + pw / 2 + 50 * s, sy + sh - 6 * s, rgba(255, 255, 255, 120), 2);  // home bar
}

void draw_phone(SPF_UI_API* ui, const Hud& h, float vw, float vh, float dt) {
  float target = g_phone_open.load() && h.on && !g_phone_away.load() ? 1.0f : 0.0f;
  g_phone_anim += (target - g_phone_anim) * (std::min)(1.0f, dt * 9.0f);
  if (g_phone_anim < 0.01f) return;
  View v; Phone3D ph;
  { std::lock_guard<std::mutex> lk(g_view_mutex); v = g_view; ph = g_phone3d; }
  if (ph.on && v.interior) {                     // in the cab, mounted where the player put it
    Proj pj;
    if (!pj.setup(v, ph, vw, vh)) return;
    float x0, y0;
    pj.map(150, 300, x0, y0);
    if (pj.behind) return;                       // we look the other way
    SPF_DrawList_Handle dl = ui->UI_GetForegroundDrawList();
    auto* raw = reinterpret_cast<ImDrawListRaw*>(dl);
    bool sane = raw && raw->VtxBuffer.Size >= 0 && raw->VtxBuffer.Capacity >= raw->VtxBuffer.Size &&
                (raw->VtxBuffer.Data != nullptr || raw->VtxBuffer.Size == 0);
    if (sane) {
      // draw it flat at the size it will roughly have on screen (sharp text), then move every vertex
      float x1, y1;
      pj.map(150, 0, x0, y0); pj.map(150, 600, x1, y1);
      float k = std::hypot(x1 - x0, y1 - y0) / 600.0f;
      k = (std::max)(0.4f, (std::min)(k, vh / 620.0f));
      int start = raw->VtxBuffer.Size;
      Pen p{ui, dl, k, g_phone_anim};
      draw_phone_at(p, h, 0, 0, k);
      int end = raw->VtxBuffer.Size;
      auto* vtx = reinterpret_cast<ImDrawVertRaw*>(raw->VtxBuffer.Data);
      for (int i = start; i < end && vtx; ++i) pj.map(vtx[i].x / k, vtx[i].y / k, vtx[i].x, vtx[i].y);
      return;
    }
    Pen p{ui, dl, 1.0f, g_phone_anim, &pj};      // fallback: shapes through the projection, flat text
    draw_phone_at(p, h, 0, 0, 1.0f);
    return;
  }
  float s = h.scale * vh / 1080.0f, pw = 300 * s, phh = 600 * s, margin = 28 * s;
  bool right = h.phone_corner == 1 || h.phone_corner == 3, bottom = h.phone_corner >= 2;
  float x = right ? vw - pw - margin : margin;
  float y = bottom ? vh - phh - margin : margin;
  y += (1 - g_phone_anim) * (bottom ? phh + margin : -(phh + margin));   // slides in from its edge
  Pen p{ui, ui->UI_GetForegroundDrawList(), s, g_phone_anim};
  draw_phone_at(p, h, x, y, s);
}

void draw_toasts(SPF_UI_API* ui, Hud& h, float vw, float vh) {
  if (!h.toasts_on || !h.on) { h.toasts.clear(); return; }
  double now = ui->UI_GetTime();
  float s = h.scale * vh / 1080.0f, tw = 380 * s, margin = 24 * s;
  bool right = h.toast_corner == 1 || h.toast_corner == 3, bottom = h.toast_corner >= 2;
  SPF_DrawList_Handle dl = ui->UI_GetForegroundDrawList();
  float y = bottom ? vh - margin : margin + (right ? 0 : 0);
  int shown = 0;
  for (auto it = h.toasts.begin(); it != h.toasts.end() && shown < 3;) {
    HudToast& t = *it;
    if (t.born < 0) t.born = now;
    float age = (float)(now - t.born);
    if (age > t.dur) { it = h.toasts.erase(it); continue; }
    float in = (std::min)(1.0f, age / 0.35f), out = (std::min)(1.0f, (t.dur - age) / 0.5f);
    float ease = 1 - (1 - in) * (1 - in) * (1 - in);
    Pen p{ui, dl, s, (std::min)(in, out)};
    auto lines = p.wrap(SPF_FONT_REGULAR, 14, t.text, tw - 74 * s);
    if (lines.size() > 4) lines.resize(4);
    float th = (40 + 18 * (float)lines.size()) * s + 6 * s;
    float x = right ? vw - margin - tw + (1 - ease) * (tw + margin) : margin - (1 - ease) * (tw + margin);
    float ty = bottom ? y - th : y;
    uint32_t col = style_color(t.style);
    p.rect(x, ty, x + tw, ty + th, rgba(20, 22, 28, 235), 16);
    p.rect(x, ty, x + 5 * s, ty + th, col, 3);
    p.circle(x + 32 * s, ty + 30 * s, 17 * s, fade(col, 0.9f));
    p.center(SPF_FONT_REGULAR, 16, x + 32 * s, ty + 21 * s, rgba(255, 255, 255), hud_icon(t.icon));
    p.text(SPF_FONT_BOLD, 15, x + 60 * s, ty + 11 * s, INK, t.title);
    for (size_t k = 0; k < lines.size(); ++k) p.text(SPF_FONT_REGULAR, 14, x + 60 * s, ty + (34 + 18 * k) * s, MUTED, lines[k]);
    y = bottom ? ty - 10 * s : ty + th + 10 * s;
    ++shown; ++it;
  }
}

#ifndef TL_BASE    // 0.9.47: the Base core (docs/MODULAR_BASE.md "The core") - no light passes, no render inventory
#include "render_pass.hpp"           // 0.8.79: F1 - our own pass after the game's tonemap (fed by the two below)
#include "live_light.hpp"            // 0.8.83: F4 - the sun pass's constants (ambient / sun / fill) swapped live
#include "live_tone.hpp"             // 0.8.84: F4 step 2 - the tonemap's constants (exposure / contrast) swapped live
#include "live_climate.hpp"          // 0.8.87: the live light through SPF's Climate API - no hooks (the way to go)
#endif
// Base too (the maintainer 2026-11-02: the drawn phone stays; the vent phone once it works)
#include "screen_stream.hpp"         // 0.8.8: the phone on the cab accessory's screen (REQ_052)
#ifndef TL_BASE
#include "render_inventory.hpp"      // 0.8.77: F0 of the volumetric light plan - one frame read, nothing changed
#endif

#ifdef _WIN32
// 0.9.2: what the cab screen shows right now during SCREENTEST, at the top of the monitor - the maintainer compares it with the
// phone in the vent
void draw_screen_test_label(SPF_UI_API* ui, float vw) {
  const int st = screen::test_stage();
  if (!st || !ui->UI_DrawList_AddText) return;
  static const char* const WHAT[] = {
      "",
      "CAB PHONE TEST 1/3: our picture is PINK now - is the phone in the vent pink?",
      "CAB PHONE TEST 2/3: the game's own picture - dark with a blue bar on top? or black?",
      "CAB PHONE TEST 3/3: our phone screen as usual - what does the vent phone show?"};
  const char* t = screen::active() ? WHAT[st] : "CAB PHONE TEST: no phone accessory screen found (is the phone mod loaded?)";
  SPF_DrawList_Handle dl = ui->UI_GetForegroundDrawList();
  const float x = vw * 0.5f - 330.0f, y = 40.0f;
  ui->UI_DrawList_AddRectFilled(dl, x - 14, y - 10, x + 674, y + 30, rgba(10, 12, 18, 220), 6, SPF_DRAW_FLAG_NONE);
  ui->UI_DrawList_AddText(dl, x, y, rgba(255, 214, 90, 255), t);
}
#endif

#ifdef _WIN32
// 0.8.8: the cab phone accessory is in the truck: draw the phone's screen into its texture (not on the monitor).
void draw_phone_screen(SPF_UI_API* ui, const Hud& h) {
  SPF_DrawList_Handle dl = ui->UI_GetForegroundDrawList();
  auto* raw = reinterpret_cast<ImDrawListRaw*>(dl);
  if (!raw || !h.on || !ui->UI_DrawList_PushClipRect || !ui->UI_DrawList_PopClipRect) {
    screen::render(screen::Frame{}, false);              // a dark screen
    return;
  }
  int v0 = raw->VtxBuffer.Size, i0 = raw->IdxBuffer.Size;
  ui->UI_DrawList_PushClipRect(dl, 0, 0, (float)screen::TEX_W, (float)screen::TEX_H, false);   // nothing culled below the monitor
  Pen p{ui, dl, screen::SCALE, 1.0f};
  draw_phone_at(p, h, -9 * screen::SCALE, -9 * screen::SCALE, screen::SCALE);   // the screen area lands on 0..564 x 0..1164
  ui->UI_DrawList_PopClipRect(dl);
  screen::submit(raw, v0, i0, true);
}
#endif

#include "inventory.hpp"                 // Base too: the radial's icons and the cab points' pop-up look come from it
#ifndef TL_BASE
#include "shop_menu.hpp"                 // 0.9.46: the gas station shop ([F] Shop at its door)
#include "fleet.hpp"
#include "sleep_menu.hpp"                               // 0.8.63: the sleep hours dial                                    // 0.8.61: Fleet in game (the app's snapshot)
#include "police_lights.hpp"
#else
#include "base_stubs.hpp"            // 0.9.47: the same names, doing nothing (the parts Base does not have)
#include "sleep_menu.hpp"            // 0.9.56: the sleep hours dial (Base's Sleep anywhere addon)
#endif
#include "radial.hpp"                // 0.8.29: the radial menu (key held in the app)
#include "pump_terminal.hpp"         // 0.8.31: the card terminal after a refuel (0.9.57: Base too - Real Economy)
#include "prompt.hpp"                // 0.8.98: one look for every prompt of ours
#include "inspect.hpp"               // 0.8.37: the pre-trip inspection on foot
#include "foot_fuel.hpp"             // 0.9.73: refuel on foot
#include "washer.hpp"                // 2026-11-10: the pressure washer in the hands
#ifndef TL_BASE
#include "dialog.hpp"                // 0.8.75: the scene dialogue (portrait + line)
#include "quiz.hpp"                  // 0.9.68: the ADR course test (LAB)
#endif
#include "kitchen.hpp"               // 0.8.92: the cab's fridge / microwave - prompt + pop-up
#ifndef TL_BASE
#include "screen_view.hpp"           // 0.9.31: the app as a page over the game (the cab laptop)
#include "shop_door.hpp"             // 0.9.43: "[F] Shop" at a gas station shop's door
#endif

// 0.8.39: legs, step 2 - getting out / back in behind a short fade (the camera jump is never seen)
std::atomic<double> g_walk_fade_at{-1.0};
constexpr double WALK_BLACK_AT = 0.5;           // 0.9.33: getting out / in - the screen is black from here
inline double walk_fade_now() {
  return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}
void walk_fade_frame(SPF_UI_API* ui, float vw, float vh) {
  const double t0 = g_walk_fade_at.load();
  if (t0 < 0 || !ui->UI_GetForegroundDrawList) return;
  const double t = walk_fade_now() - t0;
  // 0.9.33 (the maintainer: "a slower change, so the sounds have time"): 0.5 s to black, black until 2.0 s (the door, the
  // belt), back over 0.8 s - the camera switches once it is black (WALK_BLACK_AT). 0.9.43 (the maintainer: "getting in must
  // wait ~1 s more, so the sounds play in full"): black until 3.0 s - the door closing (at 1.4 s) ends in the black
  float a = t < WALK_BLACK_AT ? (float)(t / WALK_BLACK_AT) : t < 3.0 ? 1.0f : t < 3.8 ? (float)(1 - (t - 3.0) / 0.8) : 0.0f;
  if (t >= 3.8) { g_walk_fade_at = -1.0; return; }
  a = a * a * (3 - 2 * a);
  ui->UI_DrawList_AddRectFilled(ui->UI_GetForegroundDrawList(), 0, 0, vw, vh, rgba(0, 0, 0, (int)(255 * a)), 0, SPF_DRAW_FLAG_NONE);
}            // 0.8.23: the driver's inventory window (key I in the app)

// 0.8.44 (the maintainer: "the black fade, everywhere it is needed - sleep, time skip, getting out"): one screen fade the
// probe uses itself. Every SKIP waits until the screen is black, the screen stays black between the steps of a long
// wait, then comes back on its own; "FADE out" / "FADE in" from the app for anything else. Never black for more than
// FADE_MAX_S, whatever happens (a lost "FADE in" must not leave the player blind).
std::atomic<double> g_fade_out_at{-1.0};       // going black since (-1 = clear)
std::atomic<double> g_fade_in_at{-1.0};        // coming back since (-1 = not yet)
std::atomic<double> g_fade_hold_until{-1.0};   // after this (if set) it comes back by itself
constexpr double FADE_OUT_S = 0.35, FADE_IN_S = 0.8, FADE_MAX_S = 20.0;
inline void fade_out_now(double now) {
  if (g_fade_out_at.load() < 0 || g_fade_in_at.load() >= 0) { g_fade_out_at = now; g_fade_in_at = -1.0; }
  g_fade_hold_until = -1.0;
}
inline bool fade_is_black(double now) {
  const double o = g_fade_out_at.load();
  return o >= 0 && g_fade_in_at.load() < 0 && now - o >= FADE_OUT_S;
}
inline void fade_hold(double now, double s) { g_fade_hold_until = (std::max)(g_fade_hold_until.load(), now + s); }
inline void fade_in_now(double now) { if (g_fade_out_at.load() >= 0 && g_fade_in_at.load() < 0) g_fade_in_at = now; }
// 0.9.42 (the maintainer 2026-11-01: "during that black screen, put a sleep animation - an icon, something"): "SLEEPFX 1|0" from
// the app around a sleep - over the black, a crescent moon breathing slowly and three Zs rising and fading in turn
std::atomic<bool> g_fade_sleep{false};
inline void sleep_anim(SPF_UI_API* ui, SPF_DrawList_Handle dl, float vw, float vh, float a, double now,
                       float cy_k = 0.46f) {
  const float s = vh / 1080.0f, cx = vw * 0.5f, cy = vh * cy_k;
  const float breathe = 1.0f + 0.04f * (float)std::sin(now * 1.6);
  const float r = 46.0f * s * breathe;
  auto al = [&](float k) { return (int)(255 * a * (std::max)(0.0f, (std::min)(1.0f, k))); };
  ui->UI_DrawList_AddCircleFilled(dl, cx, cy, r * 1.9f, rgba(60, 70, 110, al(0.10f)), 48);     // a soft glow
  ui->UI_DrawList_AddCircleFilled(dl, cx, cy, r, rgba(240, 226, 170, al(0.95f)), 48);          // the moon
  ui->UI_DrawList_AddCircleFilled(dl, cx + r * 0.42f, cy - r * 0.22f, r * 0.86f, rgba(0, 0, 0, al(1.0f)), 48);   // its shadow
  for (int k = 0; k < 3; ++k) {                                   // Z z z: each rises 2.4 s, one after the other
    const double t = std::fmod(now / 2.4 + k / 3.0, 1.0);
    // a fixed size per Z (0.9.45): SPF's ImGui bakes every new font size into its atlas - a size changing each frame
    // grew and rebuilt the atlas all through the sleep
    const float fs = std::round((34.0f - 8.0f * k) * s);
    const float x = cx + r * 1.1f + (float)(18.0 * s * k + 26.0 * s * t);
    const float y = cy - r * 0.6f - (float)(90.0 * s * t) - 22.0f * s * k;
    const float fadek = (float)(t < 0.2 ? t / 0.2 : (1.0 - t) / 0.8);
    if (ui->UI_DrawList_AddTextWithFont)
      ui->UI_DrawList_AddTextWithFont(dl, SPF_FONT_BOLD, fs, x, y, rgba(200, 214, 255, al(fadek)), k == 0 ? "Z" : "z", 0);
  }
}

// 0.9.64 (the maintainer 2026-11-06: "at ANY time skip a loading screen + an explanation + an animated icon, like the sleep"):
// "SKIPFX <kind> <title>\t<text>" | "SKIPFX 0" from the app around every skip (the dock, no loads, the long stop, the
// meal, a repair, the pre-trip, the sleep). Over the black: the icon of what happens, moving; the title; the text (why,
// until when, how long); a clock that runs with the game's own time. Drawn shapes only (no textures yet: the
// background pictures come later).
enum SkipKind { SKX_OFF = 0, SKX_SLEEP, SKX_LOAD, SKX_UNLOAD, SKX_WAIT, SKX_COOK, SKX_REPAIR, SKX_CHECK, SKX_REST,
                SKX_WASH };                       // 0.9.65: the truck wash (LAB)
std::atomic<int> g_skipfx{SKX_OFF};
std::mutex g_skipfx_mu;
std::string g_skipfx_title, g_skipfx_text;
std::atomic<uint32_t> g_skip_game_min{0};      // the game's time (minutes), written where the telemetry arrives
std::atomic<long> g_skipfx_from{-1}, g_skipfx_to{-1};   // the bar: game minutes from (when it came) to the end
double g_skip_clock_shown = -1.0;               // render thread: the clock's minute, easing towards the game's

int skipfx_kind(const std::string& k) {
  static const char* names[] = {"0", "sleep", "load", "unload", "wait", "cook", "repair", "check", "rest", "wash"};
  for (int i = 0; i < 10; ++i) if (k == names[i]) return i;
  return -1;
}

// 0.9.67 (dev, LAB; the maintainer's pictures REQ_122 / REQ_123): "SKIPBG <folder>	<name>" | "SKIPBG 0" before SKIPFX - a
// picture behind the waiting screen. <folder> holds 1080p\ 2k\ 4k\ with <name>.jpg (or .png); the core takes the one
// for the game's own height (4k from 2000 px, 2k from 1400 px, else 1080p) and falls back to a smaller one when a size
// is missing. Covers the screen (cropped, never stretched), a dark veil over it so the text stays readable.
std::mutex g_skipbg_mu;
std::string g_skipbg_dir, g_skipbg_name;

void handle_skipbg(const std::string& arg) {   // network thread
  std::string dir, name;
  const size_t tab = arg.find('\t');
  if (arg != "0" && tab != std::string::npos) { dir = arg.substr(0, tab); name = arg.substr(tab + 1); }
  for (char c : name) if (!(std::isalnum((unsigned char)c) || c == '_' || c == '-')) { name.clear(); break; }
  std::lock_guard<std::mutex> lk(g_skipbg_mu);
  g_skipbg_dir = dir; g_skipbg_name = name.size() > 64 ? "" : name;
}

const char* skipbg_size(float vh) { return vh >= 2000.0f ? "4k" : vh >= 1400.0f ? "2k" : "1080p"; }

void* skipbg_texture(SPF_UI_API* ui, float vh, int* w, int* h) {   // render thread
  static std::map<std::string, std::tuple<void*, int, int>> cache;  // tried once per file
  std::string dir, name;
  {
    std::lock_guard<std::mutex> lk(g_skipbg_mu);
    dir = g_skipbg_dir; name = g_skipbg_name;
  }
  if (dir.empty() || name.empty() || !ui->UI_CreateTextureFromFile) return nullptr;
  static const char* sizes[] = {"4k", "2k", "1080p"};
  int first = 0;
  while (first < 2 && std::strcmp(sizes[first], skipbg_size(vh)) != 0) ++first;
  for (int k = first; k < 3; ++k) {
    for (const char* ext : {".jpg", ".png"}) {
      const std::string path = dir + "\\" + sizes[k] + "\\" + name + ext;
      auto it = cache.find(path);
      if (it == cache.end()) {
        if (GetFileAttributesA(path.c_str()) == INVALID_FILE_ATTRIBUTES) { cache[path] = {nullptr, 0, 0}; continue; }
        int tw = 0, th = 0;
        void* t = ui->UI_CreateTextureFromFile(path.c_str(), &tw, &th);
        log_line("skip", std::string(t ? "picture loaded: " : "picture NOT loaded: ") + path);
        it = cache.emplace(path, std::make_tuple(t, tw, th)).first;
      }
      if (std::get<0>(it->second) && std::get<1>(it->second) > 0 && std::get<2>(it->second) > 0) {
        *w = std::get<1>(it->second); *h = std::get<2>(it->second);
        return std::get<0>(it->second);
      }
    }
  }
  return nullptr;
}

inline void skip_picture(SPF_UI_API* ui, SPF_DrawList_Handle dl, float vw, float vh, float a) {
  int tw = 0, th = 0;
  void* tex = skipbg_texture(ui, vh, &tw, &th);
  if (!tex || !ui->UI_DrawList_AddImage) return;
  float u0 = 0, v0 = 0, u1 = 1, v1 = 1;          // cover: crop the longer side, keep the picture's shape
  const float sa = vw / vh, ta = (float)tw / (float)th;
  if (ta > sa) { const float k = sa / ta; u0 = (1 - k) / 2; u1 = 1 - u0; }
  else if (ta < sa) { const float k = ta / sa; v0 = (1 - k) / 2; v1 = 1 - v0; }
  ui->UI_DrawList_AddImage(dl, tex, 0, 0, vw, vh, u0, v0, u1, v1, rgba(255, 255, 255, (int)(255 * a)));
  ui->UI_DrawList_AddRectFilled(dl, 0, 0, vw, vh, rgba(0, 0, 0, (int)(255 * a * 0.45f)), 0, SPF_DRAW_FLAG_NONE);
  ui->UI_DrawList_AddRectFilled(dl, 0, vh * 0.45f, vw, vh, rgba(0, 0, 0, (int)(255 * a * 0.25f)), 0, SPF_DRAW_FLAG_NONE);
}

void handle_skipfx(const std::string& arg) {   // network thread
  const size_t sp = arg.find(' ');
  const int kind = skipfx_kind(arg.substr(0, sp));
  if (kind < 0) return;
  std::string rest = sp == std::string::npos ? "" : arg.substr(sp + 1), title, text;
  const size_t tab = rest.find('\t');
  title = rest.substr(0, tab);
  if (tab != std::string::npos) text = rest.substr(tab + 1);
  long to = -1;                                  // the third field: the game minute the skip ends at (the bar)
  const size_t tab2 = text.find('\t');
  if (tab2 != std::string::npos) {
    to = std::atol(text.c_str() + tab2 + 1);
    text = text.substr(0, tab2);
  }
  if (kind != SKX_OFF && to > (long)g_skip_game_min.load()) { g_skipfx_from = (long)g_skip_game_min.load(); g_skipfx_to = to; }
  else { g_skipfx_from = -1; g_skipfx_to = -1; }
  auto clean = [](std::string v, size_t n) {
    for (char& c : v) if ((unsigned char)c < 32) c = ' ';
    return v.size() > n ? v.substr(0, n) : v;
  };
  {
    std::lock_guard<std::mutex> lk(g_skipfx_mu);
    g_skipfx_title = clean(title, 80); g_skipfx_text = clean(text, 400);
  }
  g_skipfx = kind;
}

inline void skip_icon(SPF_UI_API* ui, SPF_DrawList_Handle dl, float vw, float vh, float a, double now, int kind) {
  const float s = vh / 1080.0f, cx = vw * 0.5f, cy = vh * 0.34f;
  auto al = [&](float k) { return (int)(255 * a * (std::max)(0.0f, (std::min)(1.0f, k))); };
  const uint32_t ink = rgba(244, 247, 252, al(0.98f)), soft = rgba(244, 247, 252, al(0.35f)),
                 warm = rgba(79, 227, 166, al(0.95f));     // the app's accent: what moves
  auto line = [&](float x1, float y1, float x2, float y2, uint32_t c, float w) {
    ui->UI_DrawList_AddLine(dl, x1, y1, x2, y2, c, w * s);
  };
  if (kind == SKX_SLEEP) { sleep_anim(ui, dl, vw, vh, a, now, 0.34f); return; }
  if (kind == SKX_LOAD || kind == SKX_UNLOAD) {        // a trailer; boxes go in (loading) or come out (unloading)
    const float tw = 210 * s, th = 92 * s, tx = cx - 40 * s, ty = cy - th / 2;
    ui->UI_DrawList_AddRect(dl, tx, ty, tx + tw, ty + th, ink, 10 * s, SPF_DRAW_FLAG_NONE, 9 * s);
    ui->UI_DrawList_AddCircleFilled(dl, tx + tw - 40 * s, ty + th + 14 * s, 13 * s, ink, 24);
    ui->UI_DrawList_AddCircleFilled(dl, tx + tw - 72 * s, ty + th + 14 * s, 13 * s, ink, 24);
    line(tx - 150 * s, ty + th + 2 * s, tx, ty + th + 2 * s, soft, 3);   // the dock
    for (int k = 0; k < 3; ++k) {
      double t = std::fmod(now / 2.2 + k / 3.0, 1.0);
      if (kind == SKX_UNLOAD) t = 1.0 - t;
      const float bx = tx - 140 * s + (float)(t * 200.0) * s, by = ty + th - 38 * s;
      const float fadek = (float)(t < 0.15 ? t / 0.15 : t > 0.85 ? (1.0 - t) / 0.15 : 1.0);
      ui->UI_DrawList_AddRectFilled(dl, bx, by, bx + 34 * s, by + 34 * s, rgba(79, 227, 166, al(fadek)), 5 * s,
                                    SPF_DRAW_FLAG_NONE);
    }
    return;
  }
  if (kind == SKX_WAIT) {                               // an hourglass: the sand runs down, then it turns
    const double t = std::fmod(now / 3.0, 1.0);
    const float w = 64 * s, h = 70 * s;
    const float turn = t > 0.88 ? (float)((t - 0.88) / 0.12) : 0.0f;
    const float ang = turn * 3.14159265f, ca = std::cos(ang), sa = std::sin(ang);
    auto P2 = [&](float x, float y, float* ox, float* oy) { *ox = cx + x * ca - y * sa; *oy = cy + x * sa + y * ca; };
    float ax, ay, bx, by, ex, ey, fx, fy, gx, gy, hx, hy;
    P2(-w / 2, -h, &ax, &ay); P2(w / 2, -h, &bx, &by); P2(0, 0, &ex, &ey);
    P2(-w / 2, h, &fx, &fy); P2(w / 2, h, &gx, &gy); P2(0, 0, &hx, &hy);
    line(ax, ay, bx, by, ink, 4); line(ax, ay, ex, ey, ink, 3); line(bx, by, ex, ey, ink, 3);
    line(fx, fy, gx, gy, ink, 4); line(fx, fy, hx, hy, ink, 3); line(gx, gy, hx, hy, ink, 3);
    if (turn == 0.0f) {
      const float k = (float)(t / 0.88), top = 1.0f - k;
      if (top > 0.02f)
        ui->UI_DrawList_AddTriangleFilled(dl, cx - w / 2 * top, cy - h * top, cx + w / 2 * top, cy - h * top, cx, cy - 2 * s, warm);
      ui->UI_DrawList_AddTriangleFilled(dl, cx, cy + h - h * k, cx - w / 2 * k, cy + h, cx + w / 2 * k, cy + h, warm);
      line(cx, cy, cx, cy + h, rgba(242, 178, 82, al(0.6f)), 2);
    }
    return;
  }
  if (kind == SKX_COOK || kind == SKX_REST) {           // a pot (cooking) or a cup (the long stop), steam rising
    if (kind == SKX_COOK) {
      ui->UI_DrawList_AddRectFilled(dl, cx - 70 * s, cy - 10 * s, cx + 70 * s, cy + 60 * s, ink, 10 * s, SPF_DRAW_FLAG_NONE);
      line(cx - 95 * s, cy + 4 * s, cx - 70 * s, cy + 4 * s, ink, 6); line(cx + 70 * s, cy + 4 * s, cx + 95 * s, cy + 4 * s, ink, 6);
      line(cx - 78 * s, cy - 14 * s, cx + 78 * s, cy - 14 * s, ink, 5);
    } else {
      ui->UI_DrawList_AddRectFilled(dl, cx - 40 * s, cy - 6 * s, cx + 40 * s, cy + 62 * s, ink, 8 * s, SPF_DRAW_FLAG_NONE);
      ui->UI_DrawList_AddCircle(dl, cx + 50 * s, cy + 24 * s, 16 * s, ink, 24, 5 * s);
    }
    for (int k = 0; k < 3; ++k) {
      const double t = std::fmod(now / 2.0 + k / 3.0, 1.0);
      const float x0 = cx + (k - 1) * 30 * s, fadek = (float)(t < 0.2 ? t / 0.2 : (1.0 - t) / 0.8);
      float px = x0, py = cy - 24 * s;
      for (int j = 1; j <= 8; ++j) {
        const float yy = cy - 24 * s - (float)(t * 60.0 + j * 9.0) * s;
        const float xx = x0 + (float)std::sin(now * 2.0 + j * 0.8 + k) * 7 * s;
        line(px, py, xx, yy, rgba(225, 232, 245, al(fadek * 0.7f)), 3);
        px = xx; py = yy;
      }
    }
    return;
  }
  if (kind == SKX_REPAIR) {                             // a gear turning
    const float r0 = 46 * s, r1 = 62 * s;
    ui->UI_DrawList_AddCircle(dl, cx, cy, r0, ink, 40, 10 * s);
    ui->UI_DrawList_AddCircleFilled(dl, cx, cy, 14 * s, ink, 24);
    for (int k = 0; k < 8; ++k) {
      const float an = (float)(now * 0.9) + k * 3.14159265f / 4.0f;
      line(cx + std::cos(an) * r0, cy + std::sin(an) * r0, cx + std::cos(an) * r1, cy + std::sin(an) * r1, ink, 16);
    }
    return;
  }
  if (kind == SKX_WASH) {                               // 0.9.65: a truck from the side, water falling, a shine sweeping
    const float bx0 = cx - 92 * s, bx1 = cx + 40 * s, by0 = cy - 40 * s, by1 = cy + 34 * s;   // the box / trailer
    ui->UI_DrawList_AddRect(dl, bx0, by0, bx1, by1, ink, 6 * s, SPF_DRAW_FLAG_NONE, 4 * s);
    ui->UI_DrawList_AddRect(dl, bx1 + 6 * s, cy - 14 * s, cx + 92 * s, by1, ink, 6 * s, SPF_DRAW_FLAG_NONE, 4 * s);
    ui->UI_DrawList_AddCircle(dl, cx - 60 * s, by1 + 14 * s, 13 * s, ink, 20, 4 * s);
    ui->UI_DrawList_AddCircle(dl, cx + 4 * s, by1 + 14 * s, 13 * s, ink, 20, 4 * s);
    ui->UI_DrawList_AddCircle(dl, cx + 70 * s, by1 + 14 * s, 13 * s, ink, 20, 4 * s);
    for (int k = 0; k < 9; ++k) {                       // the drops: each falls from above the roof and is gone
      const double t = std::fmod(now * 0.9 + k * 0.37, 1.0);
      const float x = cx - 84 * s + k * 21 * s, y = cy - 96 * s + (float)t * 64 * s;
      line(x, y, x, y + 10 * s, warm, 4);
    }
    const float sx = bx0 + (float)std::fmod(now * 0.45, 1.0) * (cx + 92 * s - bx0);   // the shine, left to right
    line(sx, by0 + 8 * s, sx - 18 * s, by1 - 8 * s, soft, 6);
    return;
  }
  if (kind == SKX_CHECK) {                              // a clipboard, the ticks coming one by one
    ui->UI_DrawList_AddRect(dl, cx - 60 * s, cy - 76 * s, cx + 60 * s, cy + 76 * s, ink, 8 * s, SPF_DRAW_FLAG_NONE, 4 * s);
    ui->UI_DrawList_AddRectFilled(dl, cx - 26 * s, cy - 88 * s, cx + 26 * s, cy - 68 * s, ink, 4 * s, SPF_DRAW_FLAG_NONE);
    const int shown = (int)std::fmod(now / 0.7, 5.0);
    for (int k = 0; k < 4; ++k) {
      const float y = cy - 40 * s + k * 32 * s;
      line(cx - 10 * s, y, cx + 42 * s, y, soft, 4);
      if (k < shown) { line(cx - 44 * s, y, cx - 34 * s, y + 9 * s, warm, 4); line(cx - 34 * s, y + 9 * s, cx - 18 * s, y - 10 * s, warm, 4); }
    }
  }
}

inline void skip_screen(SPF_UI_API* ui, SPF_DrawList_Handle dl, float vw, float vh, float a, double now, double dt) {
  const int kind = g_skipfx.load();
  if (kind == SKX_OFF) return;
  skip_picture(ui, dl, vw, vh, a);                // 0.9.67: the picture behind (when the app sent one)
  skip_icon(ui, dl, vw, vh, a, now, kind);
  std::string title, text;
  {
    std::lock_guard<std::mutex> lk(g_skipfx_mu);
    title = g_skipfx_title; text = g_skipfx_text;
  }
  const float s = vh / 1080.0f, cx = vw * 0.5f;
  const uint32_t white = rgba(240, 244, 250, (int)(255 * a)), grey = rgba(185, 195, 210, (int)(255 * a));
  if (!title.empty() && ui->UI_DrawList_AddTextWithFont) {
    const float fs = std::round(36.0f * s);
    float w = 0, h = 0;
    if (ui->UI_CalcTextSizeWithFont) ui->UI_CalcTextSizeWithFont(SPF_FONT_BOLD, fs, title.c_str(), &w, &h);
    ui->UI_DrawList_AddTextWithFont(dl, SPF_FONT_BOLD, fs, cx - w / 2, vh * 0.50f, white, title.c_str(), 0);
  }
  if (!text.empty() && ui->UI_DrawList_AddTextWithFont) {
    const float fs = std::round(24.0f * s), wrap = (std::min)(vw * 0.6f, 900.0f * s);
    float tw = 0, th = 0;                         // 0.9.71: one line = centred under the title
    if (ui->UI_CalcTextSizeWithFont) ui->UI_CalcTextSizeWithFont(SPF_FONT_REGULAR, fs, text.c_str(), &tw, &th);
    const float tx = tw > 0 && tw < wrap ? cx - tw / 2 : cx - wrap / 2;
    ui->UI_DrawList_AddTextWithFont(dl, SPF_FONT_REGULAR, fs, tx, vh * 0.50f + 56 * s, grey, text.c_str(), wrap);
  }
  // the clock: the game's own time, its hands easing to it (a 50-minute step turns them, not jumps them)
  const double target = (double)g_skip_game_min.load();
  if (g_skip_clock_shown < 0 || target < g_skip_clock_shown || target - g_skip_clock_shown > 3 * 1440)
    g_skip_clock_shown = target;
  else g_skip_clock_shown += (target - g_skip_clock_shown) * (std::min)(1.0, dt * 2.5);
  const double m = g_skip_clock_shown;
  {                                              // the bar: rounded, the accent colour, filled by the game's clock
    const long f = g_skipfx_from.load(), t = g_skipfx_to.load();
    if (f >= 0 && t > f) {
      const float k = (float)(std::max)(0.0, (std::min)(1.0, (m - f) / (double)(t - f)));
      const float bw = 360 * s, bh = 14 * s, bx = cx - bw / 2, by = vh * 0.68f;
      ui->UI_DrawList_AddRectFilled(dl, bx, by, bx + bw, by + bh, rgba(40, 46, 56, (int)(255 * a)), bh / 2, SPF_DRAW_FLAG_NONE);
      if (k > 0.01f)
        ui->UI_DrawList_AddRectFilled(dl, bx + 3 * s, by + 3 * s, bx + 3 * s + (bw - 6 * s) * k, by + bh - 3 * s,
                                      rgba(79, 227, 166, (int)(255 * a)), (bh - 6 * s) / 2, SPF_DRAW_FLAG_NONE);
    }
  }
  const float r = 46 * s, ccx = cx, ccy = vh * 0.80f;
  ui->UI_DrawList_AddCircle(dl, ccx, ccy, r, white, 48, 3 * s);
  for (int k = 0; k < 12; ++k) {
    const float an = k * 3.14159265f / 6.0f;
    ui->UI_DrawList_AddLine(dl, ccx + std::sin(an) * r * 0.82f, ccy - std::cos(an) * r * 0.82f, ccx + std::sin(an) * r * 0.95f,
                            ccy - std::cos(an) * r * 0.95f, grey, 2 * s);
  }
  const double hm = std::fmod(m, 720.0) / 720.0 * 2 * 3.14159265, mm = std::fmod(m, 60.0) / 60.0 * 2 * 3.14159265;
  ui->UI_DrawList_AddLine(dl, ccx, ccy, ccx + (float)std::sin(hm) * r * 0.5f, ccy - (float)std::cos(hm) * r * 0.5f, white, 5 * s);
  ui->UI_DrawList_AddLine(dl, ccx, ccy, ccx + (float)std::sin(mm) * r * 0.8f, ccy - (float)std::cos(mm) * r * 0.8f, white, 3 * s);
  if (ui->UI_DrawList_AddTextWithFont) {
    static const char* days[] = {"Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"};
    const long mi = (long)m;
    char b[24];
    std::snprintf(b, sizeof(b), "%s %02ld:%02ld", days[(mi / 1440) % 7], (mi % 1440) / 60, mi % 60);
    const float fs = std::round(26.0f * s);
    float w = 0, h = 0;
    if (ui->UI_CalcTextSizeWithFont) ui->UI_CalcTextSizeWithFont(SPF_FONT_BOLD, fs, b, &w, &h);
    ui->UI_DrawList_AddTextWithFont(dl, SPF_FONT_BOLD, fs, ccx - w / 2, ccy + r + 12 * s, white, b, 0);
  }
}

void fade_frame(SPF_UI_API* ui, float vw, float vh) {
  const double o = g_fade_out_at.load();
  if (o < 0 || !ui->UI_GetForegroundDrawList) return;
  const double now = walk_fade_now(), hold = g_fade_hold_until.load();
  double i = g_fade_in_at.load();
  if (i < 0 && now - o >= FADE_OUT_S && ((hold >= 0 && now >= hold) || now - o > FADE_MAX_S)) {
    g_fade_in_at = i = now; g_fade_hold_until = -1.0;
  }
  double a;
  if (i < 0) a = (std::min)(1.0, (now - o) / FADE_OUT_S);
  else {
    const double t = (now - i) / FADE_IN_S;
    if (t >= 1.0) { g_fade_out_at = -1.0; g_fade_in_at = -1.0; return; }
    a = (std::min)(1.0, (i - o) / FADE_OUT_S) * (1.0 - t);   // back from wherever going black had got to
  }
  a = a * a * (3 - 2 * a);
  SPF_DrawList_Handle dl = ui->UI_GetForegroundDrawList();
  ui->UI_DrawList_AddRectFilled(dl, 0, 0, vw, vh, rgba(0, 0, 0, (int)(255 * a)), 0, SPF_DRAW_FLAG_NONE);
  static double s_last = now;                        // 0.9.64: the waiting screen (any skip) over the black
  const double fdt = (std::max)(0.0, (std::min)(0.25, now - s_last));
  s_last = now;
  if (g_skipfx.load() != SKX_OFF && a > 0.05) skip_screen(ui, dl, vw, vh, (float)a, now, fdt);
  else if (g_fade_sleep.load() && a > 0.05) sleep_anim(ui, dl, vw, vh, (float)a, now);
}

void draw_overlay(SPF_UI_API* ui, void*) {            // render thread, every frame
  if (!ui || !ui->UI_GetForegroundDrawList || !ui->UI_GetMainViewportSize) return;
  inv_frame(ui);
  shop_frame(ui);                                      // 0.9.46: the shop window
  fleet_frame(ui);
  slp_frame(ui);
  if (!scr::g_open.load()) kit_frame(ui);              // 0.9.33: no cab prompt over the open app page
  scr::frame(ui);                                      // 0.9.31: the app page over the game
  ui->UI_SetWindowPos(0, 0, SPF_COND_ALWAYS);          // the host window itself is an invisible dot
  ui->UI_SetWindowSize(1, 1, SPF_COND_ALWAYS);
  float vw = 0, vh = 0;
  ui->UI_GetMainViewportSize(&vw, &vh);
  if (vw < 100 || vh < 100) return;
#ifdef _WIN32
  rinv::frame(ui, vw, vh);                              // 0.8.77: a capture starts / ends here (one game frame)
  draw_screen_test_label(ui, vw);                       // 0.9.2: the cab phone's screen test
#endif
  draw_lights(ui, vw, vh);                              // 0.8.28: the patrol car's lights behind you
  radial_frame(ui, vw, vh);
  pump_frame(ui, vw, vh);
  inspect_frame(ui, vw, vh);
  footfuel::frame(ui, vw, vh);                          // 0.9.73: the nozzle in the hand, the marker
  washer::frame(ui, vw, vh);                            // 2026-11-10: the pressure washer, its grip by the aim
  dialog_frame(ui, vw, vh);                             // 0.8.75: the officer at the window, with his face
  quiz_frame(ui, vw, vh);                               // 0.9.68: the ADR course test (LAB)
  if (g_skipfx.load() == SKX_OFF) {                     // 0.9.71: no prompt through a waiting screen
  kitchen_prompt_frame(ui, vw, vh);                     // 0.8.92: "[F] Microwave" while you look at it
  if (g_door_prompt.load() == 1) tlprompt::draw(ui, vw, vh, "F", "Get in");   // 0.9.9: at the driver's door, outside
  else if (footfuel::prompt_frame(ui, vw, vh)) {}       // 0.9.73: the pump, the filler
  else {                                                // 0.9.14: the app's own prompt (the pre-trip's repair offer)
    std::string pk, pl;
    if (app_prompt_get(&pk, &pl)) tlprompt::draw(ui, vw, vh, pk.c_str(), pl.c_str());
    else if (shopdoor::g_prompt.load() >= 0) tlprompt::draw(ui, vw, vh, "F", "Shop");   // 0.9.43
  }
  }
  {                                                     // 0.8.72 (the maintainer: "WASD moved, the head stayed fixed"):
    // every window of ours takes the mouse from the game on its own and gives it back on its own; one left "open" kept
    // the mouse away from the game. With none of them open the mouse goes back to the game, once a second.
    static double last_heal = 0;
    const bool any_open = g_rad_shown || g_inv_shown || g_shop_shown || g_fleet_shown || g_slp_shown || g_pump_mouse || g_dlg_mouse ||
                          g_kit_shown || scr::g_shown;
    const double t_heal = lights_now();
    // only while we walk (the walk lives on the game's mouse; SPF's own menu is never touched)
    if (!any_open && walk_active() && t_heal - last_heal > 1.0) {
      last_heal = t_heal;
      if (ui->UI_SetMouseBlockState) ui->UI_SetMouseBlockState(false, false, false);
      if (ui->UI_SetMouseOverride) ui->UI_SetMouseOverride(false);
    }
  }
  walk_fade_frame(ui, vw, vh);
  fade_frame(ui, vw, vh);                               // 0.8.44: time skips / app fades
  float dt = ui->UI_GetDeltaTime ? ui->UI_GetDeltaTime() : 0.016f;
  Hud copy;
  {
    std::lock_guard<std::mutex> lk(g_hud_mutex);
    draw_toasts(ui, g_hud, vw, vh);                     // toasts age inside the shared state
    copy.kv = g_hud.kv; copy.on = g_hud.on; copy.phone_corner = g_hud.phone_corner; copy.scale = g_hud.scale;
  }
#ifdef _WIN32
  if (const int ps = g_phone_screen.load()) {         // 1 = the app's phone mode "on the accessory"; 2 = mirror
    screen::install(ui);
    if (screen::active()) {
      draw_phone_screen(ui, copy);
      if (ps == 1) return;                                  // the real phone replaces the drawn one
    }
  }
#endif
  draw_phone(ui, copy, vw, vh, dt);
}

void OnRegisterUI(SPF_UI_API* ui) {
  if (!ui) return;
  g_ui = ui;
  int flags = SPF_WINDOW_FLAG_NO_TITLE_BAR | SPF_WINDOW_FLAG_NO_RESIZE | SPF_WINDOW_FLAG_NO_MOVE | SPF_WINDOW_FLAG_NO_SCROLLBAR |
              SPF_WINDOW_FLAG_NO_COLLAPSE | SPF_WINDOW_FLAG_NO_BACKGROUND | SPF_WINDOW_FLAG_NO_SAVED_SETTINGS |
              SPF_WINDOW_FLAG_NO_MOUSE_INPUTS | SPF_WINDOW_FLAG_NO_FOCUS_ON_APPEARING | SPF_WINDOW_FLAG_NO_BRING_TO_FRONT_ON_FOCUS |
              SPF_WINDOW_FLAG_NO_NAV_INPUTS | SPF_WINDOW_FLAG_NO_NAV_FOCUS | SPF_WINDOW_FLAG_NO_DOCKING;
  if (ui->UI_RegisterDrawCallbackWithFlags)
    ui->UI_RegisterDrawCallbackWithFlags(PLUGIN_NAME, "Phone", draw_overlay, nullptr, (SPF_WindowFlags)flags);
  else
    ui->UI_RegisterDrawCallback(PLUGIN_NAME, "Phone", draw_overlay, nullptr);
  register_inventory(ui);
  register_shop(ui);                                   // 0.9.46
  register_fleet(ui);
  register_sleepm(ui);
  register_kitchen(ui);
  log_line("lifecycle", "OnRegisterUI: phone overlay registered");
}
