// 0.8.37: the pre-trip inspection on foot (the maintainer: "find where you are against the truck, an overlay, a list of what
// was done and what was found - at the right places: the wheels, the lights..."). Our walk-around (the free camera) -
// only the ACTIVE camera's position is read.
//
//   INSPECT start <secs per zone> <radius m>\t<step id>|<label>\t...   steps: front steer engine coupling drive trailer
//                                                                       trailer_tires rear (unknown ids are ignored)
//   INSPECT note <step id>\t<0 ok | 1 found>\t<text>   the app's verdict for a step (also for steps it ticked itself)
//   INSPECT stop
//   INSPECT bad <zone id>    0.8.52: a low / leaking tyre (the app's finding, decided at the start): hollow thumps
//   INSPECT sound <folder>   0.8.51: the tyre thumps (insp_thump_1..3.wav) are played from there, from the tyre's side
//   INSPECT reset <zone id>  0.9.41: repaired there (the spare, a fix on the spot): that point and its step are open
//                            again - to be checked once more - and the tyre no longer thumps hollow
// Events: "inspect" {"seq":n,"zone":"steer_l","step":"steer","step_done":0|1,"all":0|1} / {"seq":n,"stop":"moved"}
// Zones are built once at start from the wheels (telemetry constants): the steer tyres left / right, the drive axles,
// the fifth wheel, the trailer's sides and axles, the front and the rear. A zone is checked by standing within
// <radius> of it (on the ground, out of the cab) for <secs>. Only drawing + reading: no game write (MP is fine).
// Included in hud_overlay.hpp (render side); the game-thread tick (inspect_tick) is in probe_plugin.cpp.

struct InspZone {
  std::string id, step, label;
  float lx = 0, lz = 0;          // truck-local (x right, z backward), metres
  float prog = 0;                // seconds stood there
  float look = 0;                // 0.8.90: seconds looked at it while walking past (the easy check)
  bool done = false;
  // 0.8.50 (the maintainer: "at the wheel you must DO something to check it, not just stand there"): with our own legs a zone
  // asks for an action, facing what it checks (tx, tz): kind 1 = a tyre, tapped <need> times with [F] (the thump),
  // then - twin tyres - [F] held to lean in to the inner ones (stage 1); kind 0 = [F] held, the body lowered by <crouch>
  float tx = 0, tz = 0;
  int kind = 0, need = 0, taps = 0, stage = 0;
  bool dual = false, bad = false;  // bad (0.8.52): the app decided this tyre is low / leaking - it thumps hollow
  float crouch = 0;
  std::string act;               // kind 0: what holding [F] does ("look at the lights")
  // 0.9.9 (the maintainer: "every check has its own TTL"): what the app's book says of it - 0 open, 1 checked OK, 2 found,
  // 3 voided (changed since the check); left = game minutes the check still counts
  int have = 0; float left = 0;
};
struct InspStep { std::string id, label, note; int state = 0; float left = -1; };   // 0 open, 1 checked, 2 ok, 3 found
                                                 // left (0.9.9): minutes its earlier check still counts (-1 = new)
