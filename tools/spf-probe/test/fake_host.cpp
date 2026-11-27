// Fake SPF host: loads Trucker Life Core as a shared object, registers fake telemetry,
// and fires synthetic callbacks so the real probe code emits real JSON lines.
#include <SPF/SPF_API/SPF_Plugin.h>
#include <SPF/SPF_API/SPF_Telemetry_API.h>
#include <SPF/SPF_API/SPF_GameConsole_API.h>
#include <SPF/SPF_API/SPF_Camera_API.h>
#include <SPF/SPF_API/SPF_GameLog_API.h>
#include <SPF/SPF_API/SPF_KeyBinds_API.h>
#include <SPF/SPF_API/SPF_GameWorld_API.h>
#include <SPF/SPF_API/SPF_Climate_API.h>
#include <SPF/SPF_API/SPF_TelemetryData.h>
#include <SPF/SPF_API/SPF_Hooks_API.h>
#include <SPF/SPF_API/SPF_UI_API.h>
#include <SPF/SPF_API/SPF_Environment_API.h>
#include <string>
#include <cstdint>
#include <cstdlib>
#ifdef _WIN32
#include <windows.h>
#else
#include <dlfcn.h>
#endif
#include <chrono>
#include <cstdio>
#include <cstring>
#include <thread>

static SPF_Telemetry_GameState_Callback cb_gs;
static SPF_Telemetry_CommonData_Callback cb_common;
static SPF_Telemetry_TruckConstants_Callback cb_tc;
static SPF_Telemetry_TruckData_Callback cb_td;
static SPF_Telemetry_GameplayEvents_Callback cb_gp;
static SPF_Telemetry_WorldReload_Callback cb_wr;
static SPF_Telemetry_Controls_Callback cb_ctl;
static SPF_Telemetry_JobConstants_Callback cb_jc;
static SPF_Telemetry_JobData_Callback cb_jd;
static SPF_Telemetry_Callback_Handle* r_jc(SPF_Telemetry_Handle*, SPF_Telemetry_JobConstants_Callback c, void*) { cb_jc = c; return nullptr; }
static SPF_Telemetry_Callback_Handle* r_jd(SPF_Telemetry_Handle*, SPF_Telemetry_JobData_Callback c, void*) { cb_jd = c; return nullptr; }

