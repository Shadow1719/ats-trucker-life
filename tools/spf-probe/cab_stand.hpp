// 2026-11-10 (refactor, cut out of probe_plugin.cpp at this exact place - included there, inside its anonymous
// namespace, so nothing changes): standing / walking in the cab (CAB stand / sit), the seat seen while driving, the
// free head turn, and the cab's camera poses (CABPOSE: the couch, the bunk).

// 0.9.9 (the maintainer 2026-10-30: "look at the passenger door / the cab: [F] Get up"): standing and walking IN the cab, ours,
// no other walker. The interior camera's seat position (SPF Cam_SetInteriorSeatPos) is moved: up by <dy> to stand,
// then W A S D (the app's "WALK keys" bits) along where the head looks (Cam_GetInteriorHeadRot), inside the cab's
// floor box (x right, z back, metres from the seat; the app sends it from the cab's kitchen points). The head may turn
// all round while standing (rotation limits widened, the game's put back after). Only the seat value is written,
// single player only; it ends - the seat put back - with "CAB sit", the truck moving, the parking brake off, or
// another camera (getting out: the walk-around's own switch).
//   CAB stand <x0> <x1> <z0> <z1> <dy> <speed m/s>    CAB sit
// Events: "cab_state" {"state":"standing"|"seated","reason":...}
struct CabStand {
  int phase = 0;                                   // 0 seated, 1 standing
  float sx = 0, sy = 0, sz = 0;                    // the game's seat position before
  float lim[4] = {0, 0, 0, 0}; bool have_lim = false;
  float ox = 0, oz = 0;                            // where we are, from the seat
  float cx = 0, cy = 0, cz = 0;                    // 0.9.14: the correction against the game's own head moves
  double t_log = 0;
  float x0 = -0.3f, x1 = 1.4f, z0 = -0.2f, z1 = 0.8f, dy = 0.35f, speed = 1.0f;
  float am = -1;                                   // 0.9.13: g_cam_auto_move_interior_mult before (-1 = left alone)
  double t_last = 0;
};
CabStand g_cab;
std::mutex g_cab_mutex;
bool g_cab_want_stand = false, g_cab_want_sit = false;
CabStand g_cab_cfg;

void cab_event(const char* state, const std::string& why) {
  snapshot_and_queue("cab_state", std::string("{\"state\":\"") + state + "\",\"reason\":\"" + esc(why.c_str()) + "\"}");
  log_line("cab", std::string(state) + (why.empty() ? "" : " - " + why));
}

void handle_cab(const std::string& line) {        // network thread
  std::lock_guard<std::mutex> lk(g_cab_mutex);
  if (line == "CAB sit") { g_cab_want_sit = true; return; }
  std::istringstream r(line.substr(10));          // "CAB stand "
  CabStand c;
  if (!(r >> c.x0 >> c.x1 >> c.z0 >> c.z1 >> c.dy >> c.speed) || !std::isfinite(c.x0) || !std::isfinite(c.x1) ||
      !std::isfinite(c.z0) || !std::isfinite(c.z1) || !std::isfinite(c.dy) || !std::isfinite(c.speed) ||
      c.x0 > 0.05f || c.x1 < -0.05f || c.z0 > 0.05f || c.z1 < -0.05f || c.x1 - c.x0 > 4 || c.z1 - c.z0 > 4 ||
      c.dy < 0 || c.dy > 0.8f || c.speed < 0.2f || c.speed > 3) {
    log_line("cmd", "cab stand ignored: " + line.substr(0, 60));
    return;
  }
  if (!(r >> c.am) || !std::isfinite(c.am) || c.am < 0 || c.am > 10) c.am = -1;   // optional 7th
  g_cab_cfg = c;
  g_cab_want_stand = true;
}