struct InspView {
  bool on = false;
  std::vector<InspZone> zones;
  std::vector<InspStep> steps;
  float px = 0, pz = 0; bool have_p = false, on_foot = false;
  float tb[4] = {0, 0, 0, 0};            // truck box x0 x1 z0 z1
  float tr[8] = {0}; bool have_trl = false;   // trailer corners in truck-local
  int checking = -1;                     // zone index being checked
  std::string hint; float ring = 0;      // 0.8.50: what to do there, and how far it is
  std::string flash; uint32_t flash_col = 0; double flash_until = 0;
  // 0.9.36: the free camera, truck-local (eye height, forward / up / right axes, vertical FOV) - the floaters
  bool have_cam = false; float ey = 0, eye_h = 1.65f, cf[3] = {0, 0, -1}, cu[3] = {0, 1, 0}, cr[3] = {1, 0, 0}, fov = 1.0f;
};
// 0.9.72: the picture clipboard's state (see insp_clip_photo)
inline std::mutex g_clip_mu;
inline std::string g_clip_dir, g_clip_form_path;
inline std::atomic<float> g_clip_light{1.0f};
inline std::atomic<bool> g_clip_hidden{false}, g_headlamp{false};
std::mutex g_insp_mutex;
InspView g_insp;
// 0.9.9 (the maintainer: "outside, look at the door: [F] Get in"): set by walk_frame while you stand at the driver's door
// and look at it; drawn by the overlay
std::atomic<int> g_door_prompt{0};
// 0.9.14: "PROMPT <key>\t<label>\t<seconds>" / "PROMPT clear" - one prompt of the app's for a few seconds (the
// pre-trip's repair offer: the toasts can be off - the maintainer "how do I repair what the pre-check found?")
inline std::mutex g_app_prompt_mu;
inline std::string g_app_prompt_key, g_app_prompt_label;
inline std::chrono::steady_clock::time_point g_app_prompt_until{};
inline void app_prompt_set(const std::string& args) {
  std::lock_guard<std::mutex> lk(g_app_prompt_mu);
  if (args == "clear") { g_app_prompt_label.clear(); return; }
  const size_t a = args.find('\t'), b = a == std::string::npos ? a : args.find('\t', a + 1);
  if (b == std::string::npos) return;
  g_app_prompt_key = args.substr(0, a).substr(0, 12);
  g_app_prompt_label = args.substr(a + 1, b - a - 1).substr(0, 60);
  const double secs = (std::max)(1.0, (std::min)(120.0, std::atof(args.c_str() + b + 1)));
  g_app_prompt_until = std::chrono::steady_clock::now() + std::chrono::milliseconds((long long)(secs * 1000));
}
inline bool app_prompt_get(std::string* key, std::string* label) {
  std::lock_guard<std::mutex> lk(g_app_prompt_mu);
  if (g_app_prompt_label.empty() || std::chrono::steady_clock::now() > g_app_prompt_until) return false;
  *key = g_app_prompt_key; *label = g_app_prompt_label;
  return true;
}
float g_insp_secs = 2.5f, g_insp_radius = 1.8f;
std::atomic<bool> g_insp_start{false}, g_insp_stop{false};
// 0.8.89 (the maintainer: "walking past ticked everything - I want the check to be an ACTION in the zone; keep the walk-past as
// an easy pre-check"): mode act = every walker does the action in the zone ([F] with our legs, the app's action key -
// g_insp_key, sent as "INSPECT key 0|1" - off our legs); mode easy = standing there ticks it
std::atomic<bool> g_insp_key{false}, g_insp_easy{false};
// 0.8.90 (the maintainer: "both at the same time, not selectable: walk past and look that way 1-2 s = easy; stop and thump =
// real"): mode both (the app's default) - a zone is ticked by either; the event says which ("easy":1)
std::atomic<bool> g_insp_both{false};
float g_insp_look_s = 1.5f;
std::string g_insp_keylabel = "E";
int g_insp_seq = 0;

double insp_now() {
  using namespace std::chrono;
  return duration<double>(steady_clock::now().time_since_epoch()).count();
}

std::string g_insp_snd_dir;                           // 0.8.51: where the app keeps insp_thump_1..3.wav

