// 0.6.0: the game's weather from the companion app, through the SPF Climate API (SPF 1.2.3 headers).
//
// Commands (newline protocol, see docs/weather/SPF_WEATHER_PROTOCOL.md):
//   WEATHER {"v":1,"id":"w1","src":"local","mode":"bad","rain":0.6,"thunder":0,"instant":false,"lease_s":120}
//   WEATHER_RELEASE {"v":1,"id":"w2","reason":"off"}
// Parsing is strict and happens on the network thread; every write happens on the game thread (on_common).
//
// What SPF 1.2.3 does (src/Data/GameData/ClimateService.cpp), and why this file uses what it uses:
// * CL_SetWeatherMode(mode, instant) calls the game's own weather switch -> the only call used for nice / bad.
// * CL_SetBadWeatherFactor is NOT used: it writes a global factor and then, for any value between 0 and 1, FLIPS the
//   current mode (curMode == 0 ? 1 : 0) instantly. It is not an intensity setter.
// * CL_SetTransitionDuration is NOT used: there is no getter (cannot be restored) and it stores minutes * 60,000,000
//   in a uint32 (overflows above 71 minutes).
// * Rain: SetRainIntensityByIndex on the BAD container's sun profiles (active and next sun index, every variation),
//   0-1 like the game's def/climate/*/bad.sii. The original value of every touched slot is saved first and put back on
//   release - only if the slot still holds what we wrote (else someone / a reload changed it: left alone).
// * Thunder: CL_Get/SetThunderstormProbability (environment profile, has a getter -> restorable).
// * Not touched in proto 1: day of year, summer time, colours, textures, fog, temperature, snow, lightning intensity,
//   wind, cloud shadows. Daylight has its own mechanism (daylight_mod.py); snow visuals are not snow on the road.
#pragma once

#include <SPF/SPF_API/SPF_Climate_API.h>

#include <cctype>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <map>
#include <set>
#include <string>
#include <vector>

