// 0.8.87: live_climate.hpp against a fake SPF Climate API: a climate of 3 nice + 2 bad sun profiles with 2 variations,
// elevations -2, 3 and 12 degrees. The dials must multiply the game's values (light dials by the sun's share: nothing
// below the horizon, half at 3 degrees, full from 6), keep the originals once (a second apply never compounds), put
// everything back on off, and start over when the climate changes. No game, no D3D.
// Build: cl ... clim_test.cpp   Run: clim_test.exe -> CLIM-TEST-OK
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <SPF/SPF_API/SPF_Climate_API.h>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <map>
#include <mutex>
#include <sstream>
#include <string>
#include <tuple>

namespace {
void log_line(const char* tag, const std::string& msg) { std::printf("[%s] %s\n", tag, msg.c_str()); }
#include "../live_climate.hpp"

int fails = 0;
void check(bool ok, const char* what) { std::printf("%s %s\n", ok ? "  ok  " : "  FAIL", what); if (!ok) ++fails; }

// the fake game: [bad][idx][var]
struct Prof { float tg = 0.26f, contrast = 1.2f, shoulder = 1.5f, sat = 1.05f, bloom = 0.5f, fog = 0.02f; SPF_Climate_Vector3 amb{0.3f, 0.32f, 0.36f}, dif{1, 0.9f, 0.8f}, spec{0.8f, 0.8f, 0.8f}, sky{0.4f, 0.5f, 0.9f}, sunc{1.0f, 0.9f, 0.7f}; };
Prof g_p[2][3][2];
const float ELEV_DEG[3] = {-2.0f, 3.0f, 12.0f};
std::string g_name = "climate.default";
bool g_ready = true;
int32_t counts[2] = {3, 2};
Prof& P(SPF_Climate_ProfileRef p, uint64_t v) { return g_p[p.isBad ? 1 : 0][p.index][v]; }

bool f_ready() { return g_ready; }
int32_t f_count(bool bad) { return counts[bad ? 1 : 0]; }
float f_elev(int32_t i) { return ELEV_DEG[i] * 3.14159265f / 180.0f; }
int f_name(char* out, int n) { std::snprintf(out, n, "%s", g_name.c_str()); return (int)g_name.size(); }
uint64_t f_cnt(SPF_Climate_ProfileRef) { return 2; }
float f_get_tg(SPF_Climate_ProfileRef p, uint64_t v) { return P(p, v).tg; }
void f_set_tg(SPF_Climate_ProfileRef p, uint64_t v, float x) { P(p, v).tg = x; }
float f_get_con(SPF_Climate_ProfileRef p, uint64_t v) { return P(p, v).contrast; }
void f_set_con(SPF_Climate_ProfileRef p, uint64_t v, float x) { P(p, v).contrast = x; }
float f_get_sh(SPF_Climate_ProfileRef p, uint64_t v) { return P(p, v).shoulder; }
void f_set_sh(SPF_Climate_ProfileRef p, uint64_t v, float x) { P(p, v).shoulder = x; }
float f_get_sat(SPF_Climate_ProfileRef p, uint64_t v) { return P(p, v).sat; }
void f_set_sat(SPF_Climate_ProfileRef p, uint64_t v, float x) { P(p, v).sat = x; }
float f_get_bl(SPF_Climate_ProfileRef p, uint64_t v) { return P(p, v).bloom; }
void f_set_bl(SPF_Climate_ProfileRef p, uint64_t v, float x) { P(p, v).bloom = x; }
void f_get_amb(SPF_Climate_ProfileRef p, uint64_t v, SPF_Climate_Vector3* o) { *o = P(p, v).amb; }
void f_set_amb(SPF_Climate_ProfileRef p, uint64_t v, SPF_Climate_Vector3 x) { P(p, v).amb = x; }
void f_get_dif(SPF_Climate_ProfileRef p, uint64_t v, SPF_Climate_Vector3* o) { *o = P(p, v).dif; }
void f_set_dif(SPF_Climate_ProfileRef p, uint64_t v, SPF_Climate_Vector3 x) { P(p, v).dif = x; }
void f_get_spec(SPF_Climate_ProfileRef p, uint64_t v, SPF_Climate_Vector3* o) { *o = P(p, v).spec; }
void f_set_spec(SPF_Climate_ProfileRef p, uint64_t v, SPF_Climate_Vector3 x) { P(p, v).spec = x; }
void f_get_sky(SPF_Climate_ProfileRef p, uint64_t v, SPF_Climate_Vector3* o) { *o = P(p, v).sky; }
void f_set_sky(SPF_Climate_ProfileRef p, uint64_t v, SPF_Climate_Vector3 x) { P(p, v).sky = x; }
float f_get_fog(SPF_Climate_ProfileRef p, uint64_t v) { return P(p, v).fog; }
void f_set_fog(SPF_Climate_ProfileRef p, uint64_t v, float x) { P(p, v).fog = x; }
void f_get_sunc(SPF_Climate_ProfileRef p, uint64_t v, SPF_Climate_Vector3* o) { *o = P(p, v).sunc; }
void f_set_sunc(SPF_Climate_ProfileRef p, uint64_t v, SPF_Climate_Vector3 x) { P(p, v).sunc = x; }
float f_blend_tg() { return g_p[0][2][0].tg; }
void f_blend_amb(SPF_Climate_Vector3* o) { *o = g_p[0][2][0].amb; }
float f_angle() { return 0.5f; }

bool close_to(float a, float b) { return std::fabs(a - b) < 1e-4f; }
}  // namespace