void handle_inspect(const std::string& line) {        // network thread
  if (line == "INSPECT stop") { g_insp_stop = true; return; }
  if (line.rfind("INSPECT key ", 0) == 0) { g_insp_key = line.substr(12) == "1"; return; }   // 0.8.89
  if (line.rfind("INSPECT have ", 0) == 0) {          // INSPECT have <zone> TAB <0|1|2|3> TAB <minutes left>   0.9.9
    auto f = split(line.substr(13), '\t');
    if (f.size() < 2) return;
    const int h = std::atoi(f[1].c_str());
    const float left = f.size() > 2 ? (float)std::atof(f[2].c_str()) : 0.0f;
    std::lock_guard<std::mutex> lk(g_insp_mutex);
    for (auto& z : g_insp.zones) {
      if (z.id != f[0]) continue;
      z.have = (h >= 0 && h <= 3) ? h : 0;
      z.left = std::isfinite(left) ? (std::max)(0.0f, left) : 0.0f;
      z.done = z.have == 1 || z.have == 2;           // still counts: nothing to do there
    }
    for (auto& st : g_insp.steps) {                  // a step whose every zone still counts
      bool all = true, any = false, bad = false; float left_min = 1e9f;
      for (const auto& z : g_insp.zones) if (z.step == st.id) {
        any = true; all = all && z.done; bad = bad || z.have == 2;
        if (z.done) left_min = (std::min)(left_min, z.left);
      }
      if (any && all && st.state == 0) st.state = bad ? 3 : 2;
      st.left = any && all && left_min < 1e8f ? left_min : -1.0f;
    }
    return;
  }
  if (line.rfind("INSPECT bad ", 0) == 0) {           // INSPECT bad <zone id>   0.8.52: that tyre sounds empty
    const std::string id = line.substr(12);
    std::lock_guard<std::mutex> lk(g_insp_mutex);
    // 0.8.70: zones per axle ("drive_l1", "drive_l2"): the app's side id picks one of that side's axles
    std::vector<InspZone*> like;
    for (auto& z : g_insp.zones) if (z.id == id || z.id.rfind(id, 0) == 0) like.push_back(&z);
    if (!like.empty()) {
      static std::mt19937 rng{std::random_device{}()};
      like[std::uniform_int_distribution<size_t>(0, like.size() - 1)(rng)]->bad = true;
    }
    return;
  }
  if (line.rfind("INSPECT reset ", 0) == 0) {         // 0.9.41 (the maintainer 2026-11-01: "I changed the flat tyre, but it
    const std::string id = line.substr(14);           // stayed in the report with problems - reset it, let me re-check")
    std::lock_guard<std::mutex> lk(g_insp_mutex);
    std::string step;
    for (auto& z : g_insp.zones) {
      if (z.id != id) continue;
      z.bad = false; z.done = false; z.prog = 0; z.look = 0; z.taps = 0; z.stage = 0; z.have = 0; z.left = 0;
      step = z.step;
    }
    for (auto& st : g_insp.steps)
      if (!step.empty() && st.id == step) { st.state = 0; st.note.clear(); st.left = -1; }
    return;
  }
  if (line.rfind("INSPECT sound ", 0) == 0) {         // INSPECT sound <folder>   (the app's assets/needs)
    std::string d = line.substr(14);
    if (d.size() < 300 && d.find("..") == std::string::npos) { std::lock_guard<std::mutex> lk(g_insp_mutex); g_insp_snd_dir = d; }
    return;
  }
  if (line.rfind("INSPECT clip ", 0) == 0) {
    std::string d = line.substr(13);
    if (d.size() < 300 && d.find("..") == std::string::npos) { std::lock_guard<std::mutex> lk(g_clip_mu); g_clip_dir = d; }
    return;
  }
  if (line.rfind("INSPECT form ", 0) == 0) {
    std::string f = line.substr(13);
    if (f.size() < 300 && f.find("..") == std::string::npos) { std::lock_guard<std::mutex> lk(g_clip_mu); g_clip_form_path = f; }
    return;
  }
  if (line.rfind("INSPECT light ", 0) == 0) {
    const float a = (float)std::atof(line.c_str() + 14);
    if (a >= 0.0f && a <= 1.0f) g_clip_light = a;
    return;
  }
  if (line.rfind("INSPECT note ", 0) == 0) {
    auto f = split(line.substr(13), '\t');
    if (f.size() < 2) return;
    std::lock_guard<std::mutex> lk(g_insp_mutex);
    for (auto& st : g_insp.steps) {
      if (st.id != f[0]) continue;
      const bool found = f[1] == "1";
      st.state = found ? 3 : 2;
      st.note = f.size() > 2 ? f[2].substr(0, 60) : "";
      if (!st.note.empty() || found) {
        g_insp.flash = (found ? "! " : "OK  ") + (st.note.empty() ? st.label : st.note);
        g_insp.flash_col = found ? rgba(242, 173, 46) : rgba(120, 220, 140);   // amber / green
        g_insp.flash_until = insp_now() + 5;
      }
      for (auto& z : g_insp.zones) if (z.step == st.id) z.done = true;   // a step the app ticked
    }
    return;
  }
  if (line.rfind("INSPECT start ", 0) != 0) return;
  auto f = split(line.substr(14), '\t');
  if (f.empty()) return;
  std::istringstream r(f[0]);
  float secs = 2.5f, rad = 1.8f;
  std::string mode = "act", key = "E";
  r >> secs >> rad;
  if (!(r >> mode)) mode = "act";                    // 0.8.89: "act" | "easy" | "both" (0.8.90), then the key's label
  if (!(r >> key) || key.empty() || key.size() > 12) key = "E";
  std::lock_guard<std::mutex> lk(g_insp_mutex);
  g_insp_easy = mode == "easy";
  g_insp_both = mode == "both";
  g_insp_keylabel = key;
  g_insp_key = false;
  g_insp_secs = (std::max)(0.5f, (std::min)(10.0f, secs));
  g_insp_radius = (std::max)(0.8f, (std::min)(4.0f, rad));
  g_insp = InspView{};
  for (size_t i = 1; i < f.size() && g_insp.steps.size() < 12; ++i) {
    const auto b = f[i].find('|');
    if (b == std::string::npos) continue;
    g_insp.steps.push_back({f[i].substr(0, b).substr(0, 20), f[i].substr(b + 1).substr(0, 48), "", 0});
  }
  g_insp_start = true;
}