namespace wx {

constexpr int kProto = 1;
constexpr size_t kMaxLine = 512;
constexpr int kLeaseMin = 10, kLeaseMax = 600;     // real seconds
constexpr uint64_t kMaxVariations = 32;            // sanity cap per profile
constexpr double kReassertEvery = 10.0;            // real seconds between two re-asserts of the mode
constexpr double kMaintainEvery = 1.0;

// ---------------------------------------------------------------------------------------------------------------------
// strict flat JSON: {"key": "string" | number | true | false | null, ...}; no nesting, no escapes, no duplicates
struct Value {
  enum Type { Str, Num, Bool, Null } t = Null;
  std::string s;
  double n = 0;
  bool b = false;
};

inline bool parse_flat(const std::string& in, std::map<std::string, Value>& out, std::string& why) {
  out.clear();
  size_t i = 0;
  auto ws = [&]() { while (i < in.size() && (in[i] == ' ' || in[i] == '\t')) ++i; };
  auto str = [&](std::string& dst) -> bool {
    if (i >= in.size() || in[i] != '"') return false;
    ++i;
    size_t start = i;
    while (i < in.size() && in[i] != '"') {
      unsigned char c = static_cast<unsigned char>(in[i]);
      if (c == '\\' || c < 0x20 || c > 0x7e) return false;   // plain ASCII only
      ++i;
    }
    if (i >= in.size()) return false;
    dst.assign(in, start, i - start);
    ++i;
    return true;
  };
  ws();
  if (i >= in.size() || in[i] != '{') { why = "json"; return false; }
  ++i; ws();
  if (i < in.size() && in[i] == '}') { ++i; ws(); if (i != in.size()) { why = "json"; return false; } return true; }
  while (true) {
    ws();
    std::string key;
    if (!str(key) || key.empty() || key.size() > 32) { why = "json"; return false; }
    ws();
    if (i >= in.size() || in[i] != ':') { why = "json"; return false; }
    ++i; ws();
    Value v;
    if (i < in.size() && in[i] == '"') {
      v.t = Value::Str;
      if (!str(v.s) || v.s.size() > 64) { why = "json"; return false; }
    } else if (in.compare(i, 4, "true") == 0) { v.t = Value::Bool; v.b = true; i += 4; }
    else if (in.compare(i, 5, "false") == 0) { v.t = Value::Bool; v.b = false; i += 5; }
    else if (in.compare(i, 4, "null") == 0) { v.t = Value::Null; i += 4; }
    else {
      size_t start = i;
      while (i < in.size() && (std::isdigit(static_cast<unsigned char>(in[i])) || in[i] == '-' || in[i] == '+' ||
                               in[i] == '.' || in[i] == 'e' || in[i] == 'E')) ++i;
      if (i == start || i - start > 24) { why = "json"; return false; }
      std::string tok(in, start, i - start);
      char* end = nullptr;
      v.n = std::strtod(tok.c_str(), &end);
      if (!end || *end != '\0' || !std::isfinite(v.n)) { why = "number"; return false; }
      v.t = Value::Num;
    }
    if (out.count(key)) { why = "duplicate"; return false; }
    out[key] = v;
    if (out.size() > 12) { why = "json"; return false; }
    ws();
    if (i < in.size() && in[i] == ',') { ++i; continue; }
    if (i < in.size() && in[i] == '}') { ++i; break; }
    why = "json";
    return false;
  }
  ws();
  if (i != in.size()) { why = "json"; return false; }
  return true;
}

inline bool valid_id(const std::string& s) {
  if (s.empty() || s.size() > 64) return false;
  for (char c : s)
    if (!(std::isalnum(static_cast<unsigned char>(c)) || c == '_' || c == '.' || c == ':' || c == '-')) return false;
  return true;
}

struct Request {
  std::string id, src;
  int mode = 0;                       // 0 nice, 1 bad (the SPF WeatherMode values)
  bool has_rain = false; float rain = 0;
  bool has_thunder = false; float thunder = 0;
  bool instant = false;
  int lease_s = 0;
  int transition_min = 0;             // 0.8.69: game minutes for the nice <-> bad blend (0 = the game's own)
};

struct Release { std::string id, reason; };

// 0.7.1 (GPT REQ_029 storm levels): "WEATHERFX wet=0.6 fog=1.15:0.02 fogoff=0.95 sun=0.9 shadow=0.85 sat=0.97
// amb=0.98 light=0.2" - the storm look on top of the held weather. Multipliers of the game's own value B per profile
// slot, wet / light absolute, fog = max(B, min(cap, max(0.0009, B) * k)). "WEATHERFX off" (or nothing) = the game's.
struct Fx {
  bool on = false;
  float wet = -1, fogk = 1, fogcap = 0.02f, fogoff = 1, sun = 1, shadow = 1, sat = 1, amb = 1, light = -1;
  float fogabs = -1;          // 0.8.5 (GPT REQ_047): "fogd=" an absolute fog density (morning fog, mist), nice or bad
};

inline bool parse_fx(const std::string& s, Fx& fx) {
  fx = Fx{};
  size_t i = 0;
  bool any = false;
  auto clamp = [](float v, float lo, float hi) { return v < lo ? lo : (v > hi ? hi : v); };
  while (i < s.size()) {
    while (i < s.size() && s[i] == ' ') ++i;
    size_t j = s.find(' ', i);
    if (j == std::string::npos) j = s.size();
    const std::string tok = s.substr(i, j - i);
    i = j;
    if (tok.empty()) continue;
    if (tok == "off") return true;
    const size_t eq = tok.find('=');
    if (eq == std::string::npos) return false;
    const std::string k = tok.substr(0, eq), v = tok.substr(eq + 1);
    char* end = nullptr;
    const float x = std::strtof(v.c_str(), &end);
    if (end == v.c_str() || !std::isfinite(x)) return false;
    if (k == "wet") fx.wet = clamp(x, 0, 1);
    else if (k == "fog") {
      fx.fogk = clamp(x, 1, 8);                      // 0.7.2: storm look up to 300 % (0.8.2: 8, the worst downpour)
      if (*end == ':') fx.fogcap = clamp(std::strtof(end + 1, nullptr), 0.0009f, 0.08f);
    }
    else if (k == "fogd") fx.fogabs = clamp(x, 0, 0.08f);
    else if (k == "fogoff") fx.fogoff = clamp(x, 0.3f, 1);
    else if (k == "sun") fx.sun = clamp(x, 0.2f, 1);
    else if (k == "shadow") fx.shadow = clamp(x, 0.1f, 1);
    else if (k == "sat") fx.sat = clamp(x, 0.7f, 1);
    else if (k == "amb") fx.amb = clamp(x, 0.7f, 1);
    else if (k == "light") fx.light = clamp(x, 0, 1);
    else return false;
    any = true;
  }
  fx.on = any;
  return true;
}

// The reasons are the same strings as companion/game_weather.py validate().
inline bool parse_weather(const std::string& json, Request& r, std::string& why) {
  if (json.size() > kMaxLine) { why = "too_long"; return false; }
  std::map<std::string, Value> m;
  if (!parse_flat(json, m, why)) return false;
  static const std::set<std::string> allowed = {"v", "id", "src", "mode", "rain", "thunder", "instant", "lease_s",
                                                "transition_game_min"};
  for (const auto& kv : m) if (!allowed.count(kv.first)) { why = "unknown_field"; return false; }
  auto num = [&](const char* k) -> const Value* { auto it = m.find(k); return it == m.end() ? nullptr : &it->second; };
  const Value* v = num("v");
  if (!v || v->t != Value::Num || v->n != kProto) { why = "proto"; return false; }
  const Value* id = num("id");
  if (!id || id->t != Value::Str || !valid_id(id->s)) { why = "id"; return false; }
  const Value* src = num("src");
  if (!src || src->t != Value::Str || (src->s != "local" && src->s != "live")) { why = "src"; return false; }
  const Value* mode = num("mode");
  if (!mode || mode->t != Value::Str || (mode->s != "nice" && mode->s != "bad")) { why = "mode"; return false; }
  Request out;
  out.id = id->s; out.src = src->s; out.mode = mode->s == "bad" ? 1 : 0;
  for (const char* k : {"rain", "thunder"}) {
    const Value* x = num(k);
    if (!x || x->t == Value::Null) continue;
    if (x->t != Value::Num || !(x->n >= 0.0 && x->n <= 1.0)) { why = k; return false; }
    if (std::string(k) == "rain") { out.has_rain = true; out.rain = static_cast<float>(x->n); }
    else { out.has_thunder = true; out.thunder = static_cast<float>(x->n); }
  }
  if (const Value* x = num("instant")) {
    if (x->t != Value::Bool) { why = "instant"; return false; }
    out.instant = x->b;
  }
  const Value* lease = num("lease_s");
  if (!lease || lease->t != Value::Num || lease->n != std::floor(lease->n) || lease->n < kLeaseMin || lease->n > kLeaseMax) {
    why = "lease_s"; return false;
  }
  out.lease_s = static_cast<int>(lease->n);
  if (const Value* x = num("transition_game_min")) {      // 0.8.69: CL_SetTransitionDuration (game minutes)
    if (x->t != Value::Null) {
      // SPF stores minutes x 60,000,000 in a uint32: above 71 it overflows - 70 at most
      if (x->t != Value::Num || x->n != std::floor(x->n) || x->n < 1 || x->n > 70) { why = "transition_game_min"; return false; }
      out.transition_min = static_cast<int>(x->n);
    }
  }
  r = out;
  return true;
}

inline bool parse_release(const std::string& json, Release& r, std::string& why) {
  if (json.size() > kMaxLine) { why = "too_long"; return false; }
  std::map<std::string, Value> m;
  if (!parse_flat(json, m, why)) return false;
  for (const auto& kv : m)
    if (kv.first != "v" && kv.first != "id" && kv.first != "reason") { why = "unknown_field"; return false; }
  auto it = m.find("v");
  if (it == m.end() || it->second.t != Value::Num || it->second.n != kProto) { why = "proto"; return false; }
  it = m.find("id");
  if (it == m.end() || it->second.t != Value::Str || !valid_id(it->second.s)) { why = "id"; return false; }
  r.id = it->second.s;
  it = m.find("reason");
  r.reason = (it != m.end() && it->second.t == Value::Str && valid_id(it->second.s)) ? it->second.s : "app";
  return true;
}

// ---------------------------------------------------------------------------------------------------------------------
struct Result { std::string id; bool ok = false; std::string reason; };

class Control {
 public:
  // what the API offers (function pointers present); the app gets this list as "caps"
  static bool has_mode(const SPF_Climate_API* a) {
    return a && a->CL_IsReady && a->CL_GetWeatherMode && a->CL_GetNextWeatherMode && a->CL_SetWeatherMode &&
           a->CL_GetCurrentClimateName;
  }
  static bool has_rain(const SPF_Climate_API* a) {
    return has_mode(a) && a->CL_GetActiveSunProfileIndex && a->CL_GetNextSunProfileIndex && a->CL_GetSunProfileCount &&
           a->GetRainIntensityCount && a->GetRainIntensityByIndex && a->SetRainIntensityByIndex;
  }
  static bool has_thunder(const SPF_Climate_API* a) {
    return has_mode(a) && a->CL_GetThunderstormProbability && a->CL_SetThunderstormProbability;
  }
  static bool ready(const SPF_Climate_API* a) { return has_mode(a) && a->CL_IsReady(); }

