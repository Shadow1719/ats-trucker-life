// 2026-11-09 (the maintainer: "1. te duci la pompa sa iei pistolul (F) to pick up 2. il tii in mana (se incarca imaginea cu mana si pistol) 3. te intorci/indrepti catre camion
// 4. jocul stie unde trebuie pus ca sa alimentezi (fix in zona de rezervor desenata pe fiecare camion) (F) hold to fuel 5. il pui inapoi in pompa (F) to put back (se
// "unload" textura)"; "e draguta ideea cu furtunul"; "poti pune un switch pt marcaj on off"). Refuel on foot, only on the truck's left side.
//   FOOT on 0|1                         the whole thing
//   FOOT marker 0|1                     rings at the filler and the pumps, to check the table in game
//   FOOT pumps <x>,<y>,<z>;...          the pumps near the truck (companion/data/pumps.json)
//   FOOT filler <x> <y> <z> <r>         the filler, truck space, and the distance it answers at
//   FOOT hose <metres>                  how far from its pump the nozzle goes
//   FOOT rate <litres a second>
//   FOOT nozzle <folder> <a|b|c> <r> <g> <b>   the picture's layers (nozzle_<v>_{cloth,skin,rubber,metal}.png) and the rubber's colour
// To the app: foot_pick {"pump":i}; foot_put {"litres":n,"walk_ended":0|1}; foot_fail {"why":"..."}; foot_zone {"price":$ a litre,"blocked":0|1}.
// the maintainer: "poti bloca triggerul de "enter to refuel" cand stau pe marcajul pus in joc". The game turns its station HUD on through one function (Ghidra, 1.61.3.18 FUN_14068cf40,
// 1.62.1.1 FUN_140680a50, the same bytes; called once, with the state's price in $ a litre; docs/research/ghidra_refuel_2026-11-09.md). Hooked: with refuel on foot on, in single
// player, the HUD is not turned on, so there is no Enter and FUN_140a5c960 (the game's filling) does nothing. Its price is what we charge. Turned off while standing there: the HUD
// comes on after all. No signature on some other version: no hook, the game's refuel stays.
// The tank is written by fuel_live.hpp's checks: single player, the formula agreeing with the telemetry; otherwise nothing is written and the app is told.
// The picture's layers are loaded when the nozzle is picked up and let go when it is put back.
#pragma once
#include <algorithm>
#include <atomic>
#include <cmath>
#include <mutex>
#include <sstream>
#include <string>
#include <vector>

int foot_fuel_add(float want, float* added, float* fraction, std::string* why);   // probe_plugin.cpp, after fuel_live.hpp

