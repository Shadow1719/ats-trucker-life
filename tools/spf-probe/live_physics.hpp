// 0.9.4: the game's physics_data, live - the first test for real ice / weak brakes (docs/research/
// ghidra_physics_1.61.3_2026-10-30.md). the maintainer 2026-10-30: grip, ice, wind through SPF + Ghidra, not steering pulses.
//
// The game loads /def/vehicle/physics.sii (with physics_interior_camera, force_feedback, damage_data ...) through
// one function into a holder; the physics is the smart pointer at holder + 0xf0. An SPF hook on that function only
// OBSERVES: it calls the game's own function first, then remembers the holder. Nothing is written by the hook.
//
// "PHYS info"                 - the offsets SPF's reflection gives, and the values now (read only)
// "PHYS set <attribute> <v>"  - one float of physics_data, single player only; the first value is kept for restore
// "PHYS restore"              - every value we changed goes back
// Attributes: slip_lateral_factor, slip_longitudinal_factor, brake_torque_factor, air_resistance and the four
// bristle factors. Each one is checked first: the reflection offset must be the one Ghidra read for 1.61.3.18 and the
// value now must be a sane float - else nothing is written. Off by default: nothing happens until the app sends it.
#pragma once
#include <cstdint>
#include <cstdio>
#include <map>
#include <mutex>
#include <sstream>
#include <string>
#include <vector>