  static std::string climate_name(const SPF_Climate_API* a) {
    char b[96] = {0};
    int n = a->CL_GetCurrentClimateName(b, sizeof(b));
    return n > 0 ? std::string(b) : std::string();
  }

  // ---- state (game thread) ----
  bool holding = false;
  std::string owner, req_id;
  Request cur;
  double lease_until = 0;
  int reasserts = 0;
  int skipped_restores = 0;
  std::vector<std::string> log;               // drained by the probe into TruckerLifeCore.log

  // A WEATHER request. block = nullptr when writes are allowed, else "multiplayer" / "mp_unknown".
  Result apply(const SPF_Climate_API* a, const Request& r, const char* block, double now) {
    Result res{r.id, false, ""};
    if (block) { res.reason = block; return res; }
    if (!has_mode(a)) { res.reason = "no_api"; return res; }
    if (!a->CL_IsReady()) { res.reason = "spf_not_ready"; return res; }
    if (holding && owner != r.src) { res.reason = "owner_busy"; return res; }
    if (r.has_rain && !has_rain(a)) { res.reason = "cap_rain"; return res; }
    if (r.has_thunder && !has_thunder(a)) { res.reason = "cap_thunder"; return res; }
    // every check passed: now write, profile values before the mode switch
    const std::string clim = climate_name(a);
    if (r.has_rain) write_rain(a, clim, r.rain);
    else restore_rain(a, clim);
    if (r.has_thunder) write_thunder(a, clim, r.thunder);
    else restore_thunder(a, clim);
    if (a->CL_GetNextWeatherMode() != r.mode || (r.instant && a->CL_GetWeatherMode() != r.mode)) {
      // 0.8.69 (the maintainer: "the weather still jumps rather suddenly"): the game's own blend, but longer
      if (!r.instant && r.transition_min > 0 && a->CL_SetTransitionDuration) a->CL_SetTransitionDuration(r.transition_min);
      a->CL_SetWeatherMode(r.mode, r.instant);
    } else if (!holding && !r.instant && r.transition_min > 0 && a->CL_SetTransitionDuration) {
      // 2026-11-10: the hold starts with the weather already right - once, the same slow blend for the game's own
      // transitions too (climate borders, after a load / skip); the duration is global and was left at its default
      a->CL_SetTransitionDuration(r.transition_min);
    }
    // 0.8.94 (the maintainer: "it still changes suddenly - x > y, never xxxxy, xxxyy ... yyyyy; do the slow change from SPF"):
    // the factor walks to the new weather over the transition (game minutes at ~20x), never a jump
    lock_cycle(a, r.mode, now, r.instant ? 0.0 : (r.transition_min > 0 ? r.transition_min : 45) * 60.0 / 20.0);
    holding = true; owner = r.src; req_id = r.id; cur = r;
    lease_until = now + r.lease_s;
    last_reassert_ = now;
    res.ok = true; res.reason = "applied";
    note("apply " + r.id + " src=" + r.src + " mode=" + (r.mode ? "bad" : "nice"));
    return res;
  }