// ---- render ------------------------------------------------------------------------------------------------------
static void insp_text(SPF_UI_API* ui, SPF_DrawList_Handle dl, float size, float x, float y, uint32_t col,
                      const std::string& s, SPF_Font font = SPF_FONT_REGULAR) {
  if (ui->UI_DrawList_AddTextWithFont) ui->UI_DrawList_AddTextWithFont(dl, font, size, x, y, col, s.c_str(), 0);
  else ui->UI_DrawList_AddText(dl, x, y, col, s.c_str());
}

// 0.9.36 (the maintainer: "a visual floater on every element; the list a clipboard you hold, ticked with a pen - the pen font
// of the v7 Logbook skin - and no list on the left"): Windows' own fonts, loaded once through SPF (asynchronous: the
// first frames use SPF's own font) - Ink Free for the pen (the v7 skin's), Courier New for the printed form
static SPF_Font_Handle insp_font(SPF_UI_API* ui, const char* key, const char* file, float px) {
  static std::map<std::string, bool> asked;
  if (!ui->UI_GetFont) return nullptr;
  SPF_Font_Handle h = ui->UI_GetFont(key);
  if (h || asked[key] || !ui->UI_LoadFontFromFile) return h;
  asked[key] = true;
  char win[MAX_PATH] = {0};
  if (!GetWindowsDirectoryA(win, MAX_PATH)) return nullptr;
  const std::string path = std::string(win) + "\\Fonts\\" + file;
  if (GetFileAttributesA(path.c_str()) == INVALID_FILE_ATTRIBUTES) return nullptr;
  SPF_Font_Config cfg{px, false, nullptr};
  ui->UI_LoadFontFromFile(key, path.c_str(), &cfg);
  return nullptr;
}

static void insp_font_text(SPF_UI_API* ui, SPF_DrawList_Handle dl, SPF_Font_Handle f, float size, float x, float y,
                           uint32_t col, const std::string& t, SPF_Font fallback) {
  if (f && ui->UI_DrawList_AddTextWithFontHandle) ui->UI_DrawList_AddTextWithFontHandle(dl, f, size, x, y, col, t.c_str(), 0);
  else insp_text(ui, dl, size, x, y, col, t, fallback);
}

// a zone's state as the clipboard and its floater show it: 0 to do, 1 checked OK, 2 found (or the book says found)
static int insp_zone_state(const InspView& v, const InspZone& z) {
  bool step_found = false;
  for (const auto& st : v.steps) if (st.id == z.step && st.state == 3) step_found = true;
  if (z.have == 2) return 2;
  if (!z.done) return 0;
  return (z.bad || step_found) ? 2 : 1;
}