namespace phys {

// physics loader of ATS 1.61.3.18 (FUN_140747930, file offset 0x746f30), unique in the exe
constexpr const char* kLoaderSig =
    "48 89 5C 24 08 48 89 74 24 10 48 89 7C 24 18 55 41 56 41 57 48 8D AC 24 70 FF FF FF 48 81 EC 90 01 00 00 "
    "48 8B FA 48 8B F1 48 8B D1 48 8B CF E8 ?? ?? ?? ?? 45 33 F6";
constexpr uintptr_t kPhysicsField = 0xf0;

struct Attr { const char* name; uintptr_t ghidra; float lo, hi; };
constexpr Attr kAttrs[] = {
    {"brake_torque_factor", 0x48, 0.05f, 5.0f},
    {"air_resistance", 0xd0, 0.05f, 50.0f},
    {"bristle_stiffness_longitudinal_factor", 0xd4, 0.01f, 20.0f},
    {"bristle_stiffness_lateral_factor", 0xd8, 0.01f, 20.0f},
    {"bristle_damping_longitudinal_factor", 0xdc, 0.01f, 20.0f},
    {"bristle_damping_lateral_factor", 0xe0, 0.01f, 20.0f},
    {"slip_longitudinal_factor", 0xe4, 0.01f, 10.0f},
    {"slip_lateral_factor", 0xe8, 0.01f, 10.0f},
};

using LoaderFn = void (*)(uintptr_t holder, uintptr_t loader);
inline LoaderFn g_orig = nullptr;
inline std::mutex g_mu;
inline std::vector<uintptr_t> g_holders;               // newest last, at most 4
inline std::map<uintptr_t, float> g_saved;             // address -> the value before our first write
inline int g_loads = 0;
inline bool g_hooked = false;

inline void detour(uintptr_t holder, uintptr_t loader) {
  g_orig(holder, loader);                              // the game's own work first, untouched
  std::lock_guard<std::mutex> lk(g_mu);
  ++g_loads;
  for (auto it = g_holders.begin(); it != g_holders.end(); ++it)
    if (*it == holder) { g_holders.erase(it); break; }
  g_holders.push_back(holder);
  if (g_holders.size() > 4) g_holders.erase(g_holders.begin());
  g_saved.clear();                                     // fresh values from the file: nothing of ours is in them
}

inline void install(const SPF_Hooks_API* h) {
  if (!h || !h->Hook_Register) { log_line("phys", "no hooks API - physics watch off"); return; }
  void* orig = nullptr;
  SPF_Hook_Handle* hk = h->Hook_Register(PLUGIN_NAME, "tl_physics_watch", "Trucker Life - physics watch (read only)",
                                         reinterpret_cast<void*>(&detour), &orig, kLoaderSig, true);
  g_orig = reinterpret_cast<LoaderFn>(orig);
  g_hooked = hk != nullptr;
  log_line("phys", g_hooked ? "physics watch registered (ATS 1.61.3.18 loader signature)"
                            : "physics watch NOT registered (signature not found - another game version?)");
}

// the physics_data object of a holder, or 0
inline bool sane_physics(uintptr_t o) {               // 0.9.22: the slip factors and the brake factor look like factors
  float a = 0, b = 0, c = 0;
  return o > 0x10000 && read_mem(o + 0xe4, &a, 4) && read_mem(o + 0xe8, &b, 4) && read_mem(o + 0x48, &c, 4) &&
         a > 0.05f && a < 20 && b > 0.05f && b < 20 && c > 0.05f && c < 20;
}
inline uintptr_t object_of(uintptr_t holder) {
  uintptr_t lo, hi;
  image_bounds(lo, hi);
  const uintptr_t o = deref_unit(holder + kPhysicsField, lo, hi);
  if (o && sane_physics(o)) return o;
  // 0.9.22 (the maintainer's PHYS info: holder+0xf0 points INTO the holder (+0x2b0), whose first field points on): follow
  // the chain a few steps, the first object whose factors look like factors
  uintptr_t at = holder + kPhysicsField;
  for (int k = 0; k < 4; ++k) {
    uint64_t q = 0;
    if (!read_mem(at, &q, 8) || q < 0x10000 || q >= 0x7FFFFFFF0000ULL) break;
    if (sane_physics((uintptr_t)q)) return (uintptr_t)q;
    at = (uintptr_t)q;
  }
  return 0;
}

inline std::string fmt(float v) { char b[32]; std::snprintf(b, sizeof b, "%.4g", v); return b; }

inline std::string info() {
  std::ostringstream o;
  o << "{\"hooked\":" << (g_hooked ? "true" : "false") << ",\"loads\":" << g_loads << ",\"offsets\":{";
  bool ok_all = true;
  for (size_t i = 0; i < sizeof(kAttrs) / sizeof(kAttrs[0]); ++i) {
    uintptr_t r = (g_hooks && g_hooks->Reflection_GetAttributeOffset)
                      ? (uintptr_t)g_hooks->Reflection_GetAttributeOffset("physics_data", kAttrs[i].name) : 0;
    ok_all = ok_all && r == kAttrs[i].ghidra;
    o << (i ? "," : "") << "\"" << kAttrs[i].name << "\":[" << r << "," << kAttrs[i].ghidra << "]";
  }
  o << "},\"offsets_match\":" << (ok_all ? "true" : "false") << ",\"objects\":[";
  std::lock_guard<std::mutex> lk(g_mu);
  for (size_t k = 0; k < g_holders.size(); ++k) {
    uintptr_t obj = object_of(g_holders[k]);
    o << (k ? "," : "") << "{\"holder\":" << g_holders[k] << ",\"object\":" << obj;
    { uint64_t raw = 0, first = 0;                     // 0.9.17: what is there when the object reads 0
      const bool r1 = read_mem(g_holders[k] + kPhysicsField, &raw, 8);
      const bool r2 = r1 && raw && read_mem((uintptr_t)raw, &first, 8);
      o << ",\"raw\":" << (r1 ? std::to_string(raw) : std::string("null")) << ",\"raw_first\":" << (r2 ? std::to_string(first) : std::string("null"));
      if (r2) for (const auto& a : kAttrs) { float v = 0; if (read_mem((uintptr_t)raw + a.ghidra, &v, 4)) o << ",\"raw_" << a.name << "\":" << fmt(v); }
      uint64_t second = 0;                              // 0.9.22: one step further
      if (r2 && first && read_mem((uintptr_t)first, &second, 8)) {
        o << ",\"raw2_first\":" << second;
        for (const auto& a : kAttrs) { float v = 0; if (read_mem((uintptr_t)first + a.ghidra, &v, 4)) o << ",\"raw2_" << a.name << "\":" << fmt(v); }
      } }
    if (obj) {
      for (const auto& a : kAttrs) {
        float v = 0;
        o << ",\"" << a.name << "\":" << (read_mem(obj + a.ghidra, &v, 4) ? fmt(v) : std::string("null"));
      }
    }
    o << "}";
  }
  o << "]}";
  return o.str();
}

inline const Attr* find(const std::string& name) {
  for (const auto& a : kAttrs) if (name == a.name) return &a;
  return nullptr;
}

// one float in every known physics_data object; "" = done, else why not
inline std::string set(const std::string& name, float value) {
  const Attr* a = find(name);
  if (!a) return "unknown attribute";
  if (!writes_allowed()) return g_mp.load() < 0 ? "mp_unknown" : "multiplayer";
  if (value < a->lo || value > a->hi) return "value out of range";
  if (!g_hooks || !g_hooks->Reflection_GetAttributeOffset || !g_hooks->Memory_WriteFloat) return "no SPF memory API";
  uintptr_t r = (uintptr_t)g_hooks->Reflection_GetAttributeOffset("physics_data", a->name);
  if (r != a->ghidra) return "reflection offset " + std::to_string(r) + " is not the one read for 1.61.3.18";
  std::lock_guard<std::mutex> lk(g_mu);
  if (g_holders.empty()) return "physics not seen loading yet (enter the world after the probe starts)";
  int done = 0;
  for (uintptr_t holder : g_holders) {
    uintptr_t obj = object_of(holder);
    float now = 0;
    if (!obj || !read_mem(obj + r, &now, 4)) continue;
    const uintptr_t at = obj + r;
    if (!g_saved.count(at)) {
      if (!(now >= a->lo && now <= a->hi)) continue;   // not the field we think it is: leave it alone
      g_saved[at] = now;
    }
    g_hooks->Memory_WriteFloat(at, value);
    ++done;
  }
  return done ? "" : "no physics object with a sane value";
}

inline int restore() {
  std::lock_guard<std::mutex> lk(g_mu);
  int n = 0;
  if (g_hooks && g_hooks->Memory_WriteFloat)
    for (const auto& kv : g_saved) { g_hooks->Memory_WriteFloat(kv.first, kv.second); ++n; }
  g_saved.clear();
  return n;
}

inline void handle(const std::string& args) {
  std::istringstream in(args);
  std::string cmd, name;
  float v = 0;
  in >> cmd;
  if (cmd == "info") {
    const std::string j = info();
    log_line("phys", "info " + j);
    snapshot_and_queue("phys_result", j);
  } else if (cmd == "set" && (in >> name >> v)) {
    const std::string why = set(name, v);
    log_line("phys", "set " + name + " " + fmt(v) + (why.empty() ? " - written" : " - refused: " + why));
    snapshot_and_queue("phys_result", "{\"set\":\"" + name + "\",\"value\":" + fmt(v) + ",\"ok\":" +
                                          (why.empty() ? "true" : "false") + ",\"why\":\"" + why + "\"}");
  } else if (cmd == "restore") {
    const int n = restore();
    log_line("phys", "restored " + std::to_string(n) + " value(s)");
    snapshot_and_queue("phys_result", "{\"restored\":" + std::to_string(n) + "}");
  } else {
    log_line("phys", "unknown: " + args);
  }
}

}  // namespace phys