  Result release(const SPF_Climate_API* a, const std::string& id, const std::string& reason, const char* block) {
    Result res{id, true, holding ? "released" : "not_holding"};
    stop(a, reason, block);
    return res;
  }

  // Every game frame. Returns a notice when the probe let go on its own (lease, disconnect, reload, multiplayer).
  bool tick(const SPF_Climate_API* a, const char* block, bool connected, double now, Result& notice) {
    const bool rdy = ready(a);
    if (was_ready_ && !rdy) {                  // the world is unloading / reloading: old slots are not ours to touch
      if (!rain_.empty() || thunder_saved_) note("world reload: " + std::to_string(rain_.size()) +
                                                 " saved values dropped, not restored over another world");
      rain_.clear(); thunder_saved_ = false; factor_saved_ = false; fade_dur_ = 0; fxs_.clear();
      was_ready_ = false;
      if (holding) { holding = false; owner.clear(); notice = {req_id, false, "world_reload"}; return true; }
      return false;
    }
    was_ready_ = rdy;
    if (!rdy) return false;
    // 0.6.8: the game's own nice / bad cycle is turned back at once, every frame - with the old 10 s re-assert the
    // game had time to start its transition (a flash of clear sky about once a minute, abrupt while driving)
    // 0.8.99 (the maintainer: "everything flickers, sound and picture, the trees shake as if at 100x" - for the 135 s of the
    // 0.8.94 walk): a factor written every frame restarts the game's weather each time. Now the game blends on its own
    // (CL_SetTransitionDuration + the mode, at apply) and the factor is left alone meanwhile; only afterwards it is
    // locked (so the game's own cycle cannot start another transition)
    if (holding && !block && connected && now <= lease_until && factor_saved_ && a->CL_GetBadWeatherFactor &&
        now >= fade_start_ + fade_dur_ && a->CL_GetBadWeatherFactor() != fade_to_)
      a->CL_SetBadWeatherFactor(fade_to_);
    if (holding && !block && connected && now <= lease_until && a->CL_GetNextWeatherMode() != cur.mode) {
      a->CL_SetWeatherMode(cur.mode, false);
      last_reassert_ = now;
      ++reasserts;
    }
    if (now - last_maint_ < kMaintainEvery) return false;
    last_maint_ = now;
    const std::string clim = climate_name(a);
    if (clim != climate_) {
      if (!climate_.empty()) note("climate " + climate_ + " -> " + clim);
      climate_ = clim;
    }
    if (holding) {
      const char* why = block ? block : !connected ? "disconnect" : now > lease_until ? "lease_expired" : nullptr;
      if (why) {
        const std::string id = req_id;
        stop(a, why, block);
        notice = {id, false, why};
        return true;
      }
      if (cur.has_rain) write_rain(a, clim, cur.rain);      // new sun profile / variation: save it, then write
      if (cur.has_thunder) write_thunder(a, clim, cur.thunder);
      if (fx_.on && cur.mode == 1) write_fx(a, clim, now);
      else restore_fx(a, clim);
      if (a->CL_GetNextWeatherMode() != cur.mode && now - last_reassert_ >= kReassertEvery) {
        a->CL_SetWeatherMode(cur.mode, false);                // the game's own cycle tried to change it: hold it
        last_reassert_ = now;
        ++reasserts;
      }
    } else if (!block) {
      restore_rain(a, clim);                                  // values left in a climate we came back to
      restore_thunder(a, clim);
    }
    return false;
  }

