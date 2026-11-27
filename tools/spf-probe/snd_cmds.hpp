// 2026-11-10 (refactor, cut out of probe_plugin.cpp at this exact place - included there, inside its anonymous
// namespace, so nothing changes): the TELEPORT / SPAWN / SND commands, the tyre and hum loops, the sound work and
// the "slept" report.

// 0.7.10: SPAWN [object [params]] - checked here: object vehicle / event (or none = the usage), at most 6 plain words.
void handle_teleport(const std::string& value) {   // 0.9.38: TELEPORT x y z [heading pitch] (game metres, radians)
  std::istringstream r(value);
  std::vector<double> v; double d;
  while (v.size() < 6 && r >> d) v.push_back(d);
  bool ok = v.size() == 3 || v.size() == 5;
  for (double x : v) if (!std::isfinite(x) || std::fabs(x) > 2.0e6) ok = false;
  if (!ok) { log_line("cmd", "teleport ignored: " + value.substr(0, 60)); return; }
  // 0.9.40: "teleport" is a sub-command of the console's "cheat" (amtrucks 1.61.3.18: FUN_1405b5a90 registers
  // get_job / teleport / explore ... next to the "cheat" name); a bare "teleport" = "unknown command" (in game 11-01).
  char b[160];
  if (v.size() == 3) std::snprintf(b, sizeof(b), "cheat teleport %.2f;%.2f;%.2f", v[0], v[1], v[2]);
  else std::snprintf(b, sizeof(b), "cheat teleport %.2f;%.2f;%.2f;%.4f;%.4f", v[0], v[1], v[2], v[3], v[4]);
  std::lock_guard<std::mutex> lk(g_cmd_mutex);
  g_pending_teleport = b;
}

void handle_spawn(const std::string& value) {
  std::istringstream r(value);
  std::vector<std::string> w; std::string t;
  while (r >> t) w.push_back(t);
  bool ok = w.size() <= 7 && (w.empty() || w[0] == "vehicle" || w[0] == "event");
  for (const auto& x : w) {
    if (x.size() > 64) ok = false;
    for (char c : x) if (!(std::isalnum(static_cast<unsigned char>(c)) || c == '_' || c == '.' || c == '-')) ok = false;
  }
  if (!ok) { log_line("cmd", "spawn ignored: " + value.substr(0, 40)); return; }
  std::string args;
  for (const auto& x : w) args += (args.empty() ? "" : " ") + x;
  std::lock_guard<std::mutex> lk(g_cmd_mutex);
  g_pending_spawn = args; g_spawn_queued = true;
}

// 0.7.9: SND - checked here (network thread), run on the game thread.
void handle_snd(const std::string& value) {
  std::istringstream r(value);
  std::string what; r >> what;
  bool ok = what == "info" || what == "params";
  if (what == "watch") { long on = -1; r >> on; ok = !r.fail() && (on == 0 || on == 1); }
  if (what == "beep") { std::string side; r >> side; ok = side == "left" || side == "right" || side == "front" ||
                                                         side == "back" || side == "up"; }
  if (what == "playw" || what == "tyreloopw") {        // 0.9.25: at a wheel
    std::string rest; std::getline(r, rest);
    ok = rest.size() < 460 && (rest.find(" truck ") == 0 || rest.find(" trailer ") == 0);
  }
  if (what == "tyreloop") {                          // 0.9.23: "SND tyreloop off" / "SND tyreloop <x> <y> <z> <vol> <k> <path>"
    std::string rest; std::getline(r, rest);
    ok = rest.find("off") != std::string::npos || rest.size() < 460;
  }
  if (what == "hum") {                               // 0.9.26: "SND hum <name> off" / "SND hum <name> <x> <y> <z> <vol> <path>"
    std::string name, rest; r >> name; std::getline(r, rest);
    ok = !name.empty() && name.size() <= 16 && rest.size() < 460;
    for (char c : name) if (!(std::isalnum(static_cast<unsigned char>(c)) || c == '_')) ok = false;
  }
  if (what == "play") {
    float x, y, z, v; std::string path;
    r >> x >> y >> z >> v; std::getline(r, path);
    while (!path.empty() && path.front() == ' ') path.erase(path.begin());
    std::string low = path; for (auto& c : low) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    auto ends = [&](const char* e) { return low.size() > 4 && low.compare(low.size() - 4, 4, e) == 0; };
    ok = !r.fail() && std::fabs(x) <= 100 && std::fabs(y) <= 100 && std::fabs(z) <= 100 && v >= 0 && v <= 2 &&
         path.size() < 400 && (ends(".wav") || ends(".ogg") || ends(".mp3"));
  }
  if (!ok) { log_line("cmd", "snd ignored: " + value.substr(0, 40)); return; }
  std::lock_guard<std::mutex> lk(g_cmd_mutex);
  if (g_pending_snd.size() < 32) g_pending_snd.push_back(value);
}

