// 0.9.5: W2 of our own walking (GPT REQ_101) - the game's PhysX scene, asked by us. Clean room: NVIDIA's public
// PhysX-3.4 headers (BSD-3), our own Ghidra analysis of SCS's amtrucks.exe 1.61.3.18 and our own runtime tests -
// nothing from any other plugin (docs/research/WALK_GROUND_CLEANROOM.md, the 2026-10-30 section).
//
// What Ghidra showed (1.61.3.18 only): the NpScene vtable at RVA 0x2504268. Three slots line up with PxScene.h's
// declaration order: fetchResults #61, getRenderBuffer #79, shiftOrigin #116 (their PxScene:: error strings). So
// raycast is #94, sweep #95, overlap #96, getGravity #67. A PxScene* of the game is an object whose first qword is
// that vtable.
//
// "WQ info": checks the exe build, scans our own memory read-only for scene objects, asks each one its gravity.
// "WQ ray": on the game thread, for every scene that answered (0, -9.81, 0): rays straight down beside the truck,
//           once with the origin shifts we saw (scene = world - shifts) and once without, so the log says which
//           coordinates the scene uses.
// The shiftOrigin hook only OBSERVES: the game's function runs first, then we add the shift up per scene.
// Single player only; every native call runs under SEH. Nothing is written into the game.
#pragma once
#ifdef _WIN32
#include <PxScene.h>
#include <geometry/PxCapsuleGeometry.h>
#include <atomic>
#include <map>
#include <mutex>
#include <sstream>
#include <string>
#include <vector>

