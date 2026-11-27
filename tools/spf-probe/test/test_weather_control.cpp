// Host-side test of weather_control.hpp with a fake SPF Climate API (no game, no probe build).
// Build: g++ -std=c++20 -I<SPF v1.2.3>/include -I<SPF v1.2.3>/include/SPF/SPF_API -I.. test_weather_control.cpp
#include "../weather_control.hpp"

#include <cstdio>
#include <cstring>
#include <map>
#include <string>

static int g_fail = 0;
#define CHECK(...) do { if (!(__VA_ARGS__)) { std::printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #__VA_ARGS__); ++g_fail; } } while (0)

// ---- a fake climate: 3 bad sun profiles x 4 variations, a mode with a "game cycle", a climate name ----
struct Fake {
  bool ready = true;
  int mode = 0, next = 0, sets = 0;
  int active = 1, nexti = 2;
  float thunder = 0.2f;
  std::string climate = "default";
  std::map<std::pair<uint64_t, uint64_t>, float> rain;   // (profile, var) of the bad container
} F;

static bool f_ready() { return F.ready; }
static int32_t f_mode() { return F.mode; }
static int32_t f_next() { return F.next; }
static void f_set_mode(int32_t m, bool instant) { F.next = m; if (instant) F.mode = m; ++F.sets; }
static int f_name(char* b, int n) { std::snprintf(b, n, "%s", F.climate.c_str()); return (int)F.climate.size(); }
static int32_t f_active() { return F.active; }
static int32_t f_nexti() { return F.nexti; }
static int32_t f_count(bool bad) { return bad ? 3 : 3; }
static uint64_t f_rcount(SPF_Climate_ProfileRef) { return 4; }
static float f_rget(SPF_Climate_ProfileRef p, uint64_t v) { return F.rain[{p.index, v}]; }
static void f_rset(SPF_Climate_ProfileRef p, uint64_t v, float x) { if (p.isBad) F.rain[{p.index, v}] = x; }
static float f_tget() { return F.thunder; }
static void f_tset(float x) { F.thunder = x; }

static SPF_Climate_API make_api() {
  SPF_Climate_API a;
  std::memset(&a, 0, sizeof(a));
  a.CL_IsReady = f_ready; a.CL_GetWeatherMode = f_mode; a.CL_GetNextWeatherMode = f_next;
  a.CL_SetWeatherMode = f_set_mode; a.CL_GetCurrentClimateName = f_name;
  a.CL_GetActiveSunProfileIndex = f_active; a.CL_GetNextSunProfileIndex = f_nexti; a.CL_GetSunProfileCount = f_count;
  a.GetRainIntensityCount = f_rcount; a.GetRainIntensityByIndex = f_rget; a.SetRainIntensityByIndex = f_rset;
  a.CL_GetThunderstormProbability = f_tget; a.CL_SetThunderstormProbability = f_tset;
  return a;
}

static void reset() {
  F = Fake();
  for (uint64_t p = 0; p < 3; ++p) for (uint64_t v = 0; v < 4; ++v) F.rain[{p, v}] = 0.2f + 0.1f * v;
}

static const char* OK = R"({"v":1,"id":"w1","src":"local","mode":"bad","rain":0.8,"thunder":1,"instant":false,"lease_s":60})";