// the floaters: a marker over each zone, where the free camera sees it (behind you / off screen = none)
static void insp_floaters(SPF_UI_API* ui, SPF_DrawList_Handle dl, const InspView& v, float vw, float vh, float s, double tnow) {
  if (!v.have_cam || !v.on_foot) return;
  const float tv = std::tan((std::max)(0.3f, (std::min)(2.6f, v.fov)) / 2), th = tv * vw / (std::max)(1.0f, vh);
  const float ground = v.ey - v.eye_h;
  for (size_t i = 0; i < v.zones.size(); ++i) {
    const auto& z = v.zones[i];
    // what it looks at (the tyre, the lights...), at the height of the thing itself
    const float hy = z.kind == 1 ? 0.55f : (z.step == "engine" ? 1.35f : z.step == "coupling" ? 1.15f : 1.05f);
    const float d[3] = {z.tx - v.px, ground + hy - v.ey, z.tz - v.pz};
    const float zc = d[0] * v.cf[0] + d[1] * v.cf[1] + d[2] * v.cf[2];
    if (zc < 0.4f) continue;                                         // behind you, or right under your nose
    const float xc = d[0] * v.cr[0] + d[1] * v.cr[1] + d[2] * v.cr[2], yc = d[0] * v.cu[0] + d[1] * v.cu[1] + d[2] * v.cu[2];
    const float sx = vw / 2 + xc / zc / th * vw / 2, sy = vh / 2 - yc / zc / tv * vh / 2;
    if (sx < -40 || sx > vw + 40 || sy < -40 || sy > vh + 40) continue;
    const float dist = std::sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]);
    const float r = (std::max)(6.0f, (std::min)(15.0f, 40.0f / (std::max)(1.0f, dist))) * s;
    const int st = insp_zone_state(v, z);
    const int a = dist > 25 ? 120 : 230;
    if (st == 0) {
      const float pulse = 0.5f + 0.5f * (float)std::sin(tnow * 3.5 + i);
      ui->UI_DrawList_AddCircleFilled(dl, sx, sy, r, rgba(14, 16, 20, a / 2), 20);
      ui->UI_DrawList_AddCircle(dl, sx, sy, r * (0.85f + 0.15f * pulse), rgba(242, 173, 46, a), 24, 2.2f * s);
    } else {
      ui->UI_DrawList_AddCircleFilled(dl, sx, sy, r, st == 2 ? rgba(214, 64, 52, a) : rgba(96, 196, 118, a), 20);
      if (st == 1) {
        ui->UI_DrawList_AddLine(dl, sx - r * 0.45f, sy, sx - r * 0.1f, sy + r * 0.38f, rgba(255, 255, 255, a), 2.2f * s);
        ui->UI_DrawList_AddLine(dl, sx - r * 0.1f, sy + r * 0.38f, sx + r * 0.5f, sy - r * 0.4f, rgba(255, 255, 255, a), 2.2f * s);
      } else {
        ui->UI_DrawList_AddLine(dl, sx, sy - r * 0.5f, sx, sy + r * 0.12f, rgba(255, 255, 255, a), 2.6f * s);
        ui->UI_DrawList_AddCircleFilled(dl, sx, sy + r * 0.42f, 1.6f * s, rgba(255, 255, 255, a), 8);
      }
    }
    if (dist < 9.0f) {                                               // near: what it is
      float tw = 0, tth = 0;
      const float fs = 12 * s;
      if (ui->UI_CalcTextSizeWithFont) ui->UI_CalcTextSizeWithFont(SPF_FONT_REGULAR, fs, z.label.c_str(), &tw, &tth);
      const float lx = sx - tw / 2, ly = sy + r + 4 * s;
      ui->UI_DrawList_AddRectFilled(dl, lx - 5 * s, ly - 2 * s, lx + tw + 5 * s, ly + tth + 2 * s, rgba(14, 16, 20, 170), 4 * s, SPF_DRAW_FLAG_NONE);
      insp_text(ui, dl, fs, lx, ly, rgba(235, 236, 240), z.label);
    }
  }
}

// 0.9.72 (the maintainer 2026-11-09: the clipboard as a real picture, "e perfect asa"; RULES 2.7: every hand reacts to the light).
//   INSPECT clip <folder>    the layers insp_clip_{cloth,skin,wood,metal,glow}.png (tools/art/make_clipboard.py)
//   INSPECT form <file>      the paper layer with the form printed on it (the app's clip_form.py, at every change)
//   INSPECT light <0-1>      the light around (the app: the game's clock, the weather)
// The core only tells the app what is on the sheet (event inspect_clip) - it cannot turn text. The middle click hides or shows
// the clipboard, the left click is the headlamp (walk_mouse in probe_plugin.cpp). Without the layers: the drawn one below.
inline std::string g_clip_sig;                       // render thread: what the app last heard
inline int g_clip_seq = 0;

struct ClipTex { void* t = nullptr; bool tried = false; };
inline bool clip_ready(SPF_UI_API* ui, void* out[6]) {   // render thread
  static std::string s_dir, s_form_path;
  static ClipTex s_tex[5];
  static void* s_form = nullptr;
  std::string dir, form;
  { std::lock_guard<std::mutex> lk(g_clip_mu); dir = g_clip_dir; form = g_clip_form_path; }
  if (dir.empty() || !ui->UI_CreateTextureFromFile || !ui->UI_DrawList_AddImage) return false;
  static const char* names[5] = {"cloth", "skin", "wood", "metal", "glow"};
  if (dir != s_dir) { s_dir = dir; for (auto& c : s_tex) c = ClipTex{}; }
  for (int i = 0; i < 5; ++i) {
    if (!s_tex[i].tried) {
      s_tex[i].tried = true;
      int w = 0, h = 0;
      s_tex[i].t = ui->UI_CreateTextureFromFile((dir + "\\insp_clip_" + names[i] + ".png").c_str(), &w, &h);
      if (!s_tex[i].t) log_line("inspect", std::string("clipboard layer not loaded: ") + names[i]);
    }
    if (!s_tex[i].t) return false;
    out[i] = s_tex[i].t;
  }
  if (form != s_form_path && !form.empty()) {        // the sheet changed: the new one in, the old one gone
    int w = 0, h = 0;
    void* n = ui->UI_CreateTextureFromFile(form.c_str(), &w, &h);
    if (n) {
      if (s_form && ui->UI_DestroyTexture) ui->UI_DestroyTexture(s_form);
      s_form = n;
    }
    s_form_path = form;
  }
  out[5] = s_form;
  return s_form != nullptr;
}