namespace footfuel {

struct Pump { double x = 0, y = 0, z = 0; };
enum { IDLE = 0, HOLDING = 1 };
enum { P_NONE = 0, P_PICK, P_PUT, P_FILL, P_FULL, P_HOSE };

constexpr double kPumpNear = 2.2, kRing = 18.0;

inline std::mutex g_mu;
inline std::vector<Pump> g_pumps;
inline std::atomic<bool> g_on{false}, g_marker{false}, g_fueling{false};
inline double g_fx = 0, g_fy = 0, g_fz = 0, g_fr = 1.6;
inline std::atomic<bool> g_have_filler{false};
inline double g_bx = 0, g_bz = 0;                // no table for this truck: the zone between the front wheel and the first rear axle, on the left
inline std::atomic<bool> g_have_between{false};
inline std::atomic<float> g_hose{6.0f}, g_rate{8.0f}, g_litres{0.0f}, g_frac{-1.0f};
inline std::atomic<int> g_state{IDLE}, g_prompt{P_NONE}, g_walking{0};
inline Pump g_held;
inline int g_held_i = -1;
inline double g_hose_msg_until = 0;
inline std::string g_dir, g_var;
inline int g_cr = 110, g_cg = 190, g_cb = 125;
inline std::atomic<int> g_gen{0};                // a new nozzle picture wanted

struct Ring { float cx, cy, cz; float metres; int kind; };   // camera space; kind 0 pump, 1 filler
inline std::vector<Ring> g_rings;

// the game's station marker
using ZoneFn = void (*)(uintptr_t, float);
constexpr const char* kZoneSig = "40 53 48 83 EC 20 48 8B 99 B0 00 00 00 B2 01 48 8B CB F3 0F 11 4B 2C E8 ?? ?? ?? ?? C6 43 28 01 48 83 C4 20 5B C3";
inline ZoneFn g_zone_orig = nullptr;
inline std::atomic<bool> g_zone_new{false}, g_zone_blocked{false}, g_zone_pending{false}, g_virtual{false};
inline std::atomic<float> g_zone_price{0.0f};
inline uintptr_t g_zone_arg = 0;

inline bool blocks() { return g_on.load() && writes_allowed(); }

inline void zone_detour(uintptr_t self, float price) {  // game thread
  g_zone_price = price;
  const bool b = blocks();
  g_zone_blocked = b;
  g_zone_new = true;
  if (b) {
    g_zone_arg = self;
    g_zone_pending = true;
    return;
  }
  if (g_zone_orig) g_zone_orig(self, price);
}

inline void install(const SPF_Hooks_API* h) {
  if (!h || !h->Hook_Register) { log_line("foot", "no hooks API - the game's refuel stays"); return; }
  void* orig = nullptr;
  SPF_Hook_Handle* hk = h->Hook_Register(PLUGIN_NAME, "tl_station_hud", "Trucker Life - refuel on foot: the station's Enter", reinterpret_cast<void*>(&zone_detour), &orig, kZoneSig, true);
  g_zone_orig = reinterpret_cast<ZoneFn>(orig);
  log_line("foot", hk ? "station HUD hook registered" : "station HUD hook NOT registered (signature not found - another game version?): the game's refuel stays");
}

inline void handle(const std::string& args) {          // network thread
  std::istringstream in(args);
  std::string c;
  in >> c;
  if (c == "on") { int v = 0; in >> v; g_on = v != 0; }
  else if (c == "marker") { int v = 0; in >> v; g_marker = v != 0; }
  else if (c == "hose") { float v = 0; if ((in >> v) && v >= 2 && v <= 60) g_hose = v; }
  else if (c == "rate") { float v = 0; if ((in >> v) && v > 0 && v <= 100) g_rate = v; }
  else if (c == "filler") {
    double x = 0, y = 0, z = 0, r = 0;
    if ((in >> x >> y >> z >> r) && std::isfinite(x) && std::isfinite(z) && r > 0) {
      std::lock_guard<std::mutex> lk(g_mu);
      g_fx = x; g_fy = y; g_fz = z; g_fr = r;
      g_have_filler = true;
    } else { g_have_filler = false; }
  } else if (c == "pumps") {
    std::vector<Pump> v;
    std::string rest, one;
    std::getline(in, rest);
    std::stringstream all(rest);
    while (std::getline(all, one, ';')) {
      std::replace(one.begin(), one.end(), ',', ' ');
      std::istringstream r(one);
      Pump p;
      if ((r >> p.x >> p.y >> p.z) && std::isfinite(p.x) && std::isfinite(p.z) && v.size() < 64) v.push_back(p);
    }
    std::lock_guard<std::mutex> lk(g_mu);
    g_pumps.swap(v);
  } else if (c == "nozzle") {
    std::string rest;
    std::getline(in, rest);
    // <folder, may hold spaces> <variant> <r> <g> <b>: from the end
    std::istringstream all(rest);
    std::vector<std::string> w;
    std::string t;
    while (all >> t) w.push_back(t);
    if (w.size() >= 5) {
      std::string dir;
      for (size_t i = 0; i + 4 < w.size(); ++i) dir += (i ? " " : "") + w[i];
      std::lock_guard<std::mutex> lk(g_mu);
      g_dir = dir; g_var = w[w.size() - 4];
      g_cr = std::atoi(w[w.size() - 3].c_str()); g_cg = std::atoi(w[w.size() - 2].c_str()); g_cb = std::atoi(w[w.size() - 1].c_str());
      g_gen++;
    }
  }
}

inline bool holding() { return g_state.load() == HOLDING; }

// 2026-11-09 (the maintainer: "poti bloca camera cat timp alimentezi/tii pe F? gen snap to grid > alimentezi > unsnap > put back nozzle"): while it runs you stand at the filler, looking at it
inline bool snap_point(double* lx, double* ly, double* lz, double box_x0) {
  std::lock_guard<std::mutex> lk(g_mu);
  if (g_have_filler.load()) { *lx = g_fx; *ly = g_fy; *lz = g_fz; }
  else if (g_have_between.load()) { *lx = box_x0; *ly = 0.9; *lz = g_bz; }
  else return false;
  return true;
}

// the walk's next position: the hose stops you at its length
inline void limit(double* x, double* z, double now) {
  if (!holding()) return;
  double px, pz;
  { std::lock_guard<std::mutex> lk(g_mu); px = g_held.x; pz = g_held.z; }
  const double dx = *x - px, dz = *z - pz, h = std::hypot(dx, dz), L = g_hose.load();
  if (h <= L || h < 1e-6) return;
  *x = px + dx / h * L;
  *z = pz + dz / h * L;
  g_hose_msg_until = now + 1.5;
}

// camera-space rings for the marker. q = the free camera's rotation, cam = its place
inline void make_rings(const double cam[3], float qx, float qy, float qz, float qw, const double filler_world[3], bool have_filler) {
  std::vector<Ring> out;
  auto add = [&](double wx, double wy, double wz, int kind) {
    const double vx = wx - cam[0], vy = wy - cam[1], vz = wz - cam[2];
    // v' = conj(q) v q
    const double tx = 2 * (-qy * vz + qz * vy), ty = 2 * (-qz * vx + qx * vz), tz = 2 * (-qx * vy + qy * vx);
    const double rx = vx + qw * tx + (-qy * tz + qz * ty), ry = vy + qw * ty + (-qz * tx + qx * tz), rz = vz + qw * tz + (-qx * ty + qy * tx);
    const float m = (float)std::sqrt(vx * vx + vy * vy + vz * vz);
    if (m < kRing) out.push_back({(float)rx, (float)ry, (float)rz, m, kind});
  };
  {
    std::lock_guard<std::mutex> lk(g_mu);
    for (const auto& p : g_pumps) add(p.x, p.y + 1.2, p.z, 0);
  }
  if (have_filler) add(filler_world[0], filler_world[1], filler_world[2], 1);
  std::lock_guard<std::mutex> lk(g_mu);
  g_rings.swap(out);
}

struct Out { std::string name, json; };

// every game frame: the marker's news; the game's HUD after all when we stopped blocking; left the marker
inline Out zone_tick(double speed) {
  Out out;
  if (g_zone_pending.load() && !blocks() && g_zone_orig) {
    g_zone_pending = false;
    g_zone_orig(g_zone_arg, g_zone_price.load());
  }
  if (std::fabs(speed) > 1.5) {
    g_zone_pending = false;
    if (g_virtual.exchange(false)) { std::lock_guard<std::mutex> lk(g_mu); g_pumps.clear(); }
  }
  if (g_zone_new.exchange(false)) {
    std::ostringstream o; o.setf(std::ios::fixed); o.precision(4);
    o << "{\"price\":" << g_zone_price.load() << ",\"blocked\":" << (g_zone_blocked.load() ? 1 : 0) << "}";
    out.name = "foot_zone";
    out.json = o.str();
  }
  return out;
}

// on the game's marker with no pump known around (a map mod, a station the table lacks): the nozzle hangs beside the truck, so it can still be filled
inline void virtual_pump(double wx, double wy, double wz) {
  std::lock_guard<std::mutex> lk(g_mu);
  if (!g_pumps.empty()) return;
  g_pumps.push_back({wx, wy, wz});
  g_virtual = true;
  log_line("foot", "no pump known here: one beside the truck");
}

// the walk frame. Returns the event to send: name + json. here = the walker in the world, local = in the truck's space
inline Out tick(double wx, double wz, double local_x, double local_z, bool blocked, bool f_now, bool f_edge, double dt, double now) {
  Out out;
  g_walking = 1;
  if (!g_on.load()) {                                   // turned off with the nozzle in hand: it goes back, or you could never get in again
    g_prompt = P_NONE;
    g_fueling = false;
    if (holding()) {
      g_state = IDLE;
      out.name = "foot_put";
      std::ostringstream o; o.setf(std::ios::fixed); o.precision(1);
      o << "{\"litres\":" << g_litres.load() << ",\"walk_ended\":0}";
      out.json = o.str();
    }
    return out;
  }
  int nearest = -1;
  double nd = kPumpNear;
  Pump np;
  double fx, fz, fr;
  {
    std::lock_guard<std::mutex> lk(g_mu);
    for (size_t i = 0; i < g_pumps.size(); ++i) {
      const double h = std::hypot(g_pumps[i].x - wx, g_pumps[i].z - wz);
      if (h < nd) { nd = h; nearest = (int)i; np = g_pumps[i]; }
    }
    fx = g_fx; fz = g_fz; fr = g_fr;
  }
  const bool at_filler = g_have_filler.load() ? std::hypot(local_x - fx, local_z - fz) < fr
                         : g_have_between.load() && std::hypot(local_x - g_bx, local_z - g_bz) < 2.0;
  if (!holding()) {
    g_fueling = false;
    g_prompt = (nearest >= 0 && !blocked) ? P_PICK : P_NONE;
    if (nearest >= 0 && !blocked && f_edge) {
      { std::lock_guard<std::mutex> lk(g_mu); g_held = np; g_held_i = nearest; }
      g_litres = 0; g_frac = -1;
      g_state = HOLDING;
      out.name = "foot_pick";
      out.json = "{\"pump\":" + std::to_string(nearest) + "}";
    }
    return out;
  }
  // the nozzle in hand
  double pdist;
  { std::lock_guard<std::mutex> lk(g_mu); pdist = std::hypot(g_held.x - wx, g_held.z - wz); }
  int prompt = P_NONE;
  bool fueling = false;
  if (at_filler) {
    prompt = P_FILL;
    static float s_pending = 0;
    static double s_next = 0;
    static bool s_full = false;
    if (f_edge) s_full = false;
    if (f_now && !s_full) {
      fueling = true;
      s_pending += g_rate.load() * (float)(std::max)(0.0, (std::min)(0.1, dt));
      if (now >= s_next && s_pending > 0.05f) {
        s_next = now + 0.2;
        float added = 0, fr_tank = -1;
        std::string why;
        const int r = foot_fuel_add(s_pending, &added, &fr_tank, &why);
        s_pending = 0;
        if (r < 0) {
          s_full = true;
          out.name = "foot_fail";
          for (char& c : why) if (c == '"' || c == '\\') c = ' ';
          out.json = "{\"why\":\"" + why + "\"}";
        } else {
          g_litres = g_litres.load() + added;
          g_frac = fr_tank;
          if (r == 1) s_full = true;
        }
      }
    }
    if (s_full && !fueling) prompt = P_FULL;
  } else if (pdist < kPumpNear + 0.6) {
    prompt = P_PUT;
    if (f_edge && !blocked) {
      g_state = IDLE;
      out.name = "foot_put";
      std::ostringstream o; o.setf(std::ios::fixed); o.precision(1);
      o << "{\"litres\":" << g_litres.load() << ",\"walk_ended\":0}";
      out.json = o.str();
      prompt = P_NONE;
    }
  }
  if (fueling && !g_fueling.load() && out.name.empty()) { out.name = "foot_fill"; out.json = "{\"go\":1}"; }   // the app asks about the engine
  g_fueling = fueling;
  if (prompt == P_NONE && now < g_hose_msg_until) prompt = P_HOSE;
  g_prompt = prompt;
  return out;
}

// the walk ended with the nozzle in hand (the truck moved, another camera): it goes back by itself, the fuel is paid
inline Out walk_ended() {
  Out out;
  g_walking = 0;
  g_prompt = P_NONE;
  g_fueling = false;
  { std::lock_guard<std::mutex> lk(g_mu); g_rings.clear(); }
  if (holding()) {
    g_state = IDLE;
    out.name = "foot_put";
    std::ostringstream o; o.setf(std::ios::fixed); o.precision(1);
    o << "{\"litres\":" << g_litres.load() << ",\"walk_ended\":1}";
    out.json = o.str();
  }
  return out;
}

struct Layers { void* t[4] = {nullptr, nullptr, nullptr, nullptr}; int gen = -1; bool failed = false; };
inline Layers g_tex;

inline void let_go(SPF_UI_API* ui) {
  for (auto*& p : g_tex.t) {
    if (p && ui->UI_DestroyTexture) ui->UI_DestroyTexture(p);
    p = nullptr;
  }
  g_tex.gen = -1;
  g_tex.failed = false;
}

inline bool ready(SPF_UI_API* ui) {                    // render thread
  if (!ui->UI_CreateTextureFromFile || !ui->UI_DrawList_AddImage) return false;
  if (g_tex.gen == g_gen.load()) return !g_tex.failed;
  let_go(ui);
  g_tex.gen = g_gen.load();
  std::string dir, var;
  { std::lock_guard<std::mutex> lk(g_mu); dir = g_dir; var = g_var; }
  if (dir.empty()) { g_tex.failed = true; return false; }
  static const char* names[4] = {"cloth", "skin", "rubber", "metal"};
  for (int i = 0; i < 4; ++i) {
    int w = 0, h = 0;
    g_tex.t[i] = ui->UI_CreateTextureFromFile((dir + "\\nozzle_" + var + "_" + names[i] + ".png").c_str(), &w, &h);
    if (!g_tex.t[i]) { log_line("foot", std::string("nozzle layer not loaded: ") + names[i]); g_tex.failed = true; return false; }
  }
  return true;
}

inline void frame(SPF_UI_API* ui, float vw, float vh) {   // render thread
  if (!ui->UI_GetForegroundDrawList) return;
  if (!holding()) {
    if (g_tex.t[0]) let_go(ui);                         // "se unload textura"
  }
  SPF_DrawList_Handle dl = ui->UI_GetForegroundDrawList();
  const float s = vh / 1080.0f;
  if (holding() && !g_clip_hidden.load() && ready(ui)) {
    static HeldSway s_sway;
    float ox = 0, oy = 0;
    sway_frame(s_sway, s, &ox, &oy);
    // while it runs: pushed toward the tank, with the pump's hum in the hand
    static float s_push = 0;
    const bool f = g_fueling.load();
    s_push += ((f ? 1.0f : 0.0f) - s_push) * 0.12f;
    const double t = insp_now();
    const float jx = f ? (float)std::sin(t * 61.0) * 1.2f * s : 0, jy = f ? (float)std::sin(t * 47.0) * 1.2f * s : 0;
    // 2026-11-09 (the maintainer: "this is art. trebuie mana mai in fata. pare ca o tine lipita de ochi"): the arm out in front -
    // smaller (900 -> 640 px at 1080p) and up toward the middle; the sleeve still leaves the frame at the bottom right
    const float sz = 640 * s, x1 = vw + 40 * s + ox - 70 * s * s_push + jx, y1 = vh + 70 * s + oy - 50 * s * s_push + jy, x0 = x1 - sz, y0 = y1 - sz;
    const float a = g_clip_light.load(), L = g_headlamp.load() ? 1.0f : 0.0f;
    int cr, cg, cb;
    { std::lock_guard<std::mutex> lk(g_mu); cr = g_cr; cg = g_cg; cb = g_cb; }
    auto img = [&](void* tex, uint32_t c) { ui->UI_DrawList_AddImage(dl, tex, x0, y0, x1, y1, 0, 0, 1, 1, c); };
    img(g_tex.t[3], clip_tint(a, L, 0.70f));            // metal + hose
    img(g_tex.t[0], clip_tint(a, L, 0.35f));            // cloth
    img(g_tex.t[1], clip_tint(a, L, 0.55f));            // skin
    img(g_tex.t[2], clip_tint(a, L, 0.45f, cr, cg, cb)); // the rubber, in the chain's colour
  }
  if (g_marker.load() && g_walking.load() && ui->UI_DrawList_AddCircle && ui->UI_DrawList_AddText) {
    std::vector<Ring> rs;
    { std::lock_guard<std::mutex> lk(g_mu); rs = g_rings; }
    float fov = 60.0f;
    if (g_cam && g_cam->Cam_GetFreeFov) { float v = 0; if (g_cam->Cam_GetFreeFov(&v) && v > 5 && v < 170) fov = v; }
    const float f = (vh * 0.5f) / std::tan(fov * 0.5f * 3.14159265f / 180.0f);
    for (const auto& r : rs) {
      if (r.cz >= -0.2f) continue;                      // behind the eye
      const float sx = vw * 0.5f + r.cx / -r.cz * f, sy = vh * 0.5f - r.cy / -r.cz * f;
      const uint32_t col = r.kind == 1 ? rgba(60, 255, 120) : rgba(255, 210, 60);
      ui->UI_DrawList_AddCircle(dl, sx, sy, (r.kind == 1 ? 16.0f : 11.0f) * s, col, 24, 2.5f * s);
      char buf[48];
      std::snprintf(buf, sizeof buf, "%s %.1f m", r.kind == 1 ? "filler" : "pump", r.metres);
      ui->UI_DrawList_AddText(dl, sx + 20 * s, sy - 8 * s, col, buf);
    }
  }
}

// the prompt, if any: true = drawn
inline bool prompt_frame(SPF_UI_API* ui, float vw, float vh) {
  switch (g_prompt.load()) {
    case P_PICK: tlprompt::draw(ui, vw, vh, "F", "Pick up the nozzle"); return true;
    case P_PUT: tlprompt::draw(ui, vw, vh, "F", "Put the nozzle back"); return true;
    case P_FILL: {
      char b[48];
      std::snprintf(b, sizeof b, g_fueling.load() ? "Filling  %.0f L" : "Hold to fill  %.0f L", g_litres.load());
      tlprompt::draw(ui, vw, vh, "F", b, g_frac.load());
      return true;
    }
    case P_FULL: tlprompt::draw(ui, vw, vh, "!", "Stopped - put the nozzle back"); return true;
    case P_HOSE: tlprompt::draw(ui, vw, vh, "!", "The hose ends here"); return true;
    default: return false;
  }
}

}  // namespace footfuel