static SPF_Telemetry_Handle* ctx(const char*) { return reinterpret_cast<SPF_Telemetry_Handle*>(0x1); }
static SPF_Telemetry_Callback_Handle* r_gs(SPF_Telemetry_Handle*, SPF_Telemetry_GameState_Callback c, void*) { cb_gs = c; return nullptr; }
static SPF_Telemetry_Callback_Handle* r_cd(SPF_Telemetry_Handle*, SPF_Telemetry_CommonData_Callback c, void*) { cb_common = c; return nullptr; }
static SPF_Telemetry_Callback_Handle* r_tc(SPF_Telemetry_Handle*, SPF_Telemetry_TruckConstants_Callback c, void*) { cb_tc = c; return nullptr; }
static SPF_Telemetry_Callback_Handle* r_td(SPF_Telemetry_Handle*, SPF_Telemetry_TruckData_Callback c, void*) { cb_td = c; return nullptr; }
static SPF_Telemetry_Callback_Handle* r_gp(SPF_Telemetry_Handle*, SPF_Telemetry_GameplayEvents_Callback c, void*) { cb_gp = c; return nullptr; }
static SPF_Telemetry_Callback_Handle* r_ctl(SPF_Telemetry_Handle*, SPF_Telemetry_Controls_Callback c, void*) { cb_ctl = c; return nullptr; }
static SPF_Telemetry_Callback_Handle* r_wr(SPF_Telemetry_Handle*, SPF_Telemetry_WorldReload_Callback c, void*) { cb_wr = c; return nullptr; }
// Fake reflection: offsets of the "bank" fields inside our planted object.
static uintptr_t fake_offset(const char* cls, const char* attr) {
  // 0.5.9: the economy unit (clock + pointers) and the player unit
  if (!std::strcmp(cls, "economy")) return !std::strcmp(attr, "game_time") ? 0x10 : !std::strcmp(attr, "bank") ? 0x18
                                         : !std::strcmp(attr, "player") ? 0x20 : 0;
  if (!std::strcmp(cls, "player")) return !std::strcmp(attr, "driving_time") ? 0x30 : !std::strcmp(attr, "last_sleep_time") ? 0x34
                                        : !std::strcmp(attr, "time_since_mandatory_break") ? 0x38 : !std::strcmp(attr, "on_break_time") ? 0x3c
                                        : !std::strcmp(attr, "my_truck") ? 0x40 : !std::strcmp(attr, "current_job") ? 0x48 : 0;
  if (!std::strcmp(cls, "player_job")) return !std::strcmp(attr, "company_truck") ? 0x28 : 0;
  // 0.5.12: vehicle -> accessories array, the paint job colors
  if (!std::strcmp(cls, "vehicle")) return !std::strcmp(attr, "accessories") ? 0x30 : 0;
  if (!std::strcmp(cls, "vehicle_paint_job_accessory"))
    return !std::strcmp(attr, "base_color") ? 0x20 : !std::strcmp(attr, "mask_r_color") ? 0x2c
         : !std::strcmp(attr, "mask_g_color") ? 0x38 : !std::strcmp(attr, "mask_b_color") ? 0x44 : 0;
  if (std::strcmp(cls, "bank") != 0) return 0;
  if (!std::strcmp(attr, "money_account")) return 0x40;
  if (!std::strcmp(attr, "coinsurance_ratio")) return 0x48;
  if (!std::strcmp(attr, "loan_limit")) return 0x4c;
  if (!std::strcmp(attr, "app_enabled")) return 0x50;
  if (!std::strcmp(attr, "overdraft")) return 0x51;
  return 0;
}
static const int kFakeVtable[4] = {1, 2, 3, 4};   // lives inside this EXE's image
static unsigned char* plant(uintptr_t vtable, int64_t money) {
  auto* obj = static_cast<unsigned char*>(std::calloc(1, 0x100));
  std::memcpy(obj, &vtable, 8);
  std::memcpy(obj + 0x40, &money, 8);
  float ratio = 0.7063f; std::memcpy(obj + 0x48, &ratio, 4);
  uint32_t limit = 3125; std::memcpy(obj + 0x4c, &limit, 4);
  obj[0x50] = 1; obj[0x51] = 0;
  return obj;
}
static void pause_ms(int ms) { std::this_thread::sleep_for(std::chrono::milliseconds(ms)); }