  // SPF's world-reload callback: the saved slots belong to the old world - dropped, never written back.
  bool world_reload(Result& notice) {
    if (!rain_.empty() || thunder_saved_)
      note("world reload: " + std::to_string(restore_pending()) + " saved values dropped, not restored over another world");
    rain_.clear(); thunder_saved_ = false; climate_.clear(); factor_saved_ = false; fade_dur_ = 0; fxs_.clear();
    if (!holding) return false;
    holding = false; owner.clear();
    notice = {req_id, false, "world_reload"};
    return true;
  }

  // 0.7.1: the storm look, applied (smoothly) while we hold a bad sky
  void set_fx(const Fx& f) { fx_ = f; if (!f.on) note("storm look off"); else note("storm look on"); }

  size_t restore_pending() const { return rain_.size() + (thunder_saved_ ? 1 : 0); }
  double lease_left(double now) const { return holding && lease_until > now ? lease_until - now : 0.0; }

 private:
  struct Key {
    std::string climate; uint64_t profile, var;
    bool operator<(const Key& o) const {
      if (climate != o.climate) return climate < o.climate;
      if (profile != o.profile) return profile < o.profile;
      return var < o.var;
    }
  };
  struct Saved { float original, written; };
  std::map<Key, Saved> rain_;               // bad-container slots we changed
  bool thunder_saved_ = false;
  bool factor_saved_ = false;                 // 0.6.9: the game's bad-weather factor before we locked it
  float factor_orig_ = 0.07f;