int main() {
  SPF_Climate_API api{};
  api.CL_IsReady = f_ready; api.CL_GetSunProfileCount = f_count; api.CL_GetSunProfileElevation = f_elev; api.CL_GetCurrentClimateName = f_name;
  api.GetTargetGrayCount = f_cnt; api.GetTargetGrayByIndex = f_get_tg; api.SetTargetGrayByIndex = f_set_tg;
  api.GetContrastByIndex = f_get_con; api.SetContrastByIndex = f_set_con; api.GetShoulderLengthByIndex = f_get_sh; api.SetShoulderLengthByIndex = f_set_sh;
  api.GetColorSaturationByIndex = f_get_sat; api.SetColorSaturationByIndex = f_set_sat; api.GetBloomIntensityByIndex = f_get_bl; api.SetBloomIntensityByIndex = f_set_bl;
  api.GetAmbientByIndex = f_get_amb; api.SetAmbientByIndex = f_set_amb; api.GetDiffuseByIndex = f_get_dif; api.SetDiffuseByIndex = f_set_dif;
  api.GetSpecularByIndex = f_get_spec; api.SetSpecularByIndex = f_set_spec; api.GetSkyColorByIndex = f_get_sky; api.SetSkyColorByIndex = f_set_sky;
  api.GetFogDensityByIndex = f_get_fog; api.SetFogDensityByIndex = f_set_fog; api.GetSunColorByIndex = f_get_sunc; api.SetSunColorByIndex = f_set_sunc;
  api.GetBlendedTargetGray = f_blend_tg; api.GetBlendedAmbient = f_blend_amb; api.CL_GetSunAngle = f_angle;

  double t = 100;
  clim::tick(&api, t);                                  // off: nothing
  check(close_to(g_p[0][2][0].tg, 0.26f) && clim::g_orig.empty(), "off: the game's values untouched");
  clim::handle("set exposure=0.8 contrast=1.1 sat=0.9 ambient=1.5 sun=0.5 sky=2.0", &api);
  clim::handle("on", &api);
  clim::tick(&api, t += 1);
  check(clim::g_applied && clim::g_orig.size() == 10, "on: every profile variation of both containers kept once (5 x 2)");
  check(close_to(g_p[0][2][0].tg, 0.26f * 0.8f) && close_to(g_p[1][1][1].tg, 0.26f * 0.8f), "exposure x0.8 on every profile, nice and bad, every variation");
  check(close_to(g_p[0][2][0].contrast, 1.2f * 1.1f) && close_to(g_p[0][2][0].sat, 1.05f * 0.9f) && close_to(g_p[0][2][0].shoulder, 1.5f) && close_to(g_p[0][2][0].bloom, 0.5f),
        "contrast / saturation scaled, shoulder and bloom untouched at 1");
  check(close_to(g_p[0][2][0].amb.x, 0.3f * 1.5f) && close_to(g_p[0][2][0].dif.y, 0.9f * 0.5f) && close_to(g_p[0][2][0].sky.z, 0.9f * 2.0f), "12 deg: the light dials in full");
  check(close_to(g_p[0][1][0].amb.x, 0.3f * 1.25f) && close_to(g_p[0][1][0].dif.y, 0.9f * 0.75f), "3 deg: half of the light dials");
  check(close_to(g_p[0][0][0].amb.x, 0.3f) && close_to(g_p[0][0][0].dif.y, 0.9f) && close_to(g_p[0][0][0].sky.z, 0.9f) && close_to(g_p[0][0][0].tg, 0.26f * 0.8f),
        "below the horizon: the light untouched, the tone dials still on");
  clim::tick(&api, t += 1);
  check(close_to(g_p[0][2][0].tg, 0.26f * 0.8f), "a second tick never compounds (originals kept)");
  clim::handle("set exposure=1.2", &api);              // the other dials stay as set
  clim::tick(&api, t += 1);
  check(close_to(g_p[0][2][0].tg, 0.26f * 1.2f) && close_to(g_p[0][2][0].amb.x, 0.3f * 1.5f), "a changed dial re-applies from the originals, the rest kept");
  clim::handle("mul FogDensity=2 SunColor=0.5 Nonsense=3", &api);
  clim::tick(&api, t += 1);
  check(close_to(g_p[0][2][0].fog, 0.04f) && close_to(g_p[1][0][1].fog, 0.04f) && close_to(g_p[0][2][0].sunc.x, 0.5f), "mul: fog density x2, sun colour x0.5, on every profile");
  check(close_to(g_p[0][2][0].tg, 0.26f * 1.2f), "mul leaves the main dials as they were");
  clim::handle("mul FogDensity=1", &api);
  clim::tick(&api, t += 1);
  check(close_to(g_p[0][2][0].fog, 0.02f) && close_to(g_p[0][2][0].sunc.x, 0.5f), "mul back to 1 = the original, the other kept");
  g_name = "climate.arid";                              // a reload: another climate, fresh values in memory
  for (auto& c : g_p) for (auto& pr : c) for (auto& v : pr) v = Prof{};
  g_p[0][2][0].tg = 0.30f;
  clim::tick(&api, t += 1);
  check(close_to(g_p[0][2][0].tg, 0.30f * 1.2f) && clim::g_orig.size() == 10, "another climate: the originals start over");
  clim::handle("off", &api);
  clim::tick(&api, t += 1);
  check(close_to(g_p[0][2][0].tg, 0.30f) && close_to(g_p[0][2][0].amb.x, 0.3f) && close_to(g_p[1][1][1].tg, 0.26f) && close_to(g_p[0][2][0].sunc.x, 1.0f) && close_to(g_p[0][2][0].fog, 0.02f) && clim::g_orig.empty() && !clim::g_applied,
        "off: every original back, nothing kept");
  clim::handle("status", &api);
  std::printf("%s (%d fails)\n", fails ? "CLIM-TEST-FAILED" : "CLIM-TEST-OK", fails);
  return fails ? 1 : 0;
}
