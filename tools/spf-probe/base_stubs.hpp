// 0.9.47: Trucker Life Base core (-DTL_BASE, docs/MODULAR_BASE.md "The core"): the names of the parts Base does not
// have, doing nothing - only empty stand-ins, so probe_plugin.cpp and hud_overlay.hpp build unchanged. Nothing of
// those parts is in here. Included by hud_overlay.hpp in place of shop / fleet / police lights (the rest below it).
// 0.9.56 (2026-11-06): the sleep hours dial is Base's now (the Sleep anywhere addon) - sleep_menu.hpp, not a stand-in.
// 0.9.57 (2026-11-06): the pump's card terminal is Base's now (the Real Economy addon) - pump_terminal.hpp.
#pragma once

// the windows and their mouse (shop, fleet, sleep dial, pump terminal, dialogue, the laptop page)
std::atomic<bool> g_fleet_open{false};
bool g_shop_shown = false, g_fleet_shown = false, g_dlg_mouse = false;
inline std::atomic<int> g_cabctl_req{0};
inline double lights_now() {
  return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}
inline void shop_frame(SPF_UI_API*) {}
inline void fleet_frame(SPF_UI_API*) {}
inline void draw_lights(SPF_UI_API*, float, float) {}
inline void dialog_frame(SPF_UI_API*, float, float) {}
inline void quiz_frame(SPF_UI_API*, float, float) {}   // 0.9.68: the ADR course test is in the full core only
inline void register_shop(SPF_UI_API*) {}
inline void register_fleet(SPF_UI_API*) {}
// the commands of those parts: read and dropped
inline void handle_shop(const std::string&) {}
inline void handle_fleet(const std::string&) {}
inline void handle_dialog(const std::string&) {}
inline void handle_quiz(const std::string&) {}
inline void handle_lights(const std::string&) {}
inline void shop_game_tick() {}
inline void fleet_game_tick() {}
namespace scr {
inline std::atomic<bool> g_open{false};
inline bool g_shown = false;
inline void frame(SPF_UI_API*) {}
inline void handle(const std::string&) {}
}  // namespace scr
namespace rinv {
inline void frame(SPF_UI_API*, float, float) {}
inline void request() {}
}  // namespace rinv
namespace post { inline void handle(const std::string&) {} }
namespace tone { inline void handle(const std::string&) {} }
namespace light { inline void handle(const std::string&) {} }
namespace clim {
inline double now_s() { return 0; }
inline void tick(const SPF_Climate_API*, double) {}
inline void handle(const std::string&, const SPF_Climate_API*) {}
}  // namespace clim
namespace shopdoor {
inline std::atomic<int> g_prompt{-1};
inline int at_door(double, double, double, double*) { return -1; }
inline void handle(const std::string&) {}
}  // namespace shopdoor
