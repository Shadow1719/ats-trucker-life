// 2026-11-10: the pressure washer in the hands while you wash on foot (the app's wash_ui.py; GPT REQ_126 / REQ_128).
// the maintainer: "cand speli partea de sus sa treaca pe celalalt grip (v2 implicit). v1 sa fie cand incerci sa speli partea de
// jos. probabil ne mai trebuie unul pentru partea medie - la nivelul abdomenului/pieptului". Three grips by where the head
// points (the free camera's pitch): high = the gun raised to the eye (REQ_126 v2), mid = at the chest (REQ_128, when it
// comes), low = held down by the pistol grip (REQ_126 v1). A change of grip is a re-grip: the hands go down out of the
// way and come back up in the new one (two pictures of different poses must never be blended into each other). On top:
// the same soft spring as the nozzle (inspect.hpp HeldSway), a push back and a buzz while the trigger is held.
//   WASH pic <folder> <a|b|c>   the layers washer_<pose>_<v>_{cloth,skin,plastic,metal}.png (a missing pose = skipped)
//   WASH on 0|1                 the washer is there (the app: wash on, the washer on, our Truck dirt build)
//   WASH hold 0|1               the trigger (the app's hold F)
//   WASH pitch <up> <down>      radians: above <up> = high, below <down> = low (default 0.10 / -0.30)
// Shown while walking with the aim on the truck or the trailer (walk_frame.hpp sets g_aim) and WASH on; the layers are
// loaded when it shows and let go 3 s after it went away.
#pragma once
#include <atomic>
#include <cmath>
#include <cstdlib>
#include <mutex>
#include <string>

#include "washer_math.hpp"