// 2026-11-09 (the maintainer: after the couch, "get in" sat him on the couch and each time "si mai in spate"): a stand or a pose
// took the seat as it was at that moment - MotionCab's walk or an earlier pose not back yet - and later put the seat back
// THERE. The seat is now the one seen while driving (nobody walks in a moving cab); 25 cm off it = not the seat.
std::atomic<bool> g_look_free{false};
struct SeatHome { bool have = false; float x = 0, y = 0, z = 0; };
SeatHome g_seat_home;
void seat_home_tick() {                            // game thread
  float speed = 0;
  { std::lock_guard<std::mutex> lk(g_state_mutex); speed = (float)g_state.truck_data.speed; }
  if (std::fabs(speed) < 3.0f || g_cab.phase || !g_cam || !g_cam->Cam_GetInteriorSeatPos) return;
  float x = 0, y = 0, z = 0;
  if (!g_cam->Cam_GetInteriorSeatPos(&x, &y, &z) || !std::isfinite(x) || !std::isfinite(y) || !std::isfinite(z)) return;
  if (!g_seat_home.have) log_line("cab", "seat while driving (" + std::to_string(x) + "," + std::to_string(y) + "," + std::to_string(z) + ")");
  g_seat_home = {true, x, y, z};
}
void seat_home_use(float* x, float* y, float* z, const char* what) {
  if (!g_seat_home.have) return;
  const float d = std::sqrt((*x - g_seat_home.x) * (*x - g_seat_home.x) + (*y - g_seat_home.y) * (*y - g_seat_home.y) +
                            (*z - g_seat_home.z) * (*z - g_seat_home.z));
  if (d > 0.25f) {
    log_line("cab", std::string(what) + ": the seat read " + std::to_string(d).substr(0, 4) + " m off the driving seat - the driving seat kept");
    *x = g_seat_home.x; *y = g_seat_home.y; *z = g_seat_home.z;
  }
}

void cab_sit(const std::string& why) {             // game thread
  if (g_cab.phase != 1) return;
  if (g_cam && g_cam->Cam_SetInteriorSeatPos) g_cam->Cam_SetInteriorSeatPos(g_cab.sx, g_cab.sy, g_cab.sz);
  if (g_cab.have_lim && g_cam && g_cam->Cam_SetInteriorRotationLimits)
    g_cam->Cam_SetInteriorRotationLimits(g_cab.lim[0], g_cab.lim[1], g_cab.lim[2], g_cab.lim[3]);
  if (g_cab.am >= 0 && g_console && g_console->GCon_ExecuteCommand) {
    std::ostringstream c; c << "g_cam_auto_move_interior_mult " << g_cab.am;
    g_console->GCon_ExecuteCommand(c.str().c_str());
    log_line("cab", "the game's own head movement back: " + c.str());
  }
  g_cab.phase = 0;
  cab_event("seated", why);
}