int main() {
  // ---- parsing: strict ----
  {
    wx::Request r; std::string why;
    CHECK(wx::parse_weather(OK, r, why));
    CHECK(r.mode == 1 && r.has_rain && r.rain > 0.79f && r.has_thunder && r.lease_s == 60);
    const char* bad[][2] = {
      {R"({"v":2,"id":"w","src":"local","mode":"bad","lease_s":60})", "proto"},
      {R"({"v":1,"id":"w w","src":"local","mode":"bad","lease_s":60})", "id"},
      {R"({"v":1,"id":"w","src":"cb","mode":"bad","lease_s":60})", "src"},
      {R"({"v":1,"id":"w","src":"local","mode":"snow","lease_s":60})", "mode"},
      {R"({"v":1,"id":"w","src":"local","mode":"bad","rain":1.5,"lease_s":60})", "rain"},
      {R"({"v":1,"id":"w","src":"local","mode":"bad","rain":"x","lease_s":60})", "rain"},
      {R"({"v":1,"id":"w","src":"local","mode":"bad","lease_s":5})", "lease_s"},
      {R"({"v":1,"id":"w","src":"local","mode":"bad","lease_s":60.5})", "lease_s"},
      {R"({"v":1,"id":"w","src":"local","mode":"bad","lease_s":60,"temp":3})", "unknown_field"},
      {R"({"v":1,"id":"w","src":"local","mode":"bad","lease_s":60,"transition_game_min":30})", "transition_unsupported"},
      {R"({"v":1,"id":"w","src":"local","mode":"bad","lease_s":60,"rain":1e999})", "number"},
      {R"({"v":1,"id":"w","id":"x","src":"local","mode":"bad","lease_s":60})", "duplicate"},
      {R"({"v":1,"id":"w","src":"local","mode":"bad","lease_s":60} x)", "json"},
      {R"({"v":1,"id":"w","src":"lo\"cal","mode":"bad","lease_s":60})", "json"},
    };
    for (auto& b : bad) {
      wx::Request x; std::string w;
      CHECK(!wx::parse_weather(b[0], x, w));
      if (w != b[1]) std::printf("  reason for %s: got %s want %s\n", b[0], w.c_str(), b[1]);
      CHECK(w == b[1]);
    }
    CHECK(!wx::parse_weather(std::string(600, ' '), r, why) && why == "too_long");
    wx::Release rel;
    CHECK(wx::parse_release(R"({"v":1,"id":"w2","reason":"off"})", rel, why) && rel.reason == "off");
    CHECK(!wx::parse_release(R"({"v":1,"id":"w2","x":1})", rel, why));
  }
  SPF_Climate_API api = make_api();
  wx::Request req; std::string why;
  wx::parse_weather(OK, req, why);
  // ---- refusals: nothing is written ----
  {
    reset(); wx::Control c;
    CHECK(c.apply(&api, req, "multiplayer", 0).reason == "multiplayer");
    CHECK(c.apply(&api, req, "mp_unknown", 0).reason == "mp_unknown");
    F.ready = false;
    CHECK(c.apply(&api, req, nullptr, 0).reason == "spf_not_ready");
    F.ready = true;
    SPF_Climate_API none; std::memset(&none, 0, sizeof(none));
    CHECK(c.apply(&none, req, nullptr, 0).reason == "no_api");
    SPF_Climate_API norain = make_api(); norain.SetRainIntensityByIndex = nullptr;
    CHECK(c.apply(&norain, req, nullptr, 0).reason == "cap_rain");
    CHECK(F.sets == 0 && F.thunder == 0.2f && F.rain[{1, 0}] == 0.2f && !c.holding);
  }
  // ---- apply, maintain, release restores only our values ----
  {
    reset(); wx::Control c; wx::Result n;
    auto r = c.apply(&api, req, nullptr, 0);
    CHECK(r.ok && c.holding && F.next == 1 && F.thunder == 1.0f);
    CHECK(F.rain[{1, 3}] > 0.79f && F.rain[{2, 0}] > 0.79f && F.rain[{0, 0}] == 0.2f);   // active + next only
    wx::Request live = req; live.src = "live"; live.id = "w9";
    CHECK(c.apply(&api, live, nullptr, 1).reason == "owner_busy");
    F.next = 0;                                       // the game's own cycle wants nice weather
    CHECK(!c.tick(&api, nullptr, true, 15, n));
    CHECK(F.next == 1 && c.reasserts == 1);
    F.active = 0; F.nexti = 1;                        // the sun moved: a new profile gets the rain too
    c.tick(&api, nullptr, true, 17, n);
    CHECK(F.rain[{0, 2}] > 0.79f);
    F.rain[{2, 1}] = 0.55f;                           // changed by something else after us
    auto rel = c.release(&api, "w2", "off", nullptr);
    CHECK(rel.ok && !c.holding);
    CHECK(F.rain[{0, 2}] == 0.2f + 0.1f * 2 && F.rain[{1, 3}] == 0.2f + 0.1f * 3 && F.thunder == 0.2f);
    CHECK(F.rain[{2, 1}] == 0.55f && c.skipped_restores == 1);
    int sets = F.sets; F.next = 0;
    c.tick(&api, nullptr, true, 40, n);
    CHECK(F.sets == sets);                            // released: no more re-asserting
  }
  // ---- lease, disconnect, multiplayer, world reload ----
  {
    reset(); wx::Control c; wx::Result n;
    c.apply(&api, req, nullptr, 0);
    CHECK(c.tick(&api, nullptr, true, 61, n) && n.reason == "lease_expired" && F.thunder == 0.2f && F.rain[{1, 0}] == 0.2f);
    c.apply(&api, req, nullptr, 100);
    CHECK(c.tick(&api, nullptr, false, 102, n) && n.reason == "disconnect" && F.rain[{1, 0}] == 0.2f);
    c.apply(&api, req, nullptr, 200);
    CHECK(c.tick(&api, "multiplayer", true, 202, n) && n.reason == "multiplayer");
    CHECK(F.rain[{1, 0}] > 0.79f && c.restore_pending() == 0);   // no write at all in multiplayer
    reset(); wx::Control d;
    d.tick(&api, nullptr, true, 299, n);
    d.apply(&api, req, nullptr, 300);
    F.ready = false;                                   // the world unloads
    CHECK(d.tick(&api, nullptr, true, 301, n) && n.reason == "world_reload" && d.restore_pending() == 0);
    F.ready = true;
    for (auto& kv : F.rain) kv.second = 0.5f;          // the new world loaded its own values
    d.tick(&api, nullptr, true, 303, n);
    CHECK(F.rain[{1, 0}] == 0.5f);                     // nothing restored over the new world
  }
  // ---- SPF world-reload callback ----
  {
    reset(); wx::Control c; wx::Result n;
    c.apply(&api, req, nullptr, 0);
    CHECK(c.world_reload(n) && n.reason == "world_reload" && !c.holding && c.restore_pending() == 0);
    for (auto& kv : F.rain) kv.second = 0.5f;
    c.tick(&api, nullptr, true, 3, n);
    CHECK(F.rain[{1, 0}] == 0.5f && F.thunder == 1.0f);   // nothing written back into the new world
  }
  // ---- climate change: values of the old climate are put back when it is current again ----
  {
    reset(); wx::Control c; wx::Result n;
    c.tick(&api, nullptr, true, 0, n);
    wx::Request r2 = req; r2.has_thunder = false;
    c.apply(&api, r2, nullptr, 1);
    F.climate = "desert";
    c.release(&api, "w3", "off", nullptr);
    CHECK(c.restore_pending() > 0);                     // "default" slots wait
    F.climate = "default";
    c.tick(&api, nullptr, true, 5, n);
    CHECK(c.restore_pending() == 0 && F.rain[{1, 0}] == 0.2f);
  }
  std::printf(g_fail ? "%d FAILED\n" : "all weather_control tests passed\n", g_fail);
  return g_fail ? 1 : 0;
}
