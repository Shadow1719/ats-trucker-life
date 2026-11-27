// look_glass.hpp: fog and ice on the cab's glass, and a defroster that matters. Included by look_more.hpp (namespace ao).
// the maintainer 2026-11-10: "aburul il putem face "dinamic" in functie de vremea (umiditate si temp) de afara si te pozitia
// geamului. vreau sa aiba o utilitate si defrostul de pe geam. dimineata daca e foarte frig (oricand e camionul oprit si
// e frig) sa inghete parbrizul. se dezgheata si dezabureste dupa ce ai pornit motorul si s-a incalzit apa/habitaclul".
//
// A small heat model in game minutes (it runs with the game's clock: a night's sleep freezes the glass, a pause stops it):
//  - the cab's air: drifts to the outside air with the engine off; warms from the coolant (telemetry water_temperature,
//    the game's own engine warm-up) through the heater when it runs; the driver's breath adds moisture, ventilation
//    trades it with the outside, the defroster dries it;
//  - each glass (windshield, side windows) sits between the cab air and the outside air: the windshield gets the
//    defroster's hot air, the side windows less, the wind of driving cools them;
//  - fog on the inside grows while a glass is colder than the cab air's dew point and goes when it is warmer;
//  - ice on the outside grows while the truck stands, the glass is below 0 C and the air holds moisture; it melts only
//    once the glass is above 0 C. The wipers do not clear it.
// The weather (outside temperature, dew point, rain) comes from the app (look_weather.txt next to the DLL, written by
// Trucker Life from its real weather) or from look.ini's glass_temp / glass_rh for a test. Without either: off.

inline float sat_vp(float t) { return 6.112f * std::exp(17.62f * t / (243.12f + t)); }   // hPa over water (Magnus)
inline float dew_of(float e) { const float l = std::log((std::max)(e, 0.01f) / 6.112f); return 243.12f * l / (17.62f - l); }

struct GlassOut {
  float fog_ws = 0, fog_side = 0, ice_ws = 0, ice_side = 0; bool active = false;
  float t_ws = 0, t_sd = 0, heat = 0;              // the glass temperatures (C) and how hard it is heated (0..1), for glass_debug 5
  float seed = 0;                                  // this frost's own pattern (a new one each time the glass freezes over)
};
std::mutex g_glass_mu;
GlassOut g_glass_out;
GlassOut glass_out() { std::lock_guard<std::mutex> lk(g_glass_mu); return g_glass_out; }

struct Glass {
  bool init = false, weather_told = false, defrost = false;
  uint32_t last_min = 0;
  float cab_t = 15, cab_e = 10;                    // cab air: temperature (C), vapour pressure (hPa)
  float cool = 20;                                 // our coolant: the game's barely warms (20 -> 28 C in 18 min, sandbox)
  float fog_ws = 0, fog_side = 0, ice_ws = 0, ice_side = 0;
  float last_t_ws = 0, last_t_sd = 0, last_heat = 0;
  float seed = 0; bool frozen = false;             // the maintainer 2026-11-10: "un pattern random de dezghetare? Regulile raman"
  float out_t = 10, out_dew = 5, rain = 0;
  bool wx = false;
  int app_defrost = -1;                            // the app's last value (radial), -1 = none yet
  uint32_t log_min = 0;
} g_gl;

// look_weather.txt: "key = value" lines written by the app: temp, dew, rain (0..1), defrost (0/1), time (unix s)
void read_glass_weather(const std::string& dir, const Params& p) {
  Glass& G = g_gl;
  G.wx = false;
  if (p.glass_temp > -90) {                        // a test from look.ini
    G.out_t = p.glass_temp;
    G.out_dew = p.glass_rh >= 0 ? dew_of(sat_vp(p.glass_temp) * (std::min)(1.0f, p.glass_rh / 100.0f)) : p.glass_temp - 3;
    G.rain = 0; G.wx = true;
    return;
  }
  std::ifstream in(dir + "\\look_weather.txt");
  if (!in) return;
  std::string line;
  float t = -999, d = -999, r = 0; long long when = 0; int df = -1;
  while (std::getline(in, line)) {
    const size_t eq = line.find('=');
    if (eq == std::string::npos) continue;
    std::string k = line.substr(0, eq), v = line.substr(eq + 1);
    k.erase(0, k.find_first_not_of(" \t")); k.erase(k.find_last_not_of(" \t\r") + 1);
    if (k == "temp") t = (float)std::atof(v.c_str()); else if (k == "dew") d = (float)std::atof(v.c_str());
    else if (k == "rain") r = (float)std::atof(v.c_str()); else if (k == "defrost") df = std::atoi(v.c_str());
    else if (k == "time") when = std::atoll(v.c_str());
  }
  if (t < -80 || t > 60 || (when && std::time(nullptr) - when > 1800)) return;   // missing or older than 30 min
  G.out_t = t; G.out_dew = d > -80 ? (std::min)(d, t) : t - 3; G.rain = (std::max)(0.0f, (std::min)(1.0f, r)); G.wx = true;
  if (df >= 0 && df != G.app_defrost) {           // the radial switched it
    if (G.app_defrost >= 0 || df == 1) { G.defrost = df != 0; log_line("look", std::string("defroster ") + (G.defrost ? "ON" : "off") + " (from the app)"); }
    G.app_defrost = df;
  }
}