// what is on the sheet, to the app, when it changes (label \t state \t note per line)
inline void clip_tell(const InspView& v) {
  std::ostringstream o;
  o << "[";
  for (size_t i = 0; i < v.zones.size(); ++i) {
    const auto& z = v.zones[i];
    const int st = insp_zone_state(v, z), m = st == 1 && z.have == 1 && z.left > 0 ? (int)z.left : 0;
    const std::string note = st == 2 ? "defect" : m >= 60 ? std::to_string(m / 60) + "h" : m > 0 ? std::to_string(m) + "m" : "";
    std::string lab = z.label;
    for (char& c : lab) if (c == '"' || c == '\\') c = ' ';
    o << (i ? "," : "") << "[\"" << lab << "\"," << st << ",\"" << note << "\"]";
  }
  o << "]";
  const std::string rows = o.str();
  if (rows == g_clip_sig) return;
  g_clip_sig = rows;
  snapshot_and_queue("inspect_clip", "{\"seq\":" + std::to_string(++g_clip_seq) + ",\"rows\":" + rows + "}");
}

// a layer's brightness: the light around, plus the lamp's share on this material
inline uint32_t clip_tint(float a, float lamp, float share, int r = 255, int g = 255, int b = 255) {
  const float k = (std::min)(1.0f, 0.10f + 0.90f * a + lamp * share);
  return rgba((int)(r * k), (int)(g * k), (int)(b * k));
}

// 0.9.72 (the maintainer 2026-11-09: "un pic de greutate ... sa nu fie lipit de ecran. te misti stanga dreapta sus jos, sa aiba un pic de
// inertie. putin, dar sa se simta natural"): what you hold lags behind your head on a soft spring and rocks with your steps.
struct HeldSway {
  float x = 0, y = 0, vx = 0, vy = 0, yaw = 0, pitch = 0, px = 0, pz = 0, phase = 0;
  double t = 0;
  bool init = false;
};
constexpr float kSwayLook = 1600.0f, kSwayStiff = 70.0f, kSwayDamp = 11.0f, kSwayMax = 46.0f, kSwayStep = 5.0f;

// pure: one step of the spring. dyaw / dpitch = how far the head turned (radians), speed in m/s, out in px at 1080p
inline void sway_step(HeldSway& w, float dyaw, float dpitch, float speed, float dt) {
  w.vx += dyaw * kSwayLook;   // the head turns left, the hand stays behind: right
  w.vy -= dpitch * kSwayLook;
  w.vx += (-kSwayStiff * w.x - kSwayDamp * w.vx) * dt;
  w.vy += (-kSwayStiff * w.y - kSwayDamp * w.vy) * dt;
  w.x += w.vx * dt;
  w.y += w.vy * dt;
  w.x = (std::max)(-kSwayMax, (std::min)(kSwayMax, w.x));
  w.y = (std::max)(-kSwayMax, (std::min)(kSwayMax, w.y));
  w.phase += speed * dt * 4.2f;                       // about two steps a second at a walk
}

inline void sway_frame(HeldSway& w, float s, float* ox, float* oy) {
  const double now = insp_now();
  const float dt = (float)(std::max)(0.0, (std::min)(0.05, now - w.t));
  w.t = now;
  float yaw = 0, pitch = 0, roll = 0, fx = 0, fy = 0, fz = 0;
  const bool have = g_cam && g_cam->Cam_GetFreeOrientation && g_cam->Cam_GetFreeOrientation(&yaw, &pitch, &roll)
                    && std::isfinite(yaw) && std::isfinite(pitch);
  const bool pos = g_cam && g_cam->Cam_GetFreePosition && g_cam->Cam_GetFreePosition(&fx, &fy, &fz);
  float dy = 0, dp = 0, speed = 0;
  if (w.init && have) {
    dy = yaw - w.yaw;
    while (dy > 3.14159265f) dy -= 6.2831853f;
    while (dy < -3.14159265f) dy += 6.2831853f;
    dp = pitch - w.pitch;
  }
  if (w.init && pos && dt > 0) speed = (std::min)(6.0f, std::hypot(fx - w.px, fz - w.pz) / dt);
  if (have) { w.yaw = yaw; w.pitch = pitch; w.init = true; }
  if (pos) { w.px = fx; w.pz = fz; }
  sway_step(w, dy, dp, speed, dt);
  const float walk = (std::min)(1.0f, speed / 1.4f);
  *ox = (w.x + std::sin(w.phase) * kSwayStep * walk) * s;
  *oy = (w.y + std::fabs(std::cos(w.phase)) * kSwayStep * 1.4f * walk) * s;
}