namespace washer {

inline std::atomic<int> g_on{0}, g_hold{0}, g_aim{0}, g_gen{0};
inline std::atomic<float> g_up{0.10f}, g_down{-0.30f};
inline std::mutex g_mu;
inline std::string g_dir, g_var = "a";

inline void handle(const std::string& a) {   // command thread
  if (a.rfind("pic ", 0) == 0) {
    const std::string r = a.substr(4);
    const size_t sp = r.rfind(' ');
    if (sp == std::string::npos || r.size() > 400 || r.find("..") != std::string::npos) return;
    const std::string v = r.substr(sp + 1);
    if (v != "a" && v != "b" && v != "c") return;
    { std::lock_guard<std::mutex> lk(g_mu); g_dir = r.substr(0, sp); g_var = v; }
    g_gen.fetch_add(1);
    log_line("wash", "washer pictures: " + v);
  } else if (a.rfind("on ", 0) == 0) {
    g_on = a.substr(3) == "1" ? 1 : 0;
  } else if (a.rfind("hold ", 0) == 0) {
    g_hold = a.substr(5) == "1" ? 1 : 0;
  } else if (a.rfind("pitch ", 0) == 0) {
    char* e = nullptr;
    const float u = std::strtof(a.c_str() + 6, &e);
    const float d = e ? std::strtof(e, nullptr) : 0.0f;
    if (std::isfinite(u) && std::isfinite(d) && u > d && u < 1.2f && d > -1.2f) { g_up = u; g_down = d; }
  }
}

struct Tex { void* t[NPOSE][4] = {}; bool have[NPOSE] = {}; int gen = -1; };
inline Tex g_tex;

inline void let_go(SPF_UI_API* ui) {          // render thread
  for (auto& p : g_tex.t)
    for (auto*& q : p) {
      if (q && ui->UI_DestroyTexture) ui->UI_DestroyTexture(q);
      q = nullptr;
    }
  for (bool& h : g_tex.have) h = false;
  g_tex.gen = -1;
}

inline bool ready(SPF_UI_API* ui) {           // render thread: at least the high and the low grip
  if (!ui->UI_CreateTextureFromFile || !ui->UI_DrawList_AddImage) return false;
  if (g_tex.gen == g_gen.load()) return g_tex.have[HIGH] && g_tex.have[LOW];
  let_go(ui);
  g_tex.gen = g_gen.load();
  std::string dir, var;
  { std::lock_guard<std::mutex> lk(g_mu); dir = g_dir; var = g_var; }
  if (dir.empty()) return false;
  static const char* poses[NPOSE] = {"high", "mid", "low"};
  static const char* mats[4] = {"cloth", "skin", "plastic", "metal"};
  for (int p = 0; p < NPOSE; ++p) {
    bool ok = true;
    for (int m = 0; m < 4 && ok; ++m) {
      int w = 0, h = 0;
      g_tex.t[p][m] = ui->UI_CreateTextureFromFile((dir + "\\washer_" + poses[p] + "_" + var + "_" + mats[m] + ".png").c_str(), &w, &h);
      ok = g_tex.t[p][m] != nullptr;
    }
    g_tex.have[p] = ok;
    if (!ok)
      for (auto*& q : g_tex.t[p]) {
        if (q && ui->UI_DestroyTexture) ui->UI_DestroyTexture(q);
        q = nullptr;
      }
  }
  log_line("wash", std::string("washer grips loaded: high ") + (g_tex.have[HIGH] ? "1" : "0") + ", mid " +
           (g_tex.have[MID] ? "1" : "0") + ", low " + (g_tex.have[LOW] ? "1" : "0"));
  return g_tex.have[HIGH] && g_tex.have[LOW];
}

inline void frame(SPF_UI_API* ui, float vw, float vh) {   // render thread
  static double s_gone = -1;                              // when it stopped being shown (to let the textures go)
  static int s_pose = HIGH, s_target = HIGH;
  static double s_regrip = -1;                            // when the re-grip began, -1 = none
  static float s_show = 0;                                // 0 = down out of sight, 1 = in the hands
  const double now = insp_now();
  const bool want = g_on.load() && g_aim.load() != 0 && walk_active() && !footfuel::holding();
  if (!want) {
    if (s_gone < 0) s_gone = now;
    if (now - s_gone > 3.0 && g_tex.gen >= 0 && s_show <= 0.0f) let_go(ui);
  } else {
    s_gone = -1;
  }
  s_show += ((want ? 1.0f : 0.0f) - s_show) * 0.18f;      // raised / lowered (about a quarter of a second)
  if (s_show < 0.01f && !want) { s_show = 0; return; }
  if (!ui->UI_GetForegroundDrawList || g_clip_hidden.load() || !ready(ui)) return;
  float yaw = 0, pitch = 0, roll = 0;
  if (g_cam && g_cam->Cam_GetFreeOrientation && g_cam->Cam_GetFreeOrientation(&yaw, &pitch, &roll) && std::isfinite(pitch)) {
    const int t = pose_for(pitch, s_target, g_tex.have[MID], g_up.load(), g_down.load());
    if (t != s_target) {
      s_target = t;
      if (s_regrip < 0) s_regrip = now;
      static const char* names[NPOSE] = {"high", "mid", "low"};
      log_line("wash", std::string("washer grip -> ") + names[t] + " (pitch " + std::to_string(pitch).substr(0, 5) + ")");
    }
  }
  float drop = 0;
  if (s_regrip >= 0) {
    const Regrip r = regrip_at((float)(now - s_regrip));
    drop = r.drop;
    if (r.new_pose) s_pose = s_target;
    if (r.done) s_regrip = s_target != s_pose ? now : -1;  // aimed elsewhere again meanwhile: one more re-grip
  }
  if (!g_tex.have[s_pose]) s_pose = s_pose == MID ? HIGH : s_pose;
  SPF_DrawList_Handle dl = ui->UI_GetForegroundDrawList();
  const float s = vh / 1080.0f;
  static HeldSway s_sway;
  float ox = 0, oy = 0;
  sway_frame(s_sway, s, &ox, &oy);
  static float s_push = 0;                                // the jet pushes the gun back while the trigger is held
  const bool held = g_hold.load() != 0;
  s_push += ((held ? 1.0f : 0.0f) - s_push) * (held ? 0.30f : 0.10f);
  const float jx = held ? (float)std::sin(now * 73.0) * 1.6f * s : 0, jy = held ? (float)std::sin(now * 59.0) * 1.6f * s : 0;
  const float hide = (std::max)(drop, 1.0f - s_show);
  const float sz = 900 * s;
  const float x0 = vw * 0.5f - sz * 0.40f + ox + jx + 24 * s * s_push;
  const float y0 = vh - sz * 0.92f + oy + jy + 30 * s * s_push + hide * sz * 0.85f;
  const float x1 = x0 + sz, y1 = y0 + sz;
  const float a = g_clip_light.load(), L = g_headlamp.load() ? 1.0f : 0.0f;
  auto img = [&](void* tex, uint32_t c) { if (tex) ui->UI_DrawList_AddImage(dl, tex, x0, y0, x1, y1, 0, 0, 1, 1, c); };
  void* const* t = g_tex.t[s_pose];
  img(t[3], clip_tint(a, L, 0.50f));                      // metal: the lance, the fittings
  img(t[2], clip_tint(a, L, 0.50f));                      // plastic: the gun, the hose (lit as the metal - see make_washer.py)
  img(t[0], clip_tint(a, L, 0.35f));                      // cloth
  img(t[1], clip_tint(a, L, 0.55f));                      // skin
}

}  // namespace washer