// 0.9.23 (the maintainer: "a blowout sound - the pop - and a flat tyre rolling, in a loop; syncing it with the speed will be
// the hard part"): the loop's pitch follows the wheel's turning - k per m/s (the app: 1 / (2 pi r x the recording's
// thumps per second)), its volume rises with the speed and it is silent standing still
struct TyreLoop { bool on = false; float x = 0, y = 0, z = 0, vol = 1, k = 0.06f; std::string path; };
TyreLoop g_tyreloop;
void tyreloop_tick() {                                   // game thread, every frame
  if (!g_tyreloop.on) { if (g_snd.looping("tyre")) g_snd.loop_off("tyre"); return; }
  float speed = 0; bool paused = false;
  { std::lock_guard<std::mutex> lk(g_state_mutex); speed = std::fabs(g_state.truck_data.speed); paused = g_state.paused; }
  const float vol = paused ? 0.0f : g_tyreloop.vol * (std::min)(1.0f, (std::max)(0.0f, (speed - 0.3f) / 2.5f));
  const float pitch = (std::max)(0.25f, (std::min)(3.0f, speed * g_tyreloop.k));
  static std::string last_err;
  const std::string err = g_snd.loop(g_sound, g_tyreloop.path, g_tyreloop.x, g_tyreloop.y, g_tyreloop.z, vol, pitch);
  if (err != last_err) { if (!err.empty()) log_line("snd", "tyre loop: " + err); last_err = err; }
}

// 0.9.26 (the maintainer: "the fridge: the door opening, its hum while the inventory is open, the door closing"): steady loops
// at points of the cab (SND's axes from the head: x right, y up, z forward), by name ("fridge", "microwave") -
// "SND hum <name> <x> <y> <z> <vol> <path>" / "SND hum <name> off"; silent while the game is paused
struct HumLoop { float x = 0, y = 0, z = 0, vol = 1; std::string path; };
std::map<std::string, HumLoop> g_hums;
std::mutex g_hum_mutex;
void hum_tick() {                                        // game thread, every frame
  std::map<std::string, HumLoop> hums;
  { std::lock_guard<std::mutex> lk(g_hum_mutex); hums = g_hums; }
  std::vector<std::string> gone;
  for (const auto& kv : g_snd.loops)
    if (kv.first.rfind("hum:", 0) == 0 && !hums.count(kv.first.substr(4))) gone.push_back(kv.first);
  for (const auto& n : gone) g_snd.loop_off(n);
  if (hums.empty()) return;
  bool paused = false;
  { std::lock_guard<std::mutex> lk(g_state_mutex); paused = g_state.paused; }
  static std::map<std::string, std::string> last_err;
  for (const auto& kv : hums) {
    const HumLoop& h = kv.second;
    // 2026-11-09 (the maintainer: the microwave "se aude si de afara"): the hums sit by the head (head-relative), so on foot
    // outside they followed him; the cab is closed - silent while our walk is out
    const std::string err = g_snd.loop(g_sound, h.path, h.x, h.y, h.z, (paused || walk_active()) ? 0.0f : h.vol, 1.0f, "hum:" + kv.first);
    if (err != last_err[kv.first]) { if (!err.empty()) log_line("snd", "hum " + kv.first + ": " + err); last_err[kv.first] = err; }
  }
}

