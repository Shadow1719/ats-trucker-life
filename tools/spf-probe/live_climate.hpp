// 0.8.87: the live light through SPF's Climate API (the maintainer, 2026-10-28, the SPF 1.2.7 "Climate & Weather" tab: "if even
// this does not help you with the light, I don't know what will"). The game keeps its look in the climate's sun
// profiles (37 per container, nice and bad, each with up to 6 variations): ambient / diffuse / specular light, the sky
// colour, the sun colour, and the "film": target_gray (exposure), contrast, shoulder_length, color_saturation, bloom.
// SPF reads and WRITES those values in the game's memory - the same dials our Light data mod bakes into a file, but
// live: no restart, no files, no D3D hooks (so it stands next to any graphics mod and renderer).
//
// How: every sun profile of both containers, every variation, is read ONCE (the originals, kept here) and written
// back as original x dial. The game blends the active and next profiles itself, so a dial changes the whole day at
// once; the light dials (ambient, sun, sky) ramp in with the sun: nothing below the horizon, full from 6 degrees up
// (the nights stay as the player's mods made them), the tone dials (exposure, contrast, shoulder, saturation, bloom)
// apply at every hour - exactly the Light part's rules (companion/light_mod.py). Off = every original written back.
// A climate reload (another map, a profile) is seen by the climate's name + profile count: originals start over.
//
//   CLIMATE on | off
//   CLIMATE set exposure=<f> contrast=<f> shoulder=<f> sat=<f> bloom=<f> ambient=<f> sun=<f> sky=<f>   (1 = untouched)
//   CLIMATE status
// Game thread only (the tick), like the weather control. Included by hud_overlay.hpp.
namespace clim {

struct Dials { float exposure = 1, contrast = 1, shoulder = 1, sat = 1, bloom = 1, ambient = 1, sun = 1, sky = 1; };
constexpr float FULL_DEG = 6.0f;                     // the light dials: full from this sun elevation up
constexpr float PI_F = 3.14159265f;

// 0.8.88 (the maintainer: "SPF 1.2.7 has a ton of options... do it NOW so I can test"): every other visible attribute of the sun
// profiles as a live multiplier too - fog, sun shafts, the sun's opacity / shadow / colour / halo, bloom's threshold,
// rain and snow, cloud shadows, the colour balance. "CLIMATE mul FogDensity=1.5 SunshaftSize=2 ..." (1 = untouched).
constexpr int N_XF = 12, N_XV = 6;
const char* const XF_NAMES[N_XF] = {"FogDensity", "FogOffset", "SunshaftSize", "SunOpacity", "SunShadowStrength", "BloomThreshold",
                                     "RainIntensity", "SnowIntensity", "CloudShadowWeight", "ColorBalance", "MoonHaloScale", "LightningIntensity"};
const char* const XV_NAMES[N_XV] = {"SunColor", "SunHaloColor", "FogColor", "FogColor2", "SunshaftColor", "SkyBottomColor"};
struct XAcc {                                        // the accessor pair of one extra attribute (from the API table)
  float (*getf)(SPF_Climate_ProfileRef, uint64_t) = nullptr; void (*setf)(SPF_Climate_ProfileRef, uint64_t, float) = nullptr;
  void (*getv)(SPF_Climate_ProfileRef, uint64_t, SPF_Climate_Vector3*) = nullptr; void (*setv)(SPF_Climate_ProfileRef, uint64_t, SPF_Climate_Vector3) = nullptr;
};
inline void xaccs(const SPF_Climate_API* a, XAcc* f, XAcc* v) {
  f[0] = {a->GetFogDensityByIndex, a->SetFogDensityByIndex}; f[1] = {a->GetFogOffsetByIndex, a->SetFogOffsetByIndex};
  f[2] = {a->GetSunshaftSizeByIndex, a->SetSunshaftSizeByIndex}; f[3] = {a->GetSunOpacityByIndex, a->SetSunOpacityByIndex};
  f[4] = {a->GetSunShadowStrengthByIndex, a->SetSunShadowStrengthByIndex}; f[5] = {a->GetBloomThresholdByIndex, a->SetBloomThresholdByIndex};
  f[6] = {a->GetRainIntensityByIndex, a->SetRainIntensityByIndex}; f[7] = {a->GetSnowIntensityByIndex, a->SetSnowIntensityByIndex};
  f[8] = {a->GetCloudShadowWeightByIndex, a->SetCloudShadowWeightByIndex}; f[9] = {a->GetColorBalanceByIndex, a->SetColorBalanceByIndex};
  f[10] = {a->GetMoonHaloScaleByIndex, a->SetMoonHaloScaleByIndex}; f[11] = {a->GetLightningIntensityByIndex, a->SetLightningIntensityByIndex};
  v[0] = {nullptr, nullptr, a->GetSunColorByIndex, a->SetSunColorByIndex}; v[1] = {nullptr, nullptr, a->GetSunHaloColorByIndex, a->SetSunHaloColorByIndex};
  v[2] = {nullptr, nullptr, a->GetFogColorByIndex, a->SetFogColorByIndex}; v[3] = {nullptr, nullptr, a->GetFogColor2ByIndex, a->SetFogColor2ByIndex};
  v[4] = {nullptr, nullptr, a->GetSunshaftColorByIndex, a->SetSunshaftColorByIndex}; v[5] = {nullptr, nullptr, a->GetSkyBottomColorByIndex, a->SetSkyBottomColorByIndex};
}
float g_xf[N_XF] = {1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1};   // the extra multipliers (under g_mu)
float g_xv[N_XV] = {1, 1, 1, 1, 1, 1};

struct Orig {                                        // one profile variation as the game had it
  float target_gray = 0, contrast = 0, shoulder = 0, sat = 0, bloom = 0;
  SPF_Climate_Vector3 ambient{}, diffuse{}, specular{}, sky{};
  float xf[N_XF] = {};                               // the extra attributes
  SPF_Climate_Vector3 xv[N_XV] = {};
  bool xf_ok[N_XF] = {}, xv_ok[N_XV] = {};           // read (the API had the accessor)
};
struct Key { bool bad; int32_t idx; uint64_t var; bool operator<(const Key& o) const { return std::tie(bad, idx, var) < std::tie(o.bad, o.idx, o.var); } };

std::mutex g_mu;                                     // dials: network thread writes, game thread reads
Dials g_dials;
const Dials g_restore_dials;                         // passed to write() when putting the originals back
std::atomic<bool> g_on{false};
std::atomic<bool> g_dirty{false};
std::map<Key, Orig> g_orig;                          // game thread only
std::string g_climate_sig;                           // "<name>|<nice count>|<bad count>": a change = a reload
bool g_applied = false;
long g_writes = 0;
double g_last_tick = 0;

inline float clampf(float v, float lo, float hi) { return v < lo ? lo : v > hi ? hi : v; }
inline double now_s() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
inline SPF_Climate_Vector3 scale(SPF_Climate_Vector3 v, float k) { return {v.x * k, v.y * k, v.z * k}; }

bool ready(const SPF_Climate_API* a) {
  return a && a->CL_IsReady && a->CL_IsReady() && a->CL_GetSunProfileCount && a->CL_GetSunProfileElevation &&
         a->GetTargetGrayByIndex && a->SetTargetGrayByIndex && a->GetAmbientByIndex && a->SetAmbientByIndex;
}

std::string signature(const SPF_Climate_API* a) {
  char name[128] = {};
  if (a->CL_GetCurrentClimateName) a->CL_GetCurrentClimateName(name, sizeof name);
  return std::string(name) + "|" + std::to_string(a->CL_GetSunProfileCount(false)) + "|" + std::to_string(a->CL_GetSunProfileCount(true));
}

// the light dials' share for a profile: by its elevation (radians, the top of its range), as the Light part does
float day_share(const SPF_Climate_API* a, int32_t idx) {
  const float deg = a->CL_GetSunProfileElevation(idx) * 180.0f / PI_F;
  return clampf(deg / FULL_DEG, 0.0f, 1.0f);
}

Orig read(const SPF_Climate_API* a, SPF_Climate_ProfileRef p, uint64_t var) {
  Orig o;
  o.target_gray = a->GetTargetGrayByIndex(p, var);
  o.contrast = a->GetContrastByIndex ? a->GetContrastByIndex(p, var) : 0;
  o.shoulder = a->GetShoulderLengthByIndex ? a->GetShoulderLengthByIndex(p, var) : 0;
  o.sat = a->GetColorSaturationByIndex ? a->GetColorSaturationByIndex(p, var) : 0;
  o.bloom = a->GetBloomIntensityByIndex ? a->GetBloomIntensityByIndex(p, var) : 0;
  a->GetAmbientByIndex(p, var, &o.ambient);
  if (a->GetDiffuseByIndex) a->GetDiffuseByIndex(p, var, &o.diffuse);
  if (a->GetSpecularByIndex) a->GetSpecularByIndex(p, var, &o.specular);
  if (a->GetSkyColorByIndex) a->GetSkyColorByIndex(p, var, &o.sky);
  XAcc f[N_XF], v[N_XV];
  xaccs(a, f, v);
  for (int i = 0; i < N_XF; ++i) if (f[i].getf && f[i].setf) { o.xf[i] = f[i].getf(p, var); o.xf_ok[i] = true; }
  for (int i = 0; i < N_XV; ++i) if (v[i].getv && v[i].setv) { v[i].getv(p, var, &o.xv[i]); o.xv_ok[i] = true; }
  return o;
}

void write(const SPF_Climate_API* a, SPF_Climate_ProfileRef p, uint64_t var, const Orig& o, const Dials& d, float day) {
  // the light dials ramp with the sun; 1 + (dial - 1) x day = the dial by day, nothing at night
  const float amb = 1 + (d.ambient - 1) * day, sun = 1 + (d.sun - 1) * day, sky = 1 + (d.sky - 1) * day;
  a->SetTargetGrayByIndex(p, var, o.target_gray * d.exposure);
  if (a->SetContrastByIndex) a->SetContrastByIndex(p, var, o.contrast * d.contrast);
  if (a->SetShoulderLengthByIndex) a->SetShoulderLengthByIndex(p, var, o.shoulder * d.shoulder);
  if (a->SetColorSaturationByIndex) a->SetColorSaturationByIndex(p, var, o.sat * d.sat);
  if (a->SetBloomIntensityByIndex) a->SetBloomIntensityByIndex(p, var, o.bloom * d.bloom);
  a->SetAmbientByIndex(p, var, scale(o.ambient, amb));
  if (a->SetDiffuseByIndex) a->SetDiffuseByIndex(p, var, scale(o.diffuse, sun));
  if (a->SetSpecularByIndex) a->SetSpecularByIndex(p, var, scale(o.specular, sun));
  if (a->SetSkyColorByIndex) a->SetSkyColorByIndex(p, var, scale(o.sky, sky));
  XAcc f[N_XF], v[N_XV];
  xaccs(a, f, v);
  float xf[N_XF], xv[N_XV];
  { std::lock_guard<std::mutex> lk(g_mu); std::memcpy(xf, g_xf, sizeof xf); std::memcpy(xv, g_xv, sizeof xv); }
  const bool one = &d == &g_restore_dials;            // restoring: the extras back to 1 as well
  for (int i = 0; i < N_XF; ++i) if (o.xf_ok[i]) f[i].setf(p, var, o.xf[i] * (one ? 1.0f : xf[i]));
  for (int i = 0; i < N_XV; ++i) if (o.xv_ok[i]) v[i].setv(p, var, scale(o.xv[i], one ? 1.0f : xv[i]));
  ++g_writes;
}

// every profile of both containers, every variation: originals kept once, then original x dials
void apply(const SPF_Climate_API* a, const Dials& d) {
  for (int bad = 0; bad < 2; ++bad) {
    const int32_t n = a->CL_GetSunProfileCount(bad != 0);
    for (int32_t i = 0; i < n && i < 128; ++i) {
      SPF_Climate_ProfileRef p{(uint64_t)i, bad != 0};
      const uint64_t nv = a->GetTargetGrayCount ? a->GetTargetGrayCount(p) : 1;
      const float day = day_share(a, i);
      for (uint64_t v = 0; v < (nv ? nv : 1) && v < 8; ++v) {
        const Key k{bad != 0, i, v};
        auto it = g_orig.find(k);
        if (it == g_orig.end()) it = g_orig.emplace(k, read(a, p, v)).first;
        write(a, p, v, it->second, d, day);
      }
    }
  }
  g_applied = true;
}

void restore(const SPF_Climate_API* a) {
  if (!a || !g_applied) { g_orig.clear(); g_applied = false; return; }
  for (const auto& [k, o] : g_orig) write(a, SPF_Climate_ProfileRef{(uint64_t)k.idx, k.bad}, k.var, o, g_restore_dials, 0.0f);
  g_orig.clear();
  g_applied = false;
}

// the game thread, once a second: on -> (re)apply when the dials changed or the climate reloaded; off -> originals back
void tick(const SPF_Climate_API* a, double now) {
  if (now - g_last_tick < 1.0) return;
  g_last_tick = now;
  const bool on = g_on.load();
  if (!on) {
    if (g_applied && ready(a)) { restore(a); log_line("climate", "live climate off: " + std::to_string(g_writes) + " writes in all, originals back"); }
    else if (g_applied) { g_orig.clear(); g_applied = false; }
    return;
  }
  if (!ready(a)) return;
  const std::string sig = signature(a);
  if (sig != g_climate_sig) {                        // another climate (a map, a profile): nothing of ours is in it
    g_orig.clear(); g_applied = false; g_climate_sig = sig; g_dirty = true;
    log_line("climate", "climate " + sig + ": the originals start over");
  }
  if (!g_dirty.exchange(false) && g_applied) return;
  Dials d;
  { std::lock_guard<std::mutex> lk(g_mu); d = g_dials; }
  apply(a, d);
  char buf[200];
  std::snprintf(buf, sizeof buf, "live climate applied to %zu profile variations: exposure %.2f contrast %.2f shoulder %.2f sat %.2f bloom %.2f ambient %.2f sun %.2f sky %.2f (light dials by day only)",
                g_orig.size(), d.exposure, d.contrast, d.shoulder, d.sat, d.bloom, d.ambient, d.sun, d.sky);
  log_line("climate", buf);
}

void handle(const std::string& line, const SPF_Climate_API* a) {       // network thread: dials + the switch only
  std::istringstream in(line);
  std::string cmd;
  in >> cmd;
  if (cmd == "on") { g_on = true; g_dirty = true; log_line("climate", "live climate ON"); return; }
  if (cmd == "off") { g_on = false; log_line("climate", "live climate off asked"); return; }
  if (cmd == "set") {
    Dials d;
    { std::lock_guard<std::mutex> lk(g_mu); d = g_dials; }
    std::string kv;
    while (in >> kv) {
      const auto eq = kv.find('=');
      if (eq == std::string::npos) continue;
      const std::string k = kv.substr(0, eq);
      float v = 0;
      try { v = std::stof(kv.substr(eq + 1)); } catch (...) { continue; }
      v = clampf(v, 0.1f, 4.0f);
      if (k == "exposure") d.exposure = v; else if (k == "contrast") d.contrast = v; else if (k == "shoulder") d.shoulder = v;
      else if (k == "sat") d.sat = v; else if (k == "bloom") d.bloom = v; else if (k == "ambient") d.ambient = v;
      else if (k == "sun") d.sun = v; else if (k == "sky") d.sky = v;
    }
    { std::lock_guard<std::mutex> lk(g_mu); g_dials = d; }
    g_dirty = true;
    char buf[160];
    std::snprintf(buf, sizeof buf, "dials: exposure %.2f contrast %.2f shoulder %.2f sat %.2f bloom %.2f ambient %.2f sun %.2f sky %.2f",
                  d.exposure, d.contrast, d.shoulder, d.sat, d.bloom, d.ambient, d.sun, d.sky);
    log_line("climate", buf);
    return;
  }
  if (cmd == "mul") {                                // 0.8.88: the extra attributes, by name (1 = untouched)
    std::string kv, said;
    std::lock_guard<std::mutex> lk(g_mu);
    while (in >> kv) {
      const auto eq = kv.find('=');
      if (eq == std::string::npos) continue;
      const std::string k = kv.substr(0, eq);
      float v = 0;
      try { v = std::stof(kv.substr(eq + 1)); } catch (...) { continue; }
      v = clampf(v, 0.0f, 5.0f);
      bool hit = false;
      for (int i = 0; i < N_XF && !hit; ++i) if (k == XF_NAMES[i]) { g_xf[i] = v; hit = true; }
      for (int i = 0; i < N_XV && !hit; ++i) if (k == XV_NAMES[i]) { g_xv[i] = v; hit = true; }
      if (hit) said += " " + k + "=" + kv.substr(eq + 1);
    }
    g_dirty = true;
    log_line("climate", "mul:" + (said.empty() ? std::string(" (nothing known)") : said));
    return;
  }
  if (cmd == "names") {                              // what "mul" knows
    std::string s;
    for (int i = 0; i < N_XF; ++i) s += std::string(i ? " " : "") + XF_NAMES[i];
    for (int i = 0; i < N_XV; ++i) s += std::string(" ") + XV_NAMES[i];
    log_line("climate", "mul names: " + s);
    return;
  }
  if (cmd == "status") {
    char buf[240];
    const bool rdy = ready(a);
    char name[128] = {};
    if (rdy && a->CL_GetCurrentClimateName) a->CL_GetCurrentClimateName(name, sizeof name);
    float tg = 0; SPF_Climate_Vector3 amb{};
    if (rdy && a->GetBlendedTargetGray) tg = a->GetBlendedTargetGray();
    if (rdy && a->GetBlendedAmbient) a->GetBlendedAmbient(&amb);
    std::snprintf(buf, sizeof buf, "status: %s, api %s, climate %s, applied %s (%zu variations, %ld writes); now blended target_gray %.4f ambient %.3f %.3f %.3f, sun %.1f deg",
                  g_on.load() ? "on" : "off", rdy ? "ready" : "not ready", rdy ? name : "-", g_applied ? "yes" : "no", g_orig.size(), g_writes,
                  tg, amb.x, amb.y, amb.z, rdy && a->CL_GetSunAngle ? a->CL_GetSunAngle() * 180.0f / PI_F : 0.0f);
    log_line("climate", buf);
    return;
  }
  log_line("climate", "? " + line);
}

}  // namespace clim