namespace wq {
using namespace physx;

// One row per supported ATS build (PE timestamp -> the NpScene vtable RVA). 2026-11-03: 1.61.3.23 has the same code as
// 1.61.3.18 (only the build stamps / PDB id / Steam's .bind differ). 2026-11-06 (the maintainer: "the latest app works on 1.61
// AND 1.62"): 1.62.1.1 added - shiftOrigin (kShiftOriginSig, slot #116) found in each exe, the vtable = the qword that
// points at it minus 116 slots; the same method gives 1.61's known 0x2504268 (research/ats-1.62/vtable_from_slot.py).
// A build with no row = world queries off, and the core says so (compat in the snapshot).
struct Build { DWORD stamp; uintptr_t vtable_rva; const char* name; };
constexpr Build kBuilds[] = {{1791880364u, 0x2504268, "1.61.3.18"}, {1793560527u, 0x2504268, "1.61.3.23"},
                             {1793691899u, 0x2557328, "1.62.1.1"}};
constexpr const char* kShiftOriginSig =
    "48 89 4C 24 08 56 41 56 48 81 EC B8 00 00 00 80 B9 19 20 00 00 00 48 8B F2 74 35 48 8B 0D ?? ?? ?? ?? "
    "48 8D 05 ?? ?? ?? ?? 41 B9 28 0C 00 00";

inline std::mutex g_mu;
inline std::map<uintptr_t, PxVec3> g_shift;            // scene -> the origin shifts added up since we loaded
inline int g_shift_calls = 0;
inline bool g_hooked = false;
inline std::vector<uintptr_t> g_scenes;                // the ones that answered a sane gravity
inline std::atomic<bool> g_ray_pending{false};

using ShiftFn = void (*)(PxScene*, const PxVec3&);
inline ShiftFn g_orig_shift = nullptr;

inline void shift_detour(PxScene* s, const PxVec3& v) {
  g_orig_shift(s, v);                                  // the game's own work first
  std::lock_guard<std::mutex> lk(g_mu);
  g_shift[reinterpret_cast<uintptr_t>(s)] += v;
  ++g_shift_calls;
}

inline DWORD exe_stamp() {
  auto* base = reinterpret_cast<const unsigned char*>(GetModuleHandleW(nullptr));
  auto* nt = reinterpret_cast<const IMAGE_NT_HEADERS*>(base + reinterpret_cast<const IMAGE_DOS_HEADER*>(base)->e_lfanew);
  return nt->FileHeader.TimeDateStamp;
}

inline const Build* build() {                          // this game's row, or nullptr
  const DWORD t = exe_stamp();
  for (const Build& b : kBuilds)
    if (b.stamp == t) return &b;
  return nullptr;
}

inline bool exe_is_target() { return build() != nullptr; }

inline void install(const SPF_Hooks_API* h) {
  if (!exe_is_target()) {
    log_line("wq", "ATS build " + std::to_string(exe_stamp()) + " has no row - world queries off");
    return;
  }
  log_line("wq", std::string("ATS ") + build()->name + ": world queries on");
  if (!h || !h->Hook_Register) { log_line("wq", "no hooks API - origin watch off"); return; }
  void* orig = nullptr;
  SPF_Hook_Handle* hk = h->Hook_Register(PLUGIN_NAME, "tl_scene_origin_watch", "Trucker Life - scene origin watch (read only)",
                                         reinterpret_cast<void*>(&shift_detour), &orig, kShiftOriginSig, true);
  g_orig_shift = reinterpret_cast<ShiftFn>(orig);
  g_hooked = hk != nullptr;
  log_line("wq", g_hooked ? "scene origin watch registered" : "scene origin watch NOT registered (signature not found)");
}

// -- native calls, each alone under SEH (no C++ objects to unwind) --
inline bool sx_gravity(PxScene* s, PxVec3* out) {
  __try { *out = s->getGravity(); return true; } __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
}
inline bool sx_ray(PxScene* s, const PxVec3* o, const PxVec3* d, float dist, PxRaycastBuffer* hit, bool* any) {
  __try {
    *any = s->raycast(*o, *d, dist, *hit, PxHitFlag::ePOSITION | PxHitFlag::eNORMAL);
    return true;
  } __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
}

// every qword in our private read-write memory equal to the vtable (read with ReadProcessMemory: a page freed
// meanwhile is an error, never a crash)
inline std::vector<uintptr_t> scan(uintptr_t vt, size_t& scanned_mb, long long& ms) {
  std::vector<uintptr_t> out;
  const size_t CHUNK = 1 << 20;
  std::vector<unsigned char> buf(CHUNK);
  auto t0 = std::chrono::steady_clock::now();
  MEMORY_BASIC_INFORMATION mbi{};
  uintptr_t a = 0x10000;
  size_t total = 0;
  while (VirtualQuery(reinterpret_cast<LPCVOID>(a), &mbi, sizeof mbi) == sizeof mbi && out.size() < 16) {
    const uintptr_t lo = reinterpret_cast<uintptr_t>(mbi.BaseAddress), hi = lo + mbi.RegionSize;
    if (mbi.State == MEM_COMMIT && mbi.Type == MEM_PRIVATE && (mbi.Protect & (PAGE_READWRITE)) && !(mbi.Protect & PAGE_GUARD)) {
      for (uintptr_t p = lo; p < hi; p += CHUNK) {
        const size_t n = (std::min)(CHUNK, static_cast<size_t>(hi - p));
        if (!read_mem(p, buf.data(), n)) continue;
        total += n;
        for (size_t k = 0; k + 8 <= n; k += 8)
          if (*reinterpret_cast<const uint64_t*>(buf.data() + k) == vt) out.push_back(p + k);
      }
    }
    if (std::chrono::steady_clock::now() - t0 > std::chrono::seconds(12)) break;
    a = hi;
  }
  scanned_mb = total >> 20;
  ms = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - t0).count();
  return out;
}

inline std::string fmt(float v) { char b[32]; std::snprintf(b, sizeof b, "%.3f", v); return b; }

inline std::string info() {
  std::ostringstream o;
  o << "{\"build_ok\":" << (exe_is_target() ? "true" : "false") << ",\"origin_watch\":" << (g_hooked ? "true" : "false");
  if (!exe_is_target()) { o << "}"; return o.str(); }
  const uintptr_t vt = reinterpret_cast<uintptr_t>(GetModuleHandleW(nullptr)) + build()->vtable_rva;
  size_t mb = 0; long long ms = 0;
  std::vector<uintptr_t> found = scan(vt, mb, ms);
  std::vector<uintptr_t> ok;
  o << ",\"scanned_mb\":" << mb << ",\"scan_ms\":" << ms << ",\"candidates\":[";
  for (size_t i = 0; i < found.size(); ++i) {
    PxVec3 g(0, 0, 0);
    const bool called = sx_gravity(reinterpret_cast<PxScene*>(found[i]), &g);
    const bool sane = called && std::fabs(g.x) < 0.5f && std::fabs(g.z) < 0.5f && g.y < -9.0f && g.y > -10.6f;
    if (sane) ok.push_back(found[i]);
    PxVec3 sh(0, 0, 0);
    { std::lock_guard<std::mutex> lk(g_mu); auto it = g_shift.find(found[i]); if (it != g_shift.end()) sh = it->second; }
    o << (i ? "," : "") << "{\"at\":" << found[i] << ",\"called\":" << (called ? "true" : "false")
      << ",\"gravity\":[" << fmt(g.x) << "," << fmt(g.y) << "," << fmt(g.z) << "],\"sane\":" << (sane ? "true" : "false")
      << ",\"shift\":[" << fmt(sh.x) << "," << fmt(sh.y) << "," << fmt(sh.z) << "]}";
  }
  { std::lock_guard<std::mutex> lk(g_mu); g_scenes = ok; o << "],\"shift_calls\":" << g_shift_calls << "}"; }
  return o.str();
}

