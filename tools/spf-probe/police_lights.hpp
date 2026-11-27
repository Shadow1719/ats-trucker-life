// 0.8.28: the patrol car's light bar behind you, as light on the edges of the screen (the maintainer: "a light leak like
// this video, red / blue, intensity / transparency adjustable"). Our own drawing - soft radial glows, red on the left
// and blue on the right (a US light bar seen from ahead: its driver side is red), alternating; nothing of the video.
//   LIGHTS on <seconds> <alpha 0..1.5> <style 0 soft | 1 flash> [streaks 0|1]   (re)start, for that long, then fade out
// 0.8.67 (the maintainer: "light streaks, the anamorphic-lens kind - it would look great"): each side's light also draws a
// thin horizontal streak across the screen (a bright core in a soft halo, from its edge, fading out past the middle),
// pulsing with the light. Gradient rectangles only (the 0.8.40 lesson: no big multicolour circles).
//   LIGHTS off                                                   fade out now
// The app works out the alpha (setting x night). Drawn on the background list: over the game, under every window.
// "soft" swells at ~1.2 Hz per side (no strobing); "flash" adds the bar's quick triple flashes (the app warns:
// flashing light, off by default). Only a picture: no game write, so multiplayer is fine.

// (std headers: included at the top of probe_plugin.cpp - this file is included inside a namespace)

struct Lights {
  bool on = false;
  double start = 0, until = 0, fade_from = 0;   // seconds (steady clock)
  float alpha = 0.6f, period = 0.8f, phase = 0;
  int style = 0;
  bool streaks = true;
};
inline std::mutex g_lights_mutex;
inline Lights g_lights;

inline double lights_now() {
  using namespace std::chrono;
  return duration<double>(steady_clock::now().time_since_epoch()).count();
}

inline void handle_lights(const std::string& line) {     // "LIGHTS on 90 0.6 0" / "LIGHTS off"
  std::istringstream in(line.substr(7));
  std::string what;
  in >> what;
  std::lock_guard<std::mutex> lk(g_lights_mutex);
  const double now = lights_now();
  if (what == "on") {
    double secs = 60; float a = 0.6f; int style = 0, streaks = 1;
    in >> secs >> a >> style;
    if (!(in >> streaks)) streaks = 1;                     // an older app: streaks on
    if (!g_lights.on || g_lights.fade_from > 0) {          // a new car: its own bar timing (they differ a little)
      static std::mt19937 rng{std::random_device{}()};
      g_lights.period = std::uniform_real_distribution<float>(0.7f, 0.9f)(rng);
      g_lights.phase = std::uniform_real_distribution<float>(0.0f, 1.0f)(rng);
      g_lights.start = now;
    }
    g_lights.on = true;
    g_lights.fade_from = 0;
    g_lights.until = now + (std::max)(1.0, (std::min)(1800.0, secs));
    g_lights.alpha = (std::max)(0.0f, (std::min)(1.5f, a));
    g_lights.style = style == 1 ? 1 : 0;
    g_lights.streaks = streaks != 0;
    log_line("lights", "on " + std::to_string((int)secs) + " s, alpha " + std::to_string(g_lights.alpha) +
                           (g_lights.style ? ", flash" : ", soft"));
  } else if (g_lights.on && g_lights.fade_from <= 0) {
    g_lights.fade_from = now;
    log_line("lights", "off");
  }
}

inline uint32_t lights_rgba(int r, int g, int b, float a) {
  const int al = (int)((std::max)(0.0f, (std::min)(1.0f, a)) * 255.0f + 0.5f);
  return (uint32_t)r | ((uint32_t)g << 8) | ((uint32_t)b << 16) | ((uint32_t)al << 24);
}

// 0..1 brightness of one side at time t: a smooth swell, plus the quick flashes in "flash" style
inline float lights_side(float t, float period, bool second, int style) {
  float x = std::fmod(t / period + (second ? 0.5f : 0.0f), 1.0f);    // 0..1 through one cycle; this side lit in 0..0.5
  if (x >= 0.5f) return 0.0f;
  const float u = x / 0.5f;
  const float swell = std::sin(u * 3.14159265f);
  if (style != 1) return swell * swell;
  const float f = std::fmod(u * 3.0f, 1.0f);                         // three flashes in the half
  const float flash = f < 0.55f ? std::sin(f / 0.55f * 3.14159265f) : 0.0f;
  return 0.35f * swell + 0.65f * flash;
}