// 0.9.25: a wheel's place from the driver's head (SND's axes: x right, y up, z forward); false = not known
bool wheel_rel(bool trailer, int wheel, float* x, float* y, float* z) {
  SPF_TruckConstants tc{}; SPF_TrailerConstants rc{}; bool ht = false, hr = false;
  { std::lock_guard<std::mutex> lk(g_state_mutex); tc = g_state.truck; rc = g_state.trl_const; ht = g_state.have_truck; hr = g_state.have_trailer; }
  if (!ht) return false;
  const double hx = tc.cabin_position.x + tc.head_position.x, hy = tc.cabin_position.y + tc.head_position.y,
               hz = tc.cabin_position.z + tc.head_position.z;
  double wx, wy, wz;
  if (!trailer) {
    if (wheel < 0 || (uint32_t)wheel >= tc.wheel_count) return false;
    wx = tc.wheels[wheel].position.x; wy = tc.wheels[wheel].position.y; wz = tc.wheels[wheel].position.z;
  } else {
    if (!hr || wheel < 0 || (uint32_t)wheel >= rc.wheel_count) return false;
    // the trailer's hook sits on the truck's: its wheels, moved by the difference (straight behind - good enough)
    wx = rc.wheels[wheel].position.x; wy = rc.wheels[wheel].position.y;
    wz = rc.wheels[wheel].position.z + (tc.hook_position.z - rc.hook_position.z);
  }
  *x = (float)(wx - hx); *y = (float)(wy - hy); *z = (float)(-(wz - hz));
  return true;
}

