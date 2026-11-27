// 0.9.43 (the maintainer 2026-11-01: "a working shopping menu - so we do not have the shops for nothing"): the gas station shop
// doors near the truck, from the app (companion/shop_doors.py - the doors read from the station models' own faces):
//   SHOPDOORS <i>,<x>,<y>,<z>,<nx>,<nz>;...     world position of each entrance + its outward direction (empty = none)
// While walking (our walk-around, phase 2) and standing within 1.8 m of one, in front of it: "[F] Shop"; F sends the
// event "shop_door" {"i": n, "d": metres} - the app opens the shop. Only drawing + reading: no game write.
// Included by hud_overlay.hpp (render side); the walking side (shop_door_tick) runs in probe_plugin.cpp's walk frame.
#pragma once
#include <cmath>
#include <mutex>
#include <sstream>
#include <string>
#include <vector>

namespace shopdoor {

struct Door { int i = -1; double x = 0, y = 0, z = 0, nx = 0, nz = 0; };
inline std::mutex g_mu;
inline std::vector<Door> g_doors;
inline std::atomic<int> g_prompt{-1};        // the door's index while "[F] Shop" shows, else -1
constexpr double kNear = 1.8, kHeight = 3.0;

inline void handle(const std::string& args) {           // network thread
  std::vector<Door> v;
  std::stringstream all(args);
  std::string one;
  while (std::getline(all, one, ';')) {
    if (one.empty()) continue;
    std::replace(one.begin(), one.end(), ',', ' ');
    std::istringstream r(one);
    Door d;
    if ((r >> d.i >> d.x >> d.y >> d.z >> d.nx >> d.nz) && std::isfinite(d.x) && std::isfinite(d.z) && v.size() < 64)
      v.push_back(d);
  }
  std::lock_guard<std::mutex> lk(g_mu);
  g_doors.swap(v);
}

// the walker at world (px, py, pz): the door he stands at (in front of it, within kNear), or -1
inline int at_door(double px, double py, double pz, double* dist) {
  std::lock_guard<std::mutex> lk(g_mu);
  int best = -1; double bd = kNear;
  for (const auto& d : g_doors) {
    const double dx = px - d.x, dz = pz - d.z, h = std::hypot(dx, dz);
    if (h >= bd || std::fabs(py - d.y) > kHeight) continue;
    if (dx * d.nx + dz * d.nz < -0.3) continue;         // behind the door = inside the shop
    best = d.i; bd = h;
  }
  if (dist) *dist = bd;
  return best;
}

// 0.9.69 (dev, LAB; the maintainer 2026-11-07: "Sa repari/construiesti si mersul la magazin" - his 0.9.51 report: "a ~20 m
// area, you don't even reach the gas station's building"): without the walk physics the tether is 25 m; with a shop
// door the app sent (a station near the truck), the tether reaches that door + kSlack m, never past the setting's own
// radius. 0 = no door within it.
constexpr double kSlack = 6.0;
inline double reach_from(double tx, double tz, double cap) {
  std::lock_guard<std::mutex> lk(g_mu);
  double best = 0;
  for (const auto& d : g_doors) {
    const double r = std::hypot(d.x - tx, d.z - tz) + kSlack;
    if (r <= cap && (best == 0 || r < best)) best = r;
  }
  return best;
}

}  // namespace shopdoor
