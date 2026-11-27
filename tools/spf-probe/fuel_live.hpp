// 0.9.37: the truck's fuel, live (the maintainer 2026-10-31: "you can raise the consumption artificially - and I think you
// can take / put diesel in the tank"). Research, not a feature yet: commands for a test, nothing runs by itself.
//
// Ghidra on SCS's own amtrucks.exe 1.61.3.18 (docs/research/ghidra_fuel_1.61.3_2026-11-01.md): the SDK channel
// "truck.fuel.amount" is read by FUN_14064cd90(vehicle):
//     data = *(vehicle + 0x1f8)                       (the same vehicle data the wheel radii hang from)
//     capacity = *(float*)(data + 400)                (worked out by the game on first use when <= 0)
//     amount = capacity * (*(float*)(data + 0x1b8) + *(float*)(vehicle + 0x1180))
// 0.9.42: on the maintainer's truck the level is in base (0.61) and the share is 0 - writes go to base. The vehicle comes from the wheel watch (tyre_live.hpp,
// observe-only hook): of the vehicles it saw, the one whose sum matches the telemetry's fuel amount AND capacity.
//
//   FUEL info            - capacity, the share, the amount by the formula vs the telemetry's (read only)
//   FUEL set <litres>    - the tank to that many litres (single player only; checked against the telemetry first)
//   FUEL add <litres>    - add (negative: take out) litres, the same checks
// Every write is refused unless the formula agrees with the telemetry right now (another game version, another
// vehicle layout = nothing is written).
#pragma once
#include <cmath>
#include <sstream>
#include <string>

namespace fuel {

constexpr uintptr_t kData = 0x1f8, kCapacity = 400, kBase = 0x1b8, kShare = 0x1180;

struct Tank { uintptr_t vehicle = 0, data = 0; float capacity = 0, base = 0, share = 0, amount = 0, tele = -1, tele_cap = -1; };

inline bool read_tank(uintptr_t v, Tank* t) {
  uintptr_t data = 0;
  if (!v || !read_mem(v + kData, &data, 8) || !data) return false;
  if (!read_mem(data + kCapacity, &t->capacity, 4) || !read_mem(data + kBase, &t->base, 4) ||
      !read_mem(v + kShare, &t->share, 4)) return false;
  if (!std::isfinite(t->capacity) || !std::isfinite(t->base) || !std::isfinite(t->share)) return false;
  if (t->capacity < 20.0f || t->capacity > 4000.0f || std::fabs(t->base) > 1.0f || t->share < -0.01f || t->share > 1.01f) return false;
  t->vehicle = v; t->data = data;
  t->amount = t->capacity * (t->base + t->share);
  return true;
}

// the truck's tank: the vehicle the wheel watch saw whose formula matches the telemetry (amount and capacity)
inline bool find(Tank* out, std::string* why) {
  float tele = -1, tele_cap = -1;
  { std::lock_guard<std::mutex> lk(g_state_mutex);
    if (g_state.have_truck_data) tele = g_state.truck_data.fuel_amount;
    if (g_state.have_truck) tele_cap = g_state.truck.fuel_capacity; }
  if (tele < 0 || tele_cap <= 0) { *why = "no telemetry fuel yet"; return false; }
  std::vector<uintptr_t> seen;
  { std::lock_guard<std::mutex> lk(tyre::g_mu); seen = tyre::g_seen; }
  if (seen.empty()) { *why = "no vehicle seen yet (enter the world after the core starts)"; return false; }
  for (auto it = seen.rbegin(); it != seen.rend(); ++it) {
    Tank t;
    if (!read_tank(*it, &t)) continue;
    t.tele = tele; t.tele_cap = tele_cap;
    if (std::fabs(t.amount - tele) <= (std::max)(2.0f, 0.01f * tele_cap) && std::fabs(t.capacity - tele_cap) <= 0.02f * tele_cap) {
      *out = t;
      return true;
    }
  }
  *why = "no vehicle's tank matches the telemetry (" + std::to_string(tele) + " L of " + std::to_string(tele_cap) + ")";
  return false;
}

inline std::string json(const Tank& t, const std::string& why) {
  std::ostringstream o; o.setf(std::ios::fixed); o.precision(2);
  o << "{\"found\":" << (t.vehicle ? "true" : "false") << ",\"capacity\":" << t.capacity << ",\"base\":" << t.base
    << ",\"share\":" << t.share << ",\"amount\":" << t.amount << ",\"telemetry\":" << t.tele << ",\"why\":\"" << why << "\"}";
  return o.str();
}

inline std::string set_litres(float litres) {
  if (!writes_allowed()) return g_mp.load() < 0 ? "mp_unknown" : "multiplayer";
  if (!g_hooks || !g_hooks->Memory_WriteFloat) return "no SPF memory API";
  Tank t; std::string why;
  if (!find(&t, &why)) return why;
  // 0.9.42 (the maintainer 2026-11-01: "you cannot change the fuel from Dev Tools; Read reads the tank"): his log - base 0.61,
  // share 0.00: the level lives in base (data + 0x1b8); share was written and a take-out clamped to 0 (no change).
  // Now base is written (share kept as it is), then read back.
  const float target = (std::max)(0.0f, (std::min)(t.capacity, litres));
  const float base = (std::max)(0.0f, (std::min)(1.0f, target / t.capacity - t.share));
  g_hooks->Memory_WriteFloat(t.data + kBase, base);
  Tank after;
  const bool back = read_tank(t.vehicle, &after);
  std::ostringstream o; o.setf(std::ios::fixed); o.precision(1);
  o << "tank " << t.amount << " -> " << t.capacity * (base + t.share) << " L (base " << t.base << " -> " << base
    << ", read back " << (back ? std::to_string(after.amount) : std::string("-")) << " L)";
  log_line("fuel", o.str());
  return "";
}

inline void handle(const std::string& args) {           // network thread
  std::istringstream in(args);
  std::string cmd; float v = 0;
  in >> cmd;
  if (cmd == "info") {
    Tank t; std::string why;
    find(&t, &why);
    const std::string j = json(t, why);
    log_line("fuel", "info " + j);
    snapshot_and_queue("fuel_result", j);
  } else if ((cmd == "set" || cmd == "add") && (in >> v) && std::isfinite(v)) {
    std::string why;
    if (cmd == "add") {
      Tank t;
      if (!find(&t, &why)) { log_line("fuel", "add refused: " + why); return; }
      v += t.amount;
    }
    why = set_litres(v);
    if (!why.empty()) log_line("fuel", cmd + " refused: " + why);
  } else {
    log_line("fuel", "usage: FUEL info | set <litres> | add <litres>");
  }
}

}  // namespace fuel