// on the game thread: rays down beside the truck (truck position from telemetry, world metres)
inline std::string rays(double tx, double ty, double tz) {
  std::ostringstream o;
  std::vector<uintptr_t> scenes;
  std::map<uintptr_t, PxVec3> shifts;
  { std::lock_guard<std::mutex> lk(g_mu); scenes = g_scenes; shifts = g_shift; }
  o << "{\"truck\":[" << tx << "," << ty << "," << tz << "],\"scenes\":[";
  const float offs[][2] = {{4.0f, 0.0f}, {-4.0f, 0.0f}, {0.0f, 12.0f}};
  for (size_t i = 0; i < scenes.size(); ++i) {
    PxScene* s = reinterpret_cast<PxScene*>(scenes[i]);
    const PxVec3 sh = shifts.count(scenes[i]) ? shifts[scenes[i]] : PxVec3(0, 0, 0);
    o << (i ? "," : "") << "{\"at\":" << scenes[i] << ",\"rays\":[";
    int n = 0;
    for (int mode = 0; mode < 2; ++mode) {                // 0: scene = world - shifts, 1: scene = world
      for (const auto& d : offs) {
        PxVec3 org(static_cast<float>(tx + d[0]), static_cast<float>(ty + 8.0), static_cast<float>(tz + d[1]));
        if (mode == 0) org -= sh;
        const PxVec3 down(0, -1, 0);
        PxRaycastBuffer hit;
        bool any = false;
        const bool called = sx_ray(s, &org, &down, 40.0f, &hit, &any);
        o << (n++ ? "," : "") << "{\"mode\":\"" << (mode == 0 ? "shifted" : "raw") << "\",\"off\":[" << d[0] << "," << d[1]
          << "],\"called\":" << (called ? "true" : "false") << ",\"hit\":" << (called && any && hit.hasBlock ? "true" : "false");
        if (called && any && hit.hasBlock) {
          const float world_y = hit.block.position.y + (mode == 0 ? sh.y : 0.0f);
          o << ",\"dist\":" << fmt(hit.block.distance) << ",\"world_y\":" << fmt(world_y)
            << ",\"below_truck\":" << fmt(static_cast<float>(ty) - world_y)
            << ",\"normal_y\":" << fmt(hit.block.normal.y);
        }
        o << "}";
      }
    }
    o << "]}";
  }
  o << "]}";
  return o.str();
}

// -- W3 first cut: the walk's ground and walls through the scene above (core 0.9.6) ------------------------------
// The same interface the walk already calls (discover / ground / move / status / invalidate). Our own code: a ray down
// for the ground, a vertical capsule swept along the step for walls, the rest of the step slid along the wall
// (walk_physics::slide). "WQ mode shifted|raw" picks the coordinates (ground test 2 tells which hit the road).
inline std::atomic<bool> g_use_shift{true};
inline std::atomic<bool> g_scanning{false};

inline bool sx_sweep(PxScene* s, const PxCapsuleGeometry* g, const PxTransform* pose, const PxVec3* d, float dist,
                     PxSweepBuffer* hit, bool* any) {
  __try {
    *any = s->sweep(*g, *pose, *d, dist, *hit, PxHitFlag::ePOSITION | PxHitFlag::eNORMAL);
    return true;
  } __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
}

struct Native {
  std::string status = "physics: looking for the game's scene (WQ)";
  uintptr_t scene = 0;
  double next_scan = 0;
  bool failed = false;