void cab_tick() {                                   // game thread, every frame
  if (g_look_free.load() && g_cam && g_cam->Cam_GetInteriorHeadRot && g_cam->Cam_SetInteriorHeadRot) {
    float hy = 0, hp = 0;                              // radians; the limits (200 degrees) are never reached
    if (g_cam->Cam_GetInteriorHeadRot(&hy, &hp) && std::isfinite(hy) && std::fabs(hy) > 3.14159265f)
      g_cam->Cam_SetInteriorHeadRot(hy - std::copysign(6.2831853f, hy), hp);
  }
  seat_home_tick();
  bool want_stand = false, want_sit = false; CabStand cfg;
  { std::lock_guard<std::mutex> lk(g_cab_mutex);
    want_stand = g_cab_want_stand; want_sit = g_cab_want_sit; cfg = g_cab_cfg;
    g_cab_want_stand = g_cab_want_sit = false; }
  if (!g_cam || !g_cam->Cam_GetInteriorSeatPos || !g_cam->Cam_SetInteriorSeatPos || !g_cam->Cam_GetCurrentCamera) {
    if (want_stand) cab_event("refused", "no seat control in this SPF");
    return;
  }
  float speed = 0; bool brake = false;
  { std::lock_guard<std::mutex> lk(g_state_mutex); speed = g_state.truck_data.speed; brake = g_state.truck_data.parking_brake; }
  SPF_CameraType ct = SPF_CAMERA_INTERIOR;
  const bool have_ct = g_cam->Cam_GetCurrentCamera(&ct);
  if (want_sit) { cab_sit("sat down"); return; }
  if (want_stand && g_cab.phase == 0) {
    if (!writes_allowed()) { cab_event("refused", "multiplayer"); return; }
    if (std::fabs(speed) > 0.5f) { cab_event("refused", "the truck moves"); return; }
    if (!brake) { cab_event("refused", "set the parking brake"); return; }
    if (!have_ct || ct != SPF_CAMERA_INTERIOR) { cab_event("refused", "not in the cab view"); return; }
    float x = 0, y = 0, z = 0;
    if (!g_cam->Cam_GetInteriorSeatPos(&x, &y, &z) || !std::isfinite(x) || !std::isfinite(y) || !std::isfinite(z)) {
      cab_event("refused", "the seat is not readable"); return;
    }
    const float x0 = cfg.x0, x1 = cfg.x1, z0 = cfg.z0, z1 = cfg.z1, dy = cfg.dy, sp = cfg.speed;
    seat_home_use(&x, &y, &z, "stand");
    g_cab = CabStand{};
    g_cab.x0 = x0; g_cab.x1 = x1; g_cab.z0 = z0; g_cab.z1 = z1; g_cab.dy = dy; g_cab.speed = sp;
    g_cab.sx = x; g_cab.sy = y; g_cab.sz = z;
    if (g_cam->Cam_GetInteriorRotationLimits && g_cam->Cam_SetInteriorRotationLimits &&
        g_cam->Cam_GetInteriorRotationLimits(&g_cab.lim[0], &g_cab.lim[1], &g_cab.lim[2], &g_cab.lim[3])) {
      g_cab.have_lim = true;
      // the unit is not documented: radians if they look like radians, else degrees - all round, the pitch kept
      const bool rad = std::fabs(g_cab.lim[0]) < 7 && std::fabs(g_cab.lim[1]) < 7;
      const float all = rad ? 3.1f : 178.0f;
      auto wide = [&](float v) { return std::fabs(v) >= all ? v : std::copysign(all, v == 0 ? 1.0f : v); };
      g_cam->Cam_SetInteriorRotationLimits(wide(g_cab.lim[0]), wide(g_cab.lim[1]), g_cab.lim[2], g_cab.lim[3]);
    }
    g_cab.am = cfg.am;
    if (g_cab.am >= 0 && g_console && g_console->GCon_ExecuteCommand) {
      g_console->GCon_ExecuteCommand("g_cam_auto_move_interior_mult 0");
      log_line("cab", "the game's own head movement off while standing (was " + std::to_string(g_cab.am) + ")");
    }
    g_cab.ox = (std::max)(x0, (std::min)(x1, 0.35f));       // out of the seat, toward the aisle
    g_cab.oz = (std::max)(z0, (std::min)(z1, 0.10f));
    g_cab.phase = 1; g_cab.t_last = mono_s();
    g_cam->Cam_SetInteriorSeatPos(x + g_cab.ox, y + dy, z + g_cab.oz);
    std::ostringstream o; o.setf(std::ios::fixed); o.precision(3);
    o << "seat (" << x << "," << y << "," << z << ") limits " << (g_cab.have_lim ? "" : "? ") << "(" << g_cab.lim[0] << ","
      << g_cab.lim[1] << "," << g_cab.lim[2] << "," << g_cab.lim[3] << ") box x " << x0 << ".." << x1 << " z " << z0 << ".." << z1;
    log_line("cab", o.str());
    cab_event("standing", "");
    return;
  }
  if (g_cab.phase != 1) return;
  if (!writes_allowed()) { cab_sit("multiplayer"); return; }
  if (std::fabs(speed) > 0.5f) { cab_sit("the truck moved"); return; }
  if (!brake) { cab_sit("parking brake released"); return; }
  if (!have_ct || ct != SPF_CAMERA_INTERIOR) { cab_sit("another camera"); return; }
  const double now = mono_s(), dt = (std::min)(0.1, now - g_cab.t_last);
  g_cab.t_last = now;
  const int k = g_walk_keys.load();
  double fwd = ((k & 1) ? 1 : 0) - ((k & 2) ? 1 : 0), side = ((k & 8) ? 1 : 0) - ((k & 4) ? 1 : 0);
  if (fwd != 0 || side != 0) {
    float yaw = 0, pitch = 0;
    if (!g_cam->Cam_GetInteriorHeadRot || !g_cam->Cam_GetInteriorHeadRot(&yaw, &pitch) || !std::isfinite(yaw)) yaw = 0;
    float ys = 1.0f;
    { std::lock_guard<std::mutex> lk(g_kit_mutex); ys = g_kit.yaw_sign; }   // the yaw's sense, as the kitchen's
    const double y = ys * yaw;                   // +yaw turns left; forward = -z at 0
    const double fx = -std::sin(y), fz = -std::cos(y), rx = std::cos(y), rz = -std::sin(y);
    const double n = std::hypot(fwd, side);
    const double v = g_cab.speed * ((k & 16) ? 1.6 : 1.0) * dt / n;
    g_cab.ox = (float)(std::max)((double)g_cab.x0, (std::min)((double)g_cab.x1, g_cab.ox + (fx * fwd + rx * side) * v));
    g_cab.oz = (float)(std::max)((double)g_cab.z0, (std::min)((double)g_cab.z1, g_cab.oz + (fz * fwd + rz * side) * v));
  }
  // 0.9.14 (the maintainer: "the camera moves the same in the cab" - after the head-movement switch): the game still moves the
  // eye away from the seat point when you look aside / down (its neck and the shoulder check toward a window), which
  // standing is a swing and a slide. Measured: where the eye really is (the camera, in the head's space - seated it
  // equals the seat point) against where we put it; the difference is taken back, a little each frame.
  const float tx = g_cab.sx + g_cab.ox, ty = g_cab.sy + g_cab.dy, tz = g_cab.sz + g_cab.oz;
  {
    SPF_DPlacement tp{}; SPF_TruckConstants tc{}; bool have_tc = false;
    { std::lock_guard<std::mutex> lk(g_state_mutex); tp = g_state.truck_data.world_placement; tc = g_state.truck; have_tc = g_state.have_truck; }
    float wx = 0, wy = 0, wz = 0;
    if (have_tc && g_cam->Cam_GetCameraWorldCoordinates && g_cam->Cam_GetCameraWorldCoordinates(&wx, &wy, &wz)) {
      const walk::V3 l = walk::to_local({tp.position.x, tp.position.y, tp.position.z}, tp.orientation.heading, {wx, wy, wz});
      const double ex = l.x - (tc.cabin_position.x + tc.head_position.x), ey = l.y - (tc.cabin_position.y + tc.head_position.y),
                   ez = l.z - (tc.cabin_position.z + tc.head_position.z);
      const double k = (std::min)(1.0, dt * 8.0);
      auto step = [&](float& c, double target, double eye) {
        const double err = target - eye;
        (void)err; (void)k; c = 0;                        // 0.9.15: off (see above) - measured only
      };
      step(g_cab.cx, tx, ex); step(g_cab.cy, ty, ey); step(g_cab.cz, tz, ez);
      if (now - g_cab.t_log > 2.0) {
        g_cab.t_log = now;
        std::ostringstream o; o.setf(std::ios::fixed); o.precision(2);
        o << "standing: target (" << tx << "," << ty << "," << tz << ") eye (" << ex << "," << ey << "," << ez << ") correction ("
          << g_cab.cx << "," << g_cab.cy << "," << g_cab.cz << ")";
        log_line("cab", o.str());
      }
    }
  }
  g_cam->Cam_SetInteriorSeatPos(tx + g_cab.cx, ty + g_cab.cy, tz + g_cab.cz);
}