inline bool insp_clip_photo(SPF_UI_API* ui, SPF_DrawList_Handle dl, float vw, float vh, float s) {
  (void)vw;
  void* t[6] = {};
  if (!clip_ready(ui, t)) return false;
  if (g_clip_hidden.load()) return true;
  static HeldSway s_sway;
  float ox = 0, oy = 0;
  sway_frame(s_sway, s, &ox, &oy);
  // a margin past the screen's edge, so the arm never shows its cut end when it swings
  const float sz = 900 * s, x0 = -90 * s + ox, y0 = vh - sz + 90 * s + oy, x1 = x0 + sz, y1 = y0 + sz;
  const float a = g_clip_light.load(), L = g_headlamp.load() ? 1.0f : 0.0f;
  auto img = [&](void* tex, uint32_t c) { ui->UI_DrawList_AddImage(dl, tex, x0, y0, x1, y1, 0, 0, 1, 1, c); };
  img(t[0], clip_tint(a, L, 0.35f));                   // cloth
  img(t[1], clip_tint(a, L, 0.55f));                   // skin
  img(t[2], clip_tint(a, L, 0.50f));                   // wood
  img(t[3], clip_tint(a, L, 0.70f));                   // metal
  img(t[5], clip_tint(a, L, 0.85f));                   // the paper, the form on it: it takes the lamp the best
  if (L > 0) img(t[4], rgba(255, 255, 255, 60));       // the lamp's warm pool
  return true;
}

// the clipboard, held low on the left: a printed form (Courier), each zone a line with its box, ticked in blue pen
static void insp_clipboard(SPF_UI_API* ui, SPF_DrawList_Handle dl, const InspView& v, float vw, float vh, float s) {
  SPF_Font_Handle type = insp_font(ui, "tl_type", "cour.ttf", 32.0f), hand = insp_font(ui, "tl_hand", "Inkfree.ttf", 40.0f);
  const float lh = 22 * s, w = 330 * s, pad = 16 * s;
  const float ph = 78 * s + lh * (float)v.zones.size() + 18 * s;      // the paper
  const float bx = 26 * s, by = vh - ph - 36 * s;                    // the board, a little bigger than the paper
  // the board (hardboard brown), its shadow, the paper, the metal clip
  ui->UI_DrawList_AddRectFilled(dl, bx + 6 * s, by + 8 * s, bx + w + 26 * s, by + ph + 34 * s, rgba(0, 0, 0, 90), 10 * s, SPF_DRAW_FLAG_NONE);
  ui->UI_DrawList_AddRectFilled(dl, bx, by, bx + w + 20 * s, by + ph + 26 * s, rgba(122, 86, 52, 245), 10 * s, SPF_DRAW_FLAG_NONE);
  const float px0 = bx + 10 * s, py0 = by + 18 * s;
  ui->UI_DrawList_AddRectFilled(dl, px0, py0, px0 + w, py0 + ph, rgba(243, 234, 211, 250), 2 * s, SPF_DRAW_FLAG_NONE);
  const float cx = px0 + w / 2;
  ui->UI_DrawList_AddRectFilled(dl, cx - 46 * s, by - 6 * s, cx + 46 * s, by + 26 * s, rgba(150, 154, 160), 6 * s, SPF_DRAW_FLAG_NONE);
  ui->UI_DrawList_AddRectFilled(dl, cx - 34 * s, by - 1 * s, cx + 34 * s, by + 9 * s, rgba(196, 200, 206), 4 * s, SPF_DRAW_FLAG_NONE);
  const uint32_t ink = rgba(43, 42, 38), pen = rgba(29, 63, 143), red = rgba(178, 40, 36), rule = rgba(150, 178, 214, 150);
  // the printed header
  insp_font_text(ui, dl, type, 15 * s, px0 + pad, py0 + 14 * s, ink, "DRIVER VEHICLE INSPECTION", SPF_FONT_BOLD);
  int done = 0;
  for (const auto& z : v.zones) done += insp_zone_state(v, z) != 0;
  insp_font_text(ui, dl, type, 12 * s, px0 + pad, py0 + 34 * s, rgba(90, 86, 78), "PRE-TRIP  -  each point, as you see it", SPF_FONT_REGULAR);
  insp_font_text(ui, dl, hand, 20 * s, px0 + w - 64 * s, py0 + 30 * s, pen,
                 std::to_string(done) + "/" + std::to_string(v.zones.size()), SPF_FONT_BOLD);
  float y = py0 + 60 * s;
  ui->UI_DrawList_AddLine(dl, px0 + 8 * s, y - 4 * s, px0 + w - 8 * s, y - 4 * s, rgba(43, 42, 38, 160), 1.2f * s);
  for (size_t i = 0; i < v.zones.size(); ++i) {
    const auto& z = v.zones[i];
    const int st = insp_zone_state(v, z);
    ui->UI_DrawList_AddLine(dl, px0 + 8 * s, y + lh - 3 * s, px0 + w - 8 * s, y + lh - 3 * s, rule, 1.0f * s);
    const float bx0 = px0 + pad, by0 = y + 3 * s, bs = 13 * s;      // the printed box
    ui->UI_DrawList_AddRect(dl, bx0, by0, bx0 + bs, by0 + bs, ink, 0, SPF_DRAW_FLAG_NONE, 1.3f * s);
    insp_font_text(ui, dl, type, 13 * s, bx0 + bs + 10 * s, y + 2 * s, ink, z.label, SPF_FONT_REGULAR);
    // the pen: a tick a little different on every line (a hand, not a stamp)
    const float j = (float)((i * 37) % 7) * 0.4f * s;
    if (st == 1) {
      ui->UI_DrawList_AddLine(dl, bx0 + 1 * s, by0 + 6 * s + j * 0.3f, bx0 + 5 * s, by0 + 11 * s, pen, 2.4f * s);
      ui->UI_DrawList_AddLine(dl, bx0 + 5 * s, by0 + 11 * s, bx0 + 17 * s + j, by0 - 5 * s, pen, 2.4f * s);
    } else if (st == 2) {
      ui->UI_DrawList_AddLine(dl, bx0 + 1 * s, by0 + 1 * s, bx0 + bs - 1 * s, by0 + bs - 1 * s, red, 2.4f * s);
      ui->UI_DrawList_AddLine(dl, bx0 + bs - 1 * s, by0 + 1 * s, bx0 + 1 * s, by0 + bs - 1 * s, red, 2.4f * s);
      insp_font_text(ui, dl, hand, 17 * s, px0 + w - 70 * s, y - 1 * s, red, "defect", SPF_FONT_BOLD);
    }
    if (st == 1 && z.have == 1 && z.left > 0) {                      // checked earlier, still counts
      const int m = (int)z.left;
      insp_font_text(ui, dl, hand, 15 * s, px0 + w - 58 * s, y, pen, m >= 60 ? std::to_string(m / 60) + "h" : std::to_string(m) + "m",
                     SPF_FONT_REGULAR);
    }
    y += lh;
  }
}