static uint32_t g_sim_time = 1000;
static bool yes() { return true; }
static float fake_temp() { return 12.5f; }
static int32_t fake_mode() { return 1; }
static float fake_bad() { return 0.6f; }
static uint32_t fake_get_time() { return g_sim_time; }
static void fake_set_time(uint32_t t) { g_sim_time = t; std::fprintf(stderr, "SIMTIME: %u\n", t); }
static uint32_t fake_dow() { return 3; }
static uint32_t city_count() { return 2; }
static int city_name(uint32_t i, char* b, int n) { const char* s = i ? "Yuma" : "Calgary"; std::snprintf(b, n, "%s", s); return (int)std::strlen(s); }
static uint32_t city_uid(uint32_t i) { return 100 + i; }
static bool city_pos(uint32_t uid, float* x, float* y, float* z) { *x = uid == 101 ? -45000.0f : 9000.0f; *y = 0; *z = uid == 101 ? 30000.0f : -80000.0f; return true; }
static SPF_Keybind_Callback_Ex g_kb_cb = nullptr;
static int g_kb_count = 0;
static SPF_KeyBinds_Handle* kb_ctx(const char*) { return reinterpret_cast<SPF_KeyBinds_Handle*>(0x2); }
static void kb_reg(SPF_KeyBinds_Handle*, const char* action, SPF_Keybind_Callback_Ex cb, void*) {
  if (action && std::strncmp(action, "CB.", 3) == 0) g_kb_cb = cb;   // the CB report keys (the phone has its own)
  ++g_kb_count;
}
static SPF_GameLog_Callback_t g_log_cb = nullptr;
static SPF_GameLog_Handle* gl_ctx(const char*) { return reinterpret_cast<SPF_GameLog_Handle*>(0x3); }
static SPF_GameLog_Callback_Handle* gl_reg(SPF_GameLog_Handle*, SPF_GameLog_Callback_t cb, void*) { g_log_cb = cb; return nullptr; }
static float g_seat[3] = {0.1f, 1.2f, 0.3f};
static float g_roll = 0.0f;
static int g_seat_sets = 0;
static bool cam_cur(SPF_CameraType* t) { *t = SPF_CAMERA_INTERIOR; return true; }
static bool seat_get(float* x, float* y, float* z) { *x = g_seat[0]; *y = g_seat[1]; *z = g_seat[2]; return true; }
static void seat_set(float x, float y, float z) { g_seat[0] = x; g_seat[1] = y; g_seat[2] = z; ++g_seat_sets; }
static bool roll_get(float* r) { *r = g_roll; return true; }
static void roll_set(float r) { g_roll = r; }
static float g_head[2] = {0.0f, 0.0f};
static int g_head_sets = 0;
static bool head_get(float* y, float* p) { *y = g_head[0]; *p = g_head[1]; return true; }
static void head_set(float y, float p) { g_head[0] = y; g_head[1] = p; ++g_head_sets; }
static float g_lim[4] = {-100.0f, 100.0f, 60.0f, -60.0f};   // 0.5.11: head turn limits (degrees here)
static float g_lim_widest = 0;
static bool lim_get(float* l, float* r, float* u, float* d) { *l = g_lim[0]; *r = g_lim[1]; *u = g_lim[2]; *d = g_lim[3]; return true; }
static void lim_set(float l, float r, float u, float d) {
  g_lim[0] = l; g_lim[1] = r; g_lim[2] = u; g_lim[3] = d;
  if (r > g_lim_widest) g_lim_widest = r;
}
static size_t az_count() { return 0; }
static bool fov_get(float* h, float* v) { *h = 70.0f; *v = 45.0f; return true; }   // degrees, like the game
static float g_text_x = -1, g_text_y = -1;   // where the phone clock was drawn (0.5.6: in the cab)
// 0.5.9: multiplayer status, from the environment variable FAKE_MP ("None" when unset, "-" = no Environment API)
static SPF_Environment_Handle* env_ctx(const char*) { return reinterpret_cast<SPF_Environment_Handle*>(0x4); }
static int env_mp(SPF_Environment_Handle*, char* b, int n) {
  const char* s = std::getenv("FAKE_MP"); if (!s) s = "None";
  std::snprintf(b, n, "%s", s); return (int)std::strlen(s);
}
static int g_console_calls = 0;
static void con_exec(const char* cmd) {   // records what the probe asks the game console to run
  ++g_console_calls;
  std::fprintf(stderr, "CONSOLE: %s\n", cmd);
}

// 0.5.4: a fake ImGui layer, enough for the phone overlay: counts what gets drawn
static SPF_DrawCallback g_draw_cb = nullptr;
static int g_draws = 0;
static std::string g_texts;
// a fake ImDrawList: the probe moves vertices of the phone in the cab (0.5.7); text adds one marker vertex
struct FakeVert { float x, y, u, v; uint32_t col; };
static FakeVert g_vtx[200000];
static struct { int cs, cc; void* cd; int is, ic; void* id; int vs, vc; void* vd; } g_fake_dl = {0, 0, nullptr, 0, 0, nullptr, 0, 200000, g_vtx};
static int g_clock_vtx = -1;
static SPF_DrawList_Handle fg() { return reinterpret_cast<SPF_DrawList_Handle>(&g_fake_dl); }
static void vp_size(float* x, float* y) { *x = 1920; *y = 1080; }
static float ui_dt() { return 0.05f; }
static double g_ui_time = 0;
static double ui_time() { return g_ui_time; }
static void win_pos(float, float, SPF_Cond) {}
static void win_size(float, float, SPF_Cond) {}
static void rect_f(SPF_DrawList_Handle, float, float, float, float, uint32_t, float, SPF_DrawFlags) { ++g_draws; }
static void rect_o(SPF_DrawList_Handle, float, float, float, float, uint32_t, float, SPF_DrawFlags, float) { ++g_draws; }
static void rect_mc(SPF_DrawList_Handle, float, float, float, float, uint32_t, uint32_t, uint32_t, uint32_t) { ++g_draws; }
static void circle_f(SPF_DrawList_Handle, float, float, float, uint32_t, int) { ++g_draws; }
static void text_f(SPF_DrawList_Handle, SPF_Font, float, float x, float y, uint32_t, const char* t, float) {
  ++g_draws; g_texts += t; g_texts += "|";
  if (std::strcmp(t, "12:34") == 0) { g_text_x = x; g_text_y = y; g_clock_vtx = g_fake_dl.vs; }
  if (g_fake_dl.vs < 200000) g_vtx[g_fake_dl.vs++] = FakeVert{x, y, 0, 0, 0};
}
static void calc_f(SPF_Font, float size, const char* t, float* w, float* h) { *w = 0.5f * size * (float)std::strlen(t); *h = size; }
static void path_clear(SPF_DrawList_Handle) {}
static void path_arc(SPF_DrawList_Handle, float, float, float, float, float, int) {}
static void path_stroke(SPF_DrawList_Handle, uint32_t, SPF_DrawFlags, float) { ++g_draws; }
static void poly_f(SPF_DrawList_Handle, const float*, const float*, int n, uint32_t) { if (n > 2) ++g_draws; }
static void poly_l(SPF_DrawList_Handle, const float*, const float*, int n, uint32_t, SPF_DrawFlags, float) { if (n > 1) ++g_draws; }
static void reg_draw(const char*, const char*, SPF_DrawCallback cb, void*, SPF_WindowFlags) { g_draw_cb = cb; }