void snd_work(const std::string& cmd) {
  std::istringstream r(cmd);
  std::string what; r >> what;
  if (what == "playw" || what == "tyreloopw") {
    std::string unit; int wheel = 0; float vol = 1, k = 0.06f; std::string path;
    r >> unit >> wheel >> vol;
    if (what == "tyreloopw") r >> k;
    std::getline(r, path);
    while (!path.empty() && path.front() == ' ') path.erase(path.begin());
    float x = 0, y = -1.5f, z = 0;
    if (!wheel_rel(unit == "trailer", wheel, &x, &y, &z)) { log_line("snd", what + ": that wheel's place is not known"); }
    if (what == "playw") {
      std::string info;
      const std::string err = g_snd.play(g_sound, path, x, y, z, (std::min)(2.0f, vol), info);
      log_line("snd", "playw " + unit + " " + std::to_string(wheel) + (err.empty() ? " ok: " + info : " failed: " + err));
    } else {
      TyreLoop t; t.x = x; t.y = y; t.z = z; t.vol = vol; t.k = k; t.path = path; t.on = !path.empty();
      g_tyreloop = t;
      log_line("snd", "tyre loop at " + unit + " wheel " + std::to_string(wheel));
    }
    return;
  }
  if (what == "tyreloop") {
    TyreLoop t; std::string rest;
    if (r >> t.x >> t.y >> t.z >> t.vol >> t.k) {
      std::getline(r, t.path);
      while (!t.path.empty() && t.path.front() == ' ') t.path.erase(t.path.begin());
      t.on = !t.path.empty();
    }
    g_tyreloop = t;
    log_line("snd", t.on ? "tyre loop on (" + t.path + ")" : std::string("tyre loop off"));
    return;
  }
  if (what == "hum") {
    std::string name; r >> name;
    HumLoop h; bool on = false;
    if (r >> h.x >> h.y >> h.z >> h.vol) {
      std::getline(r, h.path);
      while (!h.path.empty() && h.path.front() == ' ') h.path.erase(h.path.begin());
      on = !h.path.empty();
    }
    h.vol = (std::max)(0.0f, (std::min)(2.0f, h.vol));
    { std::lock_guard<std::mutex> lk(g_hum_mutex);
      if (on && g_hums.size() < 8) g_hums[name] = h; else g_hums.erase(name); }
    log_line("snd", "hum " + name + (on ? " on (" + h.path + ")" : std::string(" off")));
    return;
  }
  if (what == "info") { log_line("snd", g_snd.dump(g_sound)); log_line("snd", g_snd.params_line(g_sound)); return; }
  if (what == "params") { log_line("snd", g_snd.params_line(g_sound)); return; }
  if (what == "watch") { long on = 0; r >> on; g_snd.watch = on != 0; log_line("snd", std::string("watch ") + (on ? "on" : "off")); return; }
  float x = 0, y = 0, z = 0, v = 0.6f; std::string path;
  if (what == "beep") {
    std::string side; r >> side;
    if (side == "left") x = -1.5f; else if (side == "right") x = 1.5f; else if (side == "front") z = 1.5f;
    else if (side == "back") z = -1.5f; else y = 1.5f;
    path = snd::beep_file();
    if (path.empty()) { log_line("snd", "beep: cannot write probe_beep.wav"); return; }
  } else {
    r >> x >> y >> z >> v; std::getline(r, path);
    while (!path.empty() && path.front() == ' ') path.erase(path.begin());
  }
  std::string info;
  const std::string err = g_snd.play(g_sound, path, x, y, z, v, info);
  log_line("snd", what + (err.empty() ? " ok: " + info : " failed: " + err));
}
// 0.8.63 (the maintainer: "block the map's sleep trigger, use only ours"): after OUR sleep the game's fatigue must restart too. The player finder (read-only until now) already
// holds player.last_sleep_time; "SLEPT" sets it to the game time now - checked first (found, the value sane and not in
// the future), game thread, logged before / after. Nothing else is written.
std::atomic<bool> g_pending_slept{false};
void slept_tick() {
  if (!g_pending_slept.exchange(false)) return;
  // 0.9.60 (the maintainer's crash after every sleep, minidump 2026-11-06): the result is queued AFTER g_pl_mutex is released -
  // building the snapshot calls player_json(), which locks g_pl_mutex again: on the same thread std::mutex threw
  // std::system_error (resource deadlock), out of our frame callback into SPF, which called abort()
  std::string result;
  {
    std::lock_guard<std::mutex> lk(g_pl_mutex);
    const uint32_t now = telemetry_game_time();
    int32_t cur = 0;
    if (!g_player || !g_off_pl[1] || !now || !g_hooks || !g_hooks->Memory_WriteInt32 ||
        !read_mem(g_player + g_off_pl[1], &cur, 4) || cur <= 0 || (uint32_t)cur > now ||
        g_pl_status != "found_bank") {
      // 0.9.16 (the maintainer 2026-10-30: the game crashed right after a sleep on the road - the write went to a player found
      // WITHOUT the bank's confirmation, whose last_sleep_time read 0): only the player the bank confirmed, a value > 0
      log_line("sleep", "game rest timer NOT reset (player not confirmed by the bank, or the value is not sane): " +
                            std::to_string(cur) + " " + g_pl_status);
      result = "{\"ok\":false}";
    } else {
      g_hooks->Memory_WriteInt32(g_player + g_off_pl[1], (int32_t)now);
      int32_t after = 0;
      read_mem(g_player + g_off_pl[1], &after, 4);
      log_line("sleep", "game rest timer: last_sleep_time " + std::to_string(cur) + " -> " + std::to_string(after));
      result = "{\"ok\":" + std::string(after == (int32_t)now ? "true" : "false") + "}";
    }
  }
  snapshot_and_queue("slept", result);
}