// 0.9.46 (the maintainer: "camera animations and presets: sit - on the couch; sleep - up into the top bunk; small things that
// make it all fluid and natural"): the interior camera's seat point (the eye) travels through keyframes - offsets from
// the driver's seat, the cab kitchen's axes (x right, y up, z back, metres; yaw radians, + to the left as the kitchen's
// sign, pitch + up) - eased, the head turned along; then it holds there (the head free again) until "CABPOSE back".
//   CABPOSE go <secs><TAB>x y z yaw pitch<TAB>...      CABPOSE back <secs>
// Single player, stopped, parking brake on, the cab view; our standing (CAB stand) hands its spot over. Events:
// "cab_state" {"state":"posed"} at the end of a go, {"state":"seated"} after back.
struct CabPose {
  int phase = 0;                                   // 0 off, 1 going, 2 holding, 3 going back
  float sx = 0, sy = 0, sz = 0;                    // the game's seat point
  float lim[4] = {0, 0, 0, 0}; bool have_lim = false;
  std::vector<std::array<float, 5>> keys;          // [0] = where it starts
  double t0 = 0, dur = 1;
};
CabPose g_pose;
std::mutex g_pose_mutex;
std::string g_pose_cmd;                            // network thread -> game thread

void handle_cabpose(const std::string& line) {     // network thread
  std::lock_guard<std::mutex> lk(g_pose_mutex);
  g_pose_cmd = line.substr(8);                     // "CABPOSE "
}