int main(int argc, char** argv) {
  if (argc < 2) { std::fprintf(stderr, "usage: fake_host <TruckerLifeCore.dll|libTruckerLifeCore.so>\n"); return 2; }
#ifdef _WIN32
  HMODULE h = LoadLibraryA(argv[1]);
  if (!h) { std::fprintf(stderr, "LoadLibrary failed: %lu\n", GetLastError()); return 1; }
  auto getp = reinterpret_cast<bool (*)(SPF_Plugin_Exports*)>(
      reinterpret_cast<void*>(GetProcAddress(h, "SPF_GetPlugin")));
#else
  void* h = dlopen(argv[1], RTLD_NOW);
  if (!h) { std::fprintf(stderr, "dlopen: %s\n", dlerror()); return 1; }
  auto getp = reinterpret_cast<bool (*)(SPF_Plugin_Exports*)>(dlsym(h, "SPF_GetPlugin"));
#endif
  if (!getp) { std::fprintf(stderr, "SPF_GetPlugin export not found\n"); return 1; }
  SPF_Plugin_Exports ex{}; getp(&ex);
  SPF_Telemetry_API tel{};
  tel.Tel_RegisterForControls = r_ctl;
  tel.Tel_RegisterForJobConstants = r_jc; tel.Tel_RegisterForJobData = r_jd;
  tel.Tel_GetContext = ctx; tel.Tel_RegisterForGameState = r_gs; tel.Tel_RegisterForCommonData = r_cd;
  tel.Tel_RegisterForTruckConstants = r_tc; tel.Tel_RegisterForTruckData = r_td;
  tel.Tel_RegisterForGameplayEvents = r_gp; tel.Tel_RegisterForWorldReload = r_wr;
  SPF_Hooks_API hooks{};
  hooks.Reflection_GetAttributeOffset = fake_offset;
  SPF_GameConsole_API console{}; console.GCon_ExecuteCommand = con_exec;
  SPF_Climate_API climate{}; climate.CL_IsReady = yes; climate.GetBlendedTemperature = fake_temp;
  climate.CL_GetWeatherMode = fake_mode; climate.CL_GetBadWeatherFactor = fake_bad;
  SPF_GameWorld_API world{}; world.GW_IsReady = yes; world.GW_GetSimulationTime = fake_get_time;
  world.GW_SetSimulationTime = fake_set_time; world.GW_GetDayOfWeek = fake_dow;
  world.GW_GetCityCount = city_count; world.GW_GetCityName = city_name; world.GW_GetCityUid = city_uid;
  world.GW_GetCityPosition = city_pos;
  SPF_Core_API core{}; core.telemetry = &tel; core.hooks = &hooks; core.console = &console;
  core.climate = &climate; core.gameworld = &world;
  SPF_KeyBinds_API keybinds{}; keybinds.Kbind_GetContext = kb_ctx; keybinds.Kbind_Register_Ex = kb_reg;
  SPF_GameLog_API gamelog{}; gamelog.GLog_GetContext = gl_ctx; gamelog.GLog_RegisterCallback = gl_reg;
  core.keybinds = &keybinds; core.gamelog = &gamelog;
  SPF_Camera_API camera{}; camera.Cam_GetCurrentCamera = cam_cur; camera.Cam_GetInteriorSeatPos = seat_get;
  camera.Cam_SetInteriorSeatPos = seat_set; camera.Cam_GetInteriorRoll = roll_get; camera.Cam_SetInteriorRoll = roll_set;
  camera.Cam_GetInteriorHeadRot = head_get; camera.Cam_SetInteriorHeadRot = head_set; camera.Cam_GetInteriorFinalFov = fov_get;
  camera.Cam_GetInteriorRotationLimits = lim_get; camera.Cam_SetInteriorRotationLimits = lim_set;
  camera.Cam_GetInteriorAzimuthOverridesCount = az_count;
  core.camera = &camera;
  SPF_Environment_API env{}; env.Env_GetContext = env_ctx; env.Env_GetMultiplayerStatus = env_mp;
  const char* fake_mp = std::getenv("FAKE_MP");
  if (!(fake_mp && std::strcmp(fake_mp, "-") == 0)) core.environment = &env;
  ex.OnLoad(nullptr); ex.OnActivated(&core);
  static SPF_UI_API ui{};
  ui.UI_GetForegroundDrawList = fg; ui.UI_GetMainViewportSize = vp_size; ui.UI_GetDeltaTime = ui_dt; ui.UI_GetTime = ui_time;
  ui.UI_SetWindowPos = win_pos; ui.UI_SetWindowSize = win_size; ui.UI_DrawList_AddRectFilled = rect_f;
  ui.UI_DrawList_AddRect = rect_o; ui.UI_DrawList_AddRectFilledMultiColor = rect_mc; ui.UI_DrawList_AddCircleFilled = circle_f;
  ui.UI_DrawList_AddTextWithFont = text_f; ui.UI_CalcTextSizeWithFont = calc_f; ui.UI_DrawList_PathClear = path_clear;
  ui.UI_DrawList_PathArcTo = path_arc; ui.UI_DrawList_PathStroke = path_stroke; ui.UI_RegisterDrawCallbackWithFlags = reg_draw; ui.UI_DrawList_AddConvexPolyFilled = poly_f; ui.UI_DrawList_AddPolyline = poly_l;
  if (ex.OnRegisterUI) ex.OnRegisterUI(&ui);
  pause_ms(1500);

  SPF_GameState gs{}; gs.paused = false; cb_gs(&gs, nullptr);
  SPF_CommonData cd{}; cd.game_time = 1000; cd.next_rest_stop = 120; cb_common(&cd, nullptr);
  SPF_TruckConstants tc{}; std::strcpy(tc.id, "peterbilt.579"); std::strcpy(tc.brand, "Peterbilt");
  std::strcpy(tc.name, "579"); tc.fuel_capacity = 568.0f; cb_tc(&tc, nullptr);
  SPF_TruckData td{}; td.fuel_amount = 100.0f; td.speed = 0.0f; td.parking_brake = true;
  td.engine_enabled = false; td.electric_enabled = true;
  td.world_placement.position.x = -45123.456789; td.world_placement.position.y = 12.5;
  if (g_kb_cb) g_kb_cb("TruckerLifeCore.CB.report_police", nullptr);   // the player pressed "report police"
  if (g_log_cb) g_log_cb("01:00:43.666 : [trigger] Handled action (Weigh check (default))", nullptr);
  if (g_log_cb) g_log_cb("01:00:59.795 : <ERROR> something else", nullptr);
  td.world_placement.position.z = 30100.25; td.cruise_control_speed = 25.0f; cb_td(&td, nullptr);
  SPF_Controls ctl{}; ctl.userInput.steering = 0.25f; ctl.userInput.throttle = 0.5f;
  if (cb_ctl) cb_ctl(&ctl, nullptr);
  SPF_JobConstants jc{}; std::strcpy(jc.job_market, "quick_job"); std::strcpy(jc.cargo_name, "Film \"Bales\"");
  std::strcpy(jc.source_city, "Glasgow"); std::strcpy(jc.destination_city, "Columbus");
  jc.income = 51234; jc.planned_distance_km = 1342;
  if (cb_jc) cb_jc(&jc, nullptr);
  SPF_JobData jd{}; jd.on_job = true; if (cb_jd) cb_jd(&jd, nullptr);
  pause_ms(1100);

  // 0.5.3: standing still without input (red light): the bored driver looks around, then drives on
  ctl.userInput.steering = 0.0f; ctl.userInput.throttle = 0.0f; if (cb_ctl) cb_ctl(&ctl, nullptr);
  for (int i = 0; i < 800; ++i) { cb_td(&td, nullptr); pause_ms(15); }
  std::fprintf(stderr, "LOOKED: %d\n", g_head_sets);
  td.speed = 10.0f;
  for (int i = 0; i < 60; ++i) { cb_td(&td, nullptr); pause_ms(15); }
  td.speed = 0.0f;

  // refuel episode: fuel rises over several heartbeats while stationary
  for (int i = 0; i < 4; ++i) { td.fuel_amount += 60.0f; cb_td(&td, nullptr); pause_ms(1050); }
  for (int i = 0; i < 4; ++i) pause_ms(1050);  // idle heartbeats close the episode

  SPF_GameplayEvents ev{};
  ev.player_fined.fine_amount = 250; std::strcpy(ev.player_fined.fine_offence, "speeding");
  cb_gp("player.fined", &ev, nullptr);
  ev = SPF_GameplayEvents{};
  ev.job_delivered.revenue = 12345; ev.job_delivered.earned_xp = 400; ev.job_delivered.cargo_damage = 0.02f;
  ev.job_delivered.distance_km = 512.5f; ev.job_delivered.delivery_time = 600;
  ev.job_delivered.auto_park_used = false; ev.job_delivered.auto_load_used = true;
  cb_gp("job.delivered", &ev, nullptr);
  pause_ms(1100);

  // sleep: clock jumps 9h, rest timer resets
  cd.game_time = 1000 + 540; cd.next_rest_stop = 660; cb_common(&cd, nullptr);
  pause_ms(1100);

  // ferry with awkward strings, then another clock jump (must NOT be a sleep)
  ev = SPF_GameplayEvents{};
  ev.ferry_used.pay_amount = 150;
  std::strcpy(ev.ferry_used.source_name, "Port \"Alpha\" \\ Ünïcødé\ttab");
  std::strcpy(ev.ferry_used.target_name, "Beta"); std::strcpy(ev.ferry_used.source_id, "port_a");
  std::strcpy(ev.ferry_used.target_id, "port_b");
  cb_gp("player.use.ferry", &ev, nullptr);
  pause_ms(1100);
  cd.game_time = 1540 + 300; cd.next_rest_stop = 800; cb_common(&cd, nullptr);
  pause_ms(1100);

  unsigned char* bank = plant(reinterpret_cast<uintptr_t>(&kFakeVtable[0]), 2868);
  unsigned char* decoy = plant(0x1234, 2868);          // vtable outside the EXE: must be ignored
  // Structurally valid decoys: same shape as a bank; one even holds the same money.
  unsigned char* twin = plant(reinterpret_cast<uintptr_t>(&kFakeVtable[0]), 2868);
  unsigned char* other = plant(reinterpret_cast<uintptr_t>(&kFakeVtable[0]), 5000);
  // 0.5.9: economy -> player. The real economy has today's clock (1840); a stale copy has yesterday's.
  auto unit = [](uint32_t clock, void* bank_ptr, void* player_ptr) {
    auto* o = static_cast<unsigned char*>(std::calloc(1, 0x100));
    uintptr_t vt = reinterpret_cast<uintptr_t>(&kFakeVtable[0]); std::memcpy(o, &vt, 8);
    std::memcpy(o + 0x10, &clock, 4); std::memcpy(o + 0x18, &bank_ptr, 8); std::memcpy(o + 0x20, &player_ptr, 8);
    return o;
  };
  unsigned char* player = unit(0, nullptr, nullptr);
  int32_t pv[4] = {121, 960, 240, 0}; std::memcpy(player + 0x30, pv, sizeof(pv));
  // 0.5.12: the player's truck with three accessories; only the middle one is a paint job (sane colors)
  unsigned char* truck = unit(0, nullptr, nullptr);
  unsigned char* acc[3] = {unit(0, nullptr, nullptr), unit(0, nullptr, nullptr), unit(0, nullptr, nullptr)};
  const float junk[12] = {5, 7, 1e9f, 0, 2, 3, 4, 5, 6, 7, 8, 9};
  const float paint[12] = {0.366f, 0.328f, 0.279f, 1, 0, 0, 0, 1, 0, 0, 0, 1};
  std::memcpy(acc[0] + 0x20, junk, sizeof(junk)); std::memcpy(acc[1] + 0x20, paint, sizeof(paint));
  std::memcpy(acc[2] + 0x20, junk, sizeof(junk));
  auto* list = static_cast<unsigned char**>(std::calloc(3, sizeof(void*)));
  for (int k = 0; k < 3; ++k) list[k] = acc[k];
  uint64_t arr[3] = {reinterpret_cast<uint64_t>(list), 3, 8}; std::memcpy(truck + 0x30, arr, sizeof(arr));
  if (std::getenv("FAKE_QUICK_JOB")) {          // no own truck: the quick job's company truck
    unsigned char* job = unit(0, nullptr, nullptr);
    std::memcpy(job + 0x28, &truck, 8); std::memcpy(player + 0x48, &job, 8);
  } else {
    std::memcpy(player + 0x40, &truck, 8);
  }
  unsigned char* economy = unit(1840, bank, player);
  unsigned char* stale = unit(400, bank, player);
  (void)economy; (void)stale;
#ifdef _WIN32
  if (std::getenv("FAKE_HOST_DEBUG")) {
    char hex[32]; std::snprintf(hex, sizeof hex, "%llx", (unsigned long long)(uintptr_t)bank);
    _putenv_s("SPFPROBE_DEBUG_ADDR", hex);
  }
#endif
  ex.OnWorldUnloaded(); ex.OnGameWorldReady(); cb_wr(nullptr);
#ifdef _WIN32
  pause_ms(9000);                                       // probe scans 5 s after world_ready
  // A $200 fine: the real bank drops by 200, the twin by 100 at the same moment.
  int64_t after_fine = 2868 - 200; std::memcpy(bank + 0x40, &after_fine, 8);
  int64_t twin_after = 2868 - 100; std::memcpy(twin + 0x40, &twin_after, 8);
  SPF_GameplayEvents fine{}; fine.player_fined.fine_amount = 200; std::strcpy(fine.player_fined.fine_offence, "speeding");
  cb_gp("player.fined", &fine, nullptr);
  pause_ms(9000);
#else
  pause_ms(700);
#endif
  (void)decoy; (void)other;
  if (std::getenv("FAKE_HOST_DEBUG")) {
    int64_t final_money; std::memcpy(&final_money, bank + 0x40, 8);
    std::fprintf(stderr, "FINAL planted bank money in host memory: %lld\n", (long long)final_money);
  }
#ifdef _WIN32
  if (std::getenv("FAKE_HOST_DEBUG")) {
    MEMORY_BASIC_INFORMATION m{};
    VirtualQuery(bank, &m, sizeof(m));
    std::fprintf(stderr, "planted bank at %p region base %p size %zu state %lx type %lx protect %lx\n",
                 (void*)bank, m.BaseAddress, (size_t)m.RegionSize, m.State, m.Type, m.Protect);
  }
#endif
  if (g_draw_cb) {                       // the companion sent HUD / TOAST / PHONE: draw a few frames
    for (int page = 0; page < 4; ++page)
      for (int f = 0; f < 20; ++f) { g_ui_time += 0.05; g_draw_cb(&ui, nullptr); }
  }
  std::fprintf(stderr, "DRAWS: %d\n", g_draws);
  if (g_clock_vtx >= 0) { g_text_x = g_vtx[g_clock_vtx].x; g_text_y = g_vtx[g_clock_vtx].y; }   // where it ended up
  std::fprintf(stderr, "CLOCK_AT: %.0f %.0f\n", g_text_x, g_text_y);
  std::fprintf(stderr, "TEXTS: %s\n", g_texts.substr(0, 4000).c_str());
  std::fprintf(stderr, "CAMSETS: %d\n", g_seat_sets);
  std::fprintf(stderr, "HEADSETS: %d HEAD: %.3f %.3f\n", g_head_sets, g_head[0], g_head[1]);
  std::fprintf(stderr, "SEAT: %.3f %.3f %.3f ROLL: %.3f\n", g_seat[0], g_seat[1], g_seat[2], g_roll);
  ex.OnUnload();
  std::fprintf(stderr, "LIMITS: widest %.1f now %.1f %.1f\n", g_lim_widest, g_lim[0], g_lim[1]);
  return 0;
}