  void invalidate() { scene = 0; next_scan = 0; }
  PxVec3 origin() const {                               // scene = world - origin
    if (!g_use_shift) return PxVec3(0, 0, 0);
    std::lock_guard<std::mutex> lk(g_mu);
    auto it = g_shift.find(scene);
    return it == g_shift.end() ? PxVec3(0, 0, 0) : it->second;
  }
  bool discover(double now, const walk::V3&) {
    if (failed) return false;
    if (!exe_is_target()) { status = "physics off: this ATS build has no row"; return false; }
    {
      std::lock_guard<std::mutex> lk(g_mu);
      if (scene && std::find(g_scenes.begin(), g_scenes.end(), scene) == g_scenes.end()) scene = 0;
      if (!scene && !g_scenes.empty()) scene = g_scenes.front();
    }
    if (scene) { status = "physics: scene ready"; return true; }
    if (!g_scanning && now >= next_scan) {             // the memory scan takes seconds: never on the game thread
      next_scan = now + 15.0;
      g_scanning = true;
      std::thread([] { const std::string j = info(); log_line("wq", "walk scan " + j); g_scanning = false; }).detach();
    }
    status = "physics: scanning for the game's scene";
    return false;
  }
  void fault() { scene = 0; failed = true; status = "physics off: a native query faulted (until the game restarts)"; }

  // hit=false: a good query with no acceptable ground (the last height holds). false: no query (fallback).
  bool ground(const walk::V3& w, const walk::V3&, double reference_y, double* y, double* ny, bool* hit) {
    *hit = false;
    if (!scene) return false;
    const PxVec3 o = origin();
    const PxVec3 from(float(w.x) - o.x, float(reference_y + 3.0) - o.y, float(w.z) - o.z);
    const PxVec3 down(0, -1, 0);
    PxRaycastBuffer r;
    bool any = false;
    if (!sx_ray(reinterpret_cast<PxScene*>(scene), &from, &down, 9.0f, &r, &any)) { fault(); return false; }
    if (any && r.hasBlock) {
      const auto& b = r.block;
      const double gy = double(b.position.y) + o.y;
      if (b.position.isFinite() && b.normal.isFinite() && std::isfinite(b.distance) && b.distance >= 0 &&
          b.distance <= 9 && std::fabs(gy - reference_y) <= 6.0 && b.normal.y >= 0.65f) {
        *hit = true; *y = gy; *ny = b.normal.y;
      }
    }
    status = *hit ? "physics: ground hit" : "physics: no acceptable ground under you (last height kept)";
    return true;
  }

  bool move(const walk::V3& prev, walk::V3* next, double ground_y, const walk::V3&, bool* blocked) {
    *blocked = false;
    if (!scene) return false;
    const PxVec3 o = origin();
    // 2026-11-10: the capsule from STEP_UP over the feet to the head (walk_physics::body_capsule) - kerbs pass under it
    const walk_physics::Capsule body = walk_physics::body_capsule();
    walk::V3 pos{prev.x, ground_y + body.centre, prev.z};
    walk::V3 rest{next->x - prev.x, 0, next->z - prev.z};
    const PxCapsuleGeometry cap(float(walk_physics::BODY_R), float(body.half));   // along local X
    const PxQuat upright(PxHalfPi, PxVec3(0, 0, 1));       // local X turned to the world's up
    for (int pass = 0; pass < 3; ++pass) {
      const double dist = walk_physics::length(rest);
      if (dist < 1e-5) break;
      const walk::V3 u = walk_physics::mul(rest, 1.0 / dist);
      const PxVec3 dir(float(u.x), 0.0f, float(u.z));
      const PxTransform pose(PxVec3(float(pos.x) - o.x, float(pos.y) - o.y, float(pos.z) - o.z), upright);
      PxSweepBuffer r;
      bool any = false;
      if (!sx_sweep(reinterpret_cast<PxScene*>(scene), &cap, &pose, &dir, float(dist + 0.02), &r, &any)) { fault(); return false; }
      if (!any || !r.hasBlock) { pos = walk_physics::add(pos, rest); rest = {}; break; }
      *blocked = true;
      const auto& b = r.block;
      if (!b.normal.isFinite() || !std::isfinite(b.distance) || b.distance < 0) { status = "physics: bad sweep hit"; return false; }
      if (b.distance < 0.001f) { rest = {}; break; }        // already touching: stop, no guessed push-out
      const double adv = std::clamp(double(b.distance) - 0.02, 0.0, dist);
      pos = walk_physics::add(pos, walk_physics::mul(u, adv));
      rest = walk_physics::slide(walk_physics::mul(u, dist - adv), {b.normal.x, 0.0, b.normal.z});
    }
    next->x = pos.x; next->z = pos.z;
    status = *blocked ? "physics: wall - sliding / stopped" : "physics: clear";
    return true;
  }
};

}  // namespace wq
#endif