void pose_restore(const char* why) {               // game thread: the seat and the limits back
  if (!g_pose.phase) return;
  if (g_cam && g_cam->Cam_SetInteriorSeatPos) g_cam->Cam_SetInteriorSeatPos(g_pose.sx, g_pose.sy, g_pose.sz);
  if (g_pose.have_lim && g_cam && g_cam->Cam_SetInteriorRotationLimits)
    g_cam->Cam_SetInteriorRotationLimits(g_pose.lim[0], g_pose.lim[1], g_pose.lim[2], g_pose.lim[3]);
  g_pose.phase = 0;
  cab_event("seated", why);
}

void pose_tick() {                                 // game thread, every frame
  std::string cmd;
  { std::lock_guard<std::mutex> lk(g_pose_mutex); cmd.swap(g_pose_cmd); }
  float speed = 0; bool brake = false;
  { std::lock_guard<std::mutex> lk(g_state_mutex); speed = (float)g_state.truck_data.speed; brake = g_state.truck_data.parking_brake; }
  SPF_CameraType ct = SPF_CAMERA_INTERIOR;
  const bool cab_view = g_cam && g_cam->Cam_GetCurrentCamera && g_cam->Cam_GetCurrentCamera(&ct) && ct == SPF_CAMERA_INTERIOR;
  float ys = 1.0f;
  { std::lock_guard<std::mutex> lk(g_kit_mutex); ys = g_kit.yaw_sign; }
  const double now = mono_s();
  auto offset_now = [&](float* o) {
    float x = 0, y = 0, z = 0;
    if (g_cam && g_cam->Cam_GetInteriorSeatPos && g_cam->Cam_GetInteriorSeatPos(&x, &y, &z)) {
      o[0] = x - g_pose.sx; o[1] = y - g_pose.sy; o[2] = z - g_pose.sz;
    }
    float hy = 0, hp = 0;
    if (g_cam && g_cam->Cam_GetInteriorHeadRot && g_cam->Cam_GetInteriorHeadRot(&hy, &hp)) { o[3] = ys * hy; o[4] = hp; }
  };
  if (!cmd.empty()) {
    std::istringstream r(cmd);
    std::string what; double secs = 1;
    r >> what >> secs;
    secs = (std::max)(0.2, (std::min)(6.0, std::isfinite(secs) ? secs : 1.0));
    if (what == "go") {
      if (!writes_allowed() || std::fabs(speed) > 0.5f || !brake || !cab_view || !g_cam->Cam_SetInteriorSeatPos) {
        cab_event("refused", "a pose needs the cab view, stopped, the parking brake on (single player)");
        return;
      }
      if (!g_pose.phase) {
        if (g_cab.phase == 1) {                        // our standing hands its spot over
          g_pose.sx = g_cab.sx; g_pose.sy = g_cab.sy; g_pose.sz = g_cab.sz;
          g_pose.have_lim = g_cab.have_lim; std::copy(g_cab.lim, g_cab.lim + 4, g_pose.lim);
          g_cab.phase = 0;
        } else {
          if (!g_cam->Cam_GetInteriorSeatPos(&g_pose.sx, &g_pose.sy, &g_pose.sz)) { cab_event("refused", "the seat is not readable"); return; }
          seat_home_use(&g_pose.sx, &g_pose.sy, &g_pose.sz, "pose");
          g_pose.have_lim = g_cam->Cam_GetInteriorRotationLimits && g_cam->Cam_SetInteriorRotationLimits &&
                            g_cam->Cam_GetInteriorRotationLimits(&g_pose.lim[0], &g_pose.lim[1], &g_pose.lim[2], &g_pose.lim[3]);
          if (g_pose.have_lim) {
            const bool rad = std::fabs(g_pose.lim[0]) < 7 && std::fabs(g_pose.lim[1]) < 7;
            const float all = rad ? 3.1f : 178.0f;
            auto wide = [&](float v) { return std::fabs(v) >= all ? v : std::copysign(all, v == 0 ? 1.0f : v); };
            g_cam->Cam_SetInteriorRotationLimits(wide(g_pose.lim[0]), wide(g_pose.lim[1]), g_pose.lim[2], g_pose.lim[3]);
          }
        }
      }
      std::array<float, 5> start{0, 0, 0, 0, 0};
      offset_now(start.data());
      g_pose.keys.assign(1, start);
      std::string rest;
      std::getline(r, rest);
      for (const auto& kf : split(rest, '\t')) {
        std::istringstream k(kf);
        std::array<float, 5> v{};
        if (k >> v[0] >> v[1] >> v[2] >> v[3] >> v[4] && std::all_of(v.begin(), v.end(), [](float f) { return std::isfinite(f); }) &&
            std::fabs(v[0]) < 3 && std::fabs(v[1]) < 2 && std::fabs(v[2]) < 3.5f)
          g_pose.keys.push_back(v);
      }
      if (g_pose.keys.size() < 2) { log_line("cab", "pose ignored: no keyframe"); return; }
      g_pose.t0 = now; g_pose.dur = secs; g_pose.phase = 1;
      log_line("cab", "pose: going, " + std::to_string(g_pose.keys.size() - 1) + " keyframe(s) in " + std::to_string(secs).substr(0, 4) + " s");
    } else if (what == "back" && g_pose.phase) {
      std::array<float, 5> start{0, 0, 0, 0, 0};
      offset_now(start.data());
      g_pose.keys = {start, {0, 0, 0, 0, 0}};
      g_pose.t0 = now; g_pose.dur = secs; g_pose.phase = 3;
      log_line("cab", "pose: back to the seat");
    }
  }
  if (!g_pose.phase) return;
  if (!writes_allowed()) { pose_restore("multiplayer"); return; }
  if (std::fabs(speed) > 0.5f) { pose_restore("the truck moved"); return; }
  if (!cab_view) { pose_restore("another camera"); return; }
  if (g_pose.phase == 2) {                           // holding: only the seat point, the head is the player's
    const auto& k = g_pose.keys.back();
    g_cam->Cam_SetInteriorSeatPos(g_pose.sx + k[0], g_pose.sy + k[1], g_pose.sz + k[2]);
    return;
  }
  const size_t n = g_pose.keys.size() - 1;
  double u = (now - g_pose.t0) / g_pose.dur;
  if (u >= 1.0) {
    const auto& k = g_pose.keys.back();
    if (g_pose.phase == 3) { pose_restore("back in the seat"); return; }
    g_cam->Cam_SetInteriorSeatPos(g_pose.sx + k[0], g_pose.sy + k[1], g_pose.sz + k[2]);
    if (g_cam->Cam_SetInteriorHeadRot) g_cam->Cam_SetInteriorHeadRot(ys * k[3], k[4]);
    g_pose.phase = 2;
    cab_event("posed", "");
    return;
  }
  const double seg = u * n;
  const size_t i = (std::min)(n - 1, (size_t)seg);
  double f = seg - (double)i;
  f = f * f * (3 - 2 * f);
  const auto& a0 = g_pose.keys[i]; const auto& a1 = g_pose.keys[i + 1];
  float v[5];
  for (int c = 0; c < 5; ++c) v[c] = (float)(a0[c] + (a1[c] - a0[c]) * f);
  g_cam->Cam_SetInteriorSeatPos(g_pose.sx + v[0], g_pose.sy + v[1], g_pose.sz + v[2]);
  if (g_cam->Cam_SetInteriorHeadRot) g_cam->Cam_SetInteriorHeadRot(ys * v[3], v[4]);
}