  // The game's nice / bad cycle follows its bad-weather factor: 0 = always nice, 1 = always bad (SPF docs). Held
  // weather = the factor of our sky, so the game never starts a transition of its own; the original comes back
  // when we let go.
  float fade_from_ = 0, fade_to_ = 0;           // 0.8.94: the bad-weather factor walking from -> to
  double fade_start_ = 0, fade_dur_ = 0;
  float fade_at(double now) const {
    if (fade_dur_ <= 0 || now >= fade_start_ + fade_dur_) return fade_to_;
    const double x = (now - fade_start_) / fade_dur_, s = x * x * (3 - 2 * x);   // eased: slow in, slow out
    return static_cast<float>(fade_from_ + (fade_to_ - fade_from_) * s);
  }
  void lock_cycle(const SPF_Climate_API* a, int mode, double now = 0, double dur_s = 0) {
    if (!a->CL_SetBadWeatherFactor || !a->CL_GetBadWeatherFactor) return;
    if (!factor_saved_) { factor_orig_ = a->CL_GetBadWeatherFactor(); factor_saved_ = true;
                          note("bad-weather factor saved: " + std::to_string(factor_orig_)); }
    const float target = mode ? 1.0f : 0.0f;
    if (target == fade_to_ && fade_dur_ > 0) return;            // already blending there: leave it
    fade_from_ = a->CL_GetBadWeatherFactor();
    fade_to_ = target; fade_start_ = now; fade_dur_ = dur_s > 0 ? dur_s + 15.0 : 0;   // the game's blend + a margin
    if (fade_dur_ <= 0) a->CL_SetBadWeatherFactor(target);
    else note("the game blends " + std::to_string(fade_from_) + " -> " + std::to_string(target) + " in about " +
              std::to_string((int)dur_s) + " s (the factor left alone until then)");
  }
  void unlock_cycle(const SPF_Climate_API* a) {
    if (!factor_saved_ || !a->CL_SetBadWeatherFactor) return;
    // the factor also sets the mode; give the sky we hold back to the game's own cycle without a jump
    const int mode = a->CL_GetNextWeatherMode();
    a->CL_SetBadWeatherFactor(factor_orig_);
    if (a->CL_GetNextWeatherMode() != mode) a->CL_SetWeatherMode(mode, false);
    factor_saved_ = false; fade_dur_ = 0;
    note("bad-weather factor restored: " + std::to_string(factor_orig_));
  }
  std::string thunder_climate_;
  float thunder_orig_ = 0, thunder_written_ = 0;
  std::string climate_;
  bool was_ready_ = false;
  double last_reassert_ = -1e9, last_maint_ = -1e9;

  void note(const std::string& s) { if (log.size() < 64) log.push_back(s); }

  void stop(const SPF_Climate_API* a, const std::string& reason, const char* block) {
    if (holding) note("release " + req_id + ": " + reason);
    holding = false; owner.clear();
    if (block) {                                              // multiplayer: no write of any kind
      if (restore_pending()) note("multiplayer: " + std::to_string(restore_pending()) + " saved values dropped");
      rain_.clear(); thunder_saved_ = false; factor_saved_ = false; fade_dur_ = 0; fxs_.clear();
      return;
    }
    if (!ready(a)) return;
    const std::string clim = climate_name(a);
    restore_rain(a, clim);
    restore_thunder(a, clim);
    restore_fx(a, clim);
    unlock_cycle(a);
    // The mode is not forced back: the game's own nice / bad cycle takes over again from here.
  }