// one anamorphic streak: a horizontal line of light from the screen edge (from_left) at height y, its colour (r,g,b)
// tinted towards white in the core; a = 0..1. Bright from the edge to 35 % of the width, gone at 90 %.
inline void lights_streak(SPF_UI_API* ui, SPF_DrawList_Handle dl, float vw, float vh, float y, bool from_left,
                          int r, int g, int b, float a) {
  const float xm = from_left ? 0.35f * vw : 0.65f * vw, xe = from_left ? 0.90f * vw : 0.10f * vw;
  const uint32_t none = 0;
  // a horizontal band: colour c at the edge, c * 0.45 at xm, nothing at xe; soft = a vertical fade to its edges
  auto band = [&](float h, float a0, int rr, int gg, int bb, bool soft) {
    const uint32_t c0 = lights_rgba(rr, gg, bb, a0), cm = lights_rgba(rr, gg, bb, a0 * 0.45f);
    const float y0 = y - h * 0.5f, y1 = y + h * 0.5f;
    auto seg = [&](float xa, float xb, uint32_t ca, uint32_t cb) {   // ca at xa, cb at xb (xa < xb)
      if (!soft) {
        ui->UI_DrawList_AddRectFilledMultiColor(dl, xa, y0, xb, y1, ca, cb, cb, ca);
        return;
      }
      ui->UI_DrawList_AddRectFilledMultiColor(dl, xa, y0, xb, y, none, none, cb, ca);   // upper half: up to nothing
      ui->UI_DrawList_AddRectFilledMultiColor(dl, xa, y, xb, y1, ca, cb, none, none);   // lower half: down to nothing
    };
    if (from_left) { seg(0, xm, c0, cm); seg(xm, xe, cm, none); }
    else { seg(xm, vw, cm, c0); seg(xe, xm, none, cm); }
  };
  band(0.050f * vh, a * 0.18f, r, g, b, true);                                    // the wide glow
  band(0.012f * vh, a * 0.45f, r, g, b, true);                                    // the streak
  band((std::max)(1.5f, 0.0022f * vh), a * 0.85f, (r + 255) / 2, (g + 255) / 2, (b + 255) / 2, false);   // the core
}

inline void draw_lights(SPF_UI_API* ui, float vw, float vh) {
  if (!ui->UI_GetBackgroundDrawList || !ui->UI_DrawList_AddRectFilledMultiColor) return;
  Lights L;
  {
    std::lock_guard<std::mutex> lk(g_lights_mutex);
    if (!g_lights.on) return;
    L = g_lights;
  }
  const double now = lights_now();
  float k = 1.0f;
  if (L.fade_from <= 0 && now >= L.until) {                // time is up: fade out like "off"
    std::lock_guard<std::mutex> lk(g_lights_mutex);
    g_lights.fade_from = L.fade_from = now;
  }
  if (L.fade_from > 0) {
    k = 1.0f - (float)((now - L.fade_from) / 1.5);
    if (k <= 0) { std::lock_guard<std::mutex> lk(g_lights_mutex); g_lights.on = false; return; }
  }
  k *= (std::min)(1.0f, (float)((now - L.start) / 0.6));   // comes up, does not pop
  const float t = (float)(now - L.start) + L.phase * L.period;
  // reflections and the car moving behind you: the light breathes a little (never fully steady)
  const float wob = 0.85f + 0.08f * std::sin(t * 1.7f) + 0.07f * std::sin(t * 0.63f + 1.3f);
  const float a = L.alpha * k * wob;
  const float red = lights_side(t, L.period, false, L.style) * a, blue = lights_side(t, L.period, true, L.style) * a;
  SPF_DrawList_Handle dl = ui->UI_GetBackgroundDrawList();
  // 0.8.40: the maintainer's crash with the lights on - the 0.95-screen multicolour circles were replaced by gradient bands
  // (4 vertices each, the same call the phone uses every frame): a glow from each side, a softer one high in the corner
  const uint32_t none = 0;
  if (red > 0.004f) {
    ui->UI_DrawList_AddRectFilledMultiColor(dl, 0, 0, 0.36f * vw, vh, lights_rgba(255, 28, 18, red * 0.70f), none, none,
                                            lights_rgba(255, 28, 18, red * 0.55f));
    ui->UI_DrawList_AddRectFilledMultiColor(dl, 0, 0, 0.55f * vw, 0.32f * vh, lights_rgba(255, 60, 40, red * 0.35f), none, none, none);
  }
  if (blue > 0.004f) {
    ui->UI_DrawList_AddRectFilledMultiColor(dl, 0.64f * vw, 0, vw, vh, none, lights_rgba(40, 80, 255, blue * 0.75f),
                                            lights_rgba(40, 80, 255, blue * 0.6f), none);
    ui->UI_DrawList_AddRectFilledMultiColor(dl, 0.45f * vw, 0, vw, 0.32f * vh, none, lights_rgba(90, 120, 255, blue * 0.35f), none, none);
  }
  if (L.streaks) {                     // 0.8.67: the anamorphic streaks, a main one and a fainter one higher up
    if (red > 0.004f) {
      lights_streak(ui, dl, vw, vh, 0.43f * vh, true, 255, 40, 30, (std::min)(1.0f, red));
      lights_streak(ui, dl, vw, vh, 0.27f * vh, true, 255, 60, 40, (std::min)(1.0f, red) * 0.45f);
    }
    if (blue > 0.004f) {
      lights_streak(ui, dl, vw, vh, 0.41f * vh, false, 50, 90, 255, (std::min)(1.0f, blue));
      lights_streak(ui, dl, vw, vh, 0.25f * vh, false, 90, 130, 255, (std::min)(1.0f, blue) * 0.45f);
    }
  }
}