void toggle_defrost() {
  std::lock_guard<std::mutex> lk(g_glass_mu);
  g_gl.defrost = !g_gl.defrost;
  log_line("look", std::string("defroster ") + (g_gl.defrost ? "ON" : "off") + " (key)");
}

// once per OnUpdate, on the game's thread
void glass_tick(const Feed& f, const Params& p, const std::string& dir, unsigned long frame) {
  Glass& G = g_gl;
  if (frame % 120 == 1) read_glass_weather(dir, p);
  GlassOut o;
  if (!p.glass_on || !G.wx || !f.tel || !f.game_min) {
    if (p.glass_on && !G.wx && !G.weather_told && frame > 600) { G.weather_told = true; log_line("look", "glass: no weather from the app yet (look_weather.txt): fog / ice off"); }
    std::lock_guard<std::mutex> lk(g_glass_mu); g_glass_out = o; return;
  }
  const float e_out = sat_vp(G.out_dew);
  if (!G.init) {                                   // a start: the cab as cold and as damp as the outside, iced if it is freezing
    G.init = true; G.last_min = f.game_min; G.log_min = f.game_min;
    G.cab_t = f.engine_on ? (std::max)(G.out_t, 15.0f) : G.out_t; G.cab_e = (std::min)(e_out, sat_vp(G.cab_t));
    G.cool = f.engine_on ? (std::max)(G.out_t, 60.0f) : G.out_t;
    if (!f.engine_on && G.out_t < -1 && G.out_dew > G.out_t - 8) G.ice_ws = G.ice_side = 0.7f;
    log_line("look", "glass: outside " + std::to_string(G.out_t) + " C, dew point " + std::to_string(G.out_dew) + " C, engine " + (f.engine_on ? "on" : "off"));
  }
  uint32_t dmin = f.paused ? 0 : f.game_min - G.last_min;
  G.last_min = f.game_min;
  if (dmin > 24 * 60) dmin = 24 * 60;              // a long skip: a day is enough to reach the outside air
  bool defrost;
  { std::lock_guard<std::mutex> lk(g_glass_mu); defrost = G.defrost; }
  const float speed = f.speed;
  for (uint32_t done = 0; done < dmin; ) {
    const float dt = (float)(std::min)(5u, dmin - done) * p.glass_speed;
    done += (std::min)(5u, dmin - done);
    // the engine warms its coolant (idling: about 10 game minutes to working heat), it cools when it stops
    // the game's clock runs ~3 game minutes per real minute here (sandbox log 2026-11-10): the warm-up and the thaw are
    // set so the defroster clears the windshield in 1-2 real minutes, without it about three times slower
    G.cool += dt * (f.engine_on ? (88.0f - G.cool) / 2.5f : (G.out_t - G.cool) / 90.0f);
    // the cab's air
    const float heat_on = f.engine_on ? (std::max)(0.0f, (std::min)(1.0f, (G.cool - 15.0f) / 55.0f)) : 0.0f;
    const float target = G.cab_t < 22 ? G.cool : G.cab_t;   // the climate stops at about 22 C
    G.cab_t += dt * ((G.out_t - G.cab_t) / 150.0f + heat_on * (defrost ? 1.4f : 1.0f) * (target - G.cab_t) / 12.0f);
    const float vent = f.engine_on ? (defrost ? 1.0f / 8 : 1.0f / 25) : 1.0f / 90;
    G.cab_e += dt * ((e_out - G.cab_e) * vent + 0.012f + G.rain * 0.01f);   // breath + wet clothes
    if (defrost && f.engine_on) G.cab_e += dt * (e_out * 0.6f - G.cab_e) / 12.0f;   // the A/C dries the air
    G.cab_e = (std::min)(G.cab_e, sat_vp(G.cab_t));
    const float dew_cab = dew_of(G.cab_e);
    // each glass between the cab air and the outside air
    const float h_out = 1.0f + speed * 0.12f;
    const float h_ws = 0.8f + (defrost ? 4.0f : 0.3f) * heat_on, h_sd = 0.8f + (defrost ? 1.2f : 0.3f) * heat_on;
    float t_ws = (h_ws * G.cab_t + h_out * G.out_t) / (h_ws + h_out);
    const float t_sd = (h_sd * G.cab_t + h_out * G.out_t) / (h_sd + h_out);
    const bool wires = defrost && f.engine_on && (p.heated_windshield == 1 || (p.heated_windshield < 0 && f.heated_glass));
    if (wires) t_ws += 9.0f;   // the wires
    G.last_t_ws = t_ws; G.last_t_sd = t_sd; G.last_heat = (std::min)(1.0f, heat_on * (defrost ? 1.0f : 0.5f) + (wires ? 0.5f : 0.0f));
    auto fog = [&](float& v, float tg) {
      const float d = dew_cab - tg;
      v += dt * (d > 0 ? 0.03f * (std::min)(d, 6.0f) : -0.12f * (std::min)(-d + 0.5f, 8.0f));
      v = (std::max)(0.0f, (std::min)(1.0f, v));
    };
    fog(G.fog_ws, t_ws); fog(G.fog_side, t_sd);
    const float frost_point = G.out_dew;           // close enough below 0 C
    auto ice = [&](float& v, float tg) {
      if (tg < 0 && speed < 0.5f && frost_point > G.out_t - 8) v += dt * 0.004f * (std::min)(1.0f, -tg / 4.0f + 0.25f) * (std::min)(1.0f, (frost_point - G.out_t + 8) / 6.0f);
      if (tg > 0) v -= dt * 0.03f * (std::min)(tg, 10.0f);
      v = (std::max)(0.0f, (std::min)(1.0f, v));
    };
    ice(G.ice_ws, t_ws); ice(G.ice_side, t_sd);
    if (f.game_min - G.log_min >= 120 || (dmin > 60 && done >= dmin)) {
      G.log_min = f.game_min;
      log_line("look", "glass: outside " + std::to_string(G.out_t) + " C (dew " + std::to_string(G.out_dew) + "), cab " + std::to_string(G.cab_t) + " C (dew " +
                       std::to_string(dew_cab) + "), coolant " + std::to_string(G.cool) + " C (game " + std::to_string((int)f.water_c) + "), windshield " + std::to_string(t_ws) + " C fog " +
                       std::to_string(G.fog_ws) + " ice " + std::to_string(G.ice_ws) + ", side " + std::to_string(t_sd) + " C fog " + std::to_string(G.fog_side) +
                       " ice " + std::to_string(G.ice_side) + ", defroster " + (defrost ? "on" : "off"));
    }
  }
  o.t_ws = G.last_t_ws; o.t_sd = G.last_t_sd; o.heat = G.last_heat;
  {                                                // a new frost, a new pattern; it stays the same while that frost thaws
    const float most = (std::max)(G.ice_ws, G.ice_side);
    if (!G.frozen && most > 0.3f) {
      G.frozen = true;
      LARGE_INTEGER q{}; QueryPerformanceCounter(&q);
      G.seed = (float)((q.QuadPart * 2654435761ull >> 8) % 100000) / 100000.0f;
      log_line("look", "glass: a new frost pattern (" + std::to_string(G.seed) + ")");
    }
    if (most < 0.02f) G.frozen = false;
  }
  o.seed = G.seed;
  o.fog_ws = G.fog_ws * p.fog_strength; o.fog_side = G.fog_side * p.fog_strength;
  o.ice_ws = G.ice_ws * p.frost_strength; o.ice_side = G.ice_side * p.frost_strength;
  // what is shown follows the model smoothly in real time: the model moves in whole game minutes (steps every ~20 s)
  {
    static double last = 0;
    static GlassOut shown;
    const double now = now_s();
    const float a = last > 0 ? (float)(1.0 - std::exp(-(now - last) / 4.0)) : 1.0f;
    last = now;
    shown.fog_ws += (o.fog_ws - shown.fog_ws) * a; shown.fog_side += (o.fog_side - shown.fog_side) * a;
    shown.ice_ws += (o.ice_ws - shown.ice_ws) * a; shown.ice_side += (o.ice_side - shown.ice_side) * a;
    o.fog_ws = shown.fog_ws; o.fog_side = shown.fog_side; o.ice_ws = shown.ice_ws; o.ice_side = shown.ice_side;
  }
  o.active = o.fog_ws + o.fog_side + o.ice_ws + o.ice_side > 0.005f;
  std::lock_guard<std::mutex> lk(g_glass_mu);
  g_glass_out = o;
}