  void write_rain(const SPF_Climate_API* a, const std::string& clim, float value) {
    if (!has_rain(a)) return;
    const int32_t count = a->CL_GetSunProfileCount(true);
    std::set<int32_t> idx = {a->CL_GetActiveSunProfileIndex(), a->CL_GetNextSunProfileIndex()};
    for (int32_t k : idx) {
      if (k < 0 || k >= count) continue;
      SPF_Climate_ProfileRef p{static_cast<uint64_t>(k), true};
      uint64_t n = a->GetRainIntensityCount(p);
      if (n > kMaxVariations) n = kMaxVariations;
      for (uint64_t v = 0; v < n; ++v) {
        Key key{clim, p.index, v};
        const float now_v = a->GetRainIntensityByIndex(p, v);
        auto it = rain_.find(key);
        if (it == rain_.end()) rain_[key] = {now_v, value};
        else if (std::fabs(now_v - it->second.written) > 1e-4f) it->second.original = now_v;   // the game reloaded it
        rain_[key].written = value;
        if (std::fabs(now_v - value) > 1e-6f) a->SetRainIntensityByIndex(p, v, value);
      }
    }
  }

  void restore_rain(const SPF_Climate_API* a, const std::string& clim) {
    if (!has_rain(a)) return;
    for (auto it = rain_.begin(); it != rain_.end();) {
      if (it->first.climate != clim) { ++it; continue; }     // another climate: put back when it is current again
      SPF_Climate_ProfileRef p{it->first.profile, true};
      const float now_v = a->GetRainIntensityByIndex(p, it->first.var);
      if (std::fabs(now_v - it->second.written) <= 1e-4f) a->SetRainIntensityByIndex(p, it->first.var, it->second.original);
      else ++skipped_restores;                                // changed since: not ours any more
      it = rain_.erase(it);
    }
  }

  void write_thunder(const SPF_Climate_API* a, const std::string& clim, float value) {
    if (!has_thunder(a)) return;
    const float now_v = a->CL_GetThunderstormProbability();
    if (!thunder_saved_ || thunder_climate_ != clim) {
      if (thunder_saved_ && thunder_climate_ != clim) note("thunder: climate changed, old value not restored");
      thunder_saved_ = true; thunder_climate_ = clim; thunder_orig_ = now_v;
    } else if (std::fabs(now_v - thunder_written_) > 1e-4f) {
      thunder_orig_ = now_v;
    }
    thunder_written_ = value;
    if (std::fabs(now_v - value) > 1e-6f) a->CL_SetThunderstormProbability(value);
  }

  Fx fx_;
  std::map<std::pair<int, Key>, Saved> fxs_;   // storm-look slots we changed (attr, slot) -> original / written
  double fx_last_ = -1;