void inspect_frame(SPF_UI_API* ui, float vw, float vh) {          // render thread
  InspView v;
  { std::lock_guard<std::mutex> lk(g_insp_mutex); if (!g_insp.on) return; v = g_insp; }
  if (!ui->UI_GetForegroundDrawList) return;
  SPF_DrawList_Handle dl = ui->UI_GetForegroundDrawList();
  const float s = (std::max)(0.7f, vh / 1080.0f);
  const double tnow = insp_now();
  insp_floaters(ui, dl, v, vw, vh, s, tnow);
  clip_tell(v);
  if (!insp_clip_photo(ui, dl, vw, vh, s) && !g_clip_hidden.load()) insp_clipboard(ui, dl, v, vw, vh, s);
  // checking a zone: a ring filling at the bottom middle
  if (v.checking >= 0 && v.checking < (int)v.zones.size()) {
    const auto& z = v.zones[v.checking];
    // 0.8.98 (the maintainer: "make them all look the same"): the same prompt as the kitchen's, the progress along its bottom
    const std::string t = v.hint.empty() ? "Checking: " + z.label : v.hint;
    std::string pk, pl;
    tlprompt::split(t, pk, pl);
    tlprompt::draw(ui, vw, vh, pk, pl, (std::max)(0.0f, (std::min)(1.0f, v.ring)));
  }
  if (!v.flash.empty() && tnow < v.flash_until) {
    float tw = 0, th = 0;
    if (ui->UI_CalcTextSizeWithFont) ui->UI_CalcTextSizeWithFont(SPF_FONT_BOLD, 16 * s, v.flash.c_str(), &tw, &th);
    const float fx = vw / 2 - tw / 2, fy = vh * 0.70f;
    ui->UI_DrawList_AddRectFilled(dl, fx - 12 * s, fy - 8 * s, fx + tw + 12 * s, fy + th + 8 * s, rgba(14, 16, 20, 210), 8 * s, SPF_DRAW_FLAG_NONE);
    insp_text(ui, dl, 16 * s, fx, fy, v.flash_col, v.flash, SPF_FONT_BOLD);
  }
}
