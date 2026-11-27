// 0.9.10: one wheel's radius, live - the first test for a flat tyre that LOOKS flat (the maintainer 2026-10-30: "tilt the
// truck - the wheel through the asphalt - so it looks flat"; "the wheel's contact point nearer its centre = a flat").
//
// Ghidra on SCS's own amtrucks.exe 1.61.3.18 (docs/research/ghidra_tyre_1.61.3_2026-10-30.md): the function that
// gives the SDK's wheel configuration (FUN_1405a3ec0, "wheels.count" / "wheel.position" / "wheel.radius") reads
// every wheel's radius from a float array of the vehicle: *(vehicle + 0x1f8) -> data at +0x120, count at +0x128.
// An SPF hook on that function only OBSERVES: the game's own function first, then the vehicle is remembered.
// Whether the simulation uses that array (the wheel sinks) or it is a copy for the SDK only: the test says.
//
// "TYRE info"               - the wheels' radii now (read only)
// "TYRE set <wheel> <m>"    - one wheel's radius, single player only; its first value kept for restore
// "TYRE flat <wheel> <f>"   - that wheel's first radius times f (0.5 - 1): 0.85 = a flat
// "TYRE restore"            - every radius we changed goes back
// 0.9.17 (the maintainer's test 2026-10-30: the SDK's array changed, nothing sank - it is the SDK's copy):
// "TYRE scan"               - from the vehicle, through its pointers (3 levels), every float array holding the wheels'
//                             radii in order (the SDK's own excluded): the candidates, numbered (read only, a thread)
// "TYRE cand <i> <f> [w]"   - candidate i: wheel w (0) at its first radius times f - which one sinks the corner
// 0.9.27 (the maintainer: "the gusts the other way round from the flats: the wheels on the wind's side a little bigger, the
// other side smaller - the truck leans, tested and confirmed to work and to look right"):
// "TYRE lean <truck|trailer> <left> <right>" - every wheel of that side at its own radius x the factor (0.85 - 1.15),
//                             reached smoothly (~0.35 s) each frame; it multiplies a flat (simflat), never replaces it
#pragma once
#include <cstdint>
#include <cstdio>
#include <map>
#include <mutex>
#include <sstream>
#include <string>
#include <atomic>
#include <set>
#include <thread>
#include <vector>
#include <deque>
#include <cmath>