  struct FxAttr {
    int id;
    SPF_CL_Profile_GetCount_t count;
    SPF_CL_Profile_GetFloatByIndex_t get;
    SPF_CL_Profile_SetFloatByIndex_t set;
    float tau;                                  // seconds: REQ_029 ramps (wetness 180, lightning 60, the rest 300)
  };
  std::vector<FxAttr> fx_attrs(const SPF_Climate_API* a) const {
    return {{0, a->GetRainMaxWetnessCount, a->GetRainMaxWetnessByIndex, a->SetRainMaxWetnessByIndex, 180},
            {1, a->GetFogDensityCount, a->GetFogDensityByIndex, a->SetFogDensityByIndex, 300},
            {2, a->GetFogOffsetCount, a->GetFogOffsetByIndex, a->SetFogOffsetByIndex, 300},
            {3, a->GetSunOpacityCount, a->GetSunOpacityByIndex, a->SetSunOpacityByIndex, 300},
            {4, a->GetSunShadowStrengthCount, a->GetSunShadowStrengthByIndex, a->SetSunShadowStrengthByIndex, 300},
            {5, a->GetColorSaturationCount, a->GetColorSaturationByIndex, a->SetColorSaturationByIndex, 300},
            {6, a->GetRainAdditionalAmbientCount, a->GetRainAdditionalAmbientByIndex,
             a->SetRainAdditionalAmbientByIndex, 300},
            {7, a->GetLightningIntensityCount, a->GetLightningIntensityByIndex, a->SetLightningIntensityByIndex, 60}};
  }
  float fx_target(int id, float b) const {
    switch (id) {
      case 0: return fx_.wet < 0 ? b : fx_.wet;
      case 1: {
        if (fx_.fogabs >= 0) return fx_.fogabs;
        float v = (b > 0.0009f ? b : 0.0009f) * fx_.fogk; v = v < fx_.fogcap ? v : fx_.fogcap; return v > b ? v : b; }
      case 2: return b * fx_.fogoff;
      case 3: return b * fx_.sun;
      case 4: return b * fx_.shadow;
      case 5: return b * fx_.sat;
      case 6: return b * fx_.amb;
      default: return fx_.light < 0 ? b : fx_.light;
    }
  }
  void write_fx(const SPF_Climate_API* a, const std::string& clim, double now) {
    if (!a->CL_GetActiveSunProfileIndex || !a->CL_GetNextSunProfileIndex || !a->CL_GetSunProfileCount) return;
    double dt = fx_last_ < 0 ? 1.0 : now - fx_last_;
    fx_last_ = now;
    if (dt < 0) dt = 0;
    if (dt > 5) dt = 5;
    // 0.8.5: the profiles of the weather the game shows now (bad as before, or NICE - fog without rain), and of the
    // next one while it changes; nice slots are kept apart in the saved map (profile | 1 << 32)
    std::set<bool> sets = {true};
    if (a->CL_GetWeatherMode) {
      sets = {a->CL_GetWeatherMode() != 0};
      if (a->CL_GetNextWeatherMode) sets.insert(a->CL_GetNextWeatherMode() != 0);
    }
    std::set<int32_t> idx = {a->CL_GetActiveSunProfileIndex(), a->CL_GetNextSunProfileIndex()};
    for (const FxAttr& at : fx_attrs(a)) {
      if (!at.count || !at.get || !at.set) continue;
      const float alpha = 1.0f - static_cast<float>(std::exp(-dt / at.tau));
      for (bool bad : sets)
      for (int32_t k : idx) {
        const int32_t count = a->CL_GetSunProfileCount(bad);
        if (k < 0 || k >= count) continue;
        SPF_Climate_ProfileRef p{static_cast<uint64_t>(k), bad};
        uint64_t n = at.count(p);
        if (n > kMaxVariations) n = kMaxVariations;
        for (uint64_t v = 0; v < n; ++v) {
          const auto key = std::make_pair(at.id, Key{clim, p.index | (bad ? 0ull : (1ull << 32)), v});
          const float now_v = at.get(p, v);
          if (!std::isfinite(now_v)) continue;
          auto it = fxs_.find(key);
          if (it == fxs_.end()) it = fxs_.emplace(key, Saved{now_v, now_v}).first;
          else if (std::fabs(now_v - it->second.written) > 1e-4f) it->second = Saved{now_v, now_v};  // the game reloaded it
          const float target = fx_target(at.id, it->second.original);
          const float w = it->second.written + (target - it->second.written) * alpha;
          if (std::fabs(w - now_v) > 1e-6f) at.set(p, v, w);
          it->second.written = w;
        }
      }
    }
  }
  void restore_fx(const SPF_Climate_API* a, const std::string& clim) {
    fx_last_ = -1;
    if (fxs_.empty()) return;
    const std::vector<FxAttr> attrs = fx_attrs(a);
    for (auto it = fxs_.begin(); it != fxs_.end();) {
      if (it->first.second.climate != clim) { ++it; continue; }
      const FxAttr& at = attrs[static_cast<size_t>(it->first.first)];
      if (at.get && at.set) {
        const uint64_t pk = it->first.second.profile;
        SPF_Climate_ProfileRef p{pk & 0xFFFFFFFFull, (pk >> 32) == 0};
        const float now_v = at.get(p, it->first.second.var);
        if (std::fabs(now_v - it->second.written) <= 1e-4f) at.set(p, it->first.second.var, it->second.original);
        else ++skipped_restores;
      }
      it = fxs_.erase(it);
    }
  }

  void restore_thunder(const SPF_Climate_API* a, const std::string& clim) {
    if (!thunder_saved_ || thunder_climate_ != clim || !has_thunder(a)) return;
    if (std::fabs(a->CL_GetThunderstormProbability() - thunder_written_) <= 1e-4f)
      a->CL_SetThunderstormProbability(thunder_orig_);
    else
      ++skipped_restores;
    thunder_saved_ = false;
  }
};

}  // namespace wx
