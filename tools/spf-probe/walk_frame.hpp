// 2026-11-10 (refactor, cut out of probe_plugin.cpp at this exact place - included there, inside its anonymous
// namespace, so nothing changes): walk_frame, the walk-around's step every game frame (the door, the climb, the
// keys, the ground and walls, the refuel snap, the hose, the steps, the eye).

void walk_frame() {
  {                                                     // 0.9.73: the game's station marker (foot_fuel.hpp)
    double ff_speed = 0;
    { std::lock_guard<std::mutex> lk(g_state_mutex); if (g_state.have_truck_data) ff_speed = g_state.truck_data.speed; }
    const footfuel::Out zo = footfuel::zone_tick(ff_speed);
    if (!zo.name.empty()) { log_line("foot", zo.name + " " + zo.json); snapshot_and_queue(zo.name.c_str(), zo.json); }
  }
  if (g_walk.phase != 2) {                              // 0.9.62: no eye to place while not walking
    std::lock_guard<std::mutex> lk(g_eye_mu);
    g_eye.valid = false;
    g_woff_have = false;                                // 0.9.63: a new walk measures the origin again
  }
  if (g_walk.phase != 2) { g_door_prompt = 0; shopdoor::g_prompt = -1; }   // 0.9.9: only while walking (0.9.43: + the shop)
  if (g_walk_world_changed.exchange(false)) {
    g_walk_native.invalidate(); g_walk.physical_ground.reset();
    // Do not write to a camera from the previous world. A new WALK start is required.
    g_walk.phase = 0;
    camlock_release();                           // 0.9.5: the game's own camera free again
    { std::lock_guard<std::mutex> lk(g_walk_mutex); g_walk.pending_start = g_walk.pending_stop = false; }
    log_line("walk", "world changed: scene invalidated, walk cancelled; re-find on next start");
  }
  const bool requested = g_walk_physics_requested.load();
  if (requested != g_walk_physics_active) {
    g_walk_physics_active = requested; g_walk_native.invalidate(); g_walk.physical_ground.reset();
    log_line("walk", requested ? "physics ON (experimental): scene discovery pending" : "physics OFF: legacy ground_fix / vehicle boxes");
  }
  bool start = false, stop = false;
  { std::lock_guard<std::mutex> lk(g_walk_mutex);
    start = g_walk.pending_start; stop = g_walk.pending_stop; g_walk.pending_start = g_walk.pending_stop = false; }
  if (!start && g_walk.phase == 0) return;
  if (!g_walk_world_loaded.load()) {
    g_walk_native.invalidate(); g_walk.physical_ground.reset(); g_walk.phase = 0;
    if (start) walk_event("refused", "world not ready");
    return;
  }
  if (!writes_allowed()) {
    // Fail closed in all transition phases as well as while walking; no restoration writes in MP.
    g_walk_native.invalidate(); g_walk.physical_ground.reset();
    if (start || g_walk.phase) { g_walk.phase = 0; walk_event("refused", "multiplayer / unknown: camera writes off"); }
    return;
  }
  if (!g_cam || !g_cam->Cam_SwitchTo || !g_cam->Cam_GetCurrentCamera || !g_cam->Cam_GetFreePosition ||
      !g_cam->Cam_SetFreePosition) {
    if (start) walk_event("refused", "camera API missing");
    return;
  }
  SPF_DPlacement tp{}, rp{}; bool have_trl = false, brake = false, have_tc = false; double speed = 0;
  SPF_TruckConstants tc{}; SPF_TrailerConstants rc{};
  { std::lock_guard<std::mutex> lk(g_state_mutex);
    tp = g_state.truck_data.world_placement; rp = g_state.trl_place; have_trl = g_state.have_trailer;
    brake = g_state.truck_data.parking_brake; speed = g_state.truck_data.speed;
    have_tc = g_state.have_truck; tc = g_state.truck; rc = g_state.trl_const; }
  {                                             // 0.8.71: a real trailer placement for the collision box
    static std::string last_src;
    const char* rsrc = "none";
    if (have_trl) rp = trailer_placement(tp, tc, rc, rp, &rsrc);
    if (have_trl && last_src != rsrc) { last_src = rsrc; log_line("walk", std::string("trailer placement: ") + rsrc); }
  }
  const double now = mono_s();
  const walk::V3 tpos{tp.position.x, tp.position.y, tp.position.z};
  walk::Box tbox = walk::box_from_wheels(tc.wheels, have_tc ? tc.wheel_count : 0u, 1.6, 0.9, 0.0, false);
  tbox.pos = tpos; tbox.heading = tp.orientation.heading;
  walk::Box rbox = walk::box_from_wheels(rc.wheels, have_trl ? rc.wheel_count : 0u, 1.0, 1.4,
                                         static_cast<double>(rc.hook_position.z), true);
  rbox.pos = {rp.position.x, rp.position.y, rp.position.z}; rbox.heading = rp.orientation.heading;
  if (!have_trl) rbox.valid = false;
  const double ground = tpos.y + walk::ground_y(tc.wheels, have_tc ? tc.wheel_count : 0u);
  if (g_walk_physics_active) {
    g_walk_native.discover(now, tpos);
    walk_physics_log(g_walk_native.status, now);
  }

  if (start && g_walk.phase == 0) {
    const char* why = nullptr;
    if (!writes_allowed()) why = "multiplayer";
    else if (!have_tc || !tbox.valid) why = "no truck data yet";
    else if (std::fabs(speed) > 0.3) why = "stop the truck first";
    else if (!brake) why = "set the parking brake";
    float cx = 0, cy = 0, cz = 0;
    if (!why && g_cam->Cam_GetCameraWorldCoordinates && g_cam->Cam_GetCameraWorldCoordinates(&cx, &cy, &cz)) {
      if (std::hypot(cx - tpos.x, cz - tpos.z) > 25) why = "camera and truck positions do not match (frame)";
    }
    if (why) { walk_event("refused", why); return; }
    // the driver's door: left of the cab at the head's z (cabin pivot + head), eye height above the ground
    const double door_z = static_cast<double>(tc.cabin_position.z) + static_cast<double>(tc.head_position.z);
    g_walk.door = walk::to_world(tpos, tp.orientation.heading, {tbox.x0 - 0.8, 0, door_z});
    g_walk.door_face = walk::to_world(tpos, tp.orientation.heading, {tbox.x0, 0, door_z});
    g_walk.door.y = ground + g_walk.cfg.eye;
    // 0.8.2: the maintainer saw only the sky - the camera was probably under the ground. The in-cab eye is a known height
    // (a truck cab: ~1-2 m above a standing man's eye); the door eye is kept between in-cab - 2.2 m and in-cab - 0.3 m,
    // and the same correction holds for the ground while walking.
    g_walk.ground_fix = 0;
    if (cy != 0 || cx != 0) {
      const double lo = cy - 2.2, hi = cy - 0.3;
      const double y = (std::min)((std::max)(g_walk.door.y, lo), hi);
      g_walk.ground_fix = y - g_walk.door.y;
      g_walk.door.y = y;
    }
    { std::ostringstream o; o.setf(std::ios::fixed); o.precision(2);
      o << "start: cab eye=(" << cx << "," << cy << "," << cz << ") truck=(" << tpos.x << "," << tpos.y << ","
        << tpos.z << ",h" << tp.orientation.heading << ") ground=" << ground << " fix=" << g_walk.ground_fix
        << " door=(" << g_walk.door.x << "," << g_walk.door.y << "," << g_walk.door.z << ")";
      log_line("walk", o.str()); }
    g_walk.physical_ground.reset();
    if (g_walk_physics_active) {
      double hit_y=0, normal_y=0; bool hit=false;
      if (g_walk_native.ground(g_walk.door,tpos,g_walk.door.y-g_walk.cfg.eye,&hit_y,&normal_y,&hit) &&
          g_walk.physical_ground.update(hit,hit_y,normal_y,0)) {
        g_walk.door.y=g_walk.physical_ground.y+g_walk.cfg.eye;
      }
      walk_physics_log(g_walk_native.status, now);
    }
    g_walk.prev = g_walk.door; g_walk.stride = 0; g_walk.walked = 0; g_walk.vx = g_walk.vz = 0; g_walk.steps = 0;
    g_walk_fade_at = walk_fade_now();
    g_walk.phase = 4; g_walk.t_phase = now;                // 0.8.39: out behind the fade
    return;
  }
  if (g_walk.phase == 0) return;
  if (g_walk.phase == 4) {
    if (now - g_walk.t_phase >= WALK_BLACK_AT) { g_cam->Cam_SwitchTo(SPF_CAMERA_DEVELOPER_FREE); g_walk.phase = 1; g_walk.t_phase = now; }
    return;
  }
  if (g_walk.phase == 7) {                              // 0.9.46: climbing in (keyframes, eased)
    const double u = now - g_walk.t_phase, T = g_climb.t[4];
    if (u >= T || !have_tc) { walk_end("back in the cab (climbed in)"); return; }
    int i = 0;
    while (i < 3 && u > g_climb.t[i + 1]) ++i;
    double f = (u - g_climb.t[i]) / (g_climb.t[i + 1] - g_climb.t[i]);
    f = f * f * (3 - 2 * f);
    const walk::V3& a0 = g_climb.k[i]; const walk::V3& a1 = g_climb.k[i + 1];
    const walk::V3 l{a0.x + (a1.x - a0.x) * f, a0.y + (a1.y - a0.y) * f, a0.z + (a1.z - a0.z) * f};
    const walk::V3 w = walk::to_world(tpos, tp.orientation.heading, l);
    walk::V3 off{};
    if (free_cam_offset(&off)) free_cam_put(w, off);
    else g_cam->Cam_SetFreePosition(static_cast<float>(w.x), static_cast<float>(w.y), static_cast<float>(w.z));
    // the turn: facing the cab up the steps, then left 90 degrees while sitting down (the last two keyframes)
    double r = (u - g_climb.t[2]) / (T - g_climb.t[2]);
    r = (std::max)(0.0, (std::min)(1.0, r)); r = r * r * (3 - 2 * r);
    const double pitch = u < g_climb.t[2] ? -0.15 : -0.15 * (1 - r);          // eyes on the steps, then level
    if (g_cam->Cam_SetFreeOrientation)
      g_cam->Cam_SetFreeOrientation(static_cast<float>(g_climb.yaw0 + (g_climb.yaw1 - g_climb.yaw0) * r), static_cast<float>(pitch), 0.0f);
    return;
  }
  if (g_walk.phase == 5) {                              // back in: the screen is black now -> the cab
    if (now - g_walk.t_phase >= WALK_BLACK_AT) {
      const int m = g_walk_skip_in.exchange(0);
      if (m > 0) {                                      // 0.9.70: the screen is black: the time passes here
        std::lock_guard<std::mutex> lk(g_cmd_mutex);
        g_pending_skip = m;
        log_line("walk", "getting in: " + std::to_string(m) + " game minutes behind the black");
      }
      walk_end("back in the cab");
    }
    return;
  }

  SPF_CameraType type = SPF_CAMERA_INTERIOR;
  g_cam->Cam_GetCurrentCamera(&type);
  if (g_walk.phase == 1) {
    if (type == SPF_CAMERA_DEVELOPER_FREE) {
      // 0.8.2: the free camera is up; place it at the door and VERIFY (phase 3) where it really is before walking
      walk::V3 off{};
      if (free_cam_offset(&off)) {
        free_cam_put(g_walk.door, off);
        std::ostringstream o; o.setf(std::ios::fixed); o.precision(2);
        o << "free camera offset (" << off.x << "," << off.y << "," << off.z << ")";
        log_line("walk", o.str());
      } else {
        g_cam->Cam_SetFreePosition(static_cast<float>(g_walk.door.x), static_cast<float>(g_walk.door.y),
                                   static_cast<float>(g_walk.door.z));
      }
      if (g_cam->Cam_SetDebugHudVisible) g_cam->Cam_SetDebugHudVisible(false);
      g_walk.phase = 3; g_walk.t_phase = now;
    } else if (now - g_walk.t_phase > 0.5 && !g_walk.set_dev && g_console && g_console->GCon_ExecuteCommand) {
      g_console->GCon_ExecuteCommand("g_developer 1");      // the free camera may need it; switched off again after
      g_walk.set_dev = true;
      g_cam->Cam_SwitchTo(SPF_CAMERA_DEVELOPER_FREE);
      g_walk.t_phase = now;
    } else if (now - g_walk.t_phase > 3.0) {
      walk_end("the free camera did not start");
    }
    return;
  }
  if (g_walk.phase == 3) {
    float fx = 0, fy = 0, fz = 0, cx = 0, cy = 0, cz = 0;
    const bool hf = g_cam->Cam_GetFreePosition(&fx, &fy, &fz);
    const bool hw = g_cam->Cam_GetCameraWorldCoordinates && g_cam->Cam_GetCameraWorldCoordinates(&cx, &cy, &cz);
    // 0.8.47: the WORLD position is where the camera is drawn (the free one is relative - see free_cam_offset)
    const bool have = hw || hf;
    const float px = hw ? cx : fx, py = hw ? cy : fy, pz = hw ? cz : fz;
    const double off = have ? std::hypot(px - g_walk.door.x, pz - g_walk.door.z) : -1;
    if (have && off < 5.0 && std::fabs(py - g_walk.door.y) < 1.5 && now - g_walk.t_phase > 0.15) {
      g_walk.phase = 2; g_walk.t_last = now;
      camlock_take();                            // 0.9.5: from here ours is the only camera writer
      g_look_init = false; g_look_heading = tp.orientation.heading;   // 0.8.49: the walk starts facing the truck
      g_walk.prev = {hw ? cx : g_walk.door.x, hw ? cy : g_walk.door.y, hw ? cz : g_walk.door.z};
      walk_event("walking", g_walk.set_dev ? "developer mode on" : "");
      return;
    }
    if (now - g_walk.t_phase > 2.0) {
      std::ostringstream o; o.setf(std::ios::fixed); o.precision(2);
      o << "the free camera did not go to the truck: door=(" << g_walk.door.x << "," << g_walk.door.y << ","
        << g_walk.door.z << ") free=" << (hf ? "" : "?") << "(" << fx << "," << fy << "," << fz << ") world="
        << (hw ? "" : "?") << "(" << cx << "," << cy << "," << cz << ") truck=(" << tpos.x << "," << tpos.y << ","
        << tpos.z << ",h" << tp.orientation.heading << ")";
      log_line("walk", o.str());
      walk_end("the free camera did not go to the truck (TruckerLifeCore.log)");
      return;
    }
    { walk::V3 o3{};
      if (free_cam_offset(&o3)) free_cam_put(g_walk.door, o3);
      else g_cam->Cam_SetFreePosition(static_cast<float>(g_walk.door.x), static_cast<float>(g_walk.door.y),
                                      static_cast<float>(g_walk.door.z)); }
    return;
  }
  // phase 2: walking
  if (!writes_allowed()) { walk_end("multiplayer"); return; }
  if (std::fabs(speed) > 0.5) { walk_end("the truck moved"); return; }
  if (!brake) { walk_end("parking brake released"); return; }
  if (type != SPF_CAMERA_DEVELOPER_FREE) { walk_end("another camera", false); return; }
  // 0.9.9 (the maintainer: "look at the door: [F] Get in"): near the driver's door (1.8 m) and looking at the cab's side there
  // (within 40 degrees, the game's free camera's look); not while a pre-trip point there is being checked
  {
    int prompt = 0;
    float qx = 0, qy = 0, qz = 0, qw = 1;
    const double ddx = g_walk.door.x - g_walk.prev.x, ddz = g_walk.door.z - g_walk.prev.z;
    if (std::hypot(ddx, ddz) < 1.8 && g_cam->Cam_GetFreeQuaternion && free_quat(&qx, &qy, &qz, &qw)
        && std::isfinite(qx) && std::isfinite(qw)) {
      const double vz = -1;                       // the camera's forward (0, 0, -1) into the world: v' = q v conj(q)
      const double tx = 2 * (qy * vz), ty = 2 * (-qx * vz);
      const double fx = qw * tx + (-qz * ty), fz = vz + (qx * ty - qy * tx);
      const double ax = g_walk.door_face.x - g_walk.prev.x, az = g_walk.door_face.z - g_walk.prev.z;
      const double al = std::hypot(ax, az), fl = std::hypot(fx, fz);
      bool busy = false;
      { std::lock_guard<std::mutex> lk(g_insp_mutex);
        busy = g_insp.on && g_insp.checking >= 0 && g_insp.hint.rfind("Turn to", 0) != 0; }
      if (!busy && al > 1e-3 && fl > 1e-3 && (ax * fx + az * fz) / (al * fl) > 0.766) prompt = 1;
    }
    if (footfuel::holding()) prompt = 0;                // 0.9.73: not into the cab with the nozzle in hand
    g_door_prompt = prompt;
    walk_mouse();                                       // 0.9.72: the mouse on foot
    {                                                   // 0.9.72: the pre-trip's trigger
      // 2026-11-10 (the maintainer: "pre trip pune-l sa inceapa de la botul camionului - incurca urcatul in cabina"): at the
      // truck's nose (the bumper's middle), not the left front wheel next to the door - the walk starts at "front" too
      bool at = false;
      if (have_tc && tc.wheel_count > 0 && tbox.valid) {
        const walk::V3 tp3{tp.position.x, tp.position.y, tp.position.z};
        const walk::V3 here = walk::to_local(tp3, tp.orientation.heading, g_walk.prev);
        const double nx = 0.0, nz = tbox.z0;             // the front of the box: the bumper
        at = walk::at_nose(here.x - nx, here.z, nz);
        // 2026-11-09 (the maintainer: "nu porneste de la roata stanga fata"; the log: F went to Get in - the door is 1-2 m
        // behind that wheel): looking at the wheel = the pre-trip, and then the door's [F] is not offered
        float qx = 0, qy = 0, qz = 0, qw = 1;
        if (at && g_cam->Cam_GetFreeQuaternion && free_quat(&qx, &qy, &qz, &qw) && std::isfinite(qx) && std::isfinite(qw)) {
          const double vz = -1, tx = 2 * (qy * vz), ty = 2 * (-qx * vz);
          const double fx = qw * tx + (-qz * ty), fz = vz + (qx * ty - qy * tx);
          const walk::V3 wl{nx, 0.0, nz};
          const walk::V3 ww = walk::to_world(tp3, tp.orientation.heading, wl);
          const double ax = ww.x - g_walk.prev.x, az = ww.z - g_walk.prev.z, al = std::hypot(ax, az), fl = std::hypot(fx, fz);
          const bool facing = al < 0.6 || (fl > 1e-3 && (ax * fx + az * fz) / (al * fl) > 0.6);
          if (facing) g_door_prompt = 0;
          at = facing;
        }
      }
      static bool s_at = false;
      if (at != s_at) { s_at = at; snapshot_and_queue("pt_wheel", std::string("{\"at\":") + (at ? "1" : "0") + "}"); }
    }
    {                                                   // 2026-11-10: the pressure washer's aim
      // the maintainer: "on foot (free dar dureaza si nici nu speli la fel de bine 15-20%) cu pressure washer" - the truck (1)
      // or the trailer (2) looked at, within 4 m of its box (outside it); the app washes what is aimed at
      int aim = 0;
      double best = 1e9;
      float qx = 0, qy = 0, qz = 0, qw = 1;
      if (g_cam->Cam_GetFreeQuaternion && free_quat(&qx, &qy, &qz, &qw) && std::isfinite(qx) && std::isfinite(qw)) {
        const double vz = -1, tx = 2 * (qy * vz), ty = 2 * (-qx * vz);
        const double fx = qw * tx + (-qz * ty), fz = vz + (qx * ty - qy * tx), fl = std::hypot(fx, fz);
        auto test = [&](const walk::Box& b, int unit) {
          if (!b.valid || fl < 1e-3) return;
          const walk::V3 here = walk::to_local(b.pos, b.heading, g_walk.prev);
          const double cx = (std::max)(b.x0, (std::min)(b.x1, here.x)), cz = (std::max)(b.z0, (std::min)(b.z1, here.z));
          const double dist = std::hypot(here.x - cx, here.z - cz);
          if (dist > 4.0 || dist < 0.05) return;
          const walk::V3 cw = walk::to_world(b.pos, b.heading, {cx, 0.0, cz});
          const double ax = cw.x - g_walk.prev.x, az = cw.z - g_walk.prev.z, al = std::hypot(ax, az);
          if (al > 1e-3 && (ax * fx + az * fz) / (al * fl) > 0.7 && dist < best) { best = dist; aim = unit; }
        };
        if (have_tc) test(tbox, 1);
        test(rbox, 2);
      }
      if (g_door_prompt == 1 || footfuel::holding()) aim = 0;   // the door's F and the nozzle come first
      static int s_aim = 0;
      if (aim != s_aim) { s_aim = aim; snapshot_and_queue("wash_aim", "{\"unit\":" + std::to_string(aim) + "}"); }
      washer::g_aim = aim;                                  // 2026-11-10: the washer in the hands (washer.hpp)
    }
    // 0.9.43: at a gas station shop's door (shop_door.hpp) - "[F] Shop", the app opens the shop
    double sd = 0;
    const int shop = (prompt == 1 || footfuel::holding() || footfuel::g_prompt.load() != footfuel::P_NONE) ? -1
                     : shopdoor::at_door(g_walk.prev.x, g_walk.prev.y, g_walk.prev.z, &sd);
    if (shop != shopdoor::g_prompt.load()) {
      shopdoor::g_prompt = shop;
      if (shop >= 0) log_line("shop", "at the shop door " + std::to_string(shop) + " (" + std::to_string(sd).substr(0, 4) + " m)");
    }
    static bool f_prev = false;
    const bool f_now = (g_walk_keys.load() & 32) != 0;
    {                                                   // 0.9.73: refuel on foot (foot_fuel.hpp)
      static double s_ff_last = now;
      const double ff_dt = now - s_ff_last;
      s_ff_last = now;
      walk::V3 ff_local{};
      if (have_tc && tbox.valid && footfuel::g_zone_pending.load()) {     // on the marker, no pump in the table: one beside the truck
        double fz;
        { std::lock_guard<std::mutex> lk(footfuel::g_mu); fz = footfuel::g_have_filler.load() ? footfuel::g_fz : footfuel::g_bz; }
        const walk::V3 tp3{tp.position.x, tp.position.y, tp.position.z};
        const walk::V3 w = walk::to_world(tp3, tp.orientation.heading, {tbox.x0 - 3.5, 0.0, fz});
        footfuel::virtual_pump(w.x, w.y, w.z);
      }
      if (have_tc && tc.wheel_count >= 3 && tbox.valid) {
        const double wf = tc.wheels[0].position.z;
        double wr = wf;
        for (unsigned i = 1; i < tc.wheel_count; ++i) { const double z = tc.wheels[i].position.z; if (z > wf + 1.0 && (wr == wf || z < wr)) wr = z; }
        if (wr > wf) { footfuel::g_bx = tbox.x0; footfuel::g_bz = wf + (wr - wf) * 0.5; footfuel::g_have_between = true; }
      }
      if (have_tc) {
        const walk::V3 tp3{tp.position.x, tp.position.y, tp.position.z};
        ff_local = walk::to_local(tp3, tp.orientation.heading, g_walk.prev);
      }
      const footfuel::Out fo = footfuel::tick(g_walk.prev.x, g_walk.prev.z, ff_local.x, ff_local.z, prompt == 1 || !have_tc, f_now, f_now && !f_prev, ff_dt, now);
      if (!fo.name.empty()) {
        log_line("foot", fo.name + " " + fo.json);
        snapshot_and_queue(fo.name.c_str(), fo.json);
      }
      if (footfuel::g_marker.load()) {
        float mq[4] = {0, 0, 0, 1};
        if (g_cam->Cam_GetFreeQuaternion && free_quat(&mq[0], &mq[1], &mq[2], &mq[3]) && std::isfinite(mq[0]) && std::isfinite(mq[3])) {
          double fw[3] = {0, 0, 0};
          const bool hf = footfuel::g_have_filler.load() && have_tc;
          if (hf) {
            double lx, ly, lz;
            { std::lock_guard<std::mutex> lk(footfuel::g_mu); lx = footfuel::g_fx; ly = footfuel::g_fy; lz = footfuel::g_fz; }
            const walk::V3 tp3{tp.position.x, tp.position.y, tp.position.z};
            const walk::V3 w = walk::to_world(tp3, tp.orientation.heading, {lx, ly, lz});
            fw[0] = w.x; fw[1] = w.y; fw[2] = w.z;
          }
          const double cam[3] = {g_walk.prev.x, g_walk.prev.y, g_walk.prev.z};
          footfuel::make_rings(cam, mq[0], mq[1], mq[2], mq[3], fw, hf);
        }
      }
    }
    if (prompt == 1 && f_now && !f_prev) { stop = true; log_line("walk", "[F] Get in at the door"); }
    else if (shop >= 0 && f_now && !f_prev) {
      log_line("shop", "[F] Shop at door " + std::to_string(shop));
      snapshot_and_queue("shop_door", "{\"i\":" + std::to_string(shop) + ",\"d\":" + std::to_string(sd) + "}");
    }
    f_prev = f_now;
  }
  if (stop) {
    if (g_walk.cfg.need_door &&
        std::hypot(g_walk.prev.x - g_walk.door.x, g_walk.prev.z - g_walk.door.z) > g_walk.cfg.door_m) {
      walk_event("walking", "go back to the driver's door");
    } else if (g_cab_anim.load() && g_walk_skip_in.load() <= 0 && have_tc && tbox.valid) {   // 0.9.46: climb in
      const double door_z = static_cast<double>(tc.cabin_position.z) + static_cast<double>(tc.head_position.z);
      const walk::V3 head{static_cast<double>(tc.cabin_position.x) + tc.head_position.x,
                          static_cast<double>(tc.cabin_position.y) + tc.head_position.y,
                          static_cast<double>(tc.cabin_position.z) + tc.head_position.z};
      const double floor_l = ground - tpos.y, eye = g_walk.cfg.eye;
      const walk::V3 here = walk::to_local(tpos, tp.orientation.heading, g_walk.prev);
      g_climb.k[0] = here;
      g_climb.k[1] = {tbox.x0 - 0.45, floor_l + eye + 0.42, door_z};          // the first step
      g_climb.k[2] = {tbox.x0 - 0.20, floor_l + eye + 0.84, door_z};          // the second, at the door
      g_climb.k[3] = {head.x - 0.30, head.y + 0.20, door_z};                  // in, standing by the seat
      g_climb.k[4] = head;                                                    // sat down: the cab's own eye
      const double h = tp.orientation.heading * 2.0 * 3.14159265358979;
      g_climb.yaw0 = h - 3.14159265358979 / 2;                                 // facing the cab
      g_climb.yaw1 = h;                                                        // turned left 90: facing forward
      g_walk.phase = 7; g_walk.t_phase = now;
      log_line("walk", "[F] Get in: climbing in");
      if (!g_cab_snd_dir.empty()) {
        const double t0 = walk_fade_now();
        std::lock_guard<std::mutex> lk(g_cmd_mutex);
        g_timed_snd.emplace_back(t0 + 0.9, "play -0.60 0.00 0.00 1.00 " + g_cab_snd_dir + "\\door_open.wav");
        g_timed_snd.emplace_back(t0 + 2.1, "play -0.60 0.00 0.00 1.00 " + g_cab_snd_dir + "\\door_close.wav");
      }
      return;
    } else {
      g_walk_fade_at = walk_fade_now();                 // 0.8.39: back in behind the fade
      g_walk.phase = 5; g_walk.t_phase = now;
      if (!g_cab_snd_dir.empty()) {                     // 0.9.33: the door at once, closing behind you in the black
        const double t = walk_fade_now();
        std::lock_guard<std::mutex> lk(g_cmd_mutex);
        g_timed_snd.emplace_back(t, "play -0.60 0.00 0.00 1.00 " + g_cab_snd_dir + "\\door_open.wav");
        g_timed_snd.emplace_back(t + 1.4, "play -0.60 0.00 0.00 1.00 " + g_cab_snd_dir + "\\door_close.wav");
      }
      return;
    }
  }
  float fx = 0, fy = 0, fz = 0;
  if (!g_cam->Cam_GetFreePosition(&fx, &fy, &fz)) return;
  walk::V3 woff{};                                   // 0.8.47: free (relative) -> world, and back when writing
  if (!walk_offset(&woff)) woff = {0, 0, 0};          // 0.9.63: held while walking (no feedback with the frames)
  fx = static_cast<float>(fx + woff.x); fy = static_cast<float>(fy + woff.y); fz = static_cast<float>(fz + woff.z);
  // 0.8.44: where the camera REALLY is (the game's own free camera may have moved it with the numpad / mouse wheel).
  // With our own keys fx/fz/fy are replaced by the target below, and the write at the end used to compare the kept
  // point with that target - so it never wrote: the free camera flew anywhere and our keys moved nothing (the maintainer:
  // "numpad 4 5 6 8, unlimited range on every axis", the log "0 m walked"). The write now compares with this.
  const float rx = fx, ry = fy, rz = fz;
  const double dt = now - g_walk.t_last;
  g_walk.t_last = now;
  walk::Config cfg_now = g_walk.cfg;
  // 0.9.51 (the maintainer: "a ~20 m area, you don't even reach the gas station's building"): the long tether needs the real
  // ground (the walk physics); on the old ground from the truck's wheels it stays at most 25 m
  // 2026-11-09 (the maintainer: "dublu decat e acum"): 50 m on the old ground (a station's forecourt is flat), the setting's
  // radius (75 m by default) on the game's own ground
  if (!g_walk_physics_active) cfg_now.radius = (std::min)(cfg_now.radius, 50.0);
  if (g_walk_drive.load()) {
    // our own legs: where the camera looks (flattened), the keys held, at walking pace (Shift: a jog)
    const int k = g_walk_keys.load();
    float qx = 0, qy = 0, qz = 0, qw = 1;
    double fwx = 0, fwz = -1, rtx = 1, rtz = 0;
    // 0.8.49 (the maintainer: "facing south, A is forward, W is left / backwards"): the quaternion's order / handedness is not
    // what we assumed. The free camera's own look angle is used first - SCS heading: 0 = north (-z), + = to the left.
    float myaw = 0, mpitch = 0, mroll = 0;
    const bool have_look = g_cam->Cam_GetFreeOrientation && g_cam->Cam_GetFreeOrientation(&myaw, &mpitch, &mroll)
                           && std::isfinite(myaw);
    const bool have_q = g_cam->Cam_GetFreeQuaternion && free_quat(&qx, &qy, &qz, &qw);
    if (now - g_walk_look_log_at > 1.0) {
      g_walk_look_log_at = now;
      std::ostringstream o; o.setf(std::ios::fixed); o.precision(3);
      o << "look mouse=(" << myaw << "," << mpitch << "," << mroll << ")" << (have_look ? "" : "?") << " q=(" << qx << ","
        << qy << "," << qz << "," << qw << ")" << (have_q ? "" : "?") << " ours=(" << g_look_yaw << "," << g_look_pitch << ") keys=" << k;
      log_line("walk", o.str());
    }
    {                                      // 0.8.50: the pre-trip body, eased (about 0.2 s), stands up when not asked
      const bool asked = now - g_pose_at < 0.15;
      // 0.8.70 (the maintainer: "the tyres sound right, but I want a kick / a hammer blow - you must move a little"): a tap is
      // a short swing - down and in towards the tyre, the look dropping to it, then back up (0.45 s)
      const double tap = now - g_pose_tap_at < 0.45 ? std::sin((now - g_pose_tap_at) / 0.45 * 3.14159265358979) : 0;
      const float tc = asked ? (std::max)(g_pose_c_t, (float)(0.55 * tap)) : 0,
                  tl = asked ? (std::max)(g_pose_l_t, (float)(0.45 * tap)) : 0,
                  tpch = asked ? g_pose_p_t - (float)(0.30 * tap) : 0;
      const float e = (float)(1.0 - std::exp(-(std::max)(0.0, (std::min)(dt, 0.25)) / 0.12));
      g_pose_c += (tc - g_pose_c) * e; g_pose_l += (tl - g_pose_l) * e; g_pose_p += (tpch - g_pose_p) * e;
    }
    // 0.9.7 (the maintainer 2026-10-30, seen live on the sandbox: "the game keeps the mouse at one point - move it and it
    // comes back there"): two writers turned the head - the game's free camera from the mouse, and our angle written
    // back every frame (from raw counts we did not always get: RDP sends absolute moves, we dropped them). Now the
    // GAME owns the look: we turn it once, facing the door, and never again; the legs follow its quaternion below.
    // "WALK look ours" brings the old way back for a test.
    const bool game_look = g_look_game.load();
    if (game_look) {
      if (!g_look_init) {
        g_look_yaw = g_look_heading * 2.0 * 3.14159265358979 - 3.14159265358979 / 2; g_look_pitch = 0; g_look_init = true;
        if (g_cam->Cam_SetFreeOrientation) g_cam->Cam_SetFreeOrientation(static_cast<float>(g_look_yaw), 0.0f, 0.0f);
      } else if (have_look && std::isfinite(mpitch) && g_cam->Cam_SetFreeOrientation) {
        // 0.9.33 (the maintainer: "the camera on foot has no limits - a full 360 vertically"): the game's free camera wraps
        // its pitch (radians, 0..2pi - the log's 6.258 = -0.025); past 80 degrees up / down it is held at 80
        const double PI2 = 2.0 * 3.14159265358979, LIM = 1.40;
        const bool deg = std::fabs(myaw) > 6.4f || std::fabs(mpitch) > 6.4f;
        const double unit = deg ? 3.14159265358979 / 180.0 : 1.0;
        const double rp = std::remainder(mpitch * unit, PI2);
        if (std::fabs(rp) > LIM) {
          double t = rp > 0 ? LIM : -LIM;
          if (!deg && mpitch > 3.14159265358979) t += PI2;       // keep the game's own wrap
          g_cam->Cam_SetFreeOrientation(myaw, static_cast<float>(t / unit), mroll);
        }
      }
    } else {
      static float s_set_yaw = 0, s_set_pitch = 0;    // 0.8.65: the angle we wrote last frame, as the game reports it
      static bool s_have_set = false;
      if (!g_look_init) {                    // facing the truck's side (its door), level
        g_look_yaw = g_look_heading * 2.0 * 3.14159265358979 - 3.14159265358979 / 2; g_look_pitch = 0; g_look_init = true;
        int ddx, ddy; look_mouse_delta(&ddx, &ddy);
        s_have_set = false;
      }
      int mdx = 0, mdy = 0;
      bool paused_now; { std::lock_guard<std::mutex> lk(g_state_mutex); paused_now = g_state.paused; }
      // 0.8.65 (the maintainer: "WASD right, but I can't move the mouse - it goes back to a fixed position"): with the mouse
      // captured the game keeps the cursor still and turns its free camera itself from the raw mouse; we read no cursor
      // move and wrote our old angle back every frame. Now what the game turned since our last write is the look input;
      // the cursor is the fallback (a game that leaves the cursor alone).
      raw_hook();
      log_plugin_ranges();
      bool game_turned = false;
      const long rdx = g_raw_dx.exchange(0), rdy = g_raw_dy.exchange(0);
      const bool raw = g_raw_seen.load();
      if (raw) {                                           // 0.8.72: our own look from the raw mouse
        if (!paused_now) {
          g_look_yaw -= rdx * LOOK_SENS;                     // mouse right: turn right (SCS heading grows to the left)
          g_look_pitch = (std::max)(-1.4, (std::min)(1.4, g_look_pitch - rdy * LOOK_SENS));
        }
        game_turned = true;                                // the cursor path below stays out
      } else if (!paused_now && have_look && s_have_set && std::isfinite(mpitch)) {
        double ry = myaw, rp = mpitch;
        if (std::fabs(ry) > 6.4 || std::fabs(rp) > 6.4) { ry *= 3.14159265358979 / 180.0; rp *= 3.14159265358979 / 180.0; }
        double dyaw = std::remainder(ry - s_set_yaw, 2.0 * 3.14159265358979),
               dpitch = std::remainder(rp - s_set_pitch, 2.0 * 3.14159265358979);   // 6.258 = -0.025 (the log)
        // 0.8.71 (the maintainer: "below 60 FPS the camera goes back to a fixed point"): a quick mouse move at a low frame rate
        // turns more than 0.6 rad in one frame - it was refused and our old angle written back. Any turn short of a
        // half turn is the player's (the remainder above already folds the wrap-around)
        if (std::fabs(dyaw) < 3.0 && std::fabs(dpitch) < 1.5 && (std::fabs(dyaw) > 1e-4 || std::fabs(dpitch) > 1e-4)) {
          g_look_yaw += dyaw;
          g_look_pitch = (std::max)(-1.4, (std::min)(1.4, g_look_pitch + dpitch));
          game_turned = true;
        }
      }
      if (!paused_now && look_mouse_delta(&mdx, &mdy) && !game_turned) {   // never the cursor in the pause menu
        g_look_yaw -= mdx * LOOK_SENS;         // mouse right: turn right (SCS heading grows to the left)
        g_look_pitch = (std::max)(-1.4, (std::min)(1.4, g_look_pitch - mdy * LOOK_SENS));
      }
      if (g_cam->Cam_SetFreeOrientation) {
        s_set_yaw = static_cast<float>(g_look_yaw);
        s_set_pitch = static_cast<float>((std::max)(-1.5, (std::min)(1.5, g_look_pitch + g_pose_p)));
        g_cam->Cam_SetFreeOrientation(s_set_yaw, s_set_pitch, 0.0f);
        // read back once: the angle the game reports for what we wrote (its own units / wrap), the base next frame
        float by = 0, bp = 0, br = 0;
        if (g_cam->Cam_GetFreeOrientation && g_cam->Cam_GetFreeOrientation(&by, &bp, &br) && std::isfinite(by) && std::isfinite(bp)) {
          double fy2 = by, fp2 = bp;
          if (std::fabs(fy2) > 6.4 || std::fabs(fp2) > 6.4) { fy2 *= 3.14159265358979 / 180.0; fp2 *= 3.14159265358979 / 180.0; }
          s_set_yaw = static_cast<float>(fy2); s_set_pitch = static_cast<float>(fp2);
        }
        s_have_set = true;
      }
    }
    if (game_look && have_q) {               // 0.9.7: the legs follow where the game's camera looks (handled below)
    } else if (g_cam->Cam_SetFreeOrientation && !game_look) {   // the legs follow OUR look
      fwx = -std::sin(g_look_yaw); fwz = -std::cos(g_look_yaw);
      rtx = std::cos(g_look_yaw);  rtz = -std::sin(g_look_yaw);
    } else if (have_look) {
      if (std::fabs(myaw) > 6.4f) myaw *= 3.14159265f / 180.0f;   // degrees, not radians (the log tells)
      fwx = -std::sin(myaw); fwz = -std::cos(myaw);
      rtx = std::cos(myaw);  rtz = -std::sin(myaw);
    }
    if ((game_look && have_q) || (!game_look && !g_cam->Cam_SetFreeOrientation && !have_look && have_q)) {
      auto rot = [&](double vx, double vy, double vz, double* ox, double* oz) {   // v' = v + 2 q x (q x v + w v)
        const double cx1 = qy * vz - qz * vy + qw * vx, cy1 = qz * vx - qx * vz + qw * vy, cz1 = qx * vy - qy * vx + qw * vz;
        *ox = vx + 2 * (qy * cz1 - qz * cy1); *oz = vz + 2 * (qx * cy1 - qy * cx1);
      };
      rot(0, 0, -1, &fwx, &fwz); rot(1, 0, 0, &rtx, &rtz);
      const double lf = std::hypot(fwx, fwz), lr = std::hypot(rtx, rtz);
      if (lf > 1e-3) { fwx /= lf; fwz /= lf; } if (lr > 1e-3) { rtx /= lr; rtz /= lr; }
    }
    const bool posed = g_pose_c > 0.15f || g_pose_l > 0.15f;   // 0.8.50: bent down at a wheel: the feet stay put
    const double f = posed ? 0 : ((k & 1) ? 1 : 0) - ((k & 2) ? 1 : 0), sd = posed ? 0 : ((k & 8) ? 1 : 0) - ((k & 4) ? 1 : 0);
    double mx = fwx * f + rtx * sd, mz = fwz * f + rtz * sd;
    const double ml = std::hypot(mx, mz);
    if (ml > 1e-6) { mx /= ml; mz /= ml; }
    // 0.9.51 (the maintainer: "little difference between walking and running; make the run faster but with stamina - not
    // Usain Bolt"): Shift = a run, 3.4 x the walk (1.4 -> 4.8 m/s, a fit adult's run). A full tank lasts ~20 s of
    // running; as it empties the run slows to a jog (1.7 x the walk) and, at empty, the jog is all there is. Walking
    // refills it in ~45 s, standing still in ~25 s.
    {
      const double h0 = (std::max)(0.0, (std::min)(dt, 0.25));
      const bool moving_keys = (k & 15) != 0, running = (k & 16) && moving_keys;
      if (running) g_walk.stamina -= h0 / 20.0;
      else g_walk.stamina += h0 / (moving_keys ? 45.0 : 25.0);
      g_walk.stamina = (std::max)(0.0, (std::min)(1.0, g_walk.stamina));
      if (running) {
        const double run = (std::min)(6.0, g_walk.cfg.speed * 3.4), jog = g_walk.cfg.speed * 1.7;
        const double s = g_walk.stamina, w = s * s * (3 - 2 * s);   // smooth: full speed while fresh
        cfg_now.speed = jog + (run - jog) * w;
      }
    }
    const double h = (std::max)(0.0, (std::min)(dt, 0.25));
    const double tvx = mx * cfg_now.speed, tvz = mz * cfg_now.speed;
    const bool speeding_up = std::hypot(tvx, tvz) > std::hypot(g_walk.vx, g_walk.vz);
    // 0.9.21 (the maintainer: "a bit slidey - like walking on ice"): a body starts a little slow and stops at once
    const double a = (std::min)(1.0, h / (speeding_up ? 0.14 : 0.06));
    g_walk.vx += (tvx - g_walk.vx) * a; g_walk.vz += (tvz - g_walk.vz) * a;
    if (std::hypot(g_walk.vx, g_walk.vz) < 0.02 && ml <= 1e-6) g_walk.vx = g_walk.vz = 0;
    fx = static_cast<float>(g_walk.prev.x + g_walk.vx * h);
    fz = static_cast<float>(g_walk.prev.z + g_walk.vz * h);
    fy = static_cast<float>(g_walk.prev.y);
  }
  if (!walk_physics::finite({fx,fy,fz}) || !std::isfinite(dt)) { log_line("walk", "invalid camera sample: frame held"); return; }
  // Apply the existing speed/tether/vehicle boxes before querying the entire proposed displacement.
  const double legacy_ground=ground+g_walk.ground_fix;
  static double s_ground = legacy_ground;               // 0.8.72: a smoothed ground (it trembled a few cm per frame)
  if (std::fabs(legacy_ground - s_ground) > 0.6) s_ground = legacy_ground;     // a real step (a kerb, a ramp): at once
  else s_ground += (legacy_ground - s_ground) * (std::min)(1.0, (std::max)(0.0, dt) / 0.08);
#ifndef TL_BASE
  if (!g_walk_physics_active && tbox.valid && g_walk_reach_door.load()) {   // 0.9.69: the tether reaches a shop door
    const double reach = shopdoor::reach_from(tbox.pos.x, tbox.pos.z, g_walk.cfg.radius);
    if (reach > cfg_now.radius) cfg_now.radius = reach;
  }
#endif
  walk::V3 n = walk::constrain(cfg_now,g_walk.prev,{fx,fy,fz},dt,s_ground,tbox,rbox,nullptr,nullptr);
  double accepted_ground=legacy_ground;
  if (g_walk_physics_active) {
    bool blocked=false;
    const double reference=g_walk.physical_ground.valid?g_walk.physical_ground.y:legacy_ground;
    const bool swept=g_walk_native.move(g_walk.prev,&n,reference,tpos,&blocked);
    const std::string sweep_status=g_walk_native.status;
    double hit_y=0,normal_y=0;bool hit=false;
    const bool queried=g_walk_native.ground(n,tpos,reference,&hit_y,&normal_y,&hit);
    // 0.9.51 (the maintainer: "how big is the loaded area around the truck? 70-80 % of it as the walk's range"): the farthest
    // point from the truck with ground under it, and where the ground ran out - logged, so the range can be set from it
    static double s_far_ground = 0, s_nogr_log_at = -99;
    const double from_truck = std::hypot(n.x - tpos.x, n.z - tpos.z);
    if (queried && hit && from_truck > s_far_ground) s_far_ground = from_truck;
    bool stopped = false;
    if (queried && !g_walk.physical_ground.update(hit,hit_y,normal_y,dt) && g_walk.physical_ground.valid) {
      n.x=g_walk.prev.x;n.z=g_walk.prev.z; // stop at missing ground / cliff, preserve last good height
      stopped = true;
    }
    if (g_walk.physical_ground.valid) accepted_ground=g_walk.physical_ground.y;
    // Once physics has a floor, loss of scene freezes horizontal motion until it can be rediscovered.
    if (g_walk.physical_ground.valid && (!swept || !queried)) { n.x=g_walk.prev.x;n.z=g_walk.prev.z; stopped = true; }
    if (stopped && now - s_nogr_log_at > 3.0) {
      s_nogr_log_at = now;
      std::ostringstream o; o.setf(std::ios::fixed); o.precision(1);
      o << "range: no ground / no scene at " << from_truck << " m from the truck (" << (queried ? "no hit" : "query failed")
        << "); the farthest with ground so far " << s_far_ground << " m; the tether " << cfg_now.radius << " m";
      log_line("walk", o.str());
    }
    if (now-g_walk_physics_log_at>1.0) {
      log_line("walk", sweep_status+"; "+g_walk_native.status+
               (g_walk.physical_ground.valid?"; last-good height active":"; legacy ground_fix fallback"));
      g_walk_physics_log_at=now;
    }
  }
  // 2026-11-10 (the maintainer: "cand alimentezi, nu mai misca camera. nu o mai impinge, nu o mai muta. las-o fix acolo unde era
  // cand a inceput actiunea"): while it runs the eye stays exactly where it was when F started - no move to the filler,
  // no pull; the head is held the same way below (was 0.9.73: snapped 0.95 m out of the box at the filler, turned to it)
  static bool s_fuel_held = false;
  static double s_fuel_x = 0, s_fuel_z = 0;
  static float s_fuel_yaw = 0, s_fuel_pitch = 0;
  static bool s_fuel_head = false;
  if (footfuel::g_fueling.load()) {
    if (!s_fuel_held) {
      s_fuel_held = true; s_fuel_x = g_walk.prev.x; s_fuel_z = g_walk.prev.z; s_fuel_head = false;
      float cy = 0, cp = 0, cr = 0;
      if (g_cam->Cam_GetFreeOrientation && g_cam->Cam_GetFreeOrientation(&cy, &cp, &cr) && std::isfinite(cy) && std::isfinite(cp)) {
        s_fuel_yaw = cy; s_fuel_pitch = cp; s_fuel_head = true;
      }
    }
    n.x = s_fuel_x; n.z = s_fuel_z;
    g_walk.vx = g_walk.vz = 0;
  } else {
    s_fuel_held = false;
  }
  footfuel::limit(&n.x, &n.z, now);                     // 0.9.73: the hose ends here
  const double moved=std::hypot(n.x-g_walk.prev.x,n.z-g_walk.prev.z);
  g_walk.stride+=moved;
  const double pace = (std::min)(1.0, std::hypot(g_walk.vx, g_walk.vz) / (std::max)(0.3, g_walk.cfg.speed));
  const double ph = g_walk.stride * 3.14159265358979 / 0.75;          // a step every 0.75 m
  const double bob = g_walk.cfg.bob > 0 ? g_walk.cfg.bob * pace * (0.03 * (std::fabs(std::sin(ph)) - 0.64)) : 0;
  const double sway = g_walk.cfg.bob > 0 ? g_walk.cfg.bob * pace * 0.012 * std::sin(ph) : 0;
  n.y=accepted_ground+g_walk.cfg.eye+bob;
  {
    const long st = (long)(g_walk.stride / 0.75);
    if (st != g_walk.steps) {
      g_walk.steps = st;
      if (!g_step_dir.empty() && moved > 1e-4) {
        static std::mt19937 rng{std::random_device{}()};
        const int v = (int)(rng() % 6);
        const float vol = 0.45f * (0.85f + 0.25f * (float)(rng() % 1000) / 1000.0f);
        std::ostringstream c; c.setf(std::ios::fixed); c.precision(2);
        c << "play 0 -1.55 0 " << vol << " " << g_step_dir << "\\" << g_step_kind << "_" << v << ".wav";
        std::lock_guard<std::mutex> lk(g_cmd_mutex);
        if (g_pending_snd.size() < 32) g_pending_snd.push_back(c.str());
      }
    }
  }
  g_walk.walked += moved;
  g_walk.prev = n;
  if (now - g_walk.t_phase > 1.0) {            // 0.8.2: once a second while walking, where everything is
    g_walk.t_phase = now;
    float cx = 0, cy = 0, cz = 0;
    const bool hw = g_cam->Cam_GetCameraWorldCoordinates && g_cam->Cam_GetCameraWorldCoordinates(&cx, &cy, &cz);
    std::ostringstream o; o.setf(std::ios::fixed); o.precision(2);
    o << "free=(" << fx << "," << fy << "," << fz << ") kept=(" << n.x << "," << n.y << "," << n.z << ") world="
      << (hw ? "" : "?") << "(" << cx << "," << cy << "," << cz << ") door=(" << g_walk.door.x << "," << g_walk.door.y
      << "," << g_walk.door.z << ") dt=" << dt;
    log_line("walk", o.str());
  }
  // 0.8.50: the eye bends down / leans forward along the look; the feet (g_walk.prev) stay where they are
  walk::V3 eye = n;
  {                                                    // 0.9.18: the sway, sideways to the way you walk
    const double sp = std::hypot(g_walk.vx, g_walk.vz);
    if (sp > 1e-3) { eye.x += -g_walk.vz / sp * sway; eye.z += g_walk.vx / sp * sway; }
  }
  if (g_walk_drive.load()) {
    eye.y -= 0.85 * g_pose_c;
    eye.x += -std::sin(g_look_yaw) * 0.45 * g_pose_l;
    eye.z += -std::cos(g_look_yaw) * 0.45 * g_pose_l;
  }
  {                                                    // 0.9.62: the last two eye points, for the drawn frames
    const double t = mono_s();
    std::lock_guard<std::mutex> lk(g_eye_mu);
    if (!g_eye.valid) { g_eye.prev = eye; g_eye.t_prev = t - 1.0 / 60.0; }
    else { g_eye.prev = g_eye.cur; g_eye.t_prev = g_eye.t_cur; }
    g_eye.cur = eye; g_eye.t_cur = t; g_eye.off = woff; g_eye.valid = true;
  }
  ++g_eye_steps;
  static double s_said = 0;
  const double t5 = mono_s();
  if (t5 - s_said > 5.0) {                             // how smooth: drawn frames vs simulation steps, every 5 s
    s_said = t5;
    log_line("walk", "smooth: " + std::to_string(g_eye_frames.exchange(0)) + " drawn frames, " +
                         std::to_string(g_eye_steps.exchange(0)) + " steps in 5 s");
  }
  if (footfuel::g_fueling.load() && s_fuel_head && g_cam->Cam_SetFreeOrientation)   // 2026-11-10: the head held as it was
    g_cam->Cam_SetFreeOrientation(s_fuel_yaw, s_fuel_pitch, 0.0f);
  const bool drawn = mono_s() - g_frame_cb_at.load() < 0.5;   // the drawn frames place the eye
  if (!drawn && (std::fabs(eye.x - rx) > 1e-3 || std::fabs(eye.y - ry) > 1e-3 || std::fabs(eye.z - rz) > 1e-3))
    free_cam_put(eye, woff);
}
