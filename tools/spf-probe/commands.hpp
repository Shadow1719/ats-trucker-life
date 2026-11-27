// 2026-11-10 (refactor, cut out of probe_plugin.cpp at this exact place - included there, inside its anonymous
// namespace, so nothing changes): handle_command, the app's command lines to their handlers (ADR ... WQ).

void handle_command(const std::string& line) {
#ifdef _WIN32
  if (line.rfind("TYRE ", 0) == 0) { tyre::handle(line.substr(5)); return; }   // 0.9.10: tyre_live.hpp
  if (line.rfind("ADR ", 0) == 0) { adrlock::handle(line.substr(4)); return; }  // 0.9.68: adr_lock.hpp (LAB)
  if (line.rfind("FUEL ", 0) == 0) { fuel::handle(line.substr(5)); return; }   // 0.9.37: fuel_live.hpp
  if (line.rfind("WORLD ", 0) == 0) { world::handle(line.substr(6)); return; }   // 0.9.39: world_live.hpp
  if (line.rfind("SCREEN ", 0) == 0) { scr::handle(line.substr(7)); return; }   // 0.9.31: screen_view.hpp
  if (line == "PHYS scan") {                                // 0.9.24: the truck's physics_data, found from the truck
    static std::atomic<bool> busy{false};
    if (!busy.exchange(true)) std::thread([] {
      const std::string j = tyre::phys_scan();
      log_line("phys", "scan " + j);
      snapshot_and_queue("phys_result", j);
      busy = false;
    }).detach();
    return;
  }
  if (line.rfind("PHYS cand ", 0) == 0) {                   // 0.9.24: "PHYS cand <i> <attr> <value>"
    std::istringstream r(line.substr(10)); int i = -1; std::string attr; float v = 0;
    std::string why = "usage: PHYS cand <i> <attr> <value>";
    if (r >> i >> attr >> v) {
      const phys::Attr* a = phys::find(attr);
      uintptr_t at = 0;
      { std::lock_guard<std::mutex> lk(tyre::g_mu); if (i >= 0 && (size_t)i < tyre::g_phys_cands.size()) at = tyre::g_phys_cands[i].at; }
      if (!a) why = "unknown attribute";
      else if (!at) why = "no candidate " + std::to_string(i) + " (PHYS scan first)";
      else if (!writes_allowed()) why = "multiplayer";
      else if (v < a->lo || v > a->hi) why = "value out of range";
      else {
        float now = 0;
        std::lock_guard<std::mutex> lk(phys::g_mu);
        if (read_mem(at + a->ghidra, &now, 4) && now >= 0.2f && now <= 5.0f) {
          if (!phys::g_saved.count(at + a->ghidra)) phys::g_saved[at + a->ghidra] = now;
          g_hooks->Memory_WriteFloat(at + a->ghidra, v);
          why.clear();
        } else why = "the value there is not a factor";
      }
    }
    log_line("phys", "cand " + line.substr(10) + (why.empty() ? " - written" : " - refused: " + why));
    snapshot_and_queue("phys_result", "{\"cand\":\"" + line.substr(10) + "\",\"ok\":" + (why.empty() ? "true" : "false") + ",\"why\":\"" + why + "\"}");
    return;
  }
  if (line == "PROMPT clear" || line.rfind("PROMPT ", 0) == 0) { app_prompt_set(line.substr(7)); return; }   // 0.9.14
  if (line.rfind("PHYS ", 0) == 0) {             // 0.9.4: physics_data read / one float written (live_physics.hpp)
    phys::handle(line.substr(5));
    return;
  }
  if (line == "WQ info") {                       // 0.9.5: find the game's PhysX scene (read only, a few seconds)
    std::thread([] {
      const std::string j = wq::info();
      log_line("wq", "info " + j);
      snapshot_and_queue("wq_result", j);
    }).detach();
    return;
  }
  if (line == "WQ mode shifted" || line == "WQ mode raw") {   // 0.9.6: which coordinates the walk's queries use
    wq::g_use_shift = line == "WQ mode shifted";
    log_line("wq", std::string("walk queries: ") + (wq::g_use_shift ? "scene = world - origin shifts" : "scene = world"));
    return;
  }
  if (line == "WQ ray") {                        // 0.9.5: rays down beside the truck, on the game thread
    if (!writes_allowed()) { log_line("wq", "ray refused: multiplayer / unknown"); return; }
    wq::g_ray_pending = true;
    return;
  }
#endif
  // 0.9.41 (main PC 2026-11-01: "[cmd] ignored: SCREENTEST"): the screen test lives in handle_hud but has no HUD /
  // PHONE prefix, so it never got there since 0.9.2
  if (line.rfind("HUD", 0) == 0 || line.rfind("TOAST ", 0) == 0 || line.rfind("PHONE", 0) == 0 || line == "SCREENTEST") {
    handle_hud(line);                            // 0.5.4: the phone / notifications overlay
    return;
  }
  if (line.rfind("CABCTL ", 0) == 0) {           // 0.9.59: the cab light / a window shade, one press
    const std::string why = cabctl_queue(line.substr(7));
    log_line("cab", "control " + line.substr(7) + (why.empty() ? " - pressed" : " - refused: " + why));
    return;
  }
  if (line.rfind("HOLD ", 0) == 0) {             // 0.8.38: hold the truck while out of the seat
    handle_hold(line.substr(5));
    return;
  }
  if (line.rfind("FX ", 0) == 0) {               // 0.8.55: road effects (ice, crosswind)
    handle_fx(line.substr(3));
    return;
  }
#ifdef _WIN32
  if (line == "RINV capture") {                  // 0.8.77: one frame of the game's drawing, read only (render_inventory.hpp)
    rinv::request();
    return;
  }
  if (line.rfind("POST ", 0) == 0) {               // 0.8.79: our pass after the game's tonemap (render_pass.hpp)
    post::handle(line.substr(5));
    return;
  }
  if (line.rfind("CLIMATE ", 0) == 0) {           // 0.8.87: the live light through SPF's climate API (live_climate.hpp)
    clim::handle(line.substr(8), g_climate);
    return;
  }
  if (line.rfind("TONE ", 0) == 0) {              // 0.8.84: the live tonemap - exposure / contrast in its constants (live_tone.hpp)
    tone::handle(line.substr(5));
    return;
  }
  if (line.rfind("SMOKE ", 0) == 0) {             // 0.8.85: the engine smoke's colour and opacity (smoke_tex.hpp)
    smoke::handle(line.substr(6));
    return;
  }
  if (line.rfind("LIGHT ", 0) == 0) {              // 0.8.83: the live climate - the sun pass's constants (live_light.hpp)
    light::handle(line.substr(6));
    return;
  }
#endif
  if (line == "QUIZ hide" || line.rfind("QUIZ show\t", 0) == 0 || line.rfind("QUIZ result\t", 0) == 0) {
    handle_quiz(line);                                   // 0.9.68: the ADR course test (quiz.hpp, LAB)
    return;
  }
  if (line == "DIALOG hide" || line.rfind("DIALOG show\t", 0) == 0) {   // 0.8.75: the scene dialogue (dialog.hpp)
    handle_dialog(line);
    return;
  }
  if (line.rfind("INSPECT ", 0) == 0) {          // 0.8.37: the pre-trip inspection on foot (inspect.hpp)
    handle_inspect(line);
    return;
  }
  if (line.rfind("PUMP ", 0) == 0) {             // 0.8.31: the pump card terminal (pump_terminal.hpp)
    handle_pump(line);
    return;
  }
  if (line.rfind("RADIAL ", 0) == 0) {           // 0.8.29: the radial menu (radial.hpp)
    handle_radial(line);
    return;
  }
  if (line.rfind("LIGHTS ", 0) == 0) {           // 0.8.28: police lights on the screen edges (police_lights.hpp)
    handle_lights(line);
    return;
  }
  if (line.rfind("SLEPT", 0) == 0) {             // 0.8.63: our sleep happened - the game's own rest timer too
    g_pending_slept = true;
    return;
  }
  if (line == "CAB sit" || line.rfind("CAB stand ", 0) == 0) { handle_cab(line); return; }   // 0.9.9
  if (line.rfind("PROMPTSTYLE ", 0) == 0) {      // 0.9.61: the prompts' look (1 split tile, 2 instrument strip, 3 orbit)
    const int s = std::atoi(line.c_str() + 12);
    tlprompt::g_style = (s >= 1 && s <= 3) ? s : 3;
    log_line("prompt", "look " + std::to_string(tlprompt::g_style.load()));
    return;
  }
  if (line == "CAB look wide" || line == "CAB look normal") {   // 0.9.24: the look limits, both ways alike
    g_look_free = line == "CAB look wide";             // 2026-11-09: turning on round, cab_tick wraps the head
    static float saved[4] = {0, 0, 0, 0}; static bool have = false;
    if (g_cam && g_cam->Cam_GetInteriorRotationLimits && g_cam->Cam_SetInteriorRotationLimits) {
      if (line == "CAB look wide") {
        float l[4] = {0, 0, 0, 0};
        if (!have && g_cam->Cam_GetInteriorRotationLimits(&l[0], &l[1], &l[2], &l[3])) {
          for (int k = 0; k < 4; ++k) saved[k] = l[k];
          have = true;
        }
        if (have) {
          // 0.9.61 (the maintainer: "standing you can only turn to the left"): the game's limits are left +, right - (def:
          // mouse_left_limit 210, mouse_right_limit -30); widening both to 210 went past half a turn - now 179 at most
          // 2026-11-09 (the maintainer: "camera poate face 360 in interior, dar se opreste la 360. nu te poti roti liber"): 200
          // both ways, and cab_tick turns the head back a full turn past 180 - never at a limit, so it turns on round
          const float m = 200.0f;
          log_line("cab", "look limits were " + std::to_string(saved[0]) + " " + std::to_string(saved[1]) + " " +
                              std::to_string(saved[2]) + " " + std::to_string(saved[3]));
          g_cam->Cam_SetInteriorRotationLimits(std::copysign(m, saved[0] == 0 ? 1.0f : saved[0]),
                                               std::copysign(m, saved[1] == 0 ? -1.0f : saved[1]), saved[2], saved[3]);
          log_line("cab", "look limits both ways " + std::to_string(m));
        }
      } else if (have) {
        g_cam->Cam_SetInteriorRotationLimits(saved[0], saved[1], saved[2], saved[3]);
        have = false;
        log_line("cab", "look limits back");
      }
    }
    return;
  }
  if (line.rfind("KITCHEN ", 0) == 0 || line == "KITCHEN points") {   // 0.8.92: the cab kitchen (kitchen.hpp)
    handle_kitchen(line.size() > 8 ? line : line + " ");
    return;
  }
  if (line.rfind("SLEEPM ", 0) == 0) {           // 0.8.63: the sleep hours dial (sleep_menu.hpp)
    handle_sleepm(line);
    return;
  }
  if (line.rfind("FLEET ", 0) == 0) {            // 0.8.61: Fleet in game (fleet.hpp)
    handle_fleet(line);
    return;
  }
  if (line.rfind("SHOP ", 0) == 0) { handle_shop(line); return; }   // 0.9.46: the shop window (shop_menu.hpp)
  if (line.rfind("CABANIM ", 0) == 0) { g_cab_anim = line.substr(8) == "1"; return; }   // 0.9.46: climb in / the fade
  if (line.rfind("CABPOSE ", 0) == 0) { handle_cabpose(line); return; }   // 0.9.46: the cab's camera poses
  if (line.rfind("INV ", 0) == 0) {              // 0.8.23: the inventory window (inventory.hpp)
    handle_inv(line);
    return;
  }
  std::istringstream in(line);
  std::string verb, id; long long amount = 0, expected = 0;
  if (line.rfind("BANKRANGE ", 0) == 0) {       // 0.5.15: confirm the bank from a refuel
    std::istringstream r(line.substr(10));
    long long lo = 0, hi = 0, secs = 0;
    r >> lo >> hi >> secs;
    if (!r.fail()) bank_range(lo, hi, secs);
    return;
  }
  if (line.rfind("TRAFFIC ", 0) == 0) {
    handle_traffic(line.substr(8));
    return;
  }
  if (line.rfind("KEY ", 0) == 0) {              // 0.8.15: the app caught one of our keys first (app_keys.py)
    const std::string act = line.substr(4);
    const std::string id = std::string(PLUGIN_NAME) + "." + act;
    if (act.rfind("CB.report_", 0) == 0) on_cb_report(id.c_str(), APP_KEY);
    else if (act.rfind("Phone.", 0) == 0) on_phone_key(id.c_str(), nullptr);
    else if (act == "Scale.weigh") on_weigh_key(id.c_str(), APP_KEY);
    else log_line("cmd", "key ignored: " + act.substr(0, 40));
    return;
  }
  // 2026-11-10: the old interior camera is gone (MotionCab is the cab camera); an older app still sends these
  if (line.rfind("CAMYIELD ", 0) == 0 || line.rfind("CAM ", 0) == 0) return;
  if (line.rfind("SHOPDOORS", 0) == 0) { shopdoor::handle(line.size() > 10 ? line.substr(10) : std::string()); return; }   // 0.9.43
  if (line.rfind("PLAYERFINDER ", 0) == 0) {           // 0.9.44: the player scan on / off (off by default)
    g_pl_finder = line.substr(13) == "1";
    log_line("player", std::string("player finder ") + (g_pl_finder.load() ? "ON (research)" : "off"));
    return;
  }
  if (line.rfind("SKIPMORE ", 0) == 0) { g_skip_more = line.substr(9) == "1"; return; }   // 0.9.42
  if (line.rfind("SLEEPFX ", 0) == 0) { g_fade_sleep = line.substr(8) == "1"; return; }   // 0.9.42: the moon + Zs
  if (line.rfind("SKIPFX ", 0) == 0) { handle_skipfx(line.substr(7)); return; }   // 0.9.64: the waiting screen
  if (line.rfind("SKIPBG ", 0) == 0) { handle_skipbg(line.substr(7)); return; }   // 0.9.67: its picture
  if (line.rfind("SKIP ", 0) == 0) {
    handle_skip(line.substr(5));
    return;
  }
  if (line == "FADE out" || line == "FADE in") {        // 0.8.44: the app's own black fade (sleep, scenes ...)
    if (line == "FADE out") fade_out_now(walk_fade_now()); else fade_in_now(walk_fade_now());
    log_line("cmd", line);
    return;
  }
  if (line.rfind("SKY ", 0) == 0) {
    handle_sky(line.substr(4));
    return;
  }
  if (line == "WALK look game" || line == "WALK look ours") {   // 0.9.7: who turns the head while walking
    g_look_game = line == "WALK look game";
    log_line("walk", std::string("look: ") + (g_look_game ? "the game's free camera (we never write the angle)" : "ours (old)"));
    return;
  }
  if (line.rfind("WALK camlock ", 0) == 0) {   // 0.9.5: which of the game's camera movements we lock while walking
    const int m = std::atoi(line.c_str() + 13);
    g_camlock_mask = (m < 0 || m > 3) ? 3 : m;
    log_line("walk", "camera lock mask " + std::to_string(g_camlock_mask.load()) + " (applies from the next walk)");
    return;
  }
  if (line.rfind("FOOT ", 0) == 0) { footfuel::handle(line.substr(5)); return; }   // 0.9.73: foot_fuel.hpp
  if (line.rfind("WASH ", 0) == 0) { washer::handle(line.substr(5)); return; }    // 2026-11-10: washer.hpp
  if (line.rfind("WALK skipin ", 0) == 0) {      // 0.9.70: see g_walk_skip_in
    const int m = std::atoi(line.c_str() + 12);
    g_walk_skip_in = m >= 1 && m <= 60 ? m : 0;
    return;
  }
  if (line.rfind("WALK reachdoor ", 0) == 0) {   // 0.9.69 (LAB): the 25 m tether may reach a station's shop door
    g_walk_reach_door = line.substr(15) == "1";
    log_line("walk", std::string("reach a shop door without the walk physics: ") + (g_walk_reach_door.load() ? "on" : "off"));
    return;
  }
  if (line.rfind("WALK watch", 0) == 0) {     // 0.7.11
    handle_walk(line.substr(5));
    return;
  }
  if (line.rfind("WALK start", 0) == 0 || line == "WALK stop" || line.rfind("WALK physics", 0) == 0 ||
      line.rfind("WALK drive", 0) == 0 || line.rfind("WALK keys", 0) == 0 || line.rfind("WALK steps ", 0) == 0 ||
      line.rfind("WALK cabsnd", 0) == 0) {   // 0.8.0; 0.9.33: cabsnd
    handle_walk_cmd(line.substr(5));
    return;
  }
  if (line.rfind("TELEPORT ", 0) == 0) { handle_teleport(line.substr(9)); return; }   // 0.9.38
  if (line == "SPAWN" || line.rfind("SPAWN ", 0) == 0) {   // 0.7.10
    handle_spawn(line.size() > 6 ? line.substr(6) : std::string());
    return;
  }
  if (line.rfind("RADIO3D ", 0) == 0) {       // 0.8.16: RADIO3D on <x> <y> <z> <gain> | RADIO3D off
    std::istringstream r(line.substr(8));
    std::string what; r >> what;
    Radio3dCmd c; c.set = true; c.on = what == "on";
    if (c.on) {
      float x = 0, y = 0, z = 0, g = 1;
      if (r >> x >> y >> z >> g && std::isfinite(x) && std::isfinite(y) && std::isfinite(z) && std::isfinite(g) &&
          std::fabs(x) < 5 && std::fabs(y) < 5 && std::fabs(z) < 5 && g >= 0 && g <= 4) {
        c.x = x; c.y = y; c.z = z; c.gain = g;
      }
    }
    { std::lock_guard<std::mutex> lk(g_cmd_mutex); g_pending_radio3d = c; }
    return;
  }
  if (line.rfind("SND ", 0) == 0) {           // 0.7.9
    handle_snd(line.substr(4));
    return;
  }
  if (line.rfind("APPDIR ", 0) == 0) {            // 2026-11-05: which app's data folder (base / dev) - see tl_data_dir
    const std::string w = line.substr(7);
    if (w == "base" || w == "dev") {
      const int v = w == "base" ? 1 : 0;
      if (g_app_dir_base.exchange(v) != v) {
        g_app_dir_phone = true;                    // the UI thread drops the other app's frame (page_map)
        g_app_dir_cities = true;                   // the game thread writes the cities where this app reads them
        log_line("app", std::string("data folder: ") + tl_data_dir());
      }
    }
    return;
  }
  if (line.rfind("WINDTYPE ", 0) == 0) {          // 0.9.47: the trees' sway (the climate's wind type) - a test
    const std::string arg = line.substr(9);
    g_windtype_req = arg == "restore" ? -1 : arg == "info" ? -2 : (std::max)(0, (std::min)(9, std::atoi(arg.c_str())));
    return;
  }
  if (line.rfind("WEATHER_RELEASE ", 0) == 0) {   // 0.6.0
    handle_weather(line.substr(16), true);
    return;
  }
  if (line == "WEATHERFX" || line.rfind("WEATHERFX ", 0) == 0) {   // 0.7.1: the storm look
    wx::Fx fx;
    if (!wx::parse_fx(line.size() > 10 ? line.substr(10) : std::string(), fx)) {
      log_line("weather", "weatherfx refused: " + line.substr(0, 80));
      return;
    }
    std::lock_guard<std::mutex> lk(g_cmd_mutex);
    g_wx_fx = fx; g_wx_fx_new = true;
    return;
  }
  if (line.rfind("WEATHER ", 0) == 0) {
    handle_weather(line.substr(8), false);
    return;
  }
  in >> verb >> id >> amount >> expected;
  if ((verb != "CHARGE" && verb != "CREDIT") || id.empty() || id.size() > 120 || in.fail()) {
    log_line("cmd", "ignored: " + line.substr(0, 80));
    return;
  }
  for (char c : id) if (!(isalnum((unsigned char)c) || c == '-' || c == '_' || c == ':' || c == '.')) return;
  const std::string res = verb == "CREDIT" ? bank_credit(id, amount, expected) : bank_charge(id, amount, expected);
  if (!res.empty()) snapshot_and_queue(verb == "CREDIT" ? "credit_result" : "charge_result", res);   // "" = queued
}