namespace tyre {

// FUN_1405a3ec0 of ATS 1.61.3.18 (the SDK wheel configuration)
constexpr const char* kWheelCfgSig =
    "48 89 5C 24 20 55 57 41 54 41 55 41 56 48 8D 6C 24 B0 48 81 EC 50 01 00 00 48 8B 81 00 02 00 00 "
    "48 8D 3D ?? ?? ?? ?? 45 33 ED 48 89 7D 28 4C 8D 4C 24 40 4C 89 6C 24 70";
constexpr uintptr_t kRadiusHolder = 0x1f8, kRadiusData = 0x120, kRadiusCount = 0x128;

using CfgFn = void (*)(uintptr_t vehicle);
inline CfgFn g_orig = nullptr;
inline std::mutex g_mu;
inline uintptr_t g_vehicle = 0;
inline int g_calls = 0;
inline bool g_hooked = false;
inline std::map<uintptr_t, float> g_saved;              // address -> the radius before our first write
inline std::map<uintptr_t, float> g_wrote;              // 0.9.19: address -> what we wrote (restore only if still ours)
inline std::vector<uintptr_t> g_seen;                   // 0.9.19: the vehicles the hook saw (the truck AND the trailer)
inline std::map<std::pair<int, int>, float> g_flat_f;   // 0.9.27: (unit, wheel) -> its flat factor (simflat)
struct LeanSide { float target_l = 1, target_r = 1, l = 1, r = 1; bool dirty = false; };
inline LeanSide g_lean[2];                              // 0.9.27: the wind's lean, the truck / the trailer

inline void detour(uintptr_t vehicle) {
  g_orig(vehicle);                                      // the game's own work first, untouched
  std::lock_guard<std::mutex> lk(g_mu);
  ++g_calls;
  // 0.9.19 (the maintainer's test: candidate 0 sank the TRAILER's front left wheel): the function runs for the trailer too -
  // both are kept; what we wrote is restored only where it is still ours
  g_vehicle = vehicle;
  for (auto it = g_seen.begin(); it != g_seen.end(); ++it) if (*it == vehicle) { g_seen.erase(it); break; }
  g_seen.push_back(vehicle);
  if (g_seen.size() > 4) g_seen.erase(g_seen.begin());
}

inline void install(const SPF_Hooks_API* h) {
  if (!h || !h->Hook_Register) { log_line("tyre", "no hooks API - wheel watch off"); return; }
  void* orig = nullptr;
  SPF_Hook_Handle* hk = h->Hook_Register(PLUGIN_NAME, "tl_wheel_watch", "Trucker Life - wheel watch (read only)",
                                         reinterpret_cast<void*>(&detour), &orig, kWheelCfgSig, true);
  g_orig = reinterpret_cast<CfgFn>(orig);
  g_hooked = hk != nullptr;
  log_line("tyre", g_hooked ? "wheel watch registered (ATS 1.61.3.18 wheel configuration signature)"
                            : "wheel watch NOT registered (signature not found - another game version?)");
}

// the radius array of the vehicle we saw: data pointer and count (0 = not readable)
inline bool radii(uintptr_t vehicle, uintptr_t* data, uint64_t* count) {
  uintptr_t holder = 0;
  if (!vehicle || !read_mem(vehicle + kRadiusHolder, &holder, 8) || !holder) return false;
  if (!read_mem(holder + kRadiusData, data, 8) || !*data) return false;
  if (!read_mem(holder + kRadiusCount, count, 8) || *count == 0 || *count > 32) return false;
  return true;
}

inline std::string fmt(float v) { char b[32]; std::snprintf(b, sizeof b, "%.4g", v); return b; }

inline std::string units_json();                       // 0.9.19: below

inline std::string info() {
  std::lock_guard<std::mutex> lk(g_mu);
  std::ostringstream o;
  o << "{\"hooked\":" << (g_hooked ? "true" : "false") << ",\"calls\":" << g_calls << ",\"vehicle\":" << g_vehicle;
  uintptr_t data = 0; uint64_t n = 0;
  if (radii(g_vehicle, &data, &n)) {
    o << ",\"radius\":[";
    for (uint64_t i = 0; i < n; ++i) {
      float r = 0;
      o << (i ? "," : "") << (read_mem(data + 4 * i, &r, 4) ? fmt(r) : std::string("null"));
    }
    o << "],\"changed\":" << g_saved.size() << ",\"units\":" << units_json();
  } else {
    o << ",\"radius\":null";
  }
  o << "}";
  return o.str();
}

// "" = written, else why not
inline std::string set(int wheel, float value) {
  if (!writes_allowed()) return g_mp.load() < 0 ? "mp_unknown" : "multiplayer";
  if (!(value >= 0.1f && value <= 1.0f)) return "radius out of range (0.1 - 1.0 m)";
  if (!g_hooks || !g_hooks->Memory_WriteFloat) return "no SPF memory API";
  std::lock_guard<std::mutex> lk(g_mu);
  uintptr_t data = 0; uint64_t n = 0;
  if (!radii(g_vehicle, &data, &n)) return "wheels not seen yet (enter the world after the core starts)";
  if (wheel < 0 || (uint64_t)wheel >= n) return "no wheel " + std::to_string(wheel) + " (" + std::to_string(n) + " wheels)";
  const uintptr_t at = data + 4 * (uintptr_t)wheel;
  float now = 0;
  if (!read_mem(at, &now, 4)) return "not readable";
  if (!g_saved.count(at)) {
    if (!(now >= 0.2f && now <= 1.0f)) return "radius now " + fmt(now) + " is not a wheel's: left alone";
    g_saved[at] = now;
  }
  g_hooks->Memory_WriteFloat(at, value);
  return "";
}

inline int restore() {
  std::lock_guard<std::mutex> lk(g_mu);
  int n = 0;
  if (g_hooks && g_hooks->Memory_WriteFloat)
    for (const auto& kv : g_saved) {
      float now = 0;
      const auto w = g_wrote.find(kv.first);
      if (w != g_wrote.end() && (!read_mem(kv.first, &now, 4) || std::fabs(now - w->second) > 1e-5f)) continue;   // not ours now
      g_hooks->Memory_WriteFloat(kv.first, kv.second); ++n;
    }
  g_saved.clear(); g_wrote.clear(); g_flat_f.clear();
  for (auto& l : g_lean) l = LeanSide{};
  return n;
}

// -- 0.9.19: the truck and the trailer apart, and the simulation's radii (found by the scan, confirmed in game) ------
// the wheel positions the game keeps for the vehicle (the SDK function reads them): *(v + 0x200) -> +0x670 vec3, +0x678 n
inline bool positions(uintptr_t v, std::vector<float>* xyz) {
  uintptr_t holder = 0, data = 0; uint64_t n = 0;
  if (!v || !read_mem(v + 0x200, &holder, 8) || !holder || !read_mem(holder + 0x670, &data, 8) || !data ||
      !read_mem(holder + 0x678, &n, 8) || n == 0 || n > 32) return false;
  xyz->assign(n * 3, 0.0f);
  return read_mem(data, xyz->data(), n * 12);
}
// 0 = the truck, 1 = the trailer, -1 = not known: the wheel count and the first wheel's place, against the telemetry
inline int unit_of(uintptr_t v) {
  std::vector<float> p;
  if (!positions(v, &p)) return -1;
  const size_t n = p.size() / 3;
  SPF_TruckConstants tc{}; SPF_TrailerConstants rc{}; bool ht = false, hr = false;
  { std::lock_guard<std::mutex> lk(g_state_mutex); tc = g_state.truck; rc = g_state.trl_const; ht = g_state.have_truck; hr = g_state.have_trailer; }
  auto close = [&](const SPF_WheelConstants* w, uint32_t cnt) {
    return cnt == n && cnt > 0 && std::fabs(w[0].position.x - p[0]) < 0.05f && std::fabs(w[0].position.z - p[2]) < 0.05f;
  };
  if (ht && close(tc.wheels, tc.wheel_count)) return 0;
  if (hr && close(rc.wheels, rc.wheel_count)) return 1;
  return -1;
}
inline uintptr_t vehicle_of(int unit) {
  for (auto it = g_seen.rbegin(); it != g_seen.rend(); ++it) if (unit_of(*it) == unit) return *it;
  return 0;
}
// the simulation's radius array: *(v + 0x368) + 0x60, one float per wheel - checked against the SDK's copy first
constexpr uintptr_t kSimHolder = 0x368, kSimData = 0x60;
inline std::map<uintptr_t, uintptr_t> g_sim_found;   // 0.9.20: vehicle -> its simulation radius array (from a scan)
inline std::string g_sim_why;
inline bool same_radii(uintptr_t data, uintptr_t arr, uint64_t n) {
  for (uint64_t i = 0; i < n; ++i) {
    float a = 0, b = 0;
    const uintptr_t at = arr + 4 * i;
    if (!read_mem(data + 4 * i, &a, 4) || !read_mem(at, &b, 4)) { g_sim_why = "not readable at wheel " + std::to_string(i); return false; }
    const float sdk = g_saved.count(data + 4 * i) ? g_saved[data + 4 * i] : a;
    const float orig = g_saved.count(at) ? g_saved[at] : b;
    if (std::fabs(orig - sdk) > 1e-3f) { g_sim_why = "wheel " + std::to_string(i) + ": sdk " + fmt(sdk) + ", there " + fmt(orig); return false; }
  }
  return true;
}
inline uintptr_t sim(uintptr_t v, uint64_t* count) {
  uintptr_t data = 0, h = 0; uint64_t n = 0;
  g_sim_why.clear();
  if (!radii(v, &data, &n)) { g_sim_why = "the SDK's radii not readable"; return 0; }
  *count = n;
  auto f = g_sim_found.find(v);
  if (f != g_sim_found.end() && same_radii(data, f->second, n)) return f->second;
  if (read_mem(v + kSimHolder, &h, 8) && h && same_radii(data, h + kSimData, n)) return h + kSimData;
  if (g_sim_why.empty()) g_sim_why = "no pointer at +0x368";
  return 0;
}
// "" = written: unit's wheel at its own radius x f (0.5 - 1)
inline std::string sim_flat(int unit, int wheel, float f) {
  if (!writes_allowed()) return g_mp.load() < 0 ? "mp_unknown" : "multiplayer";
  if (!g_hooks || !g_hooks->Memory_WriteFloat) return "no SPF memory API";
  std::lock_guard<std::mutex> lk(g_mu);
  const uintptr_t v = vehicle_of(unit);
  if (!v) return unit ? "the trailer not seen (hook a trailer, enter the world after the core starts)" : "the truck not seen";
  uint64_t n = 0;
  const uintptr_t arr = sim(v, &n);
  if (!arr) return "the simulation's radii not found (" + g_sim_why + ")";
  if (wheel < 0 || (uint64_t)wheel >= n) return "no wheel " + std::to_string(wheel) + " (" + std::to_string(n) + ")";
  const uintptr_t at = arr + 4 * (uintptr_t)wheel;
  float now = 0;
  if (!read_mem(at, &now, 4)) return "not readable";
  if (!g_saved.count(at)) {
    if (!(now >= 0.2f && now <= 1.0f)) return "radius now " + fmt(now) + " is not a wheel's";
    g_saved[at] = now;
  }
  const float ff = (std::max)(0.5f, (std::min)(1.0f, f));
  g_flat_f[{unit, wheel}] = ff;
  float lean = 1.0f;                                    // 0.9.27: the wind's lean on that wheel's side
  std::vector<float> pos;
  if ((g_lean[unit].l != 1.0f || g_lean[unit].r != 1.0f) && positions(v, &pos) && pos.size() >= (size_t)(wheel * 3 + 1))
    lean = pos[wheel * 3] < 0 ? g_lean[unit].l : g_lean[unit].r;
  const float v2 = g_saved[at] * ff * lean;
  g_hooks->Memory_WriteFloat(at, v2);
  g_wrote[at] = v2;
  return "";
}

// 0.9.27: the wind's lean - every frame, the current factors eased toward the targets, and every wheel of the unit
// written (its own radius x its flat x its side's lean) while they move. Single player only, like the flats.
inline void lean_tick(double dt) {
  if (!writes_allowed() || !g_hooks || !g_hooks->Memory_WriteFloat) return;
  std::lock_guard<std::mutex> lk(g_mu);
  const float k = (float)(std::min)(1.0, dt / 0.35);
  for (int u = 0; u < 2; ++u) {
    LeanSide& L = g_lean[u];
    const float nl = L.l + (L.target_l - L.l) * k, nr = L.r + (L.target_r - L.r) * k;
    const bool moved = std::fabs(nl - L.l) > 1e-5f || std::fabs(nr - L.r) > 1e-5f;
    L.l = std::fabs(nl - L.target_l) < 1e-4f ? L.target_l : nl;
    L.r = std::fabs(nr - L.target_r) < 1e-4f ? L.target_r : nr;
    if (!moved && !L.dirty) continue;
    L.dirty = false;
    const uintptr_t v = vehicle_of(u);
    uint64_t n = 0;
    const uintptr_t arr = v ? sim(v, &n) : 0;
    std::vector<float> pos;
    if (!arr || !positions(v, &pos) || pos.size() < n * 3) continue;
    for (uint64_t i = 0; i < n; ++i) {
      const uintptr_t at = arr + 4 * i;
      if (!g_saved.count(at)) {
        float now = 0;
        if (!read_mem(at, &now, 4) || !(now >= 0.2f && now <= 1.0f)) continue;
        g_saved[at] = now;
      }
      const auto f = g_flat_f.find({u, (int)i});
      const float val = g_saved[at] * (f != g_flat_f.end() ? f->second : 1.0f) * (pos[i * 3] < 0 ? L.l : L.r);
      g_hooks->Memory_WriteFloat(at, val);
      g_wrote[at] = val;
    }
  }
}
inline std::string units_json() {
  std::ostringstream o;
  o << "[";
  bool first = true;
  for (int u = 0; u < 2; ++u) {
    const uintptr_t v = vehicle_of(u);
    if (!v) continue;
    uint64_t n = 0;
    const uintptr_t arr = sim(v, &n);
    o << (first ? "" : ",") << "{\"unit\":\"" << (u ? "trailer" : "truck") << "\",\"sim\":[";
    for (uint64_t i = 0; arr && i < n; ++i) { float r = 0; read_mem(arr + 4 * i, &r, 4); o << (i ? "," : "") << fmt(r); }
    o << "]}";
    first = false;
  }
  o << "]";
  return o.str();
}

// -- 0.9.17: where else the wheels' radii live (the simulation's copy) -------------------------------------------------
struct Cand { uintptr_t at = 0; uint32_t stride = 0; int depth = 0; std::string path; float scale = 1.0f; int run = 1; };
inline std::vector<Cand> g_cands;
inline std::atomic<bool> g_scanning{false};

inline std::string hex(uintptr_t v) { char b[24]; std::snprintf(b, sizeof b, "0x%llx", (unsigned long long)v); return b; }

inline std::string scan(uintptr_t only = 0) {
  uintptr_t vehicle = 0, data = 0; uint64_t n = 0;
  std::vector<float> r;
  {
    std::lock_guard<std::mutex> lk(g_mu);
    vehicle = only ? only : g_vehicle;
    if (!radii(vehicle, &data, &n)) return "{\"scan\":null,\"why\":\"wheels not seen yet\"}";
    for (uint64_t i = 0; i < n; ++i) {
      float v = 0; const uintptr_t at = data + 4 * i;
      if (g_saved.count(at)) v = g_saved[at]; else read_mem(at, &v, 4);
      r.push_back(v);
    }
  }
  if (r.empty() || !(r[0] > 0.2f && r[0] < 1.0f)) return "{\"scan\":null,\"why\":\"radius not sane\"}";
  uintptr_t img_lo = 0, img_hi = 0; image_bounds(img_lo, img_hi);
  struct Block { uintptr_t at; size_t size; int depth; int parent; uint32_t off; };
  std::vector<Block> blocks;
  std::deque<int> todo;
  std::set<uintptr_t> seen;
  blocks.push_back({vehicle, 0x3000, 0, -1, 0}); todo.push_back(0); seen.insert(vehicle);
  std::vector<std::pair<uintptr_t, int>> hits;               // address, block
  std::vector<unsigned char> buf;
  const size_t kSizes[4] = {0x3000, 0x1000, 0x800, 0x400};
  while (!todo.empty() && blocks.size() < 30000) {
    const int bi = todo.front(); todo.pop_front();
    const Block b = blocks[bi];
    buf.assign(b.size, 0);
    size_t got = 0;
    for (size_t off = 0; off < b.size; off += 0x100) {        // pieces: a block may run into an unreadable page
      if (!read_mem(b.at + off, buf.data() + off, 0x100)) break;
      got = off + 0x100;
    }
    for (size_t i = 0; i + 4 <= got; i += 4) {
      float f; memcpy(&f, buf.data() + i, 4);
      if (std::fabs(f - r[0]) < 1e-4f) hits.push_back({b.at + i, bi});
    }
    if (b.depth >= 3) continue;
    for (size_t i = 0; i + 8 <= got; i += 8) {
      uint64_t q; memcpy(&q, buf.data() + i, 8);
      if (q < 0x10000 || q >= 0x7FFFFFFF0000ULL || (q & 7) || (q >= img_lo && q < img_hi) || seen.count(q)) continue;
      uint64_t probe = 0;
      if (!read_mem(q, &probe, 8)) continue;
      seen.insert(q);
      blocks.push_back({q, kSizes[b.depth + 1], b.depth + 1, bi, (uint32_t)i});
      todo.push_back((int)blocks.size() - 1);
    }
  }
  std::vector<Cand> out;
  std::set<uintptr_t> taken;
  for (const auto& h : hits) {
    if (h.first >= data && h.first < data + 4 * n) continue;   // the SDK's own array
    if (taken.count(h.first)) continue;
    for (uint32_t s = 4; s <= 2048 && n >= 2; s += 4) {
      bool all = true;
      for (uint64_t k = 1; k < n && all; ++k) {
        float v = 0;
        all = read_mem(h.first + k * s, &v, 4) && std::fabs(v - r[k]) < 1e-4f;
      }
      if (!all) continue;
      Cand c; c.at = h.first; c.stride = s; c.depth = blocks[h.second].depth;
      std::string path;
      for (int bi = h.second; bi >= 0 && blocks[bi].parent >= 0; bi = blocks[bi].parent)
        path = ">" + hex(blocks[bi].off) + path;
      c.path = "vehicle" + path + "+" + hex(h.first - blocks[h.second].at);
      out.push_back(c); taken.insert(h.first);
      break;
    }
  }
  std::stable_sort(out.begin(), out.end(), [](const Cand& a, const Cand& b) { return a.depth < b.depth; });
  if (out.size() > 24) out.resize(24);
  {
    std::lock_guard<std::mutex> lk(g_mu);
    g_cands = out;
  }
  std::ostringstream o;
  o << "{\"scan\":[";
  for (size_t i = 0; i < out.size(); ++i)
    o << (i ? "," : "") << "{\"i\":" << i << ",\"at\":\"" << hex(out[i].at) << "\",\"stride\":" << out[i].stride
      << ",\"depth\":" << out[i].depth << ",\"path\":\"" << out[i].path << "\"}";
  o << "],\"hits\":" << hits.size() << ",\"blocks\":" << blocks.size() << ",\"wheels\":" << n << "}";
  return o.str();
}

// -- 0.9.28 (the maintainer: "can we limit each wheel's turning? then a flat is right"): the simulation's wheel speeds ----------
// "TYRE wscan" (driving, steady): from the truck, through its pointers (3 levels), the float arrays holding every
// wheel's angular velocity as the telemetry reports it this frame (rad/s, 3 % / 0.3 rad/s), in order - numbered.
// "TYRE wdrag <i> <wheel> <k>": every frame, candidate i's speed of that wheel x k (0.5 - 1; 1 = off): the wheel turns
// slower than the road - it scrubs, and its corner drags (a flat's resistance). "TYRE wdrag off" stops it.
inline std::vector<Cand> g_wcands;
inline std::atomic<int> g_wdrag_i{-1}, g_wdrag_w{0};
inline std::atomic<float> g_wdrag_k{1.0f};
inline std::atomic<int> g_wt_running{0};   // 0.9.30: the automatic drag test is on

inline std::string wscan() {
  uintptr_t vehicle = 0;
  std::vector<float> w;
  {
    std::lock_guard<std::mutex> lk(g_mu);
    vehicle = vehicle_of(0);
  }
  {
    std::lock_guard<std::mutex> lk(g_state_mutex);
    for (uint32_t i = 0; i < g_state.truck.wheel_count && i < 16; ++i) w.push_back(g_state.truck_data.wheels[i].angular_velocity);
  }
  if (!vehicle) return "{\"wscan\":null,\"why\":\"the truck not seen\"}";
  if (w.size() < 2 || std::fabs(w[0]) < 2.0f) return "{\"wscan\":null,\"why\":\"drive steadily first (wheel 0 at " + fmt(w.empty() ? 0 : w[0]) + " rad/s)\"}";
  // 0.9.29: the telemetry reports rotations per second; the simulation may keep rad/s (x 2 pi) - both are looked for,
  // within 2 % (0.05 rot/s)
  const float kScales[2] = {1.0f, 6.2831853f};
  auto close_to = [](float a, float b) { return std::fabs(a - b) <= (std::max)(0.05f, 0.02f * std::fabs(b)); };
  uintptr_t img_lo = 0, img_hi = 0; image_bounds(img_lo, img_hi);
  struct Block { uintptr_t at; size_t size; int depth; int parent; uint32_t off; };
  std::vector<Block> blocks;
  std::deque<int> todo;
  std::set<uintptr_t> seen;
  blocks.push_back({vehicle, 0x3000, 0, -1, 0}); todo.push_back(0); seen.insert(vehicle);
  struct Hit { uintptr_t at; int block; float scale; };
  std::vector<Hit> hits;
  std::vector<unsigned char> buf;
  const size_t kSizes[4] = {0x3000, 0x1000, 0x800, 0x400};
  while (!todo.empty() && blocks.size() < 30000) {
    const int bi = todo.front(); todo.pop_front();
    const Block b = blocks[bi];
    buf.assign(b.size, 0);
    size_t got = 0;
    for (size_t off = 0; off < b.size; off += 0x100) {
      if (!read_mem(b.at + off, buf.data() + off, 0x100)) break;
      got = off + 0x100;
    }
    for (size_t i = 0; i + 4 <= got; i += 4) {
      float f; memcpy(&f, buf.data() + i, 4);
      if (!std::isfinite(f)) continue;
      for (float sc : kScales)
        if (close_to(f / sc, w[0])) hits.push_back({b.at + i, bi, sc});
    }
    if (b.depth >= 3) continue;
    for (size_t i = 0; i + 8 <= got; i += 8) {
      uint64_t q; memcpy(&q, buf.data() + i, 8);
      if (q < 0x10000 || q >= 0x7FFFFFFF0000ULL || (q & 7) || (q >= img_lo && q < img_hi) || seen.count(q)) continue;
      uint64_t probe = 0;
      if (!read_mem(q, &probe, 8)) continue;
      seen.insert(q);
      blocks.push_back({q, kSizes[b.depth + 1], b.depth + 1, bi, (uint32_t)i});
      todo.push_back((int)blocks.size() - 1);
    }
  }
  std::vector<Cand> out;
  std::set<uintptr_t> taken;
  for (const auto& h : hits) {
    if (taken.count(h.at)) continue;
    for (uint32_t s = 4; s <= 2048; s += 4) {
      bool all = true;
      for (size_t k = 1; k < w.size() && all; ++k) {
        float v = 0;
        all = read_mem(h.at + k * s, &v, 4) && close_to(v / h.scale, w[k]);
      }
      if (!all) continue;
      // a run of equal values (all wheels alike when driving straight) matches at every record: one entry per run
      if (!out.empty() && out.back().stride == s && out.back().scale == h.scale &&
          h.at == out.back().at + (uintptr_t)out.back().run * s) { out.back().run++; taken.insert(h.at); break; }
      Cand c; c.at = h.at; c.stride = s; c.depth = blocks[h.block].depth; c.scale = h.scale;
      std::string path;
      for (int bi = h.block; bi >= 0 && blocks[bi].parent >= 0; bi = blocks[bi].parent) path = ">" + hex(blocks[bi].off) + path;
      c.path = "vehicle" + path + "+" + hex(h.at - blocks[h.block].at);
      out.push_back(c); taken.insert(h.at);
      break;
    }
  }
  std::stable_sort(out.begin(), out.end(), [](const Cand& a, const Cand& b) { return a.depth < b.depth; });
  if (out.size() > 24) out.resize(24);
  { std::lock_guard<std::mutex> lk(g_mu); g_wcands = out; }
  std::ostringstream o;
  o << "{\"wscan\":[";
  for (size_t i = 0; i < out.size(); ++i)
    o << (i ? "," : "") << "{\"i\":" << i << ",\"at\":\"" << hex(out[i].at) << "\",\"stride\":" << out[i].stride
      << ",\"depth\":" << out[i].depth << ",\"unit\":\"" << (out[i].scale > 1.5f ? "rad/s" : "rot/s")
      << "\",\"run\":" << out[i].run << ",\"path\":\"" << out[i].path << "\"}";
  o << "],\"hits\":" << hits.size() << ",\"blocks\":" << blocks.size() << ",\"wheels\":" << w.size()
    << ",\"w0\":" << fmt(w[0]) << "}";
  return o.str();
}

inline std::string wheels_now() {
  std::vector<float> w;
  float kmh = 0, cc = 0;
  {
    std::lock_guard<std::mutex> lk(g_state_mutex);
    for (uint32_t i = 0; i < g_state.truck.wheel_count && i < 16; ++i) w.push_back(g_state.truck_data.wheels[i].angular_velocity);
    kmh = g_state.truck_data.speed * 3.6f; cc = g_state.truck_data.cruise_control_speed * 3.6f;
  }
  std::ostringstream o;
  o << "{\"kmh\":" << fmt(kmh) << ",\"cruise_kmh\":" << fmt(cc) << ",\"wtest\":" << g_wt_running.load() << ",\"wheels\":[";
  for (size_t i = 0; i < w.size(); ++i) o << (i ? "," : "") << fmt(w[i]);
  o << "],\"cands\":[";
  std::lock_guard<std::mutex> lk(g_mu);
  for (size_t i = 0; i < g_wcands.size(); ++i) {
    float a = 0, b = 0;
    read_mem(g_wcands[i].at, &a, 4);
    read_mem(g_wcands[i].at + g_wcands[i].stride, &b, 4);
    o << (i ? "," : "") << "[" << fmt(a / g_wcands[i].scale) << "," << fmt(b / g_wcands[i].scale) << "]";
  }
  o << "],\"drag\":" << g_wdrag_i.load() << "}";
  return o.str();
}

// every frame while a drag is set: that wheel's speed x k (single player only)
inline void wdrag_tick() {
  const int i = g_wdrag_i.load();
  const float k = g_wdrag_k.load();
  if (i < 0 || k >= 0.9999f || !writes_allowed() || !g_hooks || !g_hooks->Memory_WriteFloat) return;
  { std::lock_guard<std::mutex> lk(g_state_mutex); if (g_state.paused) return; }      // 0.9.30
  std::lock_guard<std::mutex> lk(g_mu);
  if ((size_t)i >= g_wcands.size()) return;
  const uintptr_t at = g_wcands[i].at + (uintptr_t)g_wdrag_w.load() * g_wcands[i].stride;
  float v = 0;
  if (!read_mem(at, &v, 4) || !std::isfinite(v) || std::fabs(v) > 500.0f) return;
  g_hooks->Memory_WriteFloat(at, v * k);
}

struct WTestAcc { double yaw = 0, steer = 0, ax = 0, ay = 0, ratio = 0, speed = 0; int n = 0; };
struct WTest {
  bool on = false, drag = false;
  int cycle = 0, cycles = 4, wheel = 0, cand = -1;
  float k = 0.7f, on_s = 5.0f, off_s = 5.0f;
  double left = 0;                                   // seconds left in this phase (running frames only)
  WTestAcc ph[2];                                    // [0] drag off, [1] drag on - the whole test
  std::vector<std::pair<WTestAcc, WTestAcc>> per;    // per cycle (off, on)
  std::string why;
};
inline WTest g_wt;

inline int wtest_pick() {                           // the simulation's own array: rad/s, packed floats, else the first
  std::lock_guard<std::mutex> lk(g_mu);
  for (size_t i = 0; i < g_wcands.size(); ++i)
    if (g_wcands[i].scale > 1.5f && g_wcands[i].stride == 4) return (int)i;
  return g_wcands.empty() ? -1 : 0;
}

inline std::string wtest_json() {
  auto mean = [](const WTestAcc& a, double WTestAcc::*f) { return a.n ? a.*f / a.n : 0.0; };
  auto acc = [&](const WTestAcc& a) {
    std::ostringstream o;
    o << "{\"yaw_dps\":" << fmt((float)(mean(a, &WTestAcc::yaw) * 57.2958)) << ",\"steer\":" << fmt((float)mean(a, &WTestAcc::steer))
      << ",\"ax\":" << fmt((float)mean(a, &WTestAcc::ax)) << ",\"ay\":" << fmt((float)mean(a, &WTestAcc::ay))
      << ",\"wheel_ratio\":" << fmt((float)mean(a, &WTestAcc::ratio)) << ",\"kmh\":" << fmt((float)(mean(a, &WTestAcc::speed) * 3.6))
      << ",\"frames\":" << a.n << "}";
    return o.str();
  };
  std::ostringstream o;
  const double d_yaw = (mean(g_wt.ph[1], &WTestAcc::yaw) - mean(g_wt.ph[0], &WTestAcc::yaw)) * 57.2958;
  const double d_ax = mean(g_wt.ph[1], &WTestAcc::ax) - mean(g_wt.ph[0], &WTestAcc::ax);
  int same = 0;
  for (const auto& c : g_wt.per) {
    const double d = (mean(c.second, &WTestAcc::yaw) - mean(c.first, &WTestAcc::yaw)) * 57.2958;
    if ((d > 0) == (d_yaw > 0)) ++same;
  }
  // a pull = the yaw moves the same way in (nearly) every cycle and by more than road noise
  const bool pulls = std::fabs(d_yaw) > 0.25 && same >= (int)g_wt.per.size() - (g_wt.per.size() > 3 ? 1 : 0);
  o << "{\"wtest\":{\"cand\":" << g_wt.cand << ",\"wheel\":" << g_wt.wheel << ",\"k\":" << fmt(g_wt.k)
    << ",\"cycles\":" << g_wt.per.size() << ",\"off\":" << acc(g_wt.ph[0]) << ",\"on\":" << acc(g_wt.ph[1])
    << ",\"d_yaw_dps\":" << fmt((float)d_yaw) << ",\"d_ax\":" << fmt((float)d_ax) << ",\"same_sign\":" << same
    << ",\"per_cycle_d_yaw\":[";
  for (size_t i = 0; i < g_wt.per.size(); ++i)
    o << (i ? "," : "") << fmt((float)((mean(g_wt.per[i].second, &WTestAcc::yaw) - mean(g_wt.per[i].first, &WTestAcc::yaw)) * 57.2958));
  o << "],\"verdict\":\"" << (pulls ? "the physics feels the drag (the truck turns)" : "no steady pull measured") << "\""
    << (g_wt.why.empty() ? "" : ",\"stopped\":\"" + g_wt.why + "\"") << "}}";
  return o.str();
}

inline void wtest_end(const std::string& why) {
  g_wt.on = false; g_wt.why = why; g_wt_running = 0;
  g_wdrag_i = -1; g_wdrag_k = 1.0f;
  const std::string j = wtest_json();
  log_line("tyre", "wtest " + j);
  snapshot_and_queue("tyre_result", j);
}

inline void wtest_begin() {
  const int c = wtest_pick();
  if (c < 0) { snapshot_and_queue("tyre_result", "{\"wtest\":null,\"why\":\"no wheel-speed candidate (drive steadily, then try again)\"}"); return; }
  g_wt.cand = c; g_wt.cycle = 0; g_wt.drag = false; g_wt.left = g_wt.off_s; g_wt.ph[0] = {}; g_wt.ph[1] = {};
  g_wt.per.assign(1, {}); g_wt.why.clear(); g_wt.on = true; g_wt_running = 1;
  log_line("tyre", "wtest start: candidate " + std::to_string(c) + " wheel " + std::to_string(g_wt.wheel) + " x" + fmt(g_wt.k));
  snapshot_and_queue("tyre_result", "{\"wtest\":\"running\",\"cand\":" + std::to_string(c) + ",\"seconds\":" +
                     fmt((g_wt.on_s + g_wt.off_s) * g_wt.cycles) + "}");
}

inline void wtest_tick(double dt) {
  if (!g_wt.on) return;
  SPF_TruckData td;
  bool paused;
  uint32_t nw;
  { std::lock_guard<std::mutex> lk(g_state_mutex); td = g_state.truck_data; paused = g_state.paused; nw = g_state.truck.wheel_count; }
  if (paused || dt <= 0 || dt > 0.5) return;
  if (std::fabs(td.speed) < 8.0f) { wtest_end("the truck slowed under 30 km/h - drive on cruise control"); return; }
  WTestAcc& a = g_wt.ph[g_wt.drag ? 1 : 0];
  WTestAcc& c = g_wt.drag ? g_wt.per.back().second : g_wt.per.back().first;
  const int w = g_wt.wheel, o = w ^ 1;              // the same axle's other wheel
  const float wv = (uint32_t)w < nw ? td.wheels[w].angular_velocity : 0, ov = (uint32_t)o < nw ? td.wheels[o].angular_velocity : 0;
  const double ratio = std::fabs(ov) > 0.5f ? wv / ov : 1.0;
  for (WTestAcc* p : {&a, &c}) {
    p->yaw += td.local_angular_velocity.y; p->steer += td.effective_steering;
    p->ax += td.local_linear_acceleration.z; p->ay += td.local_linear_acceleration.x;
    p->ratio += ratio; p->speed += std::fabs(td.speed); p->n++;
  }
  g_wt.left -= dt;
  if (g_wt.left > 0) return;
  if (!g_wt.drag) {                                  // off -> on
    g_wt.drag = true; g_wt.left = g_wt.on_s;
    g_wdrag_w = g_wt.wheel; g_wdrag_k = g_wt.k; g_wdrag_i = g_wt.cand;
  } else {                                           // on -> off, next cycle
    g_wt.drag = false; g_wt.left = g_wt.off_s;
    g_wdrag_i = -1;
    if (++g_wt.cycle >= g_wt.cycles) { wtest_end(""); return; }
    g_wt.per.push_back({});
  }
}

// candidate i: wheel w at its first radius x f; "" = written
inline std::string cand(int i, float f, int w) {
  if (!writes_allowed()) return g_mp.load() < 0 ? "mp_unknown" : "multiplayer";
  if (!g_hooks || !g_hooks->Memory_WriteFloat) return "no SPF memory API";
  std::lock_guard<std::mutex> lk(g_mu);
  if (i < 0 || (size_t)i >= g_cands.size()) return "no candidate " + std::to_string(i) + " (scan first)";
  uintptr_t data = 0; uint64_t n = 0;
  if (!radii(g_vehicle, &data, &n) || w < 0 || (uint64_t)w >= n) return "no wheel " + std::to_string(w);
  const uintptr_t at = g_cands[i].at + (uintptr_t)w * g_cands[i].stride;
  float now = 0;
  if (!read_mem(at, &now, 4)) return "not readable";
  if (!g_saved.count(at)) {
    if (!(now >= 0.2f && now <= 1.0f)) return "value now " + fmt(now) + " is not a radius: left alone";
    g_saved[at] = now;
  }
  const float base = g_saved[at], v = base * (std::max)(0.5f, (std::min)(1.0f, f));
  g_hooks->Memory_WriteFloat(at, v);
  return "";
}

// 0.9.24 (the maintainer's PHYS info: the holder the loader hook saw is gone - its +0xf0 now holds garbage; the hook only saw
// the dealer preview's load, the world's happened before the core): find the truck's physics_data the way the tyre's
// radius was found - from the truck, through its pointers, an object whose brake / bristle / slip factors all look
// like factors (0.2 - 5). Read only; "PHYS cand <i> <attr> <value>" (live_physics.hpp) writes one.
struct PhysCand { uintptr_t at = 0; int depth = 0; std::string path; };
inline std::vector<PhysCand> g_phys_cands;
inline std::string phys_scan() {
  uintptr_t vehicle = 0;
  { std::lock_guard<std::mutex> lk(g_mu); vehicle = vehicle_of(0); }
  if (!vehicle) return "{\"phys_scan\":null,\"why\":\"the truck not seen\"}";
  uintptr_t img_lo = 0, img_hi = 0; image_bounds(img_lo, img_hi);
  struct Block { uintptr_t at; size_t size; int depth; int parent; uint32_t off; };
  std::vector<Block> blocks; std::deque<int> todo; std::set<uintptr_t> seen;
  blocks.push_back({vehicle, 0x3000, 0, -1, 0}); todo.push_back(0); seen.insert(vehicle);
  const size_t kSizes[4] = {0x3000, 0x1000, 0x800, 0x400};
  std::vector<PhysCand> out;
  auto factor = [](float v) { return v >= 0.2f && v <= 5.0f; };
  std::vector<unsigned char> buf;
  while (!todo.empty() && blocks.size() < 40000 && out.size() < 24) {
    const int bi = todo.front(); todo.pop_front();
    const Block b = blocks[bi];
    buf.assign(b.size, 0);
    size_t got = 0;
    for (size_t off = 0; off < b.size; off += 0x100) { if (!read_mem(b.at + off, buf.data() + off, 0x100)) break; got = off + 0x100; }
    if (got >= 0xec && b.depth > 0) {                      // the block itself as a physics_data
      float f[8]; const size_t offs[8] = {0x48, 0xd4, 0xd8, 0xdc, 0xe0, 0xe4, 0xe8, 0xd0};
      bool ok = true;
      for (int i = 0; i < 7 && ok; ++i) { memcpy(&f[i], buf.data() + offs[i], 4); ok = factor(f[i]); }
      if (ok) {
        PhysCand c; c.at = b.at; c.depth = b.depth;
        std::string path;
        for (int k = bi; k >= 0 && blocks[k].parent >= 0; k = blocks[k].parent) path = ">" + hex(blocks[k].off) + path;
        c.path = "truck" + path;
        out.push_back(c);
      }
    }
    if (b.depth >= 3) continue;
    for (size_t i = 0; i + 8 <= got; i += 8) {
      uint64_t q; memcpy(&q, buf.data() + i, 8);
      if (q < 0x10000 || q >= 0x7FFFFFFF0000ULL || (q & 7) || (q >= img_lo && q < img_hi) || seen.count(q)) continue;
      uint64_t probe = 0;
      if (!read_mem(q, &probe, 8)) continue;
      seen.insert(q);
      blocks.push_back({q, kSizes[b.depth + 1], b.depth + 1, bi, (uint32_t)i});
      todo.push_back((int)blocks.size() - 1);
    }
  }
  { std::lock_guard<std::mutex> lk(g_mu); g_phys_cands = out; }
  std::ostringstream o;
  o << "{\"phys_scan\":[";
  for (size_t i = 0; i < out.size(); ++i) {
    float bt = 0, sl = 0, sg = 0;
    read_mem(out[i].at + 0x48, &bt, 4); read_mem(out[i].at + 0xe4, &sg, 4); read_mem(out[i].at + 0xe8, &sl, 4);
    o << (i ? "," : "") << "{\"i\":" << i << ",\"path\":\"" << out[i].path << "\",\"brake\":" << fmt(bt) << ",\"slip_long\":" << fmt(sg)
      << ",\"slip_lat\":" << fmt(sl) << "}";
  }
  o << "],\"blocks\":" << blocks.size() << "}";
  return o.str();
}

inline void handle(const std::string& args) {
  std::istringstream in(args);
  std::string cmd;
  int w = 0;
  float v = 0;
  in >> cmd;
  if (cmd == "info") {
    const std::string j = info();
    log_line("tyre", "info " + j);
    snapshot_and_queue("tyre_result", j);
  } else if (cmd == "set" && (in >> w >> v)) {
    const std::string why = set(w, v);
    log_line("tyre", "set wheel " + std::to_string(w) + " " + fmt(v) + (why.empty() ? " - written" : " - refused: " + why));
    snapshot_and_queue("tyre_result", "{\"set\":" + std::to_string(w) + ",\"value\":" + fmt(v) + ",\"ok\":" +
                                          (why.empty() ? "true" : "false") + ",\"why\":\"" + why + "\"}");
  } else if (cmd == "flat" && (in >> w >> v)) {      // the wheel's first radius times <factor> (0.5 - 1)
    float base = 0;
    { std::lock_guard<std::mutex> lk(g_mu);
      uintptr_t data = 0; uint64_t n = 0;
      if (radii(g_vehicle, &data, &n) && w >= 0 && (uint64_t)w < n) {
        const uintptr_t at = data + 4 * (uintptr_t)w;
        if (g_saved.count(at)) base = g_saved[at]; else read_mem(at, &base, 4);
      } }
    const float f = (std::max)(0.5f, (std::min)(1.0f, v));
    const std::string why = base > 0 ? set(w, base * f) : "wheels not seen yet";
    log_line("tyre", "flat wheel " + std::to_string(w) + " x" + fmt(f) + " (" + fmt(base) + " -> " + fmt(base * f) + ")" +
                         (why.empty() ? " - written" : " - refused: " + why));
    snapshot_and_queue("tyre_result", "{\"flat\":" + std::to_string(w) + ",\"from\":" + fmt(base) + ",\"to\":" +
                                          fmt(base * f) + ",\"ok\":" + (why.empty() ? "true" : "false") + ",\"why\":\"" + why + "\"}");
  } else if (cmd == "randflat") {                     // 0.9.25: "randflat <truck|trailer> <f>" - the flat picks a wheel
    std::string unit; float f = 1;
    if (!(in >> unit >> f) || (unit != "truck" && unit != "trailer")) { log_line("tyre", "usage: randflat truck|trailer <f>"); return; }
    int wheel = -1; uint64_t n = 0; std::string side = "?";
    {
      std::lock_guard<std::mutex> lk(g_mu);
      const uintptr_t v = vehicle_of(unit == "trailer" ? 1 : 0);
      uintptr_t data = 0;
      std::vector<float> pos;
      if (v && radii(v, &data, &n) && n > 0) {
        static std::mt19937 rng{std::random_device{}()};
        wheel = (int)(rng() % n);
        if (positions(v, &pos) && pos.size() >= (size_t)(wheel * 3 + 1)) side = pos[wheel * 3] < 0 ? "l" : "r";
      }
    }
    snapshot_and_queue("tyre_result", "{\"randflat\":\"" + unit + "\",\"wheel\":" + std::to_string(wheel) + ",\"wheels\":" +
                                          std::to_string(n) + ",\"side\":\"" + side + "\"}");
    log_line("tyre", "randflat " + unit + ": wheel " + std::to_string(wheel) + " of " + std::to_string(n) + " (" + side + ")");
    if (wheel >= 0) handle("simflat " + unit + " " + std::to_string(wheel) + " " + fmt(f));
  } else if (cmd == "simflat") {                      // 0.9.19: "simflat <truck|trailer> <wheel> <f>"
    std::string unit; int wheel = 0; float f = 1;
    if (!(in >> unit >> wheel >> f) || (unit != "truck" && unit != "trailer")) { log_line("tyre", "usage: simflat truck|trailer <wheel> <f>"); return; }
    std::string why = sim_flat(unit == "trailer" ? 1 : 0, wheel, f);
    if (why.rfind("the simulation's radii not found", 0) == 0 && !g_scanning.exchange(true)) {
      const int u = unit == "trailer" ? 1 : 0;
      log_line("tyre", "simflat " + unit + ": the known place does not hold (" + why + ") - scanning that vehicle");
      std::thread([u, unit, wheel, f] {
        uintptr_t v = 0;
        { std::lock_guard<std::mutex> lk(g_mu); v = vehicle_of(u); }
        const std::string j = v ? scan(v) : std::string("{\"scan\":null}");
        log_line("tyre", "scan " + unit + " " + j);
        std::string w2 = "scan found nothing";
        {
          std::lock_guard<std::mutex> lk(g_mu);
          if (v && !g_cands.empty()) { g_sim_found[v] = g_cands[0].at; w2.clear(); }
        }
        if (w2.empty()) w2 = sim_flat(u, wheel, f);
        log_line("tyre", "simflat " + unit + " wheel " + std::to_string(wheel) + " x" + fmt(f) + " after the scan" +
                             (w2.empty() ? " - written" : " - refused: " + w2));
        snapshot_and_queue("tyre_result", "{\"simflat\":\"" + unit + "\",\"wheel\":" + std::to_string(wheel) + ",\"scanned\":true,\"ok\":" +
                                              (w2.empty() ? "true" : "false") + ",\"why\":\"" + w2 + "\",\"scan\":" + j + "}");
        g_scanning = false;
      }).detach();
      return;
    }
    log_line("tyre", "simflat " + unit + " wheel " + std::to_string(wheel) + " x" + fmt(f) + (why.empty() ? " - written" : " - refused: " + why));
    snapshot_and_queue("tyre_result", "{\"simflat\":\"" + unit + "\",\"wheel\":" + std::to_string(wheel) + ",\"f\":" + fmt(f) +
                                          ",\"ok\":" + (why.empty() ? "true" : "false") + ",\"why\":\"" + why + "\"}");
  } else if (cmd == "scan") {
    if (g_scanning.exchange(true)) { log_line("tyre", "scan already running"); return; }
    std::thread([] {
      const std::string j = scan();
      log_line("tyre", "scan " + j);
      snapshot_and_queue("tyre_result", j);
      g_scanning = false;
    }).detach();
  } else if (cmd == "cand" && (in >> w >> v)) {      // "cand <i> <f> [wheel]"
    int wheel = 0;
    if (!(in >> wheel)) wheel = 0;
    const std::string why = cand(w, v, wheel);
    log_line("tyre", "candidate " + std::to_string(w) + " wheel " + std::to_string(wheel) + " x" + fmt(v) +
                         (why.empty() ? " - written" : " - refused: " + why));
    snapshot_and_queue("tyre_result", "{\"cand\":" + std::to_string(w) + ",\"wheel\":" + std::to_string(wheel) +
                                          ",\"ok\":" + (why.empty() ? "true" : "false") + ",\"why\":\"" + why + "\"}");
  } else if (cmd == "lean") {                        // 0.9.27: "lean <truck|trailer> <left> <right>"
    std::string unit; float l = 1, r = 1;
    if (!(in >> unit >> l >> r) || (unit != "truck" && unit != "trailer") || !std::isfinite(l) || !std::isfinite(r)) {
      log_line("tyre", "usage: lean truck|trailer <left> <right>");
      return;
    }
    std::lock_guard<std::mutex> lk(g_mu);
    LeanSide& L = g_lean[unit == "trailer" ? 1 : 0];
    L.target_l = (std::max)(0.85f, (std::min)(1.15f, l));
    L.target_r = (std::max)(0.85f, (std::min)(1.15f, r));
    L.dirty = true;
  } else if (cmd == "wscan") {                       // 0.9.28: the simulation's wheel speeds (drive steadily)
    if (g_scanning.exchange(true)) { log_line("tyre", "a scan is already running"); return; }
    std::thread([] {
      const std::string j = wscan();
      log_line("tyre", "wscan " + j);
      snapshot_and_queue("tyre_result", j);
      g_scanning = false;
    }).detach();
  } else if (cmd == "wtest") {                       // 0.9.30: "wtest [wheel] [k] [cycles] [seconds]" / "wtest off"
    std::string a;
    in >> a;
    if (a == "off") { if (g_wt.on) wtest_end("stopped by hand"); return; }
    g_wt.wheel = a.empty() ? 0 : (std::max)(0, std::atoi(a.c_str()));
    float k = 0.7f, secs = 5.0f; int cycles = 4;
    if (in >> k) { if (in >> cycles) in >> secs; }
    g_wt.k = (std::max)(0.5f, (std::min)(0.95f, k));
    g_wt.cycles = (std::max)(2, (std::min)(10, cycles));
    g_wt.on_s = g_wt.off_s = (std::max)(2.0f, (std::min)(15.0f, secs));
    if (wtest_pick() >= 0) { wtest_begin(); return; }
    if (g_scanning.exchange(true)) { log_line("tyre", "a scan is already running"); return; }
    std::thread([] {                                 // no candidates yet: scan first, then start
      const std::string j = wscan();
      log_line("tyre", "wscan " + j);
      g_scanning = false;
      wtest_begin();
    }).detach();
  } else if (cmd == "wheels") {                      // 0.9.29: telemetry wheel speeds vs the candidates now
    const std::string j = wheels_now();
    log_line("tyre", "wheels " + j);
    snapshot_and_queue("tyre_result", j);
  } else if (cmd == "wdrag") {                       // 0.9.28: "wdrag <i> <wheel> <k>" / "wdrag off"
    std::string a;
    in >> a;
    int wheel = 0; float k = 1;
    if (a == "off" || !(in >> wheel >> k)) {
      g_wdrag_i = -1; g_wdrag_k = 1.0f;
      log_line("tyre", "wdrag off");
    } else {
      g_wdrag_w = (std::max)(0, wheel);
      g_wdrag_k = (std::max)(0.5f, (std::min)(1.0f, k));
      g_wdrag_i = std::atoi(a.c_str());
      log_line("tyre", "wdrag candidate " + a + " wheel " + std::to_string(wheel) + " x" + fmt(g_wdrag_k.load()) + " every frame");
    }
    snapshot_and_queue("tyre_result", "{\"wdrag\":\"" + a + "\",\"wheel\":" + std::to_string(wheel) + ",\"k\":" + fmt(g_wdrag_k.load()) + "}");
  } else if (cmd == "restore") {
    const int n = restore();
    log_line("tyre", "restored " + std::to_string(n) + " radius value(s)");
    snapshot_and_queue("tyre_result", "{\"restored\":" + std::to_string(n) + "}");
  } else {
    log_line("tyre", "unknown: " + args);
  }
}

}  // namespace tyre
