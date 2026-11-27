#include <SPF/SPF_API/SPF_Plugin.h>
#include <SPF/SPF_API/SPF_Manifest_API.h>
#include <SPF/SPF_API/SPF_GameConsole_API.h>
#include <SPF/SPF_API/SPF_Climate_API.h>
#include <SPF/SPF_API/SPF_GameWorld_API.h>
#include <SPF/SPF_API/SPF_Vehicle_API.h>
#include <SPF/SPF_API/SPF_KeyBinds_API.h>
#include <SPF/SPF_API/SPF_GameLog_API.h>
#include <SPF/SPF_API/SPF_Camera_API.h>
#include <SPF/SPF_API/SPF_Environment_API.h>
#include <SPF/SPF_API/SPF_UI_API.h>
#include <SPF/SPF_API/SPF_VirtInput_API.h>
#include <SPF/SPF_API/SPF_Icons.h>
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <mutex>
#include <random>
#include <deque>
#include <cstdio>
#include <cstdlib>
#include <cctype>
#include <SPF/SPF_API/SPF_Telemetry_API.h>
#include <SPF/SPF_API/SPF_TelemetryData.h>
// 0.9.47 (the maintainer's Base test: the phone map flipped between two old zooms - the core read the dev app's frames):
// the app's data folder under %LOCALAPPDATA% - Base: TruckerLifeBase; the dev app / the Dev addon: ATSDriverExpenses
#ifdef TL_BASE
#define TL_DATA_DIR "TruckerLifeBase"
#else
#define TL_DATA_DIR "ATSDriverExpenses"
#endif
// 2026-11-05 (the maintainer's phone showed Fargo and a radar from last night, the truck at Edmonton): the FULL core (licensed
// PCs, the dev tier) also runs under the Base app - with its folder fixed at compile time it read the dev app's old
// phone frames and wrote the game's cities where Base never looks. The app says which it is - "APPDIR base" /
// "APPDIR dev": one of two fixed names, never a path. Until it says, the build's own default (TL_DATA_DIR).
#include <atomic>
#include <string>
static std::atomic<int> g_app_dir_base{
#ifdef TL_BASE
  1
#else
  0
#endif
};
inline const char* tl_data_dir() { return g_app_dir_base.load() ? "TruckerLifeBase" : "ATSDriverExpenses"; }
inline const wchar_t* tl_data_dir_w() { return g_app_dir_base.load() ? L"TruckerLifeBase" : L"ATSDriverExpenses"; }
// set by APPDIR (the IPC thread); the game thread rewrites the cities, the UI thread drops the other app's phone frame
static std::atomic<bool> g_app_dir_cities{false}, g_app_dir_phone{false};
#define TL_WIDE2(x) L##x
#define TL_WIDE(x) TL_WIDE2(x)
#include "weather_control.hpp"   // 0.6.0: WEATHER / WEATHER_RELEASE (game weather from the app)

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <tlhelp32.h>
#include <shellapi.h>
#include <d3d11.h>               // 0.8.8: the cab phone screen (screen_stream.hpp)
#include <d3d11_1.h>             // 0.8.77: constant buffer ranges (render_inventory.hpp)
#pragma comment(lib, "ws2_32.lib")
#pragma comment(lib, "shell32.lib")
using socket_t = SOCKET;
static constexpr socket_t INVALID_SOCK = INVALID_SOCKET;
static void close_socket(socket_t s) { closesocket(s); }
#else
#include <arpa/inet.h>
#include <sys/socket.h>
#include <unistd.h>
using socket_t = int;
static constexpr socket_t INVALID_SOCK = -1;
static void close_socket(socket_t s) { close(s); }
#endif

#include <atomic>
#include <set>
#include <vector>
#include <chrono>
#include <cmath>
#include <climits>
#include <iomanip>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <cstring>
#include <ctime>
#include <deque>
#include <map>
#include <unordered_map>
#include <unordered_set>
#include <functional>
#include <mutex>
#include <sstream>
#include "sound_test.hpp"        // 0.7.9: SND - the game's sound engine, first look
#include "radio3d.hpp"           // 0.8.16: the app's radio through the game's sound, from the dash
#include "walk_physx.hpp"        // REQ_056: opt-in PhysX ground / capsule POC
#include "walk_mode.hpp"         // 0.8.0: walk-around (the free camera kept to a walking person)
#include "bump_detector.hpp"     // 0.8.7: jolts from the road (the twin of companion/bumps.py)
#include <string>
#include <thread>

namespace {
// 0.9.6 (the maintainer 2026-10-30: "rename the probe"): the SPF plugin is Trucker Life Core - the name is the folder, the
// DLL and the log (spfPlugins/TruckerLifeCore/TruckerLifeCore.dll, logs/TruckerLifeCore.log). Up to 0.9.5 it was
// SPFProbe; the app moves an old SPFProbe folder over (companion/plugin_housekeeping.migrate_core).
// SPF names a plugin after its folder (spfPlugins/<name>/<name>.dll), so the name is read from our own DLL's file name:
// right even while an older app still has us in the old SPFProbe folder (until it moves it), "TruckerLifeCore" else.
const std::string& plugin_name();
#define PLUGIN_NAME (plugin_name().c_str())
constexpr const char* HOST = "127.0.0.1";
constexpr unsigned short PORT = 37651;

// --- Plain-file diagnostics log ---------------------------------------
//
// Deliberately does not go through any SPF-provided logging API: this
// project has never had verified access to the real SPF-Framework source
// in the environment these changes are authored in, so no SPF logging
// function signature can be trusted. Writing our own log file next to
// TruckerLifeCore.dll needs nothing beyond plain C file I/O and is always
// writable, since the install step just wrote TruckerLifeCore.dll into that same
// directory. This is what lets us prove OnLoad/OnActivated actually ran
// and see connect/reconnect/registration failures without depending on
// any unverified SPF facility.
std::mutex g_log_mutex;
FILE* g_log_file = nullptr;

#ifdef _WIN32
std::string module_directory() {
  HMODULE hModule = nullptr;
  GetModuleHandleExA(
      GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
      reinterpret_cast<LPCSTR>(&module_directory), &hModule);
  char buf[MAX_PATH] = {0};
  if (hModule) {
    GetModuleFileNameA(hModule, buf, MAX_PATH);
  }
  std::string path(buf);
  const auto pos = path.find_last_of("\\/");
  return pos == std::string::npos ? std::string(".") : path.substr(0, pos);
}
const std::string& plugin_name() {
  static const std::string name = [] {
    HMODULE hModule = nullptr;
    GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                       reinterpret_cast<LPCSTR>(&module_directory), &hModule);
    char buf[MAX_PATH] = {0};
    if (hModule) GetModuleFileNameA(hModule, buf, MAX_PATH);
    std::string f(buf);
    const auto slash = f.find_last_of("\\/");
    if (slash != std::string::npos) f = f.substr(slash + 1);
    const auto dot = f.find_last_of('.');
    if (dot != std::string::npos) f = f.substr(0, dot);
    return f.empty() ? std::string("TruckerLifeCore") : f;
  }();
  return name;
}
#else
std::string module_directory() { return "."; }
const std::string& plugin_name() { static const std::string n = "TruckerLifeCore"; return n; }
#endif

// 0.8.70 (the maintainer's empty TruckerLifeCore.log): the log lives in our folder's logs\ - the app's housekeeping removes a log at the
// folder root as a stray one, so the root file was deleted at every app start and the diagnostic zip had none
std::string log_path() {
  const std::string dir = module_directory() + "\\logs";
#ifdef _WIN32
  CreateDirectoryA(dir.c_str(), nullptr);
#endif
  return dir + "\\" + PLUGIN_NAME + ".log";
}

void log_open() {
  std::lock_guard<std::mutex> lk(g_log_mutex);
  if (g_log_file) return;
  g_log_file = std::fopen(log_path().c_str(), "a");
}

void log_line(const char* tag, const std::string& msg) {
  std::lock_guard<std::mutex> lk(g_log_mutex);
  if (!g_log_file) return;
  const auto now = std::chrono::system_clock::now();
  const std::time_t t = std::chrono::system_clock::to_time_t(now);
  std::tm tmv{};
#ifdef _WIN32
  localtime_s(&tmv, &t);
#else
  localtime_r(&t, &tmv);
#endif
  char ts[32] = {0};
  std::strftime(ts, sizeof(ts), "%Y-%m-%d %H:%M:%S", &tmv);
  std::fprintf(g_log_file, "[%s] [%s] %s\n", ts, tag, msg.c_str());
  std::fflush(g_log_file);
}

void log_close() {
  std::lock_guard<std::mutex> lk(g_log_mutex);
  if (g_log_file) {
    std::fclose(g_log_file);
    g_log_file = nullptr;
  }
}

// Wire format version of the JSON lines sent to the companion.
// 1: game_time/truck/fuel/odometer/position/event (event id only).
// 2: + schema, rest_stop, speed, parking_brake, engine_enabled,
//    electric_enabled, paused, and event_data for SCS gameplay events.
constexpr int WIRE_SCHEMA = 2;

struct State {
  uint32_t game_time = 0;
  bool have_game_time = false;
  int32_t next_rest_stop = 0;
  bool have_rest_stop = false;
  bool paused = false;
  bool have_game_state = false;
  float speed_limit = 0.0f;   // road speed limit from navigation, m/s (0 = none)
  float nav_distance = -1.0f, nav_time = -1.0f;   // 0.8.6: GPS to the destination, m / game s (-1 = none)
  bool have_trailer = false;  // first attached trailer: wear + cargo damage (0-1)
  float trl_body = 0, trl_chassis = 0, trl_wheels = 0, trl_cargo = 0;
  bool have_speed_limit = false;
  SPF_TruckConstants truck{};
  bool have_truck = false;
  SPF_TruckData truck_data{};
  bool have_truck_data = false;
  SPF_Controls controls{};      // 0.4.7: the driver's own steering / pedals (cruise detection)
  bool have_controls = false;
  bool have_job = false;        // 0.5.3: is a job in progress ("Free as a wind" = false) + what it is
  bool on_job = false;
  uint32_t job_left = 0;       // 0.5.4: minutes left to deliver
  bool have_job_info = false;
  SPF_JobConstants job{};
  bool have_trl_const = false;                 // 0.5.14: first trailer's constants (axles, hook) + trailer count
  SPF_TrailerConstants trl_const{};
  SPF_DPlacement trl_place{};               // 0.7.11: walk-around phase A
  uint32_t trailer_count = 0;
  std::string last_event = "heartbeat";
};

std::mutex g_state_mutex;
State g_state;
std::mutex g_queue_mutex;
std::condition_variable g_queue_cv;
std::deque<std::string> g_queue;
std::atomic<bool> g_running{false};
std::thread g_sender;
SPF_Telemetry_API* g_tel_api = nullptr;
SPF_GameConsole_API* g_console = nullptr;   // 0.4.8: only "g_traffic <0-10>" is ever executed
SPF_Climate_API* g_climate = nullptr;       // 0.4.9: temperature + weather; 0.6.0: weather writes via weather_control.hpp
SPF_GameWorld_API* g_world = nullptr;       // 0.4.9: day of week; clock forward ("SKIP <1-240>") only
SPF_Vehicle_API* g_vehicles = nullptr;      // 0.4.9: traffic around the player (read only)
// commands arrive on the network thread and run on the game thread (on_common)
std::mutex g_cmd_mutex;
double g_pending_traffic = -1.0;
std::string g_pending_sky;                  // 0.7.4: "info" / "box N" / "var N" - the sky test (tornado skies)
std::atomic<bool> g_sky_watch{false};       // 0.7.8: "SKY watch 1": log the sky / weather state every 2 s (how does
                                            // the game change its sky gradually by itself?)
int g_pending_skip = 0;
std::deque<std::string> g_pending_snd;
// 0.9.33 (the maintainer: "the door / belt sounds come after it happened - the sound must start the moment I press F"): sounds
// due later (the door closing behind you), and the cab sounds' folder from the app ("WALK cabsnd <folder>")
std::vector<std::pair<double, std::string>> g_timed_snd;
std::string g_cab_snd_dir;
std::string g_pending_spawn;                // 0.7.10: "vehicle ..." / "event ..." / "" (= plain "spawn": the usage)
bool g_spawn_queued = false;      // 0.7.9: "info" / "watch 0|1" / "beep side" / "play x y z vol path"
// 0.9.38 (the maintainer: "a teleporter in Dev Tools to every kind of gas station"): the game's own console command
// "teleport X;Y;Z;A;E" (amtrucks.exe: "[actor] Teleported from [..] to [..]"), single player only, behind the fade
std::string g_pending_teleport;
SPF_Sound_API* g_sound = nullptr;
snd::Tester g_snd;                          // game thread only
radio3d::Player g_radio3d;                  // 0.8.16: game thread only
struct Radio3dCmd { bool set = false, on = false; float x = 0.45f, y = -0.3f, z = 0.7f, gain = 1.0f; } g_pending_radio3d;
// 0.6.0: weather commands, parsed on the network thread (strict, whole command or nothing), run on the game thread
struct WxCmd { bool release = false; wx::Request req; wx::Release rel; };
std::deque<WxCmd> g_wx_cmds;                 // under g_cmd_mutex
wx::Control g_wx;                            // game thread only
std::atomic<bool> g_app_connected{false};    // the companion is connected (the lease also ends on disconnect)
std::atomic<bool> g_wx_world_reload{false};  // set by SPF's world-reload callback
std::mutex g_wx_json_mutex;
std::string g_wx_json = "{\"proto\":1,\"caps\":[],\"ready\":false,\"owner\":null}";
// world sample, written on the game thread about once a second
struct World {
  bool have_temp = false; float temp_c = 0;
  bool have_weather = false; int weather_mode = 0; float bad_factor = 0, rain = 0;
  int sky_var = -1;      // 0.7.5: the active sky variation (the app holds its storm / tornado sky on it)
  bool have_traffic = false; int vehicles = 0, slow = 0; float avg_speed = 0;
  int hard_brakes = 0;   // 0.5.3: total AI vehicles that braked hard (cut off?), counts up
  // 2026-11-10: the last counted hard brake (the app logs it as the evidence of a road-rage line): its speed before
  // and after (m/s), its own acceleration (m/s2, NaN = SPF gave none) and our speed then
  float hb_from = NAN, hb_to = NAN, hb_acc = NAN, hb_me = NAN;
  int with_us = 0;       // 0.8.46: vehicles moving at about our speed (traffic flowing with us - SPF has no positions)
  bool have_day = false; int day_of_week = 0;
  std::string city; float city_dist = -1;    // 0.5.2: the nearest city (region for the CB)
  // 0.8.57: the game's own sound parameters for the cab (the maintainer: "voices from outside louder with the window open,
  // muffled with it closed"): how far the left / right windows are down, and the camera outside the cab (0..1)
  bool have_cab_snd = false; float wnd_left = 0, wnd_right = 0, cabin_out = 0;
} g_world_state;
struct CityPos { std::string name; float x, z; };
std::vector<CityPos> g_cities;              // game thread only

// 0.7.4: the game's own city positions for the app's map calibration (game metres -> the real city), written once
// per world to <LOCALAPPDATA>/<the app's folder, TL_DATA_DIR>/game_cities.json. Read only by the app.
void write_cities_file() {
#ifdef _WIN32
  wchar_t root[32768];
  DWORD n = GetEnvironmentVariableW(L"LOCALAPPDATA", root, 32768);
  if (!n || n >= 32768) return;
  std::wstring dir = std::wstring(root) + L"\\" + tl_data_dir_w();
  std::wstring path = dir + L"\\game_cities.json", tmp = path + L".tmp";
  FILE* f = nullptr;
  if (_wfopen_s(&f, tmp.c_str(), L"wb") || !f) return;
  std::string out = "{\"v\":1,\"cities\":[";
  char buf[64];
  for (size_t i = 0; i < g_cities.size(); ++i) {
    const auto& c = g_cities[i];
    std::string nm;
    for (char ch : c.name) { if (ch == '"' || ch == '\\') nm += '\\'; if ((unsigned char)ch >= 0x20) nm += ch; }
    std::snprintf(buf, sizeof(buf), "\",\"x\":%.1f,\"z\":%.1f}", c.x, c.z);
    out += (i ? ",{\"n\":\"" : "{\"n\":\"") + nm + buf;
  }
  out += "]}";
  std::fwrite(out.data(), 1, out.size(), f);
  std::fclose(f);
  MoveFileExW(tmp.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING);
#endif
}
std::chrono::steady_clock::time_point g_last_city;
std::string g_city; float g_city_dist = -1;
std::chrono::steady_clock::time_point g_last_world_sample;
// game thread: last speed per AI vehicle id + in how many 1 s samples in a row it was seen (2026-11-10: a vehicle
// seen only once or twice - just streamed in / a recycled id - never counts as a hard brake)
struct VehSeen { float v = 0.0f; int n = 0; };
std::map<int32_t, VehSeen> g_veh_speed;
int g_hard_brakes = 0;
float g_hb_from = NAN, g_hb_to = NAN, g_hb_acc = NAN, g_hb_me = NAN;   // the last counted hard brake (World::hb_*)

void snapshot_and_queue(const char* event, const std::string& event_data);

// 0.5.9: multiplayer kill-switch. In Convoy or TruckersMP every write (CHARGE, TRAFFIC, SKIP, camera) is off;
// fail closed: when SPF cannot tell (no Environment API, unknown answer) it counts as multiplayer.
SPF_Environment_API* g_env = nullptr;
SPF_Environment_Handle* g_env_h = nullptr;
std::atomic<int> g_mp{-2};                     // -2 not read yet, -1 unknown, 0 single player, 1 Convoy, 2 TruckersMP

const char* mp_name(int m) {
  return m == 0 ? "None" : m == 1 ? "Convoy" : m == 2 ? "TruckersMP" : "unknown";
}

bool writes_allowed() { return g_mp.load() == 0; }

void poll_mp() {
  int m = -1;
  if (g_env && g_env_h && g_env->Env_GetMultiplayerStatus) {
    char b[64] = {0};
    if (g_env->Env_GetMultiplayerStatus(g_env_h, b, sizeof(b)) > 0) {
      const std::string s(b);
      m = s == "None" ? 0 : s == "Convoy" ? 1 : s == "TruckersMP" ? 2 : -1;
    }
  }
  const int old = g_mp.exchange(m);
  if (m != old) {
    log_line("mp", std::string("multiplayer: ") + mp_name(m) + (m == 0 ? " - writes allowed" : " - ALL WRITES OFF"));
    snapshot_and_queue("mp_status", std::string("{\"mp\":\"") + mp_name(m) + "\",\"writes\":" + (m == 0 ? "true" : "false") + "}");
  }
}

// The SPF camera API: the free camera (walking), the cab camera's seat / head (the phone, the cab walk). 2026-11-10
// (the maintainer: "camera veche din cabina - renuntam complet"): our old interior camera (lean, bounce, glances at a red
// light, the bunk rotate camera; CAM / CAMYIELD) is gone - MotionCab is the cab camera.
SPF_Camera_API* g_cam = nullptr;

// 0.9.12 (the maintainer 2026-10-30: "walking goes by the world's axes, not the camera; no [F] Get in"): SPF's free-camera
// quaternion arrives w FIRST although its header says (x, y, z, w) - his log: yaw 2.234 rad, a little pitch down ->
// (-0.437, 0.039, -0.895, -0.080), i.e. w -0.437, y -0.895. Read as (x, y, z, w) the camera "looked" along a nonsense
// axis: the legs and the door prompt followed it. Which order is decided against the free camera's own yaw
// (Cam_GetFreeOrientation) and kept once sure; w first when there is nothing to compare with.
static int g_quat_order = -1;              // -1 unknown, 0 = x y z w (as documented), 1 = w x y z (as seen)
static bool free_quat(float* x, float* y, float* z, float* w) {
  if (!g_cam || !g_cam->Cam_GetFreeQuaternion) return false;
  float a = 0, b = 0, c = 0, d = 1;
  if (!g_cam->Cam_GetFreeQuaternion(&a, &b, &c, &d) || !std::isfinite(a) || !std::isfinite(b) || !std::isfinite(c) || !std::isfinite(d))
    return false;
  auto fwd = [](double qx, double qy, double qz, double qw, double* fx, double* fz) {   // (0, 0, -1) turned by q
    *fx = 2 * (-qy * qw - qz * qx); *fz = -1 + 2 * (qx * qx + qy * qy);
  };
  if (g_quat_order < 0 && g_cam->Cam_GetFreeOrientation) {
    float yaw = 0, pitch = 0, roll = 0;
    if (g_cam->Cam_GetFreeOrientation(&yaw, &pitch, &roll) && std::isfinite(yaw)) {
      double ry = yaw;
      if (std::fabs(ry) > 6.4) ry *= 3.14159265358979 / 180.0;
      const double ex = -std::sin(ry), ez = -std::cos(ry);          // SCS heading: 0 = -z, + = to the left
      double f0x, f0z, f1x, f1z;
      fwd(a, b, c, d, &f0x, &f0z);
      fwd(b, c, d, a, &f1x, &f1z);
      const double l0 = std::hypot(f0x, f0z), l1 = std::hypot(f1x, f1z);
      const double d0 = l0 > 0.2 ? (f0x * ex + f0z * ez) / l0 : -2, d1 = l1 > 0.2 ? (f1x * ex + f1z * ez) / l1 : -2;
      if ((std::max)(d0, d1) > 0.95 && std::fabs(d0 - d1) > 0.3) {
        g_quat_order = d1 > d0 ? 1 : 0;
        log_line("walk", std::string("free camera quaternion: ") + (g_quat_order ? "w first (not as documented)" : "x y z w"));
      }
    }
  }
  if (g_quat_order == 0) { *x = a; *y = b; *z = c; *w = d; }
  else { *x = b; *y = c; *z = d; *w = a; }
  return true;
}
// 0.8.45: the cab camera's getters / setters only while the cab camera is the active one. the maintainer's crash 23:05
// (2026-10-26, out on foot = the debug camera): our phone anchor asked SPF for the cab's seat position
// every frame and SPF crashed reading the inactive cab camera. Leaving it alone while another camera runs.
inline bool cab_camera_active() {
  if (!g_cam || !g_cam->Cam_GetCurrentCamera) return false;
  if (g_cam->Cam_IsServiceReady && !g_cam->Cam_IsServiceReady()) return false;
  SPF_CameraType type{};
  return g_cam->Cam_GetCurrentCamera(&type) && type == SPF_CAMERA_INTERIOR;
}
#include "bank_eco.hpp"          // 0.8.62: the game's bank via SPF 1.2.6+ (read-only; idle on 1.2.5)
bool walk_active();                    // 0.8.72: our walk is out (defined after WalkState)
#include "hud_overlay.hpp"

// 0.5.0: CB reports by the player (SPF keybinds) and game-log moments (weigh stations)
const char* CB_REPORTS[] = {"police", "accident", "roadwork", "traffic", "debris", "weather"};

// 0.8.48 (the maintainer: "I can't use the app's keys even in the menu"): our SPF keys were "always" consumed - hidden from
// the game everywhere, also while typing in the Mod Manager. Now "manual": blocked from the game only while we are in
// the world and the game runs; in menus / on pause the game gets them and our actions ignore them.
std::atomic<bool> g_keys_live{false};
SPF_KeyBinds_API* g_kbapi = nullptr;
SPF_KeyBinds_Handle* g_kbh = nullptr;
void keys_live_tick(bool live) {                 // game thread, every frame
  static int last = -1;
  g_keys_live = live;
  g_phone_away = !live;                          // 0.9.1: the drawn phone out of the way of the game's menus
  if (last == static_cast<int>(live) || !g_kbapi || !g_kbh || !g_kbapi->Kbind_SetBlockState) return;
  last = live;
  for (const char* kind : CB_REPORTS) g_kbapi->Kbind_SetBlockState(g_kbh, (std::string("CB.report_") + kind).c_str(), live);
  for (const char* a : {"Phone.toggle", "Phone.next", "Phone.prev", "Scale.weigh"})
    g_kbapi->Kbind_SetBlockState(g_kbh, a, live);
  log_line("keys", live ? "in the world: our keys are ours" : "menu / pause: our keys are the game's");
}

// 0.8.58: user = APP_KEY when the app sent it (KEY ..., e.g. a pick in the radial ring - which pauses the game, so the
// 0.8.48 "only in the running world" check dropped every ring action: the maintainer's "the scale from the ring does nothing").
// The app decides itself when its keys count; only SPF's own key callbacks are held to the running world.
void* const APP_KEY = reinterpret_cast<void*>(1);
void on_weigh_key(const char*, void* user) {   // 0.5.14: weigh at a truck stop scale (by choice: never a ticket)
  if (user != APP_KEY && !g_keys_live.load()) return;
  log_line("cb", "weigh key");
  snapshot_and_queue("weigh", "{}");
}

void on_shop_key(const char*, void* user) {   // 0.5.8: the player stops at a store (no refuel needed)
  if (user != APP_KEY && !g_keys_live.load()) return;
  log_line("cb", "shop key");
  snapshot_and_queue("shop", "{}");
}

void on_cb_report(const char* action_id, void* user) {
  if (user != APP_KEY && !g_keys_live.load()) return;
  std::string id = action_id ? action_id : "";
  for (const char* kind : CB_REPORTS) {
    if (id.size() >= std::strlen(kind) + 7 && id.compare(id.size() - std::strlen(kind), std::string::npos, kind) == 0) {
      log_line("cb", std::string("report ") + kind);
      snapshot_and_queue("cb_report", std::string("{\"kind\":\"") + kind + "\"}");
      return;
    }
  }
}

void on_phone_kb(const char* id, void* user) {   // 0.8.48: the SPF phone keys, only in the world
  if (g_keys_live.load()) on_phone_key(id, user);
}

// 0.7.10: the game's "spawn (object) [params]" console command, objects 'vehicle' / 'event' (found in amtrucks.exe).
// After a SPAWN the game log is captured for 5 s: what the game answers ([spawn] usage, "Successfully spawned ... near",
// "Unable to spawn", [traffic] spawn errors, road event lines) goes to TruckerLifeCore.log and to the app (spawn_result).
std::atomic<double> g_spawn_capture_until{0.0};
BumpDetector g_bumps;                          // 0.8.7

double mono_s() {
  return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}
void spawn_capture(const char* message) {
  if (mono_s() > g_spawn_capture_until.load()) return;
  std::string m(message);
  if (m.size() > 300) m.resize(300);
  std::string safe;
  for (char c : m) if (static_cast<unsigned char>(c) >= 0x20 && c != '"' && c != '\\') safe += c;
  log_line("spawn", safe);
  snapshot_and_queue("spawn_result", "{\"line\":\"" + safe + "\"}");
}

void on_game_log(const char* message, void*) {
  if (!message) return;
  spawn_capture(message);
  const char* key = std::strstr(message, "[trigger] Handled action (");
  if (!key) return;
  std::string action(key + 26);
  size_t end = action.find(')');
  if (end == std::string::npos || end > 80) return;
  action = action.substr(0, end);
  std::string safe;
  for (char c : action) if (std::isalnum(static_cast<unsigned char>(c)) || c == ' ' || c == '_' || c == '-' || c == '.') safe += c;
  snapshot_and_queue("game_action", "{\"action\":\"" + safe + "\"}");
}
SPF_Telemetry_Handle* g_tel = nullptr;
SPF_DPlacement trailer_placement(const SPF_DPlacement& tp, const SPF_TruckConstants& tc, const SPF_TrailerConstants& rc,
                                 const SPF_DPlacement& cb, const char** src);   // 0.8.71
std::chrono::steady_clock::time_point g_last_poll_emit;
bool g_poll_log_written = false;

std::string esc(const char* s) {
  if (!s) return "";
  std::string out;
  for (const unsigned char c : std::string(s)) {
    if (c == '"') out += "\\\"";
    else if (c == '\\') out += "\\\\";
    else if (c == '\n') out += "\\n";
    else if (c == '\r') out += "\\r";
    else if (c == '\t') out += "\\t";
    else if (c < 0x20) out += '?';
    else out += static_cast<char>(c);
  }
  return out;
}

template <size_t N>
std::string bounded(const char (&arr)[N]) {
  // SPF fixed-size char arrays: never read past the array even if the
  // terminator is missing.
  return std::string(arr, strnlen(arr, N));
}

std::string num(double v) {
  if (!std::isfinite(v)) return "null";
  std::ostringstream o;
  o << std::setprecision(12) << v;
  return o.str();
}

std::string boolean(bool v) { return v ? "true" : "false"; }

// Serialises the attribute struct that belongs to event_id, or "" if the
// event has no attributes we know about. Field names follow the SPF struct;
// the Python adapter maps them to SCS attribute ids.
std::string event_data_json(const std::string& id, const SPF_GameplayEvents& e) {
  std::ostringstream o;
  if (id == "job.delivered") {
    const auto& d = e.job_delivered;
    o << "{\"revenue\":" << d.revenue << ",\"earned_xp\":" << d.earned_xp
      << ",\"cargo_damage\":" << num(d.cargo_damage) << ",\"distance_km\":" << num(d.distance_km)
      << ",\"delivery_time\":" << d.delivery_time << ",\"auto_park_used\":" << boolean(d.auto_park_used)
      << ",\"auto_load_used\":" << boolean(d.auto_load_used) << "}";
  } else if (id == "job.cancelled") {
    o << "{\"penalty\":" << e.job_cancelled.penalty << "}";
  } else if (id == "player.fined") {
    o << "{\"fine_amount\":" << e.player_fined.fine_amount
      << ",\"fine_offence\":\"" << esc(bounded(e.player_fined.fine_offence).c_str()) << "\"}";
  } else if (id == "player.tollgate.paid") {
    o << "{\"pay_amount\":" << e.tollgate_paid.pay_amount << "}";
  } else if (id == "player.use.ferry" || id == "player.use.train") {
    const bool ferry = id == "player.use.ferry";
    const int64_t pay = ferry ? e.ferry_used.pay_amount : e.train_used.pay_amount;
    const std::string sn = ferry ? bounded(e.ferry_used.source_name) : bounded(e.train_used.source_name);
    const std::string tn = ferry ? bounded(e.ferry_used.target_name) : bounded(e.train_used.target_name);
    const std::string si = ferry ? bounded(e.ferry_used.source_id) : bounded(e.train_used.source_id);
    const std::string ti = ferry ? bounded(e.ferry_used.target_id) : bounded(e.train_used.target_id);
    o << "{\"pay_amount\":" << pay
      << ",\"source_name\":\"" << esc(sn.c_str()) << "\",\"target_name\":\"" << esc(tn.c_str())
      << "\",\"source_id\":\"" << esc(si.c_str()) << "\",\"target_id\":\"" << esc(ti.c_str()) << "\"}";
  }
  return o.str();
}

// ---------------------------------------------------------------------------
// Bank finder (READ-ONLY). Phase A of live money.
// 1. Resolve every "bank" field offset via SPF reflection (same names as game.sii).
// 2. Scan this process's private RW memory for objects shaped like a bank: vtable
//    pointing into the game image + plausible values in every resolved field.
// 3. Confirm by event: when a fine/toll/ferry/train/delivery arrives with an exact
//    amount, the real bank is the candidate whose money moved by exactly that
//    amount between the heartbeat before the event and the following heartbeats.
// Memory is only ever read through ReadProcessMemory on our own process, so a page
// freed mid-scan returns an error instead of crashing ATS. Nothing is written.
const SPF_Hooks_API* g_hooks = nullptr;
std::mutex g_bank_mutex;
std::string g_bank_status = "idle";
std::vector<uintptr_t> g_bank_candidates;
std::vector<int64_t> g_bank_prev, g_bank_cur;   // money at previous / current heartbeat
uintptr_t g_bank_confirmed = 0;
long long g_bank_scan_ms = -1, g_bank_scanned_mb = -1;
std::string g_bank_filter, g_bank_offsets_json = "{}";
uintptr_t g_off_money = 0;
std::atomic<bool> g_bank_scanning{false};
// 0.9.43 (main PC 2026-11-01, Windows event log: 5 crashes in spf-framework.dll c0000409 @0x4173e1 + heap corruption in
// ntdll, each a few seconds after our sleep's clock jumps, while the player scan - a detached thread asking SPF's
// reflection for 'player' / 'economy' - ran beside them): no scan from a time skip until 90 s after the last one, and a
// time skip waits for a scan already running
std::atomic<long long> g_last_skip_ms{0};
inline long long steady_ms() {
  return std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now().time_since_epoch()).count();
}
// 0.9.44 (main PC 23:47: the same crash with NO time skip - 11 s after "[player] retry after idle" started SPF's
// FindAttributeOffset harvest of 'player' / 'economy' on a worker thread, as at 23:16 and 22:32): the player scan is OFF
// unless the app asks for it ("PLAYERFINDER 1", Dev Tools only). It only fed the game's rest timer after our sleep.
std::atomic<bool> g_pl_finder{false};
inline bool skip_recent() { const long long t = g_last_skip_ms.load(); return t && steady_ms() - t < 90000; }
struct PendingCheck { int64_t delta; std::vector<int64_t> baseline; int ticks_left; };
std::vector<PendingCheck> g_bank_pending;
std::string g_bank_last_check = "none";
constexpr size_t kMaxCandidates = 200000;   // real sessions saw 600-9,300
// 0.5.15: the money of every candidate for the last kHist heartbeats (1/s), so a refuel - whose price the game does
// not report - can still confirm the bank: the app sends the expected range once the refuel is over (BANKRANGE).
std::deque<std::vector<int64_t>> g_bank_hist;
constexpr size_t kHist = 300;

void refresh_money_values(const std::vector<uintptr_t>& cands, std::vector<int64_t>& out);
void player_scan();

#ifdef _WIN32
bool read_mem(uintptr_t addr, void* out, size_t n) {
  SIZE_T got = 0;
  return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<LPCVOID>(addr), out, n, &got) && got == n;
}

void bank_scan() {
  auto set_status = [](const std::string& st) { std::lock_guard<std::mutex> lk(g_bank_mutex); g_bank_status = st; };
  if (!g_hooks || !g_hooks->Reflection_GetAttributeOffset) { set_status("no_reflection_api"); return; }
  static const char* kFields[] = {"money_account", "coinsurance_fixed", "coinsurance_ratio", "accident_severity",
    "app_enabled", "loan_limit", "payment_timer", "overdraft", "overdraft_timer", "overdraft_warn_count",
    "sell_players_truck_later", "sell_players_trailer_later"};
  uintptr_t off[12] = {0};
  std::ostringstream oj; oj << "{";
  for (int k = 0; k < 12; ++k) {
    uintptr_t v = (uintptr_t)g_hooks->Reflection_GetAttributeOffset("bank", kFields[k]);
    off[k] = (v > 0 && v < 0x400) ? v : 0;
    oj << (k ? "," : "") << "\"" << kFields[k] << "\":" << v;
  }
  oj << "}";
  uintptr_t om = off[0];
  { std::lock_guard<std::mutex> lk(g_bank_mutex); g_bank_offsets_json = oj.str(); g_off_money = om; }
  if (!om) { set_status("no_offset_money_account"); return; }
  uintptr_t maxoff = 0;
  for (int k = 0; k < 12; ++k) if (off[k] + 8 > maxoff) maxoff = off[k] + 8;

  auto* base = reinterpret_cast<const unsigned char*>(GetModuleHandleW(nullptr));
  auto* dos = reinterpret_cast<const IMAGE_DOS_HEADER*>(base);
  auto* nt = reinterpret_cast<const IMAGE_NT_HEADERS*>(base + dos->e_lfanew);
  uintptr_t img_lo = (uintptr_t)base, img_hi = img_lo + nt->OptionalHeader.SizeOfImage;

  const size_t CHUNK = 1 << 20;
  auto* buf = static_cast<unsigned char*>(VirtualAlloc(nullptr, CHUNK + 0x1000, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE));
  if (!buf) { set_status("no_buffer"); return; }
  uintptr_t own_lo = (uintptr_t)buf, own_hi = own_lo + CHUNK + 0x1000;
  set_status("scanning");
  auto t0 = std::chrono::steady_clock::now();
  std::vector<uintptr_t> found;
  uint64_t scanned = 0, c_vt = 0, c_money = 0, c_full = 0;
  bool timeout = false;
  auto f32 = [&](size_t i, uintptr_t o, float& v) { memcpy(&v, buf + i + o, 4); return std::isfinite(v); };
  auto u32 = [&](size_t i, uintptr_t o) { uint32_t v; memcpy(&v, buf + i + o, 4); return v; };
  MEMORY_BASIC_INFORMATION mbi;
  uintptr_t addr = 0x10000;
  while (addr < 0x7FFFFFFF0000ULL && VirtualQuery(reinterpret_cast<LPCVOID>(addr), &mbi, sizeof(mbi))) {
    uintptr_t rb = (uintptr_t)mbi.BaseAddress, re = rb + mbi.RegionSize;
    bool rw = mbi.State == MEM_COMMIT && mbi.Type == MEM_PRIVATE &&
              (mbi.Protect & (PAGE_READWRITE | PAGE_EXECUTE_READWRITE)) &&
              !(mbi.Protect & (PAGE_GUARD | PAGE_NOACCESS)) && !(rb < own_hi && re > own_lo);
    for (uintptr_t p = rb; rw && p < re; p += CHUNK) {
      size_t n = (size_t)std::min<uintptr_t>(CHUNK + maxoff, re - p);
      if (n <= maxoff || !read_mem(p, buf, n)) continue;
      scanned += n;
      for (size_t i = 0; i + maxoff <= n && i < CHUNK; i += 8) {
        uint64_t vt; memcpy(&vt, buf + i, 8);
        if (vt < img_lo || vt >= img_hi) continue;
        ++c_vt;
        int64_t money; memcpy(&money, buf + i + om, 8);
        if (money < -1000000000LL || money > 10000000000LL) continue;
        ++c_money;
        float f;
        // A zero-filled object passes every range check, so the fields a real bank always has
        // non-zero (insurance ratio, payment timer, loan limit) must be non-zero.
        if (off[2] && (!f32(i, off[2], f) || f <= 0.0f || f > 1.0f)) continue;           // coinsurance_ratio
        if (off[6] && (!f32(i, off[6], f) || f <= 0.0f || f > 1e8f)) continue;           // payment_timer
        if (off[3] && (!f32(i, off[3], f) || f < 0.0f || f > 1e6f)) continue;            // accident_severity
        if (off[1] && u32(i, off[1]) > 100000000u) continue;                              // coinsurance_fixed
        if (off[5] && (u32(i, off[5]) == 0 || u32(i, off[5]) > 100000000u)) continue;     // loan_limit
        if (off[9] && u32(i, off[9]) > 1000u) continue;                                   // overdraft_warn_count
        bool ok = true;
        for (int k : {4, 7, 10, 11}) if (off[k] && buf[i + off[k]] > 1) { ok = false; break; }  // bools
        if (!ok) continue;
        ++c_full;
        if (found.size() < kMaxCandidates) found.push_back(p + i);
      }
      if (std::chrono::steady_clock::now() - t0 > std::chrono::seconds(120)) { timeout = true; break; }
    }
    if (timeout) break;
    addr = re;
  }
  VirtualFree(buf, 0, MEM_RELEASE);
  auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - t0).count();
  std::lock_guard<std::mutex> lk(g_bank_mutex);
  g_off_money = om;
  std::vector<int64_t> vals;
  refresh_money_values(found, vals);
  g_bank_candidates = found; g_bank_prev = vals; g_bank_cur = vals; g_bank_confirmed = 0; g_bank_pending.clear();
  g_bank_hist.clear();
  g_bank_scan_ms = ms; g_bank_scanned_mb = (long long)(scanned >> 20);
  g_bank_filter = "vt=" + std::to_string(c_vt) + " money=" + std::to_string(c_money) + " full=" + std::to_string(c_full);
  g_bank_status = timeout ? "timeout_partial" : (found.empty() ? "not_found" : (found.size() == 1 ? "single_candidate" : "candidates"));
  if (c_full > kMaxCandidates) g_bank_status = "too_many";
  log_line("bank", "scan " + g_bank_status + " " + std::to_string(scanned >> 20) + "MB " + std::to_string(ms) + "ms "
           + g_bank_filter + " offsets=" + g_bank_offsets_json);
}
#endif

void start_bank_scan() {
#ifdef _WIN32
  if (g_bank_scanning.exchange(true)) return;
  std::thread([] {
    std::this_thread::sleep_for(std::chrono::seconds(5));   // let the loaded world settle
    bank_scan();
    if (g_pl_finder.load()) player_scan();                  // 0.5.9: after the bank, never two scans at once (0.9.44: off)
    g_bank_scanning = false;
  }).detach();
#endif
}

// Reads the money field of every candidate, one ReadProcessMemory per 4 KB page
// (candidates are kept in ascending address order by the scan).
void refresh_money_values(const std::vector<uintptr_t>& cands, std::vector<int64_t>& out) {
#ifdef _WIN32
  out.resize(cands.size());
  static unsigned char page[4096];
  uintptr_t loaded = 0; bool ok = false;
  for (size_t k = 0; k < cands.size(); ++k) {
    uintptr_t a = cands[k] + g_off_money, pg = a & ~uintptr_t(0xFFF);
    if (a + 8 > pg + 4096) { if (!read_mem(a, &out[k], 8)) out[k] = INT64_MIN; continue; }  // straddles a page
    if (pg != loaded) { ok = read_mem(pg, page, 4096); loaded = pg; }
    if (ok) memcpy(&out[k], page + (a - pg), 8); else out[k] = INT64_MIN;
  }
#else
  (void)cands; (void)out;
#endif
}

// Called from the gameplay callback: expected money change for this event.
void bank_note_event(int64_t delta) {
  if (delta == 0) return;
  std::lock_guard<std::mutex> lk(g_bank_mutex);
  log_line("bank", "event delta=" + std::to_string(delta) + " candidates=" + std::to_string(g_bank_candidates.size())
           + " status=" + g_bank_status);
  if (g_bank_candidates.empty()) return;
  g_bank_pending.push_back({delta, g_bank_prev, 6});
}

// Called once per heartbeat (sender thread): refresh values, run pending checks.
void bank_tick() {
#ifdef _WIN32
  std::lock_guard<std::mutex> lk(g_bank_mutex);
  if (g_bank_candidates.empty()) return;
  refresh_money_values(g_bank_candidates, g_bank_cur);
  for (auto it = g_bank_pending.begin(); it != g_bank_pending.end();) {
    std::vector<size_t> hit;
    size_t changed = 0;
    for (size_t k = 0; k < g_bank_candidates.size() && k < it->baseline.size(); ++k)
      if (it->baseline[k] != INT64_MIN && g_bank_cur[k] != INT64_MIN && g_bank_cur[k] != it->baseline[k]) ++changed;
    for (size_t k = 0; k < g_bank_candidates.size() && k < it->baseline.size(); ++k)
      if (it->baseline[k] != INT64_MIN && g_bank_cur[k] != INT64_MIN && g_bank_cur[k] - it->baseline[k] == it->delta)
        hit.push_back(k);
    {
      std::ostringstream lc;
      lc << "delta=" << it->delta << " candidates=" << g_bank_candidates.size() << " changed=" << changed
         << " exact=" << hit.size() << " ticks_left=" << it->ticks_left;
      g_bank_last_check = lc.str();
      log_line("bank", "check " + g_bank_last_check);
    }
    if (!hit.empty()) {
      std::vector<uintptr_t> c; std::vector<int64_t> v;
      for (size_t k : hit) { c.push_back(g_bank_candidates[k]); v.push_back(g_bank_cur[k]); }
      g_bank_candidates = c; g_bank_cur = v;
      g_bank_hist.clear();             // indexes changed
      g_bank_confirmed = c.size() == 1 ? c[0] : 0;
      g_bank_status = c.size() == 1 ? "confirmed" : "narrowed";
      g_bank_pending.clear();          // baselines no longer line up with the new candidate list
      break;
    }
    if (--it->ticks_left <= 0) it = g_bank_pending.erase(it); else ++it;
  }
  g_bank_prev = g_bank_cur;
  g_bank_hist.push_back(g_bank_cur);
  while (g_bank_hist.size() > kHist) g_bank_hist.pop_front();
#endif
}

// 0.5.15: "BANKRANGE lo hi secs" from the app after a refuel: the bank is the candidate whose money changed by an
// amount in [lo, hi] (dollars, negative = paid) since `secs` heartbeats ago. Read-only, like the event check.
void bank_range(int64_t lo, int64_t hi, long long secs) {
#ifdef _WIN32
  std::lock_guard<std::mutex> lk(g_bank_mutex);
  if (g_bank_candidates.empty() || g_bank_hist.empty() || g_bank_confirmed || lo > hi) {
    log_line("bank", "range skipped (candidates=" + std::to_string(g_bank_candidates.size()) + " hist="
             + std::to_string(g_bank_hist.size()) + " status=" + g_bank_status + ")");
    return;
  }
  size_t back = (size_t)std::max<long long>(1, std::min<long long>(secs, (long long)g_bank_hist.size()));
  const std::vector<int64_t>& base = g_bank_hist[g_bank_hist.size() - back];
  std::vector<size_t> hit;
  for (size_t k = 0; k < g_bank_candidates.size() && k < base.size() && k < g_bank_cur.size(); ++k) {
    if (base[k] == INT64_MIN || g_bank_cur[k] == INT64_MIN) continue;
    int64_t d = g_bank_cur[k] - base[k];
    if (d != 0 && d >= lo && d <= hi) hit.push_back(k);
  }
  log_line("bank", "range lo=" + std::to_string(lo) + " hi=" + std::to_string(hi) + " back=" + std::to_string(back)
           + " candidates=" + std::to_string(g_bank_candidates.size()) + " hits=" + std::to_string(hit.size()));
  if (hit.empty()) return;
  std::vector<uintptr_t> c; std::vector<int64_t> v;
  for (size_t k : hit) { c.push_back(g_bank_candidates[k]); v.push_back(g_bank_cur[k]); }
  g_bank_candidates = c; g_bank_cur = v; g_bank_prev = v;
  g_bank_hist.clear();
  g_bank_pending.clear();
  g_bank_confirmed = c.size() == 1 ? c[0] : 0;
  g_bank_status = c.size() == 1 ? "confirmed" : "narrowed";
#else
  (void)lo; (void)hi; (void)secs;
#endif
}

// ---------------------------------------------------------------------------
// 0.5.9: player finder (READ-ONLY), for sleep / driving-time detection.
// The save has no "sleeping_count"; the player unit holds driving_time, last_sleep_time,
// time_since_mandatory_break and on_break_time. The way in is the economy unit (same names as game.sii):
// an object with a vtable in the game image whose "game_time" equals the telemetry game time, whose
// "bank" points at a bank-shaped object (the confirmed bank when there is one) and whose "player"
// points at an object with a vtable in the image. Every heartbeat re-checks economy.game_time against
// telemetry; any mismatch drops the find ("lost") and nothing more is read. Nothing is ever written.
std::mutex g_pl_mutex;
std::string g_pl_status = "idle", g_pl_offsets_json = "{}", g_pl_detail;
uintptr_t g_econ = 0, g_player = 0;
uintptr_t g_off_econ_time = 0, g_off_econ_bank = 0, g_off_econ_player = 0;
const char* kPlFields[4] = {"driving_time", "last_sleep_time", "time_since_mandatory_break", "on_break_time"};
uintptr_t g_off_pl[4] = {0, 0, 0, 0};
int64_t g_pl_vals[4] = {INT64_MIN, INT64_MIN, INT64_MIN, INT64_MIN};

// 0.5.12: read-only paint finder (step a of the "dirty truck" test). player.my_truck (or assigned_truck) ->
// vehicle.accessories -> the one accessory whose base / mask colors are sane floats. Nothing is written; the app
// checks the colors against the save before anything else is ever allowed.
const char* kPaintFields[4] = {"base_color", "mask_r_color", "mask_g_color", "mask_b_color"};
std::string g_pt_status = "idle", g_pt_detail, g_pt_offsets_json = "{}";
uintptr_t g_paint = 0, g_pt_truck = 0;
uintptr_t g_off_pt[4] = {0, 0, 0, 0};
float g_pt_vals[4][3] = {};
int g_pt_wait = 0;

uint32_t telemetry_game_time() {
  std::lock_guard<std::mutex> lk(g_state_mutex);
  return g_state.have_game_time ? g_state.game_time : 0;
}

#ifdef _WIN32
void image_bounds(uintptr_t& lo, uintptr_t& hi) {
  auto* base = reinterpret_cast<const unsigned char*>(GetModuleHandleW(nullptr));
  auto* nt = reinterpret_cast<const IMAGE_NT_HEADERS*>(base + reinterpret_cast<const IMAGE_DOS_HEADER*>(base)->e_lfanew);
  lo = (uintptr_t)base; hi = lo + nt->OptionalHeader.SizeOfImage;
}

// The object a unit field refers to: a raw pointer, or an SCS smart_ptr resolved by SPF. 0 = nothing valid.
uintptr_t deref_unit(uintptr_t field, uintptr_t img_lo, uintptr_t img_hi) {
  auto object_ok = [&](uintptr_t a) {
    uint64_t vt = 0;
    return a >= 0x10000 && a < 0x7FFFFFFF0000ULL && read_mem(a, &vt, 8) && vt >= img_lo && vt < img_hi;
  };
  uint64_t v = 0;
  if (!read_mem(field, &v, 8)) return 0;
  if (object_ok(v)) return v;
  if (g_hooks && g_hooks->Reflection_ResolveSmartPtr) {
    uintptr_t r = g_hooks->Reflection_ResolveSmartPtr(field);
    if (object_ok(r)) return r;
  }
  return 0;
}

void player_scan() {
  auto set = [](const std::string& st, const std::string& detail) {
    std::lock_guard<std::mutex> lk(g_pl_mutex); g_pl_status = st; g_pl_detail = detail;
  };
  if (!g_hooks || !g_hooks->Reflection_GetAttributeOffset) { set("no_reflection_api", ""); return; }
  auto off = [](const char* cls, const char* attr) {
    uintptr_t v = (uintptr_t)g_hooks->Reflection_GetAttributeOffset(cls, attr);
    return (v > 0 && v < 0x4000) ? v : 0;
  };
  uintptr_t ot = off("economy", "game_time"), ob = off("economy", "bank"), op = off("economy", "player");
  uintptr_t opl[4];
  std::ostringstream oj;
  oj << "{\"economy.game_time\":" << ot << ",\"economy.bank\":" << ob << ",\"economy.player\":" << op;
  for (int k = 0; k < 4; ++k) { opl[k] = off("player", kPlFields[k]); oj << ",\"player." << kPlFields[k] << "\":" << opl[k]; }
  oj << "}";
  {
    std::lock_guard<std::mutex> lk(g_pl_mutex);
    g_pl_offsets_json = oj.str(); g_off_econ_time = ot; g_off_econ_bank = ob; g_off_econ_player = op;
    for (int k = 0; k < 4; ++k) g_off_pl[k] = opl[k];
    g_econ = g_player = 0;
  }
  if (!ot || !op) { set("no_offsets", ""); log_line("player", "no offsets " + oj.str()); return; }
  const uint32_t t0 = telemetry_game_time();
  if (!t0) { set("no_game_time", ""); log_line("player", "no game time yet - will retry"); return; }
  uintptr_t img_lo, img_hi; image_bounds(img_lo, img_hi);
  uintptr_t maxoff = (std::max)(ot + 4, (std::max)(ob + 8, op + 8));

  const size_t CHUNK = 1 << 20;
  auto* buf = static_cast<unsigned char*>(VirtualAlloc(nullptr, CHUNK + 0x4000, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE));
  if (!buf) { set("no_buffer", ""); return; }
  uintptr_t own_lo = (uintptr_t)buf, own_hi = own_lo + CHUNK + 0x4000;
  set("scanning", "");
  auto start = std::chrono::steady_clock::now();
  std::vector<uintptr_t> found;
  uint64_t c_vt = 0, c_time = 0;
  MEMORY_BASIC_INFORMATION mbi;
  uintptr_t addr = 0x10000;
  bool timeout = false;
  while (addr < 0x7FFFFFFF0000ULL && VirtualQuery(reinterpret_cast<LPCVOID>(addr), &mbi, sizeof(mbi))) {
    uintptr_t rb = (uintptr_t)mbi.BaseAddress, re = rb + mbi.RegionSize;
    bool rw = mbi.State == MEM_COMMIT && mbi.Type == MEM_PRIVATE &&
              (mbi.Protect & (PAGE_READWRITE | PAGE_EXECUTE_READWRITE)) &&
              !(mbi.Protect & (PAGE_GUARD | PAGE_NOACCESS)) && !(rb < own_hi && re > own_lo);
    for (uintptr_t p = rb; rw && p < re; p += CHUNK) {
      size_t n = (size_t)std::min<uintptr_t>(CHUNK + maxoff, re - p);
      if (n <= maxoff || !read_mem(p, buf, n)) continue;
      for (size_t i = 0; i + maxoff <= n && i < CHUNK; i += 8) {
        uint64_t vt; memcpy(&vt, buf + i, 8);
        if (vt < img_lo || vt >= img_hi) continue;
        ++c_vt;
        uint32_t gt; memcpy(&gt, buf + i + ot, 4);
        if (gt + 2 < t0 || gt > t0 + 240) continue;          // the clock may run on while we scan
        ++c_time;
        if (found.size() < 64) found.push_back(p + i);
      }
      if (std::chrono::steady_clock::now() - start > std::chrono::seconds(120)) { timeout = true; break; }
    }
    if (timeout) break;
    addr = re;
  }
  VirtualFree(buf, 0, MEM_RELEASE);
  // second pass on the few survivors: the clock must match telemetry now, and both pointers must lead somewhere
  const uint32_t t1 = telemetry_game_time();
  uintptr_t bank_now; { std::lock_guard<std::mutex> lk(g_bank_mutex); bank_now = g_bank_confirmed; }
  std::vector<std::pair<uintptr_t, uintptr_t>> ok, ok_bank;
  for (uintptr_t e : found) {
    uint32_t gt = 0;
    if (!read_mem(e + ot, &gt, 4) || gt + 2 < t1 || gt > t1 + 2) continue;
    uintptr_t pl = deref_unit(e + op, img_lo, img_hi);
    if (!pl) continue;
    uintptr_t bk = ob ? deref_unit(e + ob, img_lo, img_hi) : 0;
    if (ob && !bk) continue;
    ok.push_back({e, pl});
    if (bank_now && bk == bank_now) ok_bank.push_back({e, pl});
  }
  auto& pick = !ok_bank.empty() ? ok_bank : ok;
  auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - start).count();
  std::string detail = "vt=" + std::to_string(c_vt) + " time=" + std::to_string(c_time) + " valid=" + std::to_string(ok.size()) +
                       " bank_match=" + std::to_string(ok_bank.size()) + " " + std::to_string(ms) + "ms" + (timeout ? " timeout" : "");
  {
    std::lock_guard<std::mutex> lk(g_pl_mutex);
    g_pl_detail = detail;
    if (pick.size() == 1) { g_econ = pick[0].first; g_player = pick[0].second; g_pl_status = ok_bank.empty() ? "found" : "found_bank"; }
    else g_pl_status = pick.empty() ? "not_found" : "ambiguous";
  }
  log_line("player", "scan " + g_pl_status + " " + detail + " offsets=" + oj.str());
}
#endif

// Heartbeat: re-check the economy clock, then read the four player values (or drop the find).
// 0.5.13: the player scan ran once, right after the bank scan; when the telemetry clock was still 0 it stopped at
// "no_game_time" and never tried again (gaming PC 2026-10-11 23:13), so the paint finder never ran either.
// Now a failed or lost find is retried on its own: soon when it could not even start, rarely after a full scan.
std::chrono::steady_clock::time_point g_pl_retry_at{};

void player_retry() {
#ifdef _WIN32
  std::string st;
  { std::lock_guard<std::mutex> lk(g_pl_mutex); st = g_pl_status; }
  const bool quick = st == "no_game_time" || st == "idle";
  const bool slow = st == "not_found" || st == "ambiguous" || st == "lost";
  if (!g_pl_finder.load()) return;                         // 0.9.44: off (SPF crashed under its harvest)
  if ((!quick && !slow) || !telemetry_game_time() || g_bank_scanning.load()) return;
  if (skip_recent()) { g_pl_retry_at = {}; return; }      // 0.9.43: not while the clock jumps (crashes in SPF)
  const auto now = std::chrono::steady_clock::now();
  if (g_pl_retry_at.time_since_epoch().count() == 0) {
    g_pl_retry_at = now + std::chrono::seconds(quick ? 30 : 300);
    return;
  }
  if (now < g_pl_retry_at) return;
  g_pl_retry_at = {};
  if (g_bank_scanning.exchange(true)) return;
  log_line("player", "retry after " + st);
  std::thread([] { player_scan(); g_bank_scanning = false; }).detach();
#endif
}

void player_tick() {
#ifdef _WIN32
  player_retry();
  const uint32_t t = telemetry_game_time();      // before g_pl_mutex: the JSON writer takes them the other way round
  std::lock_guard<std::mutex> lk(g_pl_mutex);
  for (auto& v : g_pl_vals) v = INT64_MIN;
  if (!g_econ || !g_player) return;
  uint32_t gt = 0;
  if (!read_mem(g_econ + g_off_econ_time, &gt, 4) || (t && (gt + 2 < t || gt > t + 2))) {
    log_line("player", "lost: economy.game_time " + std::to_string(gt) + " vs telemetry " + std::to_string(t));
    g_econ = g_player = 0; g_pl_status = "lost";
    return;
  }
  for (int k = 0; k < 4; ++k) {
    int32_t v = 0;
    if (g_off_pl[k] && read_mem(g_player + g_off_pl[k], &v, 4)) g_pl_vals[k] = v;
  }
#endif
}
void paint_tick_locked();

#ifdef _WIN32
bool paint_colors(uintptr_t obj, const uintptr_t* offs, float out[4][3]) {   // all 12 floats in 0..1, not all zero
  float sum = 0;
  for (int k = 0; k < 4; ++k) {
    if (!offs[k] || !read_mem(obj + offs[k], out[k], 12)) return false;
    for (float v : out[k]) { if (!(v >= 0.0f && v <= 1.0001f)) return false; sum += v; }
  }
  return sum > 0.01f;
}

void paint_find_locked() {                      // under g_pl_mutex, with g_player found
  auto off = [](const char* cls, const char* attr) {
    uintptr_t v = (uintptr_t)g_hooks->Reflection_GetAttributeOffset(cls, attr);
    return (v > 0 && v < 0x4000) ? v : 0;
  };
  uintptr_t omt = off("player", "my_truck"), oat = off("player", "assigned_truck"), oacc = off("vehicle", "accessories");
  std::ostringstream oj;
  oj << "{\"player.my_truck\":" << omt << ",\"player.assigned_truck\":" << oat << ",\"vehicle.accessories\":" << oacc;
  for (int k = 0; k < 4; ++k) { g_off_pt[k] = off("vehicle_paint_job_accessory", kPaintFields[k]); oj << ",\"paint." << kPaintFields[k] << "\":" << g_off_pt[k]; }
  oj << "}";
  g_pt_offsets_json = oj.str();
  if (!oacc || !g_off_pt[0] || !g_off_pt[1]) { g_pt_status = "no_offsets"; return; }
  uintptr_t img_lo, img_hi; image_bounds(img_lo, img_hi);
  uintptr_t truck = omt ? deref_unit(g_player + omt, img_lo, img_hi) : 0;
  if (!truck && oat) truck = deref_unit(g_player + oat, img_lo, img_hi);
  uintptr_t ocj = off("player", "current_job"), oct = off("player_job", "company_truck");
  oj.seekp(-1, std::ios_base::end);
  oj << ",\"player.current_job\":" << ocj << ",\"player_job.company_truck\":" << oct << "}";
  g_pt_offsets_json = oj.str();
  if (!truck && ocj && oct) {                   // a quick job: the company's truck
    uintptr_t job = deref_unit(g_player + ocj, img_lo, img_hi);
    if (job) truck = deref_unit(job + oct, img_lo, img_hi);
  }
  if (!truck) { g_pt_status = "no_truck"; g_pt_detail = "no own truck and no job truck"; return; }
  uint64_t q[4] = {};
  if (!read_mem(truck + oacc, q, sizeof(q))) { g_pt_status = "no_array"; return; }
  // The array layout is not documented: try every (data pointer, count) pair among the first four words.
  std::vector<uintptr_t> hits; std::string layout;
  for (int i = 0; i < 4 && hits.empty(); ++i)
    for (int j = 0; j < 4 && hits.empty(); ++j) {
      const uint64_t data = q[i], n = q[j] & 0xFFFFFFFFULL;
      if (i == j || data < 0x10000 || data >= 0x7FFFFFFF0000ULL || n < 1 || n > 256) continue;
      std::vector<uintptr_t> h;
      for (uint64_t k = 0; k < n; ++k) {
        uintptr_t obj = deref_unit(data + 8 * k, img_lo, img_hi);
        float c[4][3];
        if (obj && paint_colors(obj, g_off_pt, c)) h.push_back(obj);
      }
      if (!h.empty()) { hits = h; layout = "data@" + std::to_string(i * 8) + " count@" + std::to_string(j * 8) + " n=" + std::to_string(n); }
    }
  g_pt_truck = truck;
  g_pt_detail = layout + " hits=" + std::to_string(hits.size());
  if (hits.size() == 1) { g_paint = hits[0]; g_pt_status = "found"; }
  else g_pt_status = hits.empty() ? "not_found" : "ambiguous";
  log_line("paint", "find " + g_pt_status + " " + g_pt_detail + " offsets=" + g_pt_offsets_json);
}
#endif

void paint_tick_locked() {                      // every heartbeat: re-read the colors, or look again every 30 s
#ifdef _WIN32
  if (!g_hooks || !g_hooks->Reflection_GetAttributeOffset) { g_pt_status = "no_reflection_api"; return; }
  if (!g_player) { g_paint = 0; g_pt_status = "no_player"; return; }
  if (g_paint) {
    float c[4][3];
    if (paint_colors(g_paint, g_off_pt, c)) { std::memcpy(g_pt_vals, c, sizeof(c)); return; }
    log_line("paint", "lost");
    g_paint = 0; g_pt_status = "lost"; g_pt_wait = 0;
  }
  if (g_pt_wait-- > 0) return;
  g_pt_wait = 30;
  paint_find_locked();
  if (g_paint) paint_colors(g_paint, g_off_pt, g_pt_vals);
#endif
}

std::string paint_json() {
  std::lock_guard<std::mutex> lk(g_pl_mutex);
  std::ostringstream o;
  o << "{\"status\":\"" << g_pt_status << "\",\"detail\":\"" << esc(g_pt_detail.c_str()) << "\",\"offsets\":" << g_pt_offsets_json;
  if (g_paint)
    for (int k = 0; k < 4; ++k)
      o << ",\"" << kPaintFields[k] << "\":[" << g_pt_vals[k][0] << "," << g_pt_vals[k][1] << "," << g_pt_vals[k][2] << "]";
  o << "}";
  return o.str();
}

std::string player_json() {
  std::lock_guard<std::mutex> lk(g_pl_mutex);
  auto val = [](int64_t v) { return v == INT64_MIN ? std::string("null") : std::to_string(v); };
  std::ostringstream o;
  o << "{\"status\":\"" << g_pl_status << "\",\"detail\":\"" << esc(g_pl_detail.c_str()) << "\",\"offsets\":" << g_pl_offsets_json
    << ",\"driving_time\":" << val(g_pl_vals[0]) << ",\"last_sleep_time\":" << val(g_pl_vals[1])
    << ",\"since_break\":" << val(g_pl_vals[2]) << ",\"on_break\":" << val(g_pl_vals[3]) << "}";
  return o.str();
}

// ---------------------------------------------------------------------------
// Phase B: live charge (the ONLY write path). Triggered solely by an explicit
// "CHARGE <id> <amount> <expected>" line from the companion. Writes only when the
// bank is confirmed and the current money equals <expected> (compare-and-set),
// never below zero, then reads back. Each id is applied at most once per game run.
std::set<std::string> g_charge_applied;

std::string charge_json(const std::string& id, bool ok, const std::string& reason, int64_t before, int64_t after) {
  std::ostringstream o;
  o << "{\"id\":\"" << esc(id.c_str()) << "\",\"ok\":" << (ok ? "true" : "false") << ",\"reason\":\"" << reason
    << "\",\"before\":" << before << ",\"after\":" << after << "}";
  return o.str();
}

std::string bank_charge(const std::string& id, int64_t amount, int64_t expected) {
#ifdef _WIN32
  if (!writes_allowed()) return charge_json(id, false, g_mp.load() < 0 ? "mp_unknown" : "multiplayer", 0, 0);
  if (eco_enqueue(id, amount, expected, false)) return "";      // 0.8.68: SPF 1.2.7's bank (the result comes later)
  std::lock_guard<std::mutex> lk(g_bank_mutex);
  if (g_charge_applied.count(id)) return charge_json(id, true, "duplicate", expected, expected - amount);
  if (g_bank_status != "confirmed" || g_bank_candidates.size() != 1 || !g_off_money)
    return charge_json(id, false, "not_confirmed", 0, 0);
  if (amount <= 0 || amount > 1000000) return charge_json(id, false, "bad_amount", 0, 0);
  uintptr_t a = g_bank_candidates[0] + g_off_money;
  int64_t cur = 0;
  if (!read_mem(a, &cur, 8)) return charge_json(id, false, "read_failed", 0, 0);
  if (cur != expected) return charge_json(id, false, "money_changed", cur, cur);
  int64_t next = cur - amount;
  if (next < 0) return charge_json(id, false, "insufficient", cur, cur);
  SIZE_T wrote = 0;
  if (!WriteProcessMemory(GetCurrentProcess(), reinterpret_cast<LPVOID>(a), &next, 8, &wrote) || wrote != 8)
    return charge_json(id, false, "write_failed", cur, cur);
  int64_t check = 0;
  if (!read_mem(a, &check, 8) || check != next) return charge_json(id, false, "verify_failed", cur, check);
  g_charge_applied.insert(id);
  if (!g_bank_cur.empty()) g_bank_cur[0] = next;
  if (!g_bank_prev.empty()) g_bank_prev[0] = next;
  g_bank_pending.clear();
  log_line("bank", "charge " + id + " " + std::to_string(cur) + " -> " + std::to_string(next));
  return charge_json(id, true, "charged", cur, next);
#else
  (void)amount; (void)expected;
  return charge_json(id, false, "unsupported_platform", 0, 0);
#endif
}

// 0.5.14: "CREDIT <id> <amount> <expected>" - the mirror of CHARGE: money INTO the bank (the consignee's bonus for
// a heavy load, approved by the user 2026-10-12). Same guards: single player only, a confirmed bank, compare-and-set
// against the expected money, read back, each id once per game run, at most $100,000 per credit.
std::set<std::string> g_credit_applied;

std::string bank_credit(const std::string& id, int64_t amount, int64_t expected) {
#ifdef _WIN32
  if (!writes_allowed()) return charge_json(id, false, g_mp.load() < 0 ? "mp_unknown" : "multiplayer", 0, 0);
  if (eco_enqueue(id, amount, expected, true)) return "";       // 0.8.68: SPF 1.2.7's bank
  std::lock_guard<std::mutex> lk(g_bank_mutex);
  if (g_credit_applied.count(id)) return charge_json(id, true, "duplicate", expected, expected + amount);
  if (g_bank_status != "confirmed" || g_bank_candidates.size() != 1 || !g_off_money)
    return charge_json(id, false, "not_confirmed", 0, 0);
  if (amount <= 0 || amount > 100000) return charge_json(id, false, "bad_amount", 0, 0);
  uintptr_t a = g_bank_candidates[0] + g_off_money;
  int64_t cur = 0;
  if (!read_mem(a, &cur, 8)) return charge_json(id, false, "read_failed", 0, 0);
  if (cur != expected) return charge_json(id, false, "money_changed", cur, cur);
  int64_t next = cur + amount;
  SIZE_T wrote = 0;
  if (!WriteProcessMemory(GetCurrentProcess(), reinterpret_cast<LPVOID>(a), &next, 8, &wrote) || wrote != 8)
    return charge_json(id, false, "write_failed", cur, cur);
  int64_t check = 0;
  if (!read_mem(a, &check, 8) || check != next) return charge_json(id, false, "verify_failed", cur, check);
  g_credit_applied.insert(id);
  if (!g_bank_cur.empty()) g_bank_cur[0] = next;
  if (!g_bank_prev.empty()) g_bank_prev[0] = next;
  g_bank_pending.clear();
  log_line("bank", "credit " + id + " " + std::to_string(cur) + " -> " + std::to_string(next));
  return charge_json(id, true, "credited", cur, next);
#else
  (void)amount; (void)expected;
  return charge_json(id, false, "unsupported_platform", 0, 0);
#endif
}

void snapshot_and_queue(const char* event, const std::string& event_data);

// 0.4.8: the companion may set the AI traffic density (rush hour / night). Whitelisted: exactly
// "TRAFFIC <number 0-10>", executed as the console command "g_traffic <number>". Nothing else.
void handle_traffic(const std::string& value) {
  char* end = nullptr;
  double v = std::strtod(value.c_str(), &end);
  if (value.empty() || !end || *end != '\0' || !(v >= 0.0 && v <= 10.0)) {
    log_line("cmd", "traffic ignored: " + value.substr(0, 20));
    return;
  }
  std::lock_guard<std::mutex> lk(g_cmd_mutex);
  g_pending_traffic = v;                      // run by on_common, on the game thread
}

// 0.7.4: "SKY info" logs the active sky (weather mode, variation, every skybox texture of the active profile);
// "SKY box <0-999>" runs the console command "g_set_skybox <n>"; "SKY var <0-127>" picks that variation of the
// active profile. A test for a chosen sky (tornado warnings); single player only, nothing else accepted.
void handle_sky(const std::string& value) {
  std::istringstream r(value);
  std::string what; long n = -1;
  r >> what;
  if (what == "watch") {
    long on = 0; r >> on;
    g_sky_watch = on != 0;
    log_line("sky", std::string("watch ") + (on ? "on" : "off"));
    return;
  }
  long m = 0;
  if (what != "info") { r >> n; if (r.fail() || (what != "box" && what != "var" && what != "next" && what != "fade") ||
                                    n < 0 || n > (what == "box" ? 999 : 127)) {
    log_line("cmd", "sky ignored: " + value.substr(0, 20)); return; } }
  if (what == "fade") { r >> m; if (r.fail() || m < 1 || m > 600) { log_line("cmd", "sky ignored: " + value.substr(0, 20)); return; } }
  std::lock_guard<std::mutex> lk(g_cmd_mutex);
  g_pending_sky = what == "info" ? "info" : what + " " + std::to_string(n) + (what == "fade" ? " " + std::to_string(m) : "");
}

// 0.7.11: walk-around phase A - read only. "WALK watch 1": once a second, which camera is active, where it is in the
// world and in TRUCK-LOCAL coordinates (x right, y up, z forward, from the truck's telemetry origin), the distance, the
// free camera's own position / speed, and the same against the trailer. Nothing is written to the game.
std::atomic<bool> g_walk_watch{false};

void handle_walk(const std::string& value) {
  std::istringstream r(value);
  std::string what; long on = -1;
  r >> what >> on;
  if (what != "watch" || r.fail() || (on != 0 && on != 1)) { log_line("cmd", "walk ignored: " + value.substr(0, 30)); return; }
  g_walk_watch = on != 0;
  log_line("walk", std::string("watch ") + (on ? "on" : "off"));
}

// world (x east, y up, z south) -> local to a placement (SCS heading: 0 north, 0.25 west, turns counter-clockwise)
void to_local(double dx, double dy, double dz, double heading, double* lx, double* ly, double* lz) {
  const double a = heading * 2.0 * 3.14159265358979;
  const double fx = -std::sin(a), fz = -std::cos(a);       // forward
  const double rx = std::cos(a), rz = -std::sin(a);        // right
  *lx = dx * rx + dz * rz; *ly = dy; *lz = dx * fx + dz * fz;
}

void walk_tick() {
  if (!g_walk_watch.load() || !g_cam) return;
  static auto last = std::chrono::steady_clock::now();
  const auto now = std::chrono::steady_clock::now();
  if (now - last < std::chrono::seconds(1)) return;
  last = now;
  if (g_cam->Cam_IsServiceReady && !g_cam->Cam_IsServiceReady()) { log_line("walk", "camera service not ready"); return; }
  SPF_CameraType type = SPF_CAMERA_INTERIOR;
  const bool have_type = g_cam->Cam_GetCurrentCamera && g_cam->Cam_GetCurrentCamera(&type);
  float cx = 0, cy = 0, cz = 0, fx = 0, fy = 0, fz = 0, sp = -1;
  const bool have_world = g_cam->Cam_GetCameraWorldCoordinates && g_cam->Cam_GetCameraWorldCoordinates(&cx, &cy, &cz);
  const bool have_free = g_cam->Cam_GetFreePosition && g_cam->Cam_GetFreePosition(&fx, &fy, &fz);
  if (g_cam->Cam_GetFreeSpeed) g_cam->Cam_GetFreeSpeed(&sp);
  bool outside = false;
  if (g_cam->Cam_GetInteriorOutside && cab_camera_active()) g_cam->Cam_GetInteriorOutside(&outside);
  SPF_DPlacement tp{}, rp{}; bool have_trl = false; double speed = 0;
  { std::lock_guard<std::mutex> lk(g_state_mutex);
    tp = g_state.truck_data.world_placement; rp = g_state.trl_place; have_trl = g_state.have_trailer;
    speed = g_state.truck_data.speed; }
  std::ostringstream o;
  o.setf(std::ios::fixed); o.precision(2);
  o << "cam=" << (have_type ? static_cast<int>(type) : -1);
  if (have_world) {
    double lx, ly, lz;
    to_local(cx - tp.position.x, cy - tp.position.y, cz - tp.position.z, tp.orientation.heading, &lx, &ly, &lz);
    o << " world=(" << cx << "," << cy << "," << cz << ") local=(" << lx << "," << ly << "," << lz << ") dist="
      << std::sqrt(lx * lx + ly * ly + lz * lz);
    if (have_trl) {
      double tx, ty, tz;
      to_local(cx - rp.position.x, cy - rp.position.y, cz - rp.position.z, rp.orientation.heading, &tx, &ty, &tz);
      o << " trl_local=(" << tx << "," << ty << "," << tz << ")";
    }
  } else {
    o << " world=?";
  }
  if (have_free) o << " free=(" << fx << "," << fy << "," << fz << ")";
  o << " freespeed=" << sp << " outside=" << (outside ? 1 : 0)
    << " truck=(" << tp.position.x << "," << tp.position.y << "," << tp.position.z << ",h" << tp.orientation.heading
    << ") speed=" << speed;
  if (have_trl) o << " trailer=(" << rp.position.x << "," << rp.position.y << "," << rp.position.z << ",h"
                  << rp.orientation.heading << ")";
  log_line("walk", o.str());
  snapshot_and_queue("walk_info", "{\"line\":\"" + o.str() + "\"}");
}

// 0.8.0: WALK start <eye> <speed> <radius> <collide> <bob> <need_door> <door_m> / WALK stop - get out / back in.
struct WalkState {
  int phase = 0;                 // 0 off, 1 switching to the free camera, 2 walking
  bool pending_start = false, pending_stop = false, set_dev = false;
  walk::Config cfg;
  walk::V3 prev, door, door_face;   // door_face (0.9.9): the cab's side at the door - what you look at to get in
  walk_physics::Ground physical_ground;
  double t_phase = 0, t_last = 0, stride = 0, walked = 0, ground_fix = 0;
  double vx = 0, vz = 0;          // 0.9.18: the walker's speed now (it eases in and out - a body has weight)
  double stamina = 1.0;           // 0.9.51: 1 = rested, 0 = out of breath (Shift runs it down, walking / standing refills)
  long steps = 0;                 // 0.9.18: footsteps so far (a sound each)
};
// 0.9.18 (the maintainer: "MotionCab in the cab: footsteps, the head has some weight, smoother - outside too"): our own, from
// the idea only. "WALK steps <kind> <folder>" - the surface (asphalt / gravel / grass / metal) and where the app's
// footstep WAVs are (<kind>_<0-5>.wav); none = silent.
std::string g_step_kind = "asphalt", g_step_dir;
WalkState g_walk;
bool walk_active() { return g_walk.phase == 2; }   // 0.8.72: read by the overlay (render thread)
// 0.9.46 (the maintainer 2026-11-01: "when he gets in: up the steps, turn left 90 degrees, sit down in the seat"): [F] Get in
// climbs - the free camera goes up the two steps at the driver's door, into the cab, turns from facing the cab to facing
// forward and sinks into the seat (the cab's own head point), then the interior camera takes over at that very spot.
// Keyframes in the truck's space (x right, y up, z back), eased; the door opens on the second step and shuts once in.
// "CABANIM 0|1" from the app (Settings: on by default); off = the black fade as before.
std::atomic<bool> g_cab_anim{true};
// 0.9.70 (dev; the maintainer 2026-11-08: "poti sari timpul la pre-check (cateva minute in game) dar doar in loading screenul de la
// urcarea in camion. asa va fi seamless"): "WALK skipin <minutes>" - the clock moves only behind the black of getting back
// in. While one waits, getting in is the black fade (the climb animation would show the jump). Any other end drops it.
std::atomic<int> g_walk_skip_in{0};
void walk_mouse_reset();                // 0.9.72: the zoom back, the lamp off (below)
struct Climb { walk::V3 k[5]; double t[5] = {0, 0.55, 1.1, 1.75, 2.45}; double yaw0 = 0, yaw1 = 0; };
Climb g_climb;
std::mutex g_walk_mutex;
std::atomic<bool> g_walk_physics_requested{false}; // WALK physics 1 / 0; default off
// 0.8.39: legs, step 1 - "WALK drive 1": the app takes W A S D (+ Shift) from the game while walking and sends
// "WALK keys <bits>" (1 W, 2 S, 4 A, 8 D, 16 Shift); the walker moves by them along the free camera's look.
std::atomic<bool> g_walk_drive{false};
std::atomic<int> g_walk_keys{0};
double g_walk_look_log_at = 0;            // 0.8.49: the camera look angle, logged once a second while walking
// 0.8.49 (the maintainer: "to turn round you must press Space - it lets the handbrake off"): the walk
// turns the head itself from the mouse (the cursor held in the window's middle) - the game's Space look is not needed.
double g_look_yaw = 0, g_look_pitch = 0, g_look_heading = 0;
bool g_look_init = false;
std::atomic<bool> g_look_game{true};               // 0.9.7: the game's free camera owns the look
// 0.8.50: the body during the pre-trip (inspect_tick asks, walk_tick eases the camera there; both on the game thread):
// crouch 0..1 (0.9 = about 0.8 m lower), lean 0..1 (0.45 m forward along the look), pitch added (rad, - = down)
float g_pose_c_t = 0, g_pose_l_t = 0, g_pose_p_t = 0, g_pose_c = 0, g_pose_l = 0, g_pose_p = 0;
double g_pose_at = -9, g_pose_tap_at = -9;     // last asked (stale = stand up again), last tyre thump (a quick dip)
constexpr double LOOK_SENS = 0.0018;      // radians per mouse count

// 0.8.72 (the maintainer: "still jerky - the camera must be very smooth"): the walk turns the head from the RAW mouse counts
// (0.0018 rad per count) - the game window's
// WM_INPUT messages are read on their way (GetRawInputData does not consume them; the game still gets every one) and
// summed. No cursor, no fight with the game's own free-camera look, no frame-rate dependence.
std::atomic<long> g_raw_dx{0}, g_raw_dy{0};
std::atomic<bool> g_raw_seen{false};
#ifdef _WIN32
WNDPROC g_raw_prev = nullptr;
HWND g_raw_hwnd = nullptr;
LRESULT CALLBACK raw_wndproc(HWND h, UINT msg, WPARAM wp, LPARAM lp) {
  if (msg == WM_INPUT) {
    RAWINPUT ri{};
    UINT size = sizeof(ri);
    if (GetRawInputData(reinterpret_cast<HRAWINPUT>(lp), RID_INPUT, &ri, &size, sizeof(RAWINPUTHEADER)) != (UINT)-1 &&
        ri.header.dwType == RIM_TYPEMOUSE && !(ri.data.mouse.usFlags & MOUSE_MOVE_ABSOLUTE)) {
      g_raw_dx.fetch_add(ri.data.mouse.lLastX);
      g_raw_dy.fetch_add(ri.data.mouse.lLastY);
      g_raw_seen = true;
    }
  }
  return CallWindowProcW(g_raw_prev, h, msg, wp, lp);
}
// 2026-11-09 (the mouse that stopped moving): SPF's log names a mouse block's source only by an address - which plugin
// it is: every loaded plugin's address range, once a game, at the first walk
void log_plugin_ranges() {
  static bool done = false;
  if (done) return;
  done = true;
  HANDLE s = CreateToolhelp32Snapshot(TH32CS_SNAPMODULE, GetCurrentProcessId());
  if (s == INVALID_HANDLE_VALUE) return;
  MODULEENTRY32W m{}; m.dwSize = sizeof(m);
  std::ostringstream o; o << std::hex;
  for (BOOL ok = Module32FirstW(s, &m); ok; ok = Module32NextW(s, &m)) {
    const std::wstring path = m.szExePath;
    if (path.find(L"plugins") == std::wstring::npos) continue;
    std::string name; for (wchar_t c : std::wstring(m.szModule)) name += (c < 128 ? static_cast<char>(c) : '?');
    const auto a = reinterpret_cast<uintptr_t>(m.modBaseAddr);
    o << " " << name << " 0x" << a << "-0x" << (a + m.modBaseSize) << ";";
  }
  CloseHandle(s);
  log_line("walk", "plugins in memory:" + o.str());
}
void raw_hook() {                                        // game thread; once the game window exists
  if (g_raw_prev) return;
  HWND w = GetForegroundWindow();
  DWORD pid = 0;
  if (!w || (GetWindowThreadProcessId(w, &pid), pid != GetCurrentProcessId())) return;
  g_raw_prev = reinterpret_cast<WNDPROC>(SetWindowLongPtrW(w, GWLP_WNDPROC, reinterpret_cast<LONG_PTR>(&raw_wndproc)));
  if (g_raw_prev) { g_raw_hwnd = w; log_line("walk", "raw mouse: listening on the game window"); }
}
#else
void log_plugin_ranges() {}
void raw_hook() {}
#endif

// the mouse moved since the last frame, the cursor put back in the game window's middle; false: the game is not in front
bool look_mouse_delta(int* dx, int* dy) {
  HWND w = GetForegroundWindow();
  DWORD pid = 0;
  if (!w || (GetWindowThreadProcessId(w, &pid), pid != GetCurrentProcessId())) return false;
  RECT rc{};
  if (!GetClientRect(w, &rc)) return false;
  POINT mid{(rc.right - rc.left) / 2, (rc.bottom - rc.top) / 2};
  ClientToScreen(w, &mid);
  POINT cur{};
  if (!GetCursorPos(&cur)) return false;
  static bool centred = false;
  *dx = centred ? cur.x - mid.x : 0; *dy = centred ? cur.y - mid.y : 0;
  SetCursorPos(mid.x, mid.y);
  centred = true;
  return true;
}
std::atomic<bool> g_walk_world_changed{false};
std::atomic<bool> g_walk_world_loaded{false};
#ifdef _WIN32
#include "world_query.hpp"       // 0.9.5: W2 of our own walking - the game's PhysX scene (WQ); 0.9.6: the walk's backend
#endif
#ifndef _WIN32
walk_physx::Native g_walk_native;
#else
wq::Native g_walk_native;                       // 0.9.6: our own ground / walls through the scene WQ found
#endif
bool g_walk_physics_active = false;
double g_walk_physics_log_at = 0;
std::string g_walk_physics_log;
void walk_physics_log(const std::string& text, double now) {
  if (text != g_walk_physics_log || now - g_walk_physics_log_at > 5.0) {
    log_line("walk", text); g_walk_physics_log = text; g_walk_physics_log_at = now;
  }
}

void walk_event(const char* state, const std::string& why) {
  snapshot_and_queue("walk_state", std::string("{\"state\":\"") + state + "\",\"reason\":\"" + why +
                     "\",\"walked\":" + std::to_string(static_cast<int>(g_walk.walked)) + "}");
  log_line("walk", std::string(state) + (why.empty() ? "" : " - " + why));
}

void handle_walk_cmd(const std::string& value) {
  std::istringstream r(value);
  std::string what; r >> what;
  std::lock_guard<std::mutex> lk(g_walk_mutex);
  if (what == "physics") {
    int on = -1; std::string extra;
    if (!(r >> on) || (on != 0 && on != 1) || (r >> extra)) { log_line("walk", "usage: WALK physics 0|1"); return; }
    g_walk_physics_requested.store(on != 0); return;
  }
  if (what == "stop") { g_walk.pending_stop = true; return; }
  if (what == "cabsnd") {                           // 0.9.33: "WALK cabsnd <folder>" (empty = no cab sounds)
    std::string dir; std::getline(r, dir);
    while (!dir.empty() && dir.front() == ' ') dir.erase(dir.begin());
    if (dir.size() < 300 && dir.find("..") == std::string::npos) g_cab_snd_dir = dir;
    return;
  }
  if (what == "steps") {                            // 0.9.18: "WALK steps <kind> <folder>"
    std::string kind, dir; r >> kind; std::getline(r, dir);
    while (!dir.empty() && dir.front() == ' ') dir.erase(dir.begin());
    if (kind == "asphalt" || kind == "gravel" || kind == "grass" || kind == "metal" || kind == "snow" || kind == "wet") g_step_kind = kind;
    if (dir.size() < 300) g_step_dir = dir;
    return;
  }
  if (what == "drive") { int on = 0; r >> on; g_walk_drive = on != 0; g_walk_keys = 0; return; }
  if (what == "keys") {
    int bits = 0; r >> bits;
    if ((bits & 63) != g_walk_keys.load()) log_line("walk", "keys " + std::to_string(bits & 31));   // 0.8.47: seen?
    g_walk_keys = bits & 63; return;   // 0.8.50: 32 = F (the pre-trip's action)
  }
  walk::Config c;
  int col = 1, bob = 1, door = 1;
  r >> c.eye >> c.speed >> c.radius >> col >> bob >> door >> c.door_m;
  if (r.fail() || c.eye < 1.2 || c.eye > 2.2 || c.speed < 0.5 || c.speed > 3.0 || c.radius < 5 || c.radius > 300 ||
      c.door_m < 1 || c.door_m > 10 || !std::isfinite(c.eye) || !std::isfinite(c.speed) ||
      !std::isfinite(c.radius) || !std::isfinite(c.door_m)) { log_line("cmd", "walk ignored: " + value.substr(0, 40)); return; }
  c.collide = col != 0; c.bob = bob ? 1.0 : 0.0; c.need_door = door != 0;
  g_walk.cfg = c; g_walk.pending_start = true;
}

// 0.9.5 (W1 of our own walking; the maintainer: "the walk stutters, the mouse / view gets stuck"): TWO writers moved the
// camera - ours (from the telemetry callback) and the game's own free camera, which moves itself from the mouse and
// WASD in its own phase of the frame. While we walk the game's own movement is locked through SPF (debug position /
// rotation lock), so ours is the only writer; the game's values come back when the walk ends. "WALK camlock <0-3>":
// 1 = position, 2 = rotation (3 both, the default; 0 = off) - to test which lock our own writes survive.
std::atomic<int> g_camlock_mask{1};             // 0.9.7: position only - the game turns the head
struct CamLockSaved { bool held = false, pos = false, rot = false, have_pos = false, have_rot = false;
                      float speed = 0; bool have_speed = false; };
CamLockSaved g_camlock;
void camlock_take() {
  if (g_camlock.held || !g_cam) return;
  const int m = g_camlock_mask.load();
  g_camlock = CamLockSaved{};
  if (g_cam->Cam_GetDebugPosLock) g_camlock.have_pos = g_cam->Cam_GetDebugPosLock(&g_camlock.pos);
  if (g_cam->Cam_GetDebugRotLock) g_camlock.have_rot = g_cam->Cam_GetDebugRotLock(&g_camlock.rot);
  if ((m & 1) && g_cam->Cam_SetDebugPosLock) g_cam->Cam_SetDebugPosLock(true);
  if ((m & 2) && g_cam->Cam_SetDebugRotLock) g_cam->Cam_SetDebugRotLock(true);
  // 0.9.8 (the maintainer on the sandbox: "I pressed WASD and the world unloaded around me, then loaded back"): the game's own
  // free camera flew with the same keys - the position lock does not stop it - kilometres away (the log: -95533,
  // 12638), the streaming dropped the truck's area. Its speed is 0 while we walk: the keys move only our walk.
  if (g_cam->Cam_GetFreeSpeed) g_camlock.have_speed = g_cam->Cam_GetFreeSpeed(&g_camlock.speed);
  if (g_cam->Cam_SetFreeSpeed) g_cam->Cam_SetFreeSpeed(0.0f);
  g_camlock.held = true;
  log_line("walk", std::string("camera lock: the game's own free-camera ") + ((m & 1) ? "position " : "") +
                   ((m & 2) ? "rotation " : "") + (m ? "locked - ours is the only writer" : "NOT locked (camlock 0)"));
}
void camlock_release() {
  if (!g_camlock.held || !g_cam) return;
  const int m = g_camlock_mask.load();
  if ((m & 1) && g_cam->Cam_SetDebugPosLock) g_cam->Cam_SetDebugPosLock(g_camlock.have_pos ? g_camlock.pos : false);
  if ((m & 2) && g_cam->Cam_SetDebugRotLock) g_cam->Cam_SetDebugRotLock(g_camlock.have_rot ? g_camlock.rot : false);
  if (g_cam->Cam_SetFreeSpeed && g_camlock.have_speed && g_camlock.speed > 0) g_cam->Cam_SetFreeSpeed(g_camlock.speed);
  g_camlock.held = false;
  log_line("walk", "camera lock: the game's values back");
}

void walk_end(const char* why, bool to_cab = true) {
  camlock_release();                             // 0.9.5: before the camera goes back to the cab
  if (to_cab && g_cam && g_cam->Cam_SwitchTo) g_cam->Cam_SwitchTo(SPF_CAMERA_INTERIOR);
  if (g_cam && g_cam->Cam_SetDebugHudVisible) g_cam->Cam_SetDebugHudVisible(true);
  // 0.8.44: developer mode is left on. Setting it back to 0 here broke other free-camera tools for the rest of the
  // session (the maintainer 2026-10-26), and the player may have set 1 in config.cfg on purpose.
  g_walk.set_dev = false;
  g_walk.phase = 0;
  g_walk.physical_ground.reset();
  g_walk_skip_in = 0;
  walk_mouse_reset();
  { const footfuel::Out fo = footfuel::walk_ended();     // 0.9.73: the nozzle goes back, the fuel is paid
    if (!fo.name.empty()) snapshot_and_queue(fo.name.c_str(), fo.json); }
  walk_event("in_cab", why);
}


// 0.8.37: the pre-trip inspection on foot (inspect.hpp): zones from the wheels, the active camera's place against them.
std::atomic<bool> g_walk_reach_door{false};   // 0.9.69 (LAB): WALK reachdoor 1|0
struct InspGeo { walk::V3 tpos; double th = 0; walk::Box tbox; bool ok = false; };
InspGeo g_insp_geo;

void insp_emit(const std::string& body) {
  ++g_insp_seq;
  snapshot_and_queue("inspect", "{\"seq\":" + std::to_string(g_insp_seq) + "," + body + "}");
}

std::mt19937& rng_thump() {
  static std::mt19937 r{static_cast<unsigned>(std::chrono::steady_clock::now().time_since_epoch().count() ^ 0x5eed)};
  return r;
}

// 0.8.92: the cab kitchen (kitchen.hpp) - where the eye is in the interior model's space (the driver's head = 0,0,0:
// the truck-local camera minus the cabin's place and the head's place the game reports) and where it looks (the
// interior camera's head rotation, or the free camera another walker drives); the point you are near AND look at.
void kitchen_tick() {                                   // game thread, every frame
  std::vector<KitPoint> pts;
  float ys = 1.0f, look_deg = 35.0f;
  std::string prev;
  { std::lock_guard<std::mutex> lk(g_kit_mutex); pts = g_kit.pts; ys = g_kit.yaw_sign; look_deg = g_kit.look_deg; prev = g_kit.at; }
  std::string at;
  static double last_log = 0;
  const double now = mono_s();
  // 0.9.14: our walk outside has its own door prompt - the cab's points (its "Get out") are off while it is out
  if (!pts.empty() && g_walk.phase == 0 && g_cam && g_cam->Cam_GetCameraWorldCoordinates && g_cam->Cam_GetCurrentCamera) {
    SPF_DPlacement tp{}; SPF_TruckConstants tc{}; bool have_tc = false; float speed = 0; bool brake = false;
    { std::lock_guard<std::mutex> lk(g_state_mutex);
      tp = g_state.truck_data.world_placement; tc = g_state.truck; have_tc = g_state.have_truck; speed = g_state.truck_data.speed;
      brake = g_state.truck_data.parking_brake; }
    float cx = 0, cy = 0, cz = 0;
    SPF_CameraType ct = SPF_CAMERA_INTERIOR;
    // 0.8.93: the kitchen only when stopped, the CB radio driving too. 0.9.15 (the maintainer: "F works with the parking brake
    // off - a Get out prompt while driving"): stopped = still AND the parking brake on
    const bool moving = std::fabs(speed) >= 0.5f || !brake;
    bool any_drive = false;
    for (const auto& p : pts) any_drive = any_drive || p.drive;
    if (have_tc && (!moving || any_drive) && g_cam->Cam_GetCurrentCamera(&ct) && g_cam->Cam_GetCameraWorldCoordinates(&cx, &cy, &cz)) {
      const walk::V3 tpos{tp.position.x, tp.position.y, tp.position.z};
      const walk::V3 l = walk::to_local(tpos, tp.orientation.heading, {cx, cy, cz});
      const double ox = tc.cabin_position.x + tc.head_position.x, oy = tc.cabin_position.y + tc.head_position.y,
                   oz = tc.cabin_position.z + tc.head_position.z;
      const double ex = l.x - ox, ey = l.y - oy, ez = l.z - oz;
      double gx = 0, gy = 0, gz = 0; bool have_g = false;
      if (ct == SPF_CAMERA_INTERIOR && g_cam->Cam_GetInteriorHeadRot) {
        float yaw = 0, pitch = 0;
        if (g_cam->Cam_GetInteriorHeadRot(&yaw, &pitch) && std::isfinite(yaw) && std::isfinite(pitch)) {
          const double y = ys * yaw;                   // +yaw turns left (a right-hand turn about +Y), the sense settable
          gx = -std::sin(y) * std::cos(pitch); gy = std::sin(pitch); gz = -std::cos(y) * std::cos(pitch); have_g = true;
        }
      } else if (ct == SPF_CAMERA_DEVELOPER_FREE && g_cam->Cam_GetFreeQuaternion) {
        float qx = 0, qy = 0, qz = 0, qw = 1;
        if (free_quat(&qx, &qy, &qz, &qw) && std::isfinite(qx) && std::isfinite(qw)) {
          const double vx = 0, vy = 0, vz = -1;           // the camera's forward into the world: v' = q v conj(q)
          const double tx = 2 * (qy * vz - qz * vy), ty = 2 * (qz * vx - qx * vz), tz = 2 * (qx * vy - qy * vx);
          const double fx = vx + qw * tx + (qy * tz - qz * ty), fy = vy + qw * ty + (qz * tx - qx * tz),
                       fz = vz + qw * tz + (qx * ty - qy * tx);
          const walk::V3 a = walk::to_local(tpos, tp.orientation.heading, {cx + (float)fx, cy + (float)fy, cz + (float)fz});
          gx = a.x - l.x; gy = a.y - l.y; gz = a.z - l.z; have_g = std::hypot(gx, std::hypot(gy, gz)) > 1e-3;
        }
      }
      {                                                  // 0.9.26: KITCHEN mark - the eye and the look, once
        bool want = false;
        { std::lock_guard<std::mutex> lk(g_kit_mutex); want = g_kit.mark_req && have_g; if (want) g_kit.mark_req = false; }
        if (want) {
          const double gl = std::sqrt(gx * gx + gy * gy + gz * gz);
          std::ostringstream o; o.setf(std::ios::fixed); o.precision(4);
          o << "{\"eye\":[" << ex << "," << ey << "," << ez << "],\"look\":[" << gx / gl << "," << gy / gl << "," << gz / gl
            << "],\"cam\":" << (int)ct << "}";
          snapshot_and_queue("kitchen_mark", o.str());
          log_line("kitchen", "mark: " + o.str());
        }
      }
      const double cos_in = std::cos(look_deg * 3.14159265 / 180.0), cos_keep = std::cos((look_deg + 10) * 3.14159265 / 180.0);
      double best = -2, near_best = 1e9; std::string near_id;
      for (const auto& p : pts) {
        if (moving && !p.drive) continue;
        const double dx = p.x - ex, dy = p.y - ey, dz = p.z - ez, d = std::sqrt(dx * dx + dy * dy + dz * dz);
        const bool keep = p.id == prev;                // a little more room to stay on the one you already look at
        if (d < near_best) { near_best = d; near_id = p.id; }
        if (d > p.near_m * (keep ? 1.15 : 1.0) || !have_g) continue;   // ONLY near it and looking at it (the maintainer)
        const double gl = std::sqrt(gx * gx + gy * gy + gz * gz), c = d < 0.2 ? 1.0 : (dx * gx + dy * gy + dz * gz) / (d * gl);
        double ci = cos_in, ck = cos_keep;              // 0.8.93: a point's own cone (the CB radio: narrow)
        if (p.cone_deg > 0) { ci = std::cos(p.cone_deg * 3.14159265 / 180.0); ck = std::cos((p.cone_deg + 4) * 3.14159265 / 180.0); }
        if (c >= (keep ? ck : ci) && c > best) { best = c; at = p.id; }
      }
      if (near_best < 2.0 && now - last_log > 5.0) {   // for the first tests: where the eye and the look are
        last_log = now;
        std::ostringstream o; o.setf(std::ios::fixed); o.precision(2);
        o << "eye (" << ex << "," << ey << "," << ez << ") cam " << (int)ct << " look (" << gx << "," << gy << "," << gz
          << ") nearest " << near_id << " " << near_best << " m -> " << (at.empty() ? "-" : at)
          << " | cabin+head (" << ox << "," << oy << "," << oz << ")";
        log_line("kitchen", o.str());
      }
    }
  }
  if (at != prev) {
    int seq;
    { std::lock_guard<std::mutex> lk(g_kit_mutex); g_kit.at = at; seq = ++g_kit.seq; }
    snapshot_and_queue("kitchen", "{\"seq\":" + std::to_string(seq) + ",\"at\":\"" + at + "\"}");
  }
}

#include "cab_stand.hpp"         // 0.9.9 / 0.9.46: standing in the cab, the seat, the poses (moved 2026-11-10)

void inspect_tick() {                                   // game thread, every frame
  if (g_insp_stop.exchange(false)) {
    std::lock_guard<std::mutex> lk(g_insp_mutex);
    if (g_insp.on) log_line("inspect", "stopped");
    g_insp.on = false;
  }
  const bool start = g_insp_start.exchange(false);
  { std::lock_guard<std::mutex> lk(g_insp_mutex); if (!start && !g_insp.on) return; }
  SPF_DPlacement tp{}, rp{}; bool have_trl = false, have_tc = false;
  SPF_TruckConstants tc{}; SPF_TrailerConstants rc{};
  { std::lock_guard<std::mutex> lk(g_state_mutex);
    tp = g_state.truck_data.world_placement; rp = g_state.trl_place; have_trl = g_state.have_trailer;
    have_tc = g_state.have_truck; tc = g_state.truck; rc = g_state.trl_const; }
  const char* rsrc = "none";
  if (have_trl) rp = trailer_placement(tp, tc, rc, rp, &rsrc);
  const walk::V3 tpos{tp.position.x, tp.position.y, tp.position.z};
  if (start) {
    log_line("inspect", std::string("trailer placement: ") + rsrc);
    if (!have_tc || tc.wheel_count == 0) { insp_emit("\"stop\":\"no truck data\""); return; }
    InspGeo g; g.tpos = tpos; g.th = tp.orientation.heading;
    g.tbox = walk::box_from_wheels(tc.wheels, tc.wheel_count, 1.6, 0.9, 0.0, false);
    g.ok = true;
    walk::Box rbox = walk::box_from_wheels(rc.wheels, have_trl ? rc.wheel_count : 0u, 1.0, 1.4,
                                           static_cast<double>(rc.hook_position.z), true);
    const walk::V3 rpos{rp.position.x, rp.position.y, rp.position.z};
    auto trl_to_truck = [&](double lx, double lz, float* ox, float* oz) {
      const walk::V3 w = walk::to_world(rpos, rp.orientation.heading, {lx, 0, lz});
      const walk::V3 l = walk::to_local(tpos, g.th, w);
      *ox = (float)l.x; *oz = (float)l.z;
    };
    std::vector<InspZone> zones;
    // 0.8.50: each zone also says what it looks at (tx, tz), what you do there and how low you go
    static std::mt19937 rng{static_cast<unsigned>(std::chrono::steady_clock::now().time_since_epoch().count())};
    auto add = [&](const char* id, const char* step, const char* label, double lx, double lz, double tx, double tz,
                   int kind, float crouch, const char* act) {
      InspZone z; z.id = id; z.step = step; z.label = label; z.lx = (float)lx; z.lz = (float)lz;
      z.tx = (float)tx; z.tz = (float)tz; z.kind = kind; z.crouch = crouch; z.act = act;
      if (kind == 1) z.need = std::uniform_int_distribution<int>(2, 4)(rng);   // a few thumps, never the same count
      zones.push_back(z);
    };
    // twin tyres on one side: two wheels of that side on the same axle, side by side
    auto twins = [](const auto& wheels, unsigned n, bool left, auto pick) {
      for (unsigned i = 0; i < n; ++i) for (unsigned j = i + 1; j < n; ++j) {
        const auto &a = wheels[i].position, &b = wheels[j].position;
        if (!pick(i) || !pick(j) || (a.x < 0) != left || (b.x < 0) != left) continue;
        if (std::fabs(a.z - b.z) < 0.3 && std::fabs(a.x - b.x) > 0.15) return true;
      }
      return false;
    };
    // wheels: the steer axle (steerable, else the front one), the drive axles (powered, else the rear ones)
    double sx0 = 0, sx1 = 0, sz = 1e9, dx0 = 0, dx1 = 0, dz = 0; int dn = 0;
    for (unsigned i = 0; i < tc.wheel_count; ++i) if (tc.wheels[i].steerable) sz = (std::min)(sz, (double)tc.wheels[i].position.z);
    if (sz > 1e8) for (unsigned i = 0; i < tc.wheel_count; ++i) sz = (std::min)(sz, (double)tc.wheels[i].position.z);
    double zrear = -1e9;
    for (unsigned i = 0; i < tc.wheel_count; ++i) zrear = (std::max)(zrear, (double)tc.wheels[i].position.z);
    for (unsigned i = 0; i < tc.wheel_count; ++i) {
      const auto& wh = tc.wheels[i];
      const double x = wh.position.x, z = wh.position.z;
      if (std::fabs(z - sz) < 0.3) { sx0 = (std::min)(sx0, x); sx1 = (std::max)(sx1, x); }
      if (wh.powered || (std::fabs(z - zrear) < 1.6 && z > sz + 1.0)) { dx0 = (std::min)(dx0, x); dx1 = (std::max)(dx1, x); dz += z; ++dn; }
    }
    if (dn) dz /= dn; else dz = zrear;
    const double side = 1.0;
    std::lock_guard<std::mutex> lk(g_insp_mutex);
    for (const auto& st : g_insp.steps) {
      const std::string& s = st.id;
      if (s == "front") add("front", "front", "Front: lights, wipers", 0, g.tbox.z0 - 1.0, 0, g.tbox.z0, 0, 0.0f,
                            "look over the lights and the glass");
      else if (s == "steer") {
        add("steer_l", "steer", "Steer tire (left)", sx0 - side, sz, sx0, sz, 1, 0.0f, "");
        add("steer_r", "steer", "Steer tire (right)", sx1 + side, sz, sx1, sz, 1, 0.0f, "");
      } else if (s == "engine") add("engine", "engine", "Engine (hood)", g.tbox.x0 - side, g.tbox.z0 + 0.7, g.tbox.x0,
                                    g.tbox.z0 + 0.7, 0, 0.25f, "check the fluids and the belts");
      else if (s == "coupling" && have_trl) add("coupling", "coupling", "Fifth wheel, hoses", g.tbox.x0 - side,
                                                tc.hook_position.z, 0, tc.hook_position.z, 0, 0.55f,
                                                "check the jaws, the hoses and the cable");
      else if (s == "drive") {
        auto drv = [&](unsigned i) {
          const auto& wh = tc.wheels[i];
          return wh.powered || (std::fabs(wh.position.z - zrear) < 1.6 && wh.position.z > sz + 1.0);
        };
        // 0.8.70 (the maintainer: "it checked ONE wheel of the four on a side, and did not lean to the inner ones"): one zone
        // per drive AXLE and side; the game reports a twin tyre as one wheel, so drive axles are twins (US standard)
        std::vector<double> axles;
        for (unsigned i = 0; i < tc.wheel_count; ++i) {
          if (!drv(i)) continue;
          const double z = tc.wheels[i].position.z;
          bool seen = false;
          for (double a : axles) seen = seen || std::fabs(a - z) < 0.3;
          if (!seen) axles.push_back(z);
        }
        std::sort(axles.begin(), axles.end());
        if (axles.empty()) axles.push_back(dz);
        static const char* NTH[] = {"front", "rear", "third", "fourth"};
        for (size_t k = 0; k < axles.size() && k < 4; ++k) {
          const std::string n = axles.size() > 1 ? std::string(", ") + NTH[k] + " axle" : "";
          const std::string sfx = axles.size() > 1 ? std::to_string(k + 1) : "";
          add(("drive_l" + sfx).c_str(), "drive", ("Drive tires (left" + n + ")").c_str(), dx0 - side, axles[k], dx0, axles[k], 1, 0.0f, "");
          zones.back().dual = true;
          add(("drive_r" + sfx).c_str(), "drive", ("Drive tires (right" + n + ")").c_str(), dx1 + side, axles[k], dx1, axles[k], 1, 0.0f, "");
          zones.back().dual = true;
        }
      } else if (s == "trailer" && have_trl && rbox.valid) {
        float ax, az, bx, bz, mx, mz;
        trl_to_truck(0, (rbox.z0 + rbox.z1) / 2, &mx, &mz);
        trl_to_truck(rbox.x0 - side, (rbox.z0 + rbox.z1) / 2, &ax, &az);
        add("trailer_l", "trailer", "Trailer (left side)", ax, az, mx, mz, 0, 0.35f, "look along and under the trailer");
        trl_to_truck(rbox.x1 + side, (rbox.z0 + rbox.z1) / 2, &bx, &bz);
        add("trailer_r", "trailer", "Trailer (right side)", bx, bz, mx, mz, 0, 0.35f, "look along and under the trailer");
      } else if (s == "trailer_tires" && have_trl && rc.wheel_count) {
        double tx0 = 0, tx1 = 0;
        std::vector<double> taxles;                       // 0.8.70: one zone per trailer axle and side, twins
        for (unsigned i = 0; i < rc.wheel_count; ++i) {
          tx0 = (std::min)(tx0, (double)rc.wheels[i].position.x); tx1 = (std::max)(tx1, (double)rc.wheels[i].position.x);
          const double z = rc.wheels[i].position.z;
          bool seen = false;
          for (double a : taxles) seen = seen || std::fabs(a - z) < 0.3;
          if (!seen) taxles.push_back(z);
        }
        std::sort(taxles.begin(), taxles.end());
        static const char* TNTH[] = {"front", "rear", "third", "fourth"};
        for (size_t k = 0; k < taxles.size() && k < 4; ++k) {
          const double tz = taxles[k];
          const std::string n = taxles.size() > 1 ? std::string(", ") + TNTH[k] + " axle" : "";
          const std::string sfx = taxles.size() > 1 ? std::to_string(k + 1) : "";
          float ax, az, bx, bz, wax, waz, wbx, wbz;
          trl_to_truck(tx0 - side, tz, &ax, &az); trl_to_truck(tx0, tz, &wax, &waz);
          add(("trailer_tires_l" + sfx).c_str(), "trailer_tires", ("Trailer tires (left" + n + ")").c_str(), ax, az, wax, waz, 1, 0.0f, "");
          zones.back().dual = true;
          trl_to_truck(tx1 + side, tz, &bx, &bz); trl_to_truck(tx1, tz, &wbx, &wbz);
          add(("trailer_tires_r" + sfx).c_str(), "trailer_tires", ("Trailer tires (right" + n + ")").c_str(), bx, bz, wbx, wbz, 1, 0.0f, "");
          zones.back().dual = true;
        }
      } else if (s == "rear") {
        if (have_trl && rbox.valid) {
          float ax, az, tx, tz; trl_to_truck(0, rbox.z1 + 1.0, &ax, &az); trl_to_truck(0, rbox.z1, &tx, &tz);
          add("rear", "rear", "Rear: lights, plate", ax, az, tx, tz, 0, 0.15f, "look over the lights and the plate");
        } else add("rear", "rear", "Rear: lights, plate", 0, g.tbox.z1 + 1.0, 0, g.tbox.z1, 0, 0.15f,
                   "look over the lights and the plate");
      }
    }
    // steps with no zone (no trailer): nothing to walk to - left out of the list
    std::vector<InspStep> keep;
    for (const auto& st : g_insp.steps) {
      bool has = false;
      for (const auto& z : zones) has = has || z.step == st.id;
      if (has) keep.push_back(st);
    }
    g_insp.steps = keep;
    g_insp.zones = zones;
    g_insp.tb[0] = (float)g.tbox.x0; g_insp.tb[1] = (float)g.tbox.x1; g_insp.tb[2] = (float)g.tbox.z0; g_insp.tb[3] = (float)g.tbox.z1;
    g_insp.have_trl = have_trl && rbox.valid;
    if (g_insp.have_trl) {
      const double cx[4] = {rbox.x0, rbox.x1, rbox.x1, rbox.x0}, cz[4] = {rbox.z0, rbox.z0, rbox.z1, rbox.z1};
      for (int i = 0; i < 4; ++i) trl_to_truck(cx[i], cz[i], &g_insp.tr[2 * i], &g_insp.tr[2 * i + 1]);
    }
    g_insp.on = true;
    g_insp_geo = g;
    log_line("inspect", "started: " + std::to_string(zones.size()) + " zones, " + std::to_string(keep.size()) + " steps");
    {                                   // 0.8.70: where each zone is (truck-local m) - "I did not know where to go"
      std::ostringstream o; o.setf(std::ios::fixed); o.precision(1);
      o << "truck box x " << g.tbox.x0 << ".." << g.tbox.x1 << " z " << g.tbox.z0 << ".." << g.tbox.z1
        << (g_insp.have_trl ? " trailer at " : " no trailer");
      if (g_insp.have_trl) o << "(" << g_insp.tr[0] << "," << g_insp.tr[1] << ")-(" << g_insp.tr[4] << "," << g_insp.tr[5] << ")"
                             << " trailer pos " << rp.position.x << "," << rp.position.z << " truck " << tp.position.x << "," << tp.position.z;
      for (const auto& z : zones) o << " | " << z.id << " (" << z.lx << "," << z.lz << ")";
      log_line("inspect", o.str());
    }
    std::string ids, zids;
    for (const auto& st : keep) ids += (ids.empty() ? "\"" : ",\"") + st.id + "\"";
    for (const auto& z : zones) zids += (zids.empty() ? "\"" : ",\"") + z.id + "\"";
    // 0.9.9: the zones (the app's book answers with INSPECT have) and which trailer it is (a record of another
    // trailer does not count): its model id and plate
    std::string trl;
    if (have_trl) trl = esc((std::string(rc.id) + "|" + std::string(rc.license_plate)).c_str());
    // 0.9.9: which tyre zone each wheel of the SDK is in (its index = the telemetry's, the one other tyre plugins use
    // too, e.g. the MIT "ETS2 & ATS Tire Wear" blowouts): the nearest tyre zone's wheel point, within 1.2 m
    auto wmap = [&](const auto& wheels, unsigned n, bool trailer) {
      std::string out = "[";
      for (unsigned i = 0; i < n && i < SPF_TELEMETRY_WHEEL_MAX_COUNT; ++i) {
        float wx = wheels[i].position.x, wz = wheels[i].position.z;
        if (trailer) trl_to_truck(wheels[i].position.x, wheels[i].position.z, &wx, &wz);
        std::string best; double bd = 1.2;
        for (const auto& z : zones) {
          if (z.kind != 1 || (z.step == "trailer_tires") != trailer) continue;
          const double d = std::hypot(z.tx - wx, z.tz - wz);
          if (d < bd) { bd = d; best = z.id; }
        }
        out += (i ? ",\"" : "\"") + best + "\"";
      }
      return out + "]";
    };
    const std::string wm = wmap(tc.wheels, tc.wheel_count, false), tm = have_trl ? wmap(rc.wheels, rc.wheel_count, true) : "[]";
    insp_emit("\"started\":[" + ids + "],\"zones\":[" + zids + "],\"trl\":\"" + trl + "\",\"wmap\":" + wm + ",\"tmap\":" + tm);
    return;
  }
  // the truck moved: the inspection is over
  if (std::hypot(tpos.x - g_insp_geo.tpos.x, tpos.z - g_insp_geo.tpos.z) > 1.5) {
    { std::lock_guard<std::mutex> lk(g_insp_mutex); g_insp.on = false; }
    log_line("inspect", "stopped: the truck moved");
    insp_emit("\"stop\":\"moved\"");
    return;
  }
  static double last = 0;
  const double now = mono_s(), dt = last > 0 ? (std::min)(0.25, now - last) : 0.0;
  last = now;
  float cx = 0, cy = 0, cz = 0;
  if (!g_cam || !g_cam->Cam_GetCameraWorldCoordinates) return;
  SPF_CameraType ctype = SPF_CAMERA_INTERIOR;
  const bool freecam = g_cam->Cam_GetCurrentCamera && g_cam->Cam_GetCurrentCamera(&ctype) && ctype == SPF_CAMERA_DEVELOPER_FREE;
  (void)freecam;                       // 0.8.47: the world position is where any camera is (the free one is relative)
  if (!g_cam->Cam_GetCameraWorldCoordinates(&cx, &cy, &cz)) return;
  const walk::V3 l = walk::to_local(g_insp_geo.tpos, g_insp_geo.th, {cx, cy, cz});
  const auto& b = g_insp_geo.tbox;
  // 0.8.90: the walking speed (the easy check is a look while walking past) - smoothed, truck-local metres a second
  static double lpx = 0, lpz = 0, wvx = 0, wvz = 0;
  if (dt > 0 && std::hypot(l.x - lpx, l.z - lpz) < 3.0) {
    const double k = (std::min)(1.0, dt / 0.3);
    wvx += ((l.x - lpx) / dt - wvx) * k;
    wvz += ((l.z - lpz) / dt - wvz) * k;
  }
  lpx = l.x; lpz = l.z;
  const double wspeed = std::hypot(wvx, wvz);
  // where the eyes look, truck-local: our own walk's head, else the free camera
  double eyex = 0, eyez = 0; bool have_eye = false;
  if (g_walk.phase == 2 && g_walk_drive.load() && !g_look_game.load()) {
    const walk::V3 a = walk::to_local(g_insp_geo.tpos, g_insp_geo.th, {cx - std::sin(g_look_yaw), cy, cz - std::cos(g_look_yaw)});
    eyex = a.x - l.x; eyez = a.z - l.z; have_eye = true;
  } else if (freecam && g_cam->Cam_GetFreeQuaternion) {
    float qx = 0, qy = 0, qz = 0, qw = 1;
    if (free_quat(&qx, &qy, &qz, &qw) && std::isfinite(qx) && std::isfinite(qw)) {
      // the camera's forward (0, 0, -1) into the world: v' = q v conj(q)
      const double vx = 0, vy = 0, vz = -1;
      const double tx = 2 * (qy * vz - qz * vy), ty = 2 * (qz * vx - qx * vz), tz = 2 * (qx * vy - qy * vx);
      const double fx = vx + qw * tx + (qy * tz - qz * ty), fz = vz + qw * tz + (qx * ty - qy * tx);
      const walk::V3 a = walk::to_local(g_insp_geo.tpos, g_insp_geo.th, {cx + (float)fx, cy, cz + (float)fz});
      eyex = a.x - l.x; eyez = a.z - l.z; have_eye = std::hypot(eyex, eyez) > 1e-3;
    }
  }
  const bool in_cab = l.x > b.x0 - 0.1 && l.x < b.x1 + 0.1 && l.z > b.z0 - 0.1 && l.z < b.z1 + 0.1 && l.y > 1.2;
  const bool on_foot = !in_cab && l.y < 3.2 && std::hypot(l.x, l.z) < 60;
  std::string ev, thump;
  float pose_c = 0, pose_l = 0, pose_p = 0;
  {
    std::lock_guard<std::mutex> lk(g_insp_mutex);
    if (!g_insp.on) return;
    g_insp.px = (float)l.x; g_insp.pz = (float)l.z; g_insp.have_p = true; g_insp.on_foot = on_foot;
    // 0.9.36 (the maintainer: "a visual floater on every element"): the free camera's eye and axes in truck-local metres, so
    // the overlay can put a marker over each zone; another camera = no markers
    g_insp.have_cam = false;
    if (freecam && g_cam->Cam_GetFreeQuaternion) {
      float qx = 0, qy = 0, qz = 0, qw = 1;
      if (free_quat(&qx, &qy, &qz, &qw) && std::isfinite(qx) && std::isfinite(qw)) {
        auto rot = [&](double vx, double vy, double vz, float* out) {    // v' = q v conj(q), then into the truck's frame
          const double tx = 2 * (qy * vz - qz * vy), ty = 2 * (qz * vx - qx * vz), tz = 2 * (qx * vy - qy * vx);
          const double wx = vx + qw * tx + (qy * tz - qz * ty), wy = vy + qw * ty + (qz * tx - qx * tz),
                       wz = vz + qw * tz + (qx * ty - qy * tx);
          const walk::V3 a = walk::to_local(g_insp_geo.tpos, g_insp_geo.th, {cx + (float)wx, cy + (float)wy, cz + (float)wz});
          out[0] = (float)(a.x - l.x); out[1] = (float)(a.y - l.y); out[2] = (float)(a.z - l.z);
        };
        rot(0, 0, -1, g_insp.cf); rot(0, 1, 0, g_insp.cu); rot(1, 0, 0, g_insp.cr);
        g_insp.ey = (float)l.y;
        g_insp.eye_h = (g_walk.phase == 2 && g_walk_drive.load()) ? (float)g_walk.cfg.eye : 1.65f;
        float fov = 0;
        if (g_cam->Cam_GetFreeFov && g_cam->Cam_GetFreeFov(&fov) && std::isfinite(fov) && fov > 0) {
          if (fov > 3.2f) fov *= 0.0174533f;                              // degrees -> radians
          g_insp.fov = fov;
        }
        g_insp.have_cam = true;
        static bool logged = false;
        if (!logged) {
          logged = true;
          std::ostringstream o; o.setf(std::ios::fixed); o.precision(3);
          o << "floaters: free camera fov " << g_insp.fov << " rad (vertical assumed), fwd (" << g_insp.cf[0] << ","
            << g_insp.cf[1] << "," << g_insp.cf[2] << ") up (" << g_insp.cu[0] << "," << g_insp.cu[1] << "," << g_insp.cu[2]
            << ") eye y " << l.y;
          log_line("inspect", o.str());
        }
      }
    }
    g_insp.checking = -1; g_insp.hint.clear(); g_insp.ring = 0;
    if (!on_foot) return;
    // 0.8.50: with OUR legs a zone wants an action (F), facing what it checks. 0.8.89: on any other camera the same
    // action comes with the app's key (INSPECT key); only the easy mode ticks a zone by standing there
    const bool ours = g_walk.phase == 2 && g_walk_drive.load();
    const bool easy = g_insp_easy.load();
    const bool fkey = ours ? (g_walk_keys.load() & 32) != 0 : g_insp_key.load();
    const std::string K = ours ? "F" : g_insp_keylabel;
    static bool fprev = false;
    const bool fdown = fkey && !fprev;
    fprev = fkey;
    // our look in truck-local space (x right, z backward)
    const walk::V3 ahead = walk::to_local(g_insp_geo.tpos, g_insp_geo.th,
                                          {cx - std::sin(g_look_yaw), cy, cz - std::cos(g_look_yaw)});
    // 0.9.9: with the game's look (0.9.7) our facing is the free camera's, the same as another walker's
    const double lfx = g_look_game.load() && have_eye ? eyex : ahead.x - l.x, lfz = g_look_game.load() && have_eye ? eyez : ahead.z - l.z;
    bool by_look = false;
    auto finish = [&](InspZone& z) {
      z.done = true;
      g_insp.checking = -1;
      bool step_done = true, all = true;
      for (const auto& o : g_insp.zones) { if (o.step == z.step && !o.done) step_done = false; if (!o.done) all = false; }
      if (step_done) for (auto& st : g_insp.steps) if (st.id == z.step && st.state == 0) st.state = 1;
      ev = "\"zone\":\"" + z.id + "\",\"step\":\"" + z.step + "\",\"step_done\":" + (step_done ? "1" : "0") + ",\"all\":" + (all ? "1" : "0")
           + ",\"dual\":" + (z.dual ? "1" : "0") + ",\"bad\":" + (z.bad ? "1" : "0") + ",\"easy\":" + (by_look ? "1" : "0");   // 0.8.70: which tyre was low     // 0.8.54: the twin tyres' inner side was checked too (the driver says it)
    };
    for (size_t i = 0; i < g_insp.zones.size(); ++i) {
      auto& z = g_insp.zones[i];
      if (z.done || std::hypot(l.x - z.lx, l.z - z.lz) > g_insp_radius) continue;
      g_insp.checking = (int)i;
      // 0.8.96 (the maintainer: "during the pre-check I uncoupled the trailer"): at the fifth wheel [F] off our legs is the
      // game's Couple / Uncouple - there the coupling is checked by standing there, no key
      const bool no_key_here = !ours && z.step == "coupling";
      if (easy || no_key_here) {
        if (no_key_here && !easy) g_insp.hint = "Checking: " + z.label + " (stay here, no key)";
        z.prog += (float)dt;
        g_insp.ring = z.prog / g_insp_secs;
        if (z.prog >= g_insp_secs) finish(z);
        break;
      }
      // 0.8.90: both ways at once - walking past while looking at it (1-2 s) is the quick check, stopping and [F]
      // is the real one; a zone you have started thumping waits for the thumps
      if (g_insp_both.load() && z.taps == 0 && z.stage == 0 && z.prog <= 0 && !fkey && wspeed > 0.35) {
        const double ax = z.tx - l.x, az = z.tz - l.z, al = std::hypot(ax, az), el = std::hypot(eyex, eyez);
        const bool looking = !have_eye || al < 0.4 || (ax * eyex + az * eyez) / (al * el) > 0.7;   // within ~45 deg
        // walking TO it (to stop and thump) is not walking past it: only the sideways part of the walk counts
        const bool passing = al < 0.4 || (ax * wvx + az * wvz) / (al * wspeed) < 0.6;
        if (!passing) { g_insp.hint.clear(); g_insp.ring = 0; break; }
        if (looking) z.look += (float)dt;
        g_insp.hint = looking ? "Looking: " + z.label : "Look at the " + z.label;
        g_insp.ring = z.look / g_insp_look_s;
        if (z.look >= g_insp_look_s) { by_look = true; finish(z); }
        break;
      }
      const double vx = z.tx - l.x, vz = z.tz - l.z, vl = std::hypot(vx, vz), ll = std::hypot(lfx, lfz);
      // facing: only our own look is known (another walker's head is its own) - with it, standing there is enough
      const bool facing = !ours || vl < 0.4 || ll < 1e-6 || (vx * lfx + vz * lfz) / (vl * ll) > 0.5;   // within 60 degrees
      if (!facing) { g_insp.hint = "Turn to the " + z.label; break; }
      if (z.kind == 1 && z.stage == 0) {                 // a tyre: the thumps
        if (fdown) {
          ++z.taps;
          g_pose_tap_at = now;
          if (!g_insp_snd_dir.empty())   // 0.8.51: one of three takes, never the same twice in a row
          {
            static int last_take = 0;
            const int takes = z.bad ? 2 : 5;               // 0.8.53: good 1-5 (4, 5 roomy), a flat: the two dead ones
            int take = std::uniform_int_distribution<int>(1, takes)(rng_thump());
            if (take == last_take) take = take % takes + 1;
            last_take = take;
            thump = g_insp_snd_dir + (z.bad ? "\\insp_thump_flat_" : "\\insp_thump_") + std::to_string(take) + ".wav";
          }
          if (z.taps >= z.need) {
            if (z.dual) { z.stage = 1; z.prog = 0; }
            else { finish(z); break; }
          }
        }
        g_insp.hint = z.stage == 1 ? "Hold [" + K + "]: lean in, check the inner tires"
                                   : "[" + K + "] thump the tire  " + std::to_string(z.taps) + " / " + std::to_string(z.need);
        g_insp.ring = z.stage == 1 ? 0.0f : (float)z.taps / (float)(std::max)(1, z.need);
        break;
      }
      const bool inner = z.kind == 1;                     // stage 1: the twin tyres' inner side
      g_insp.hint = inner ? "Hold [" + K + "]: lean in, check the inner tires" : "Hold [" + K + "]: " + z.act;
      if (fkey) {
        pose_c = inner ? 0.9f : z.crouch;
        pose_l = inner ? 1.0f : 0.35f;
        pose_p = inner ? -0.30f : (z.crouch > 0.3f ? -0.35f : -0.10f);
        z.prog += (float)dt;
      }
      g_insp.ring = z.prog / g_insp_secs;
      if (z.prog >= g_insp_secs) finish(z);
      break;
    }
  }
  g_pose_c_t = pose_c; g_pose_l_t = pose_l; g_pose_p_t = pose_p; g_pose_at = now;
  if (!thump.empty()) {          // down in front of you, where the tyre is (head-relative: x right, y up, z forward)
    std::string info;
    const std::string err = g_snd.play(g_sound, thump, 0.0f, -0.9f, 0.8f, 0.9f, info);
    if (!err.empty()) log_line("inspect", "thump: " + err);
  }
  if (!ev.empty()) { log_line("inspect", ev); insp_emit(ev); }
}


// 0.8.38: the truck holds still while you are out of the driver's seat (the maintainer: "W A S D sometimes move the truck
// when you walk in the cab or outside - it should be blocked"). No key is taken away from anybody (MotionCab still
// walks with them): the game's own "handbrake (hold)" control is held through a semantical virtual
// device (SPF VirtInput, the official SCS input SDK) while the eyes are away from the driver's seat:
//   interior camera more than <dist> m from the seat's head point (standing up / walking in the cab), or the free /
//   developer camera (walking outside). Never put on while moving (> 1 m/s); let go at once back in the seat, on
//   any other camera, or above 3 m/s. "HOLD <0|1> <dist m>" from the app (on by default, 0.55 m).
SPF_VirtInput_API* g_vin = nullptr;
SPF_VirtualDevice_Handle* g_vdev = nullptr;
bool g_vdev_ok = false;
bool g_brake_axis = false;                               // 0.9.32: "abackward" registered (FX drag)
std::atomic<bool> g_hold_on{true};
std::atomic<float> g_hold_dist{0.55f};
std::atomic<int> g_hold_btn{0};                          // 0 handbrake, 1 embrake (which one holds the truck: a test)
const char* HOLD_BTN[2] = {"handbrake", "embrake"};
int g_hold_pressed = 0;
bool g_holding = false;

void hold_register(const SPF_Load_API* api) {           // OnLoad: the game takes new devices only now
  if (!api || !api->input || !api->input->Virt_CreateDevice) { log_line("hold", "no input API: the hold is off"); return; }
  g_vin = api->input;
  g_vdev = g_vin->Virt_CreateDevice(PLUGIN_NAME, "tl_hold", "Trucker Life hold", SPF_INPUT_DEVICE_TYPE_SEMANTICAL);
  if (!g_vdev) { log_line("hold", "device not created: the hold is off"); return; }
  // 0.9.34 (the maintainer's game.log, every start: "input_register_device: invalid display_name of input 0"): the SDK
  // takes only letters, digits, underscore, space and dot in a display name - our "(...)" got the WHOLE device refused,
  // so the hold, the gusts, the flat's pull and drag never reached the game. No brackets any more.
  g_vin->Virt_AddButton(g_vdev, "handbrake", "Handbrake hold");
  g_vin->Virt_AddButton(g_vdev, "embrake", "Emergency brake");
  // 0.9.44: the dialogue's Window button presses the game's own controls (controls.sii mixes "semantical.lwinopen"
  // etc. into every player's bindings) - the window on the speaker's side, the ignition on first when it is off
  g_vin->Virt_AddButton(g_vdev, "lwinopen", "Left window open");
  g_vin->Virt_AddButton(g_vdev, "lwinclose", "Left window close");
  g_vin->Virt_AddButton(g_vdev, "rwinopen", "Right window open");
  g_vin->Virt_AddButton(g_vdev, "rwinclose", "Right window close");
  g_vin->Virt_AddButton(g_vdev, "ignitionon", "Ignition on");
  g_vin->Virt_AddButton(g_vdev, "parkingbrake", "Parking brake");   // 0.9.61: the hold puts it back as it was
  // 0.9.59 (the maintainer 2026-11-06): the cab light and the window shades, pressed by the app (CABCTL below)
  g_vin->Virt_AddButton(g_vdev, "cabinlight", "Cab light");
  g_vin->Virt_AddButton(g_vdev, "winlshadeup", "Left shade up");
  g_vin->Virt_AddButton(g_vdev, "winlshadedwn", "Left shade down");
  g_vin->Virt_AddButton(g_vdev, "winrshadeup", "Right shade up");
  g_vin->Virt_AddButton(g_vdev, "winrshadedwn", "Right shade down");
  // 0.9.27 (the maintainer: "something moves the steering wheel 1-10 degrees, left and right" - no FX was sent in his logs):
  // the steering axis is registered only without <core folder>/no_steering_axis.txt (Settings > Debug > Road & grip),
  // to test whether the game mixing an idle device axis into the keyboard's steering is what moves it
  FILE* no_axis = std::fopen((module_directory() + "/no_steering_axis.txt").c_str(), "rb");
  if (no_axis) { std::fclose(no_axis); log_line("hold", "no_steering_axis.txt: the steering axis is NOT registered (no FX)"); }
  else if (g_vin->Virt_AddAxis) g_vin->Virt_AddAxis(g_vdev, "steering", "Steering road effects");   // 0.8.55: FX below
  // 0.9.32: the service brake as an axis - the game ADDS a semantical "abackward" to the player's own brake
  // (controls.sii: "mix abackward `... + semantical.abackward`"), so a flat tyre can drag the truck (FX drag below).
  // Off with <core folder>/no_brake_axis.txt, like the steering axis.
  FILE* no_brake = std::fopen((module_directory() + "/no_brake_axis.txt").c_str(), "rb");
  if (no_brake) { std::fclose(no_brake); log_line("hold", "no_brake_axis.txt: the brake axis is NOT registered (no FX drag)"); }
  else if (g_vin->Virt_AddAxis) { g_vin->Virt_AddAxis(g_vdev, "abackward", "Brake flat tyre drag"); g_brake_axis = true; }
  g_vdev_ok = g_vin->Virt_Register && g_vin->Virt_Register(g_vdev);
  log_line("hold", g_vdev_ok ? std::string("semantical device registered (handbrake, embrake, windows, ignition, cab light, shades, steering") +
                                   (g_brake_axis ? ", brake)" : ")") : "device NOT registered: the hold is off");
}

void handle_hold(const std::string& value) {             // "HOLD 1 0.55"
  std::istringstream r(value);
  int on = 1, btn = 0; float d = 0.55f;
  r >> on >> d >> btn;
  g_hold_btn = btn == 1 ? 1 : 0;
  g_hold_on = on != 0;
  g_hold_dist = (std::max)(0.3f, (std::min)(2.0f, d));
  log_line("hold", std::string("auto ") + (on ? "on" : "off") + " " + std::to_string(g_hold_dist.load()));
}

// 0.9.61 (the maintainer: "back in the seat - from outside or from the cab - the parking brake switches: on > off, off > on"):
// with the parking brake already on nothing is pressed (the truck is held anyway); with it off the hold works as
// before, and after the let go the parking brake is put back off if the hold left it on (the game's own toggle)
bool g_hold_skipped = false;
double g_hold_fix_at = -1;
bool hold_parking_brake() {
  std::lock_guard<std::mutex> lk(g_state_mutex);
  return g_state.have_truck_data && g_state.truck_data.parking_brake;
}
void hold_set(bool want, const std::string& why) {
  if (want == g_holding || !g_vdev_ok) return;
  g_holding = want;
  if (want) {
    g_hold_skipped = hold_parking_brake();
    if (!g_hold_skipped) { g_hold_pressed = g_hold_btn.load(); g_vin->Virt_PressButton(g_vdev, HOLD_BTN[g_hold_pressed]); }
  } else if (!g_hold_skipped) {
    g_vin->Virt_ReleaseButton(g_vdev, HOLD_BTN[g_hold_pressed]);
    g_hold_fix_at = mono_s() + 0.6;
  }
  log_line("hold", std::string(want ? "held (" : "let go (") + (g_hold_skipped ? "nothing pressed - the parking brake is on"
                                                                              : HOLD_BTN[g_hold_pressed]) + "): " + why);
  snapshot_and_queue("hold", std::string("{\"on\":") + (want ? "1" : "0") + "}");
}

// 0.9.44: a click on the dialogue's Window (dialog.hpp g_cabctl_req: 1 left, 4 right) -> timed presses, game thread
struct CabPress { const char* name; double at, until; bool down = false; };
std::vector<CabPress> g_cab_presses;
bool g_win_open[2] = {false, false};                     // which way the next click goes, per side (left, right)
// 0.9.59 (the maintainer 2026-11-06: the cab light and the shades, for the walk in the cab and the low sun): "CABCTL <name>
// [seconds]" from the app - one press of a game control, only these names (the IPC thread queues, the game thread presses)
const char* CABCTL_NAMES[] = {"cabinlight", "winlshadeup", "winlshadedwn", "winrshadeup", "winrshadedwn"};
std::mutex g_cabctl_mu;
std::vector<std::pair<const char*, double>> g_cabctl_pending;
std::string cabctl_queue(const std::string& args) {    // "" = queued, else why not
  std::istringstream r(args);
  std::string name; double secs = 0.25;
  r >> name >> secs;
  if (!g_vdev_ok) return "no input device";
  for (const char* n : CABCTL_NAMES)
    if (name == n) {
      std::lock_guard<std::mutex> lk(g_cabctl_mu);
      g_cabctl_pending.push_back({n, (std::max)(0.1, (std::min)(secs, 3.0))});
      return "";
    }
  return "unknown control";
}
void cabctl_tick() {
  const int req = g_cabctl_req.exchange(0);
  const double now = mono_s();
  {
    std::lock_guard<std::mutex> lk(g_cabctl_mu);
    for (const auto& p : g_cabctl_pending) g_cab_presses.push_back({p.first, now, now + p.second});
    g_cabctl_pending.clear();
  }
  if (req & (1 | 4)) {
    bool electric = false;
    { std::lock_guard<std::mutex> lk(g_state_mutex); electric = g_state.have_truck_data && g_state.truck_data.electric_enabled; }
    double t0 = now;
    if (!electric) { g_cab_presses.push_back({"ignitionon", t0, t0 + 0.25}); t0 += 0.6; }   // no window without power
    const int side = (req & 4) ? 1 : 0;
    static const char* OPEN[2] = {"lwinopen", "rwinopen"};
    static const char* CLOSE[2] = {"lwinclose", "rwinclose"};
    g_cab_presses.push_back({g_win_open[side] ? CLOSE[side] : OPEN[side], t0, t0 + 2.2});
    log_line("cab", std::string("dialogue: the ") + (side ? "right" : "left") + " window " + (g_win_open[side] ? "up" : "down") +
                        (electric ? "" : " (the ignition on first)"));
    g_win_open[side] = !g_win_open[side];
  }
  for (auto& c : g_cab_presses) {
    if (!c.down && now >= c.at) { g_vin->Virt_PressButton(g_vdev, c.name); c.down = true; }
    if (c.down && now >= c.until) { g_vin->Virt_ReleaseButton(g_vdev, c.name); c.at = -1; }
  }
  g_cab_presses.erase(std::remove_if(g_cab_presses.begin(), g_cab_presses.end(), [](const CabPress& c) { return c.at < 0; }),
                      g_cab_presses.end());
}

void hold_tick() {                                       // game thread, every frame
  if (!g_vdev_ok) return;
  cabctl_tick();
  if (g_hold_fix_at > 0 && mono_s() >= g_hold_fix_at) {   // 0.9.61: the parking brake back off, as it was
    g_hold_fix_at = -1;
    if (hold_parking_brake()) {
      const double t = mono_s();
      g_cab_presses.push_back({"parkingbrake", t, t + 0.15});
      log_line("hold", "the parking brake was off before the hold - put back off");
    }
  }
  if (!g_hold_on.load() || !g_cam || !g_cam->Cam_GetCurrentCamera || !g_cam->Cam_GetCameraWorldCoordinates) {
    hold_set(false, "off");
    return;
  }
  SPF_DPlacement tp{}; SPF_TruckConstants tc{}; bool have_tc = false; double speed = 0;
  { std::lock_guard<std::mutex> lk(g_state_mutex);
    tp = g_state.truck_data.world_placement; have_tc = g_state.have_truck; tc = g_state.truck; speed = g_state.truck_data.speed; }
  if (std::fabs(speed) > 3.0) { hold_set(false, "the truck is moving"); return; }
  SPF_CameraType type = SPF_CAMERA_INTERIOR;
  float cx = 0, cy = 0, cz = 0;
  if (!have_tc || !g_cam->Cam_GetCurrentCamera(&type) || !g_cam->Cam_GetCameraWorldCoordinates(&cx, &cy, &cz)) return;
  static double away_since = -1, near_since = -1;
  const double now = mono_s();
  bool away = false;
  std::string why;
  if (type == SPF_CAMERA_DEVELOPER_FREE) {
    away = true; why = "free camera (on foot)";
  } else if (type == SPF_CAMERA_INTERIOR) {
    const walk::V3 l = walk::to_local({tp.position.x, tp.position.y, tp.position.z}, tp.orientation.heading, {cx, cy, cz});
    const double hx = (double)tc.cabin_position.x + tc.head_position.x, hy = (double)tc.cabin_position.y + tc.head_position.y,
                 hz = (double)tc.cabin_position.z + tc.head_position.z;
    const double d = std::sqrt((l.x - hx) * (l.x - hx) + (l.y - hy) * (l.y - hy) + (l.z - hz) * (l.z - hz));
    away = d > g_hold_dist.load();
    // 2026-11-06 (the maintainer: "it puts the parking brake on by itself while I park - the rear wheels spin"; his log:
    // "held: eyes 0.87 m from the seat" each time he looked out of the window): leaning out of the driver's window
    // moves the eyes sideways toward the driver's door and not back into the cab - that is driving, never a hold.
    // Standing up / walking in the cab moves them up and back (toward the bunk) - that still holds.
    const double side = hx < 0 ? -1.0 : 1.0;                       // the driver's door side (left-hand drive: -x)
    const double out = (l.x - hx) * side, back = std::fabs(l.z - hz);
    const bool leaning_out = out > 0.25 && back < 0.45;
    if (leaning_out) away = false;
    if (!away && !leaning_out && d > g_hold_dist.load() * 0.7) return;   // between: keep as it is
    std::ostringstream o; o.precision(2); o << std::fixed << "eyes " << d << " m from the seat"
      << (leaning_out ? " (leaning out of the window)" : "");
    why = o.str();
  } else {
    hold_set(false, "a driving camera");
    away_since = near_since = -1;
    return;
  }
  if (away) {
    near_since = -1;
    if (away_since < 0) away_since = now;
    if (!g_holding && now - away_since > 0.7 && std::fabs(speed) < 1.0) hold_set(true, why);
  } else {
    away_since = -1;
    if (near_since < 0) near_since = now;
    if (g_holding && now - near_since > 0.2) hold_set(false, why);
  }
}

// 0.8.55: road effects (the maintainer: "ice: grip on sub-zero days, and the crosswind") - a short pull on the steering through
// the same semantical device (the official SCS input SDK - no game memory touched): "FX steer <peak -1..1> <seconds>".
// The app decides when (a gust from the side, a slide on ice) and how much; here only a smooth bump (sin envelope) is
// played, never in multiplayer, never paused, only while driving (> 3 m/s). A new pulse replaces a running one.
// How the game mixes it with the player's keys / wheel is what the first in-game test shows (logged per pulse).
std::mutex g_fx_mutex;
float g_fx_peak = 0; double g_fx_start = -1, g_fx_dur = 0; bool g_fx_sent = false;
std::atomic<float> g_fx_bias{0.0f};   // 0.9.25: "FX bias <v>" - a flat tyre pulls to its side (from 15 m/s at full)
// 0.9.32: "FX drag <brake 0..0.3> <cap m/s or 0>" - a flat tyre drags: a light service brake (full from 8 m/s) and,
// above the cap, more brake the faster the truck goes (a blowout is not driven at highway speed)
std::atomic<float> g_fx_drag{0.0f}, g_fx_cap{0.0f};
bool g_fx_drag_sent = false;
double g_fx_armed_until = -1, g_fx_live_since = -1, g_fx_last = -1;   // 0.9.4: armed until the game runs
bool g_fx_prev_live = false, g_fx_arm_live = false;   // the game was running when the pulse came: no wait

void handle_fx(const std::string& value) {               // network thread
  std::istringstream r(value);
  std::string what; float peak = 0, secs = 0;
  r >> what >> peak;
  if (what == "bias" && !r.fail() && std::isfinite(peak)) {          // 0.9.25
    g_fx_bias = (std::max)(-0.3f, (std::min)(0.3f, peak));
    log_line("fx", "bias " + std::to_string(g_fx_bias.load()));
    return;
  }
  if (what == "drag" && !r.fail() && std::isfinite(peak)) {          // 0.9.32
    float cap = 0;
    r >> cap;
    if (r.fail() || !std::isfinite(cap)) cap = 0;
    g_fx_drag = (std::max)(0.0f, (std::min)(0.3f, peak));
    g_fx_cap = (std::max)(0.0f, (std::min)(60.0f, cap));
    log_line("fx", "drag " + std::to_string(g_fx_drag.load()) + " cap " + std::to_string(g_fx_cap.load()) + " m/s" +
                       (g_brake_axis ? "" : " (no brake axis registered: nothing happens)"));
    return;
  }
  r >> secs;
  if (what != "steer" || r.fail() || !std::isfinite(peak) || !std::isfinite(secs)) { log_line("fx", "ignored: " + value.substr(0, 40)); return; }
  std::lock_guard<std::mutex> lk(g_fx_mutex);
  g_fx_peak = (std::max)(-0.5f, (std::min)(0.5f, peak));
  g_fx_dur = (std::max)(0.1, (std::min)(10.0, (double)secs));      // 0.9.4: up to 10 s (a long gust)
  // 0.9.4 (the maintainer: "a click in the app pauses the game - by the time you are back the 1 s test is over"): the pulse
  // is ARMED, not started - it starts after the game has run (unpaused, driving) for 1 s, within 60 s
  g_fx_start = -1;
  g_fx_armed_until = mono_s() + 60.0;
  g_fx_live_since = -1;
  g_fx_arm_live = g_fx_prev_live;                        // sent while driving (the live grip): it starts at once
  std::ostringstream o; o.precision(3); o << std::fixed << "steer pulse " << g_fx_peak << " for " << g_fx_dur
                                          << " s - armed, starts 1 s after the game runs again";
  log_line("fx", o.str());
}

void fx_tick() {                                         // game thread, every frame
  if (!g_vdev_ok || !g_vin || !g_vin->Virt_SetAxisValue) return;
  double speed = 0; bool paused = false;
  { std::lock_guard<std::mutex> lk(g_state_mutex); speed = g_state.truck_data.speed; paused = g_state.paused; }
  float v = 0;
  {
    std::lock_guard<std::mutex> lk(g_fx_mutex);
    const double now = mono_s();
    const bool live = writes_allowed() && !paused && std::fabs(speed) > 3.0;
    if (g_fx_armed_until > 0) {                          // armed: wait for 1 s of the game really running
      if (now > g_fx_armed_until) { g_fx_armed_until = -1; log_line("fx", "armed pulse expired (the game never ran)"); }
      else if (!live) { g_fx_live_since = -1; g_fx_arm_live = false; }
      else if (g_fx_arm_live) { g_fx_armed_until = -1; g_fx_start = now; g_fx_last = now; }
      else if (g_fx_live_since < 0) g_fx_live_since = now;
      else if (now - g_fx_live_since >= 1.0) { g_fx_armed_until = -1; g_fx_start = now; g_fx_last = now; }
    }
    if (g_fx_start >= 0) {
      if (!live) g_fx_start += now - g_fx_last;          // paused / slow mid-pulse: it holds, then goes on
      g_fx_last = now;
      const double t = now - g_fx_start;
      if (t >= g_fx_dur) g_fx_start = -1;
      else if (live) v = g_fx_peak * (float)std::sin(3.14159265358979 * t / g_fx_dur);
    }
    g_fx_prev_live = live;
    const float bias = g_fx_bias.load();
    if (bias != 0 && live) v += bias * (float)(std::min)(1.0, std::fabs(speed) / 15.0);
  }
  if (v != 0) { g_vin->Virt_SetAxisValue(g_vdev, "steering", v); g_fx_sent = true; }
  else if (g_fx_sent) { g_vin->Virt_SetAxisValue(g_vdev, "steering", 0.0f); g_fx_sent = false; }   // once back to centre
  // 0.9.32: the flat tyre's drag on the service brake
  if (!g_brake_axis) return;
  const float drag = g_fx_drag.load(), cap = g_fx_cap.load();
  const double sp = std::fabs(speed);
  float b = 0;
  if ((drag > 0 || cap > 0) && writes_allowed() && !paused && sp > 1.0) {
    b = drag * (float)(std::min)(1.0, sp / 8.0);
    // 0.9.35 (the maintainer: "it almost stops you"): above the blowout's speed a gentle extra, not a stop
    if (cap > 0 && sp > cap) b += (float)(std::min)(0.12, (sp - cap) * 0.02);
    b = (std::min)(0.3f, b);
  }
  if (b > 0.001f) { g_vin->Virt_SetAxisValue(g_vdev, "abackward", b); g_fx_drag_sent = true; }
  else if (g_fx_drag_sent) { g_vin->Virt_SetAxisValue(g_vdev, "abackward", 0.0f); g_fx_drag_sent = false; }
}

// 0.8.47: the free camera's own position (Cam_Get/SetFreePosition) is RELATIVE to an origin the game moves, while
// Cam_GetCameraWorldCoordinates is where it really is. the maintainer's log (1.61): set at the truck (32099, 13.7, 5345), it was
// drawn at (147811, 13.7, 93921) - 140 km off the map: only sky, nothing loaded (the "only sky" of 0.8.2, the "doubled
// world" of 0.8.40 were the same thing). offset = world - free, both read in the same frame; write free = target - offset.
bool free_cam_offset(walk::V3* off) {
  if (!g_cam || !g_cam->Cam_GetFreePosition || !g_cam->Cam_GetCameraWorldCoordinates) return false;
  float fx = 0, fy = 0, fz = 0, wx = 0, wy = 0, wz = 0;
  if (!g_cam->Cam_GetFreePosition(&fx, &fy, &fz) || !g_cam->Cam_GetCameraWorldCoordinates(&wx, &wy, &wz)) return false;
  *off = {static_cast<double>(wx) - fx, static_cast<double>(wy) - fy, static_cast<double>(wz) - fz};
  return std::isfinite(off->x) && std::isfinite(off->y) && std::isfinite(off->z);
}
void free_cam_put(const walk::V3& world, const walk::V3& off) {     // the free camera to a WORLD point
  g_cam->Cam_SetFreePosition(static_cast<float>(world.x - off.x), static_cast<float>(world.y - off.y),
                             static_cast<float>(world.z - off.z));
}

// 0.9.63 (the maintainer 0.79.0: "the camera sways like on an elastic: 5 cm one way, 10 back, bigger and bigger"): since 0.9.62
// every DRAWN frame writes the free position, so the step's two reads (free = just written, world = the last drawn
// frame) were from different moments - the offset carried that gap, the next write corrected by it and overshot:
// a feedback that grew. The origin itself only jumps (km tiles), so while walking the offset is HELD and taken again
// only when the measured one moved more than 20 m (a real origin move), or at a new walk.
walk::V3 g_woff_held{};
bool g_woff_have = false;
bool walk_offset(walk::V3* off) {
  walk::V3 m{};
  const bool got = free_cam_offset(&m);
  if (got && (!g_woff_have || std::fabs(m.x - g_woff_held.x) > 20.0 || std::fabs(m.y - g_woff_held.y) > 20.0 ||
              std::fabs(m.z - g_woff_held.z) > 20.0)) {
    if (g_woff_have) {
      std::ostringstream o; o.setf(std::ios::fixed); o.precision(1);
      o << "origin moved: offset (" << g_woff_held.x << "," << g_woff_held.y << "," << g_woff_held.z << ") -> ("
        << m.x << "," << m.y << "," << m.z << ")";
      log_line("walk", o.str());
    }
    g_woff_held = m; g_woff_have = true;
  }
  if (!g_woff_have) return false;
  *off = g_woff_held;
  return true;
}

// 0.9.62 (the maintainer: "walking stutters with Snowymoon's TAA - only when not near 60 fps, worse around 50"): the eye was
// written on the simulation's steps while the screen drew another number of frames - some frames got two steps, some
// one, and TAA blended that into a stutter. Now walk_frame only keeps the last two eye points; every DRAWN frame (SPF
// OnUpdate) puts the eye between them by the real time (one step behind). Without OnUpdate calls, walk_frame writes
// as before.
struct EyeTrack { walk::V3 prev, cur, off; double t_prev = 0, t_cur = 0; bool valid = false; };
std::mutex g_eye_mu;
EyeTrack g_eye;
std::atomic<double> g_frame_cb_at{0};
std::atomic<int> g_eye_frames{0}, g_eye_steps{0};

// 0.9.72 (the maintainer 2026-11-09: "pe leftclick vreau lanterna, si pe right click hold, vreau zoomul"; "vreau sa pot inchide/ascunde
// oricand clipboardul cu middle mouse click"): the mouse on foot, game thread, only with the game in front. The zoom is the free
// camera's FOV, eased; the headlamp's own light in the world is still to come (C:/ade/research/flashlight): for now it
// lights what you hold.
float g_zoom_base = 0.0f, g_zoom_k = 1.0f;
void walk_mouse_reset() {
  if (g_zoom_base > 0.0f && g_cam && g_cam->Cam_SetFreeFov) g_cam->Cam_SetFreeFov(g_zoom_base);
  g_zoom_base = 0.0f; g_zoom_k = 1.0f;
  g_headlamp = false;
  g_clip_hidden = false;
}
void walk_mouse() {
  static double s_last = mono_s();
  const double t_now = mono_s(), dt = t_now - s_last;
  s_last = t_now;
  HWND w = GetForegroundWindow();
  DWORD pid = 0;
  if (w) GetWindowThreadProcessId(w, &pid);
  const bool front = pid == GetCurrentProcessId() && !g_inv_open.load();
  auto down = [&](int vk) { return front && (GetAsyncKeyState(vk) & 0x8000) != 0; };
  static bool s_m = false, s_l = false;
  const bool m = down(VK_MBUTTON), l = down(VK_LBUTTON), r = down(VK_RBUTTON);
  if (m && !s_m) g_clip_hidden = !g_clip_hidden.load();
  if (l && !s_l) { g_headlamp = !g_headlamp.load(); log_line("walk", g_headlamp.load() ? "headlamp on" : "headlamp off"); }
  s_m = m; s_l = l;
  if (!g_cam || !g_cam->Cam_SetFreeFov || !g_cam->Cam_GetFreeFov) return;
  if (g_zoom_base <= 0.0f) {
    float f = 0;
    if (!r || !g_cam->Cam_GetFreeFov(&f) || !(f > 0)) return;
    g_zoom_base = f;
  }
  const float want = r ? 0.45f : 1.0f;
  g_zoom_k += (want - g_zoom_k) * (float)(std::min)(1.0, (std::max)(0.0, dt) / 0.12);
  g_cam->Cam_SetFreeFov(g_zoom_base * g_zoom_k);
  if (!r && g_zoom_k > 0.995f) { g_cam->Cam_SetFreeFov(g_zoom_base); g_zoom_base = 0.0f; g_zoom_k = 1.0f; }
}

#include "walk_frame.hpp"         // 0.8.0+: the walk-around's step every frame (moved 2026-11-10)

// 0.9.62: every drawn frame (SPF's OnUpdate, from the renderer): the eye between the last two steps, by the real time
void OnUpdateFrame() {
  const double t = mono_s();
  g_frame_cb_at = t;
  if (!g_cam || !g_cam->Cam_SetFreePosition || g_walk.phase != 2) return;
  walk::V3 p, off;
  {
    std::lock_guard<std::mutex> lk(g_eye_mu);
    if (!g_eye.valid) return;
    const double span = g_eye.t_cur - g_eye.t_prev;
    double a = span > 1e-4 ? (t - g_eye.t_cur) / span : 1.0;
    a = a < 0.0 ? 0.0 : (a > 1.0 ? 1.0 : a);
    p = {g_eye.prev.x + (g_eye.cur.x - g_eye.prev.x) * a, g_eye.prev.y + (g_eye.cur.y - g_eye.prev.y) * a,
         g_eye.prev.z + (g_eye.cur.z - g_eye.prev.z) * a};
    off = g_eye.off;
  }
  free_cam_put(p, off);
  ++g_eye_frames;
}

#include "snd_cmds.hpp"           // 0.7.10+: TELEPORT / SPAWN / SND, the loops (moved 2026-11-10)


// 0.9.11: the fewest skies of every profile the game may draw now - the active and the next sun profile, in the
// current and the next weather (the maintainer's crash 2026-10-30: variation 87 of the storm sky set in fair weather, whose
// profiles have 7 - "Index outside array boundaries: 87 >= 7"; CL_ActiveProfile alone had said the storm profile).
static uint64_t sky_cap(const SPF_Climate_API* a) {
  uint64_t cap = UINT64_MAX;
  if (!a || !a->GetSkyboxTextureCount || !a->CL_GetActiveSunProfileIndex) return cap;
  std::set<int32_t> idx = {a->CL_GetActiveSunProfileIndex()};
  if (a->CL_GetNextSunProfileIndex) idx.insert(a->CL_GetNextSunProfileIndex());
  std::set<bool> bads = {a->CL_GetWeatherMode ? a->CL_GetWeatherMode() != 0 : true};
  if (a->CL_GetNextWeatherMode) bads.insert(a->CL_GetNextWeatherMode() != 0);
  for (bool bad : bads)
    for (int32_t k : idx) {
      if (k < 0 || (a->CL_GetSunProfileCount && k >= a->CL_GetSunProfileCount(bad))) continue;
      cap = std::min<uint64_t>(cap, a->GetSkyboxTextureCount(SPF_Climate_ProfileRef{static_cast<uint64_t>(k), bad}));
    }
  return cap;
}

// 2026-11-10 (the maintainer: "verifica si vremea. inca mai are jump-uri"): after a sleep / time skip the game swaps to its
// next sky variation a moment later, in plain sight. Called every frame of the black screen after the LAST skip step:
// the next variation becomes the active one now, under the black (never past what every drawn profile has: sky_cap).
// Returns the index committed, or -1 when nothing changed.
static int64_t sky_commit_next(const SPF_Climate_API* a) {
  if (!a || !a->CL_IsReady || !a->CL_IsReady() || !a->CL_GetActiveVariationIndex || !a->CL_GetNextVariationIndex ||
      !a->CL_SetActiveVariationIndex)
    return -1;
  const uint64_t next = a->CL_GetNextVariationIndex();
  const uint64_t cap = sky_cap(a);
  if (next == a->CL_GetActiveVariationIndex() || cap == UINT64_MAX || next >= cap) return -1;
  a->CL_SetActiveVariationIndex(next);
  return static_cast<int64_t>(next);
}

void sky_work(const std::string& cmd) {
  const SPF_Climate_API* a = g_climate;
  auto info = [&]() {
    if (!a || !a->CL_IsReady || !a->CL_IsReady()) { log_line("sky", "climate not ready"); return; }
    std::string s = "mode=" + std::to_string(a->CL_GetWeatherMode ? a->CL_GetWeatherMode() : -1) +
                    " next=" + std::to_string(a->CL_GetNextWeatherMode ? a->CL_GetNextWeatherMode() : -1);
    if (a->CL_GetActiveVariationIndex) s += " var=" + std::to_string(a->CL_GetActiveVariationIndex());
    if (a->CL_GetNextVariationIndex) s += " nextvar=" + std::to_string(a->CL_GetNextVariationIndex());
    if (a->CL_GetActiveSunProfileIndex) s += " sun=" + std::to_string(a->CL_GetActiveSunProfileIndex());
    log_line("sky", s);
    if (a->CL_ActiveProfile && a->GetSkyboxTextureCount && a->GetSkyboxTextureByIndex) {
      SPF_Climate_ProfileRef p = a->CL_ActiveProfile();
      uint64_t cnt = a->GetSkyboxTextureCount(p);
      for (uint64_t i = 0; i < cnt && i < 32; ++i) {
        char buf[512] = {0};
        a->GetSkyboxTextureByIndex(p, i, buf, sizeof(buf));
        log_line("sky", "skybox[" + std::to_string(i) + "] " + buf);
      }
    }
  };
  if (cmd == "info") { info(); return; }
  if (cmd.rfind("box ", 0) == 0) {
    const std::string c = "g_set_skybox " + cmd.substr(4);
    const bool ok = g_console && g_console->GCon_ExecuteCommand;
    if (ok) g_console->GCon_ExecuteCommand(c.c_str());
    log_line("sky", c + (ok ? " executed" : " NOT executed (no console API)"));
  } else if (cmd.rfind("fade ", 0) == 0 && a && a->CL_SetWeatherMode && a->CL_SetNextVariationIndex) {
    // 0.7.7: "fade <var> <game min>" - the game blends skies only on its own nice <-> bad transition: a slow change to
    // nice weather onto variation <var> of the NICE profiles (the mod puts the tornado skies there too)
    std::istringstream r(cmd.substr(5));
    uint64_t v = 0; int32_t mins = 30;
    r >> v >> mins;
    if (a->CL_GetActiveSunProfileIndex && a->GetSkyboxTextureCount) {
      SPF_Climate_ProfileRef nice{static_cast<uint64_t>(a->CL_GetActiveSunProfileIndex()), false};
      const uint64_t cnt = a->GetSkyboxTextureCount(nice);
      if (v >= cnt) { log_line("sky", "fade " + std::to_string(v) + " refused: the nice profile has " + std::to_string(cnt)); return; }
    }
    // 2026-11-10: the duration only where a transition really starts here. It is global and has no getter: set on every
    // fade it left every later game transition (climate borders, after a load / skip) at 5 game min (~15 s real).
    if (a->CL_GetNextWeatherMode && a->CL_GetNextWeatherMode() != 0) {
      if (a->CL_SetTransitionDuration) a->CL_SetTransitionDuration(mins);
      a->CL_SetWeatherMode(0, false);
    }
    a->CL_SetNextVariationIndex(v);
    log_line("sky", "fade to nice variation " + std::to_string(v) + " over " + std::to_string(mins) + " game min" +
             (a->CL_GetWeatherBlendProgress ? ", blend " + std::to_string(a->CL_GetWeatherBlendProgress()) : ""));
    return;
  } else if (cmd.rfind("next ", 0) == 0 && a && a->CL_SetNextVariationIndex) {
    // 0.7.6: only the NEXT variation - does the game blend into it (no jump from the sky's drift)?
    const uint64_t v = std::strtoull(cmd.c_str() + 5, nullptr, 10);
    if (v >= sky_cap(a)) { log_line("sky", "next variation " + std::to_string(v) + " refused"); return; }
    a->CL_SetNextVariationIndex(v);
    log_line("sky", "next variation set to " + std::to_string(v));
    return;
  } else if (cmd.rfind("var ", 0) == 0 && a && a->CL_SetActiveVariationIndex) {
    const uint64_t v = std::strtoull(cmd.c_str() + 4, nullptr, 10);
    {                                                          // 0.7.5: never past the profile's own skies
      const uint64_t cnt = sky_cap(a);                         // 0.9.11: of every profile drawn now
      if (v >= cnt) { log_line("sky", "variation " + std::to_string(v) + " refused: the skies drawn now have " + std::to_string(cnt)); return; }
    }
    if (a->CL_SetNextVariationIndex) a->CL_SetNextVariationIndex(v);
    a->CL_SetActiveVariationIndex(v);
    log_line("sky", "variation set to " + std::to_string(v));
    return;                // 0.7.5: the app sets it on every weather change - no texture list each time
  }
  info();
}

// 0.4.9: "SKIP <minutes 1-240>" moves the game clock forward (a long stop at the truck stop)
// 0.9.42: "SKIPMORE 1" before a SKIP - another step follows (a sleep of 10 h = 240 + 240 + 120, sent 5 s apart): the
// screen stays black until it comes (the maintainer 2026-11-01: "after the sleep, 3 changes of weather / time"). A separate
// line so an older core only ignores it and still skips.
std::atomic<bool> g_skip_more{false};
double g_sky_commit_until = -1.0;   // 2026-11-10: game thread only - after the last skip step, till then (sky_commit_next)
void handle_skip(const std::string& value) {
  char* end = nullptr;
  long m = std::strtol(value.c_str(), &end, 10);
  if (value.empty() || !end || *end != '\0' || m < 1 || m > 240) {
    log_line("cmd", "skip ignored: " + value.substr(0, 20));
    return;
  }
  std::lock_guard<std::mutex> lk(g_cmd_mutex);
  g_pending_skip = static_cast<int>(m);
}

// 0.6.0: "WEATHER {json}" / "WEATHER_RELEASE {json}" (docs/weather/SPF_WEATHER_PROTOCOL.md)
std::string wx_result_json(const wx::Result& r) {
  return std::string("{\"id\":\"") + esc(r.id.c_str()) + "\",\"ok\":" + (r.ok ? "true" : "false") +
         ",\"reason\":\"" + esc(r.reason.c_str()) + "\",\"proto\":" + std::to_string(wx::kProto) + "}";
}

wx::Fx g_wx_fx;                 // 0.7.1: the last WEATHERFX (under g_cmd_mutex)
bool g_wx_fx_new = false;

void handle_weather(const std::string& body, bool release) {
  WxCmd c;
  c.release = release;
  std::string why;
  const bool ok = release ? wx::parse_release(body, c.rel, why) : wx::parse_weather(body, c.req, why);
  if (!ok) {                                   // refused as a whole, nothing queued
    log_line("weather", std::string(release ? "release" : "weather") + " refused: " + why);
    snapshot_and_queue("weather_result", wx_result_json({"", false, why}));
    return;
  }
  std::lock_guard<std::mutex> lk(g_cmd_mutex);
  if (g_wx_cmds.size() >= 4) g_wx_cmds.pop_front();
  g_wx_cmds.push_back(c);
}

// 0.9.47 (the maintainer: "can we change how the trees sway? it would help a lot once the wind works"): the climate's own
// wind type (def/climate/*/nice|bad.sii wind_type[], SPF Climate API WindType) on every sun profile, both weathers.
// "WINDTYPE info" / "WINDTYPE <n>" / "WINDTYPE restore" - the test before tying it to the real wind. The first change
// keeps every profile's own value; restore puts them back. Single player only; the game thread applies it.
std::atomic<int> g_windtype_req{-100};          // -100 none, -1 restore, -2 info, >= 0 the type
std::map<std::pair<uint64_t, bool>, int32_t> g_windtype_orig;

void windtype_work() {
  const int req = g_windtype_req.exchange(-100);
  const SPF_Climate_API* a = g_climate;
  if (req == -100 || !a || !a->CL_IsReady || !a->CL_IsReady() || !a->CL_GetSunProfileCount || !a->GetWindType ||
      !a->SetWindType)
    return;
  if (req != -2 && !writes_allowed()) { log_line("weather", "windtype: not in multiplayer"); return; }
  std::ostringstream o;
  o << "{\"req\":" << req << ",\"profiles\":[";
  bool first = true;
  for (bool bad : {false, true}) {
    const int32_t count = a->CL_GetSunProfileCount(bad);
    for (int32_t k = 0; k < count && k < 64; ++k) {
      SPF_Climate_ProfileRef pr{static_cast<uint64_t>(k), bad};
      const auto key = std::make_pair(static_cast<uint64_t>(k), bad);
      const int32_t now = a->GetWindType(pr);
      if (req >= 0) {
        if (!g_windtype_orig.count(key)) g_windtype_orig[key] = now;
        a->SetWindType(pr, req);
      } else if (req == -1 && g_windtype_orig.count(key)) {
        a->SetWindType(pr, g_windtype_orig[key]);
      }
      o << (first ? "" : ",") << "[" << (bad ? 1 : 0) << "," << k << "," << now << "," << a->GetWindType(pr) << "]";
      first = false;
    }
  }
  if (req == -1) g_windtype_orig.clear();
  o << "]}";
  log_line("weather", "windtype " + o.str());
  snapshot_and_queue("windtype", o.str());
}

// game thread: the queued weather commands, the lease / restore upkeep, and the weather_api block
void weather_work() {
  windtype_work();
  std::deque<WxCmd> cmds;
  { std::lock_guard<std::mutex> lk(g_cmd_mutex); cmds.swap(g_wx_cmds); }
  const char* block = writes_allowed() ? nullptr : (g_mp.load() < 0 ? "mp_unknown" : "multiplayer");
  const double now_s = std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
  {                                               // 0.7.1: the storm look
    std::lock_guard<std::mutex> lk(g_cmd_mutex);
    if (g_wx_fx_new) { g_wx.set_fx(g_wx_fx); g_wx_fx_new = false; }
  }
  for (const auto& c : cmds) {
    const wx::Result r = c.release ? g_wx.release(g_climate, c.rel.id, c.rel.reason, block)
                                   : g_wx.apply(g_climate, c.req, block, now_s);
    snapshot_and_queue("weather_result", wx_result_json(r));
  }
  wx::Result notice;
  if (g_wx_world_reload.exchange(false) && g_wx.world_reload(notice))
    snapshot_and_queue("weather_result", wx_result_json(notice));
  if (g_wx.tick(g_climate, block, g_app_connected.load(), now_s, notice))
    snapshot_and_queue("weather_result", wx_result_json(notice));
  for (const auto& line : g_wx.log) log_line("weather", line);
  g_wx.log.clear();
  static double last_watch = 0;
  if (g_sky_watch.load() && now_s - last_watch >= 2.0 && g_climate && g_climate->CL_IsReady && g_climate->CL_IsReady()) {
    last_watch = now_s;
    const SPF_Climate_API* a = g_climate;
    std::ostringstream w;
    w.setf(std::ios::fixed); w.precision(3);
    w << "mode=" << (a->CL_GetWeatherMode ? a->CL_GetWeatherMode() : -1)
      << " next=" << (a->CL_GetNextWeatherMode ? a->CL_GetNextWeatherMode() : -1)
      << " var=" << (a->CL_GetActiveVariationIndex ? static_cast<long long>(a->CL_GetActiveVariationIndex()) : -1)
      << " nextvar=" << (a->CL_GetNextVariationIndex ? static_cast<long long>(a->CL_GetNextVariationIndex()) : -1)
      << " sun=" << (a->CL_GetActiveSunProfileIndex ? a->CL_GetActiveSunProfileIndex() : -1)
      << " nextsun=" << (a->CL_GetNextSunProfileIndex ? a->CL_GetNextSunProfileIndex() : -1)
      << " sunprog=" << (a->CL_GetTransitionProgress ? a->CL_GetTransitionProgress() : -1.0f)
      << " wxblend=" << (a->CL_GetWeatherBlendProgress ? a->CL_GetWeatherBlendProgress() : -1.0f)
      << " badleft=" << (a->CL_GetRemainingBadWeatherTime ? a->CL_GetRemainingBadWeatherTime() : -1.0f)
      << " factor=" << (a->CL_GetBadWeatherFactor ? a->CL_GetBadWeatherFactor() : -1.0f)
      << " owner=" << (g_wx.holding ? g_wx.owner : std::string("game"));
    log_line("skywatch", w.str());
  }
  static double last_json = 0;
  if (now_s - last_json < 1.0) return;
  last_json = now_s;
  std::ostringstream o;
  o << "{\"proto\":" << wx::kProto << ",\"caps\":[";
  bool first = true;
  auto cap = [&](const char* n, bool on) { if (on) { o << (first ? "" : ",") << "\"" << n << "\""; first = false; } };
  cap("mode", wx::Control::has_mode(g_climate));
  cap("rain", wx::Control::has_rain(g_climate));
  cap("thunder", wx::Control::has_thunder(g_climate));
  cap("transition", wx::Control::has_mode(g_climate) && g_climate && g_climate->CL_SetTransitionDuration);   // 0.8.69
  o << "],\"ready\":" << (wx::Control::ready(g_climate) ? "true" : "false")
    << ",\"owner\":" << (g_wx.holding ? "\"" + g_wx.owner + "\"" : std::string("null"))
    << ",\"id\":" << (g_wx.holding ? "\"" + g_wx.req_id + "\"" : std::string("null"))
    << ",\"lease_left\":" << static_cast<int>(g_wx.lease_left(now_s))
    << ",\"reasserts\":" << g_wx.reasserts << ",\"restore_pending\":" << g_wx.restore_pending()
    << ",\"skipped_restores\":" << g_wx.skipped_restores << "}";
  std::lock_guard<std::mutex> lk(g_wx_json_mutex);
  g_wx_json = o.str();
}


#ifdef _WIN32
#include "live_physics.hpp"      // 0.9.4: the game's physics_data, live (PHYS - the real-ice test)
#include "tyre_live.hpp"         // 0.9.10: one wheel's radius, live (TYRE - the flat tyre test)
#include "fuel_live.hpp"         // 0.9.37: the tank, live (FUEL - research: info / set / add)
// 0.9.73: refuel on foot, through fuel_live's own checks. 0 = added, 1 = the tank is full now, -1 = refused (why)
int foot_fuel_add(float want, float* added, float* fraction, std::string* why) {
  fuel::Tank t;
  if (!fuel::find(&t, why)) return -1;
  const float room = t.capacity - t.amount;
  if (room <= 0.3f) { *added = 0; *fraction = 1.0f; return 1; }
  const float a = (std::min)(want, room);
  const std::string r = fuel::set_litres(t.amount + a);
  if (!r.empty()) { *why = r; return -1; }
  *added = a;
  *fraction = (t.amount + a) / t.capacity;
  return a < want ? 1 : 0;
}
#include "world_live.hpp"        // 0.9.39: the map pieces, live (WORLD - research, read only)
#include "adr_lock.hpp"          // 0.9.68: ADR classes only through the course (LAB)
#endif

// 0.9.8 (the maintainer 2026-10-30, the sandbox walk froze 1-5 s: "RDP, a low frame rate, the mouse - or all of them"):
// how long OUR work holds the game's thread each call, by part, and the gap between calls (the game's own frame).
// Logged only when our part takes over 30 ms, or the game was away over 0.5 s - then we can tell whose it is.
struct FrameClock { double t0 = 0; const char* worst = ""; double worst_ms = 0;
  void mark(const char* name, double& last) { const double n = mono_s(); const double ms = (n - last) * 1000.0;
    if (ms > worst_ms) { worst_ms = ms; worst = name; } last = n; } };
FrameClock g_fc;
double g_fc_last_call = 0;
#define FC(name, call) do { call; g_fc.mark(name, fc_last); } while (0)
void game_thread_work_body();
void game_thread_work() {
  const double start = mono_s();
  const double gap = g_fc_last_call > 0 ? start - g_fc_last_call : 0;
  g_fc = FrameClock{}; g_fc.t0 = start;
  // 0.9.60: nothing of ours may leave this callback as a C++ exception - SPF calls abort() on it (the crash after
  // our sleep, 2026-11-06). Caught, logged once in a while, the game goes on.
  try {
    game_thread_work_body();
  } catch (const std::exception& e) {
    static double s_said = 0;
    if (start - s_said > 10) { s_said = start; log_line("frame", std::string("caught an exception (the game goes on): ") + e.what()); }
  } catch (...) {
    static double s_said2 = 0;
    if (start - s_said2 > 10) { s_said2 = start; log_line("frame", "caught an unknown exception (the game goes on)"); }
  }
  const double end = mono_s(), ours = (end - start) * 1000.0;
  g_fc_last_call = end;
  static double s_last_log = 0;
  if ((ours > 30.0 || gap > 0.5) && end - s_last_log > 1.0) {
    s_last_log = end;
    char b[200];
    std::snprintf(b, sizeof b, "ours %.1f ms (most: %s %.1f ms), the game away %.2f s since our last call",
                  ours, g_fc.worst, g_fc.worst_ms, gap);
    log_line("frame", b);
  }
}

// game thread: pending commands + a world sample about once a second
void game_thread_work_body() {
  double fc_last = mono_s();
#ifdef _WIN32
  if (wq::g_ray_pending.exchange(false) && writes_allowed()) {     // 0.9.5: W2 rays, here between the game's frames
    double tx, ty, tz;
    { std::lock_guard<std::mutex> lk(g_state_mutex);
      tx = g_state.truck_data.world_placement.position.x; ty = g_state.truck_data.world_placement.position.y;
      tz = g_state.truck_data.world_placement.position.z; }
    const std::string j = wq::rays(tx, ty, tz);
    log_line("wq", "rays " + j);
    snapshot_and_queue("wq_result", j);
  }
#endif
  double traffic = -1.0; int skip = 0; std::string sky;
  std::deque<std::string> snds;
  std::string spawn; bool do_spawn = false;
  std::string tele;
  {
    std::lock_guard<std::mutex> lk(g_cmd_mutex);
    traffic = g_pending_traffic; g_pending_traffic = -1.0;
    skip = g_pending_skip; g_pending_skip = 0;
    sky.swap(g_pending_sky);
    snds.swap(g_pending_snd);
    const double tn = walk_fade_now();                // 0.9.33: the timed ones that are due
    for (auto it = g_timed_snd.begin(); it != g_timed_snd.end();) {
      if (it->first <= tn) { snds.push_back(it->second); it = g_timed_snd.erase(it); } else ++it;
    }
    if (g_spawn_queued) { spawn = g_pending_spawn; do_spawn = true; g_spawn_queued = false; }
    tele.swap(g_pending_teleport);
  }
  poll_mp();                                    // 0.5.9: checked right before anything is executed
  if (!writes_allowed() && (traffic >= 0.0 || skip > 0)) {
    const std::string why = std::string("\"reason\":\"") + (g_mp.load() < 0 ? "mp_unknown" : "multiplayer") + "\"";
    log_line("cmd", std::string("traffic/skip refused: multiplayer ") + mp_name(g_mp.load()));
    if (traffic >= 0.0) snapshot_and_queue("traffic_result", "{\"value\":" + std::to_string(traffic) + ",\"ok\":false," + why + "}");
    if (skip > 0) snapshot_and_queue("skip_result", "{\"minutes\":" + std::to_string(skip) + ",\"ok\":false," + why + "}");
    traffic = -1.0; skip = 0;
  }
  {   // 0.8.44: every time skip happens behind the black fade (the clock jump is never seen); a long wait sent in
      // steps stays black between them, then the screen comes back by itself
    static int s_skip_wait = 0;
    const double fnow = walk_fade_now();
    if (skip > 0) { s_skip_wait = skip; skip = 0; fade_out_now(fnow); g_last_skip_ms = steady_ms(); }
    if (s_skip_wait > 0 && g_bank_scanning.load()) {      // 0.9.43: a player scan is running - wait, black
      static double s_said = 0;
      if (fnow - s_said > 5) { log_line("cmd", "skip waits for the player scan to finish"); s_said = fnow; }
      fade_hold(fnow, 2.0);
    } else if (s_skip_wait > 0 && fade_is_black(fnow)) {
      skip = s_skip_wait; s_skip_wait = 0;
      // 0.9.42: black until the next step (the app waits 5 s); 0.9.64: with the waiting screen up, the last step
      // stays 5 s so its text can be read even when the skip itself is short (a meal, a tyre)
      fade_hold(fnow, g_skip_more.load() ? 8.0 : (g_skipfx.load() != SKX_OFF ? 5.0 : 1.5));
    }
  }
  if (!sky.empty()) {
    if (sky != "info" && !writes_allowed()) log_line("sky", std::string("refused: multiplayer ") + mp_name(g_mp.load()));
    else sky_work(sky);
  }
  auto tele_paused = [] {
    bool p; { std::lock_guard<std::mutex> lk(g_state_mutex); p = g_state.paused; }
    return p || (g_world && g_world->GW_IsGamePaused && g_world->GW_IsGamePaused());
  };
  {   // 0.9.38: the teleport waits for the black screen (as the time skip), then the game answers in its log
    static std::string s_tele;
    const double fnow = walk_fade_now();
    if (!tele.empty()) {
      if (!writes_allowed()) {
        log_line("teleport", std::string("refused: multiplayer ") + mp_name(g_mp.load()));
        snapshot_and_queue("spawn_result", "{\"line\":\"teleport refused: multiplayer\"}");
      } else if (!g_console || !g_console->GCon_ExecuteCommand) {
        snapshot_and_queue("spawn_result", "{\"line\":\"console API missing\"}");
      } else if (tele_paused()) {   // 0.9.40: sent while the pause menu was open, the game stayed paused for good (11-01)
        log_line("teleport", "refused: the game is paused");
        snapshot_and_queue("spawn_result", "{\"line\":\"teleport refused: the game is paused - resume, then Go there again\"}");
      } else { s_tele = tele; fade_out_now(fnow); }
    }
    if (!s_tele.empty() && fade_is_black(fnow) && !tele_paused()) {
      log_line("teleport", "run: " + s_tele);
      g_spawn_capture_until.store(mono_s() + 5.0);
      g_console->GCon_ExecuteCommand(s_tele.c_str());
      s_tele.clear();
      fade_hold(fnow, 1.5);
    }
  }
  if (do_spawn) {                                // 0.7.10: single player only (it changes the world)
    if (!writes_allowed()) {
      log_line("spawn", std::string("refused: multiplayer ") + mp_name(g_mp.load()));
      snapshot_and_queue("spawn_result", "{\"line\":\"refused: multiplayer\"}");
    } else if (!g_console || !g_console->GCon_ExecuteCommand) {
      log_line("spawn", "console API missing");
      snapshot_and_queue("spawn_result", "{\"line\":\"console API missing\"}");
    } else {
      const std::string cmd = spawn.empty() ? std::string("spawn") : "spawn " + spawn;
      log_line("spawn", "run: " + cmd);
      g_spawn_capture_until.store(mono_s() + 5.0);
      g_console->GCon_ExecuteCommand(cmd.c_str());
    }
  }
  for (const auto& c : snds) snd_work(c);
  {                                             // 0.8.16: the radio from the dash (plays only - also in MP)
    Radio3dCmd rc;
    { std::lock_guard<std::mutex> lk(g_cmd_mutex); rc = g_pending_radio3d; g_pending_radio3d.set = false; }
    if (rc.set) { g_radio3d.want = rc.on; g_radio3d.x = rc.x; g_radio3d.y = rc.y; g_radio3d.z = rc.z; g_radio3d.gain = rc.gain; }
    if (g_radio3d.want || g_radio3d.sound) {
      float yaw = 0, pitch = 0; SPF_CameraType type{};
      const bool have_type = g_cam && g_cam->Cam_GetCurrentCamera && g_cam->Cam_GetCurrentCamera(&type);
      // 0.8.59 (the maintainer: "the radio on, I get out - it still sounds as in the cab"): a walk can move the INTERIOR
      // camera out of the cab, so the camera type alone said "inside". The game's own sound parameter
      // cabin_out (what it muffles its own cab sounds by) says where the camera really is.
      const bool cab_out = g_sound && g_sound->SND_IsReady && g_sound->SND_IsReady() && g_sound->SND_GetGlobalParamValue &&
                           g_sound->SND_GetGlobalParamValue("cabin_out") > 0.5f;
      const bool interior = have_type && type == SPF_CAMERA_INTERIOR && !cab_out && g_cam->Cam_GetInteriorHeadRot &&
                            g_cam->Cam_GetInteriorHeadRot(&yaw, &pitch);
      // 0.8.45: any other camera (on foot, the chase cameras) = outside the cab - the speaker stays
      // in the dash of the truck in the world, the listener is the camera
      g_radio3d.outside = have_type && (type != SPF_CAMERA_INTERIOR || cab_out);
      if (g_radio3d.outside) {
        SPF_DPlacement tp{}; SPF_TruckConstants tc{}; bool have_tc = false;
        { std::lock_guard<std::mutex> lk(g_state_mutex);
          tp = g_state.truck_data.world_placement; tc = g_state.truck; have_tc = g_state.have_truck; }
        float cx = 0, cy = 0, cz = 0;
        const bool free_cam = type == SPF_CAMERA_DEVELOPER_FREE;
        // 0.8.47: the world position is where the camera is drawn (the free camera's own one is relative)
        const bool have_cam = g_cam->Cam_GetCameraWorldCoordinates && g_cam->Cam_GetCameraWorldCoordinates(&cx, &cy, &cz);
        if (have_tc && have_cam) {
          // the speaker in the truck's own space (x right, y up, z BACKWARD) from the cab's head point
          const walk::V3 local{static_cast<double>(tc.cabin_position.x) + tc.head_position.x + g_radio3d.x,
                               static_cast<double>(tc.cabin_position.y) + tc.head_position.y + g_radio3d.y,
                               static_cast<double>(tc.cabin_position.z) + tc.head_position.z - g_radio3d.z};
          const walk::V3 dash = walk::to_world({tp.position.x, tp.position.y, tp.position.z}, tp.orientation.heading, local);
          const double dx = dash.x - cx, dy = dash.y - cy, dz = dash.z - cz;
          float qx = 0, qy = 0, qz = 0, qw = 1;
          if (free_cam && g_walk.phase == 2 && g_walk_drive.load()) {
            // 0.8.59: our own walk turns the head itself (g_look_yaw, SCS heading: 0 = -z, + = left) - the free
            // camera's quaternion is read in another order (the 0.8.49 walk bug), so the speaker was turned too
            const double fx = -std::sin(g_look_yaw), fz = -std::cos(g_look_yaw), rx = std::cos(g_look_yaw), rz = -std::sin(g_look_yaw);
            g_radio3d.out_r = static_cast<float>(dx * rx + dz * rz);
            g_radio3d.out_u = static_cast<float>(dy);
            g_radio3d.out_f = static_cast<float>(dx * fx + dz * fz);
          } else if (free_cam && g_cam->Cam_GetFreeQuaternion && free_quat(&qx, &qy, &qz, &qw)) {
            // into the camera's space: v' = conj(q) v q (camera: x right, y up, -z forward)
            const double ix = -qx, iy = -qy, iz = -qz, iw = qw;
            const double tx = 2 * (iy * dz - iz * dy), ty = 2 * (iz * dx - ix * dz), tz = 2 * (ix * dy - iy * dx);
            const double rx = dx + iw * tx + (iy * tz - iz * ty), ry = dy + iw * ty + (iz * tx - ix * tz),
                         rz = dz + iw * tz + (ix * ty - iy * tx);
            g_radio3d.out_r = static_cast<float>(rx); g_radio3d.out_u = static_cast<float>(ry);
            g_radio3d.out_f = static_cast<float>(-rz);
          } else {                                  // a chase camera: its turn is unknown - only the distance counts
            g_radio3d.out_r = 0; g_radio3d.out_u = 0;
            g_radio3d.out_f = static_cast<float>(std::sqrt(dx * dx + dy * dy + dz * dz));
          }
        } else {
          g_radio3d.out_r = 0; g_radio3d.out_u = 0; g_radio3d.out_f = 5.0f;
        }
      }
      const std::string msg = g_radio3d.frame(g_snd, g_sound, interior, yaw, pitch, mono_s());
      if (!msg.empty()) { log_line("radio3d", msg); snapshot_and_queue("radio3d", "{\"status\":\"" + g_radio3d.status + "\"}"); }
    }
  }
  g_fc.mark("commands / radio / sounds", fc_last);
  FC("walk_tick", walk_tick());   // 0.7.11: read only
  { bool paused; { std::lock_guard<std::mutex> lk(g_state_mutex); paused = g_state.paused; }
    keys_live_tick(g_walk_world_loaded.load() && !paused); }   // 0.8.48: our SPF keys only in the running world
  FC("inv_game_tick", inv_game_tick());   // 0.8.23: the pause the inventory asked for
  FC("shop_game_tick", shop_game_tick()); // 0.9.46: the pause the shop asked for
  FC("fleet_game_tick", fleet_game_tick());   // 0.8.61: the same for the Fleet window
  FC("climate", clim::tick(g_climate, clim::now_s()));   // 0.8.87: the live climate dials, once a second, on the game thread
  FC("eco_tick", eco_tick());   // 0.8.62: the bank, live (SPF 1.2.6+ only)
  FC("slp_game_tick", slp_game_tick());   // 0.8.63: the sleep dial pauses the game
  FC("kit_game_tick", kit_game_tick());   // 0.8.92: the kitchen pop-up pauses it too
  FC("cab_tick", cab_tick());   // 0.9.9: standing / walking in the cab
  FC("pose_tick", pose_tick());   // 0.9.46: the cab's camera poses (the couch, the bunk)
  FC("tyreloop", tyreloop_tick());   // 0.9.23: a flat tyre rolling
  FC("hum", hum_tick());   // 0.9.26: the fridge running
  { static double last = mono_s(); const double now = mono_s();          // 0.9.27: the wind's lean (tyre_live.hpp)
    FC("tyre_lean", tyre::lean_tick(now - last)); last = now; }
  FC("tyre_wdrag", tyre::wdrag_tick());   // 0.9.28: a wheel turning slower than the road (the flat's drag test)
  FC("adr", adrlock::tick());              // 0.9.68: a passed course's ADR class (LAB)
  { static double last = mono_s(); const double now = mono_s();          // 0.9.30: the automatic drag test
    FC("tyre_wtest", tyre::wtest_tick(now - last)); last = now; }
  FC("kitchen_tick", kitchen_tick());   // 0.8.92: which kitchen point you stand at and look at
  FC("slept_tick", slept_tick());   // 0.8.63: after our sleep, the game's last_sleep_time = now
  FC("rad_game_tick", rad_game_tick());   // 0.8.46: the same while a radial ring is open
  FC("walk_frame", walk_frame());   // 0.8.0: every frame while walking
  FC("inspect_tick", inspect_tick());   // 0.8.37: the pre-trip inspection on foot (read only)
  FC("hold_tick", hold_tick());   // 0.8.38: the truck holds still while you are out of the seat
  FC("fx_tick", fx_tick());   // 0.8.55: road effects (ice, crosswind)
  if (!g_snd.live.empty()) g_snd.reap();
  if (g_snd.watch) {
    static auto last = std::chrono::steady_clock::now();
    const auto t = std::chrono::steady_clock::now();
    if (t - last >= std::chrono::seconds(2)) { last = t; log_line("sndwatch", g_snd.params_line(g_sound)); }
  }
  FC("weather_work", weather_work());   // 0.6.0: after poll_mp, so the kill-switch state is fresh
  if (traffic >= 0.0) {
    char cmd[48];
    std::snprintf(cmd, sizeof(cmd), "g_traffic %.2f", traffic);
    bool ok = g_console && g_console->GCon_ExecuteCommand;
    if (ok) g_console->GCon_ExecuteCommand(cmd);
    log_line("cmd", std::string(cmd) + (ok ? " executed" : " NOT executed (no console API)"));
    snapshot_and_queue("traffic_result", std::string("{\"value\":") + std::to_string(traffic) + ",\"ok\":" + (ok ? "true" : "false") + "}");
  }
  if (skip > 0) {
    bool ok = g_world && g_world->GW_IsReady && g_world->GW_IsReady() && g_world->GW_GetSimulationTime && g_world->GW_SetSimulationTime;
    uint32_t before = 0, after = 0;
    if (ok) {
      before = g_world->GW_GetSimulationTime();
      g_world->GW_SetSimulationTime(before + static_cast<uint32_t>(skip));
      after = g_world->GW_GetSimulationTime();
    }
    g_last_skip_ms = steady_ms();
    log_line("cmd", "skip " + std::to_string(skip) + " min: " + (ok ? std::to_string(before) + " -> " + std::to_string(after) : "NOT done (no world API)"));
    snapshot_and_queue("skip_result", "{\"minutes\":" + std::to_string(skip) + ",\"ok\":" + (ok ? "true" : "false") +
                       ",\"before\":" + std::to_string(before) + ",\"after\":" + std::to_string(after) + "}");
    if (ok && !g_skip_more.load()) g_sky_commit_until = walk_fade_now() + 1.2;   // the last step (black >= 1.5 s more)
  }
  if (g_sky_commit_until > 0) {   // 2026-11-10: the game's post-skip sky swap, under the black screen (sky_commit_next)
    const double fnow = walk_fade_now();
    if (fnow > g_sky_commit_until || !fade_is_black(fnow) || !writes_allowed()) {
      g_sky_commit_until = -1.0;
    } else {
      const SPF_Climate_API* a = g_climate;
      const uint64_t was = a && a->CL_IsReady && a->CL_IsReady() && a->CL_GetActiveVariationIndex
                               ? a->CL_GetActiveVariationIndex() : 0;
      const int64_t v = sky_commit_next(a);
      if (v >= 0) log_line("sky", "after the skip: variation " + std::to_string(was) + " -> " + std::to_string(v) +
                                  " under the black screen (the game's next)");
    }
  }
  const auto now = std::chrono::steady_clock::now();
  if (now - g_last_world_sample < std::chrono::seconds(1)) return;
  g_last_world_sample = now;
  World w;
  if (g_climate && g_climate->CL_IsReady && g_climate->CL_IsReady()) {
    if (g_climate->GetBlendedTemperature) { w.temp_c = g_climate->GetBlendedTemperature(); w.have_temp = true; }
    if (g_climate->CL_GetWeatherMode && g_climate->CL_GetBadWeatherFactor) {
      w.weather_mode = g_climate->CL_GetWeatherMode();
      w.bad_factor = g_climate->CL_GetBadWeatherFactor();
      w.rain = g_climate->GetBlendedRainIntensity ? g_climate->GetBlendedRainIntensity() : 0.0f;
      w.have_weather = true;
    }
    if (g_climate->CL_GetActiveVariationIndex) w.sky_var = static_cast<int>(g_climate->CL_GetActiveVariationIndex());
  }
  if (g_world && g_world->GW_IsReady && g_world->GW_IsReady() && g_world->GW_GetDayOfWeek) {
    w.day_of_week = static_cast<int>(g_world->GW_GetDayOfWeek()); w.have_day = true;
  }
  if (g_app_dir_cities.exchange(false) && !g_cities.empty()) write_cities_file();   // 2026-11-05: APPDIR changed
  // 0.5.2: nearest city every 5 s (positions read once per world)
  if (g_world && g_world->GW_IsReady && g_world->GW_IsReady() && g_world->GW_GetCityCount && g_world->GW_GetCityName &&
      g_world->GW_GetCityUid && g_world->GW_GetCityPosition && now - g_last_city >= std::chrono::seconds(5)) {
    g_last_city = now;
    uint32_t n = g_world->GW_GetCityCount();
    if (n > 0 && n < 20000 && g_cities.size() != n) {
      g_cities.clear();
      for (uint32_t k = 0; k < n; ++k) {
        char name[96] = {0};
        float x = 0, y = 0, z = 0;
        if (g_world->GW_GetCityName(k, name, sizeof(name)) > 0 && g_world->GW_GetCityPosition(g_world->GW_GetCityUid(k), &x, &y, &z))
          g_cities.push_back({name, x, z});
      }
      log_line("world", "cities read: " + std::to_string(g_cities.size()));
      write_cities_file();
    }
    double px, pz;
    { std::lock_guard<std::mutex> lk(g_state_mutex);
      px = g_state.truck_data.world_placement.position.x; pz = g_state.truck_data.world_placement.position.z; }
    double best = 1e18; const CityPos* bc = nullptr;
    for (const auto& c : g_cities) {
      double dx = c.x - px, dz = c.z - pz, d = dx * dx + dz * dz;
      if (d < best) { best = d; bc = &c; }
    }
    if (bc) { g_city = bc->name; g_city_dist = static_cast<float>(std::sqrt(best)); }
  }
  w.city = g_city; w.city_dist = g_city_dist;
  if (g_vehicles && g_vehicles->Veh_IsReady && g_vehicles->Veh_IsReady() && g_vehicles->Veh_GetAllHandles) {
    SPF_VehicleHandle hs[128];
    uint32_t n = g_vehicles->Veh_GetAllHandles(hs, 128);
    SPF_VehicleHandle me = g_vehicles->Veh_GetPlayerVehicle ? g_vehicles->Veh_GetPlayerVehicle() : nullptr;
    double sum = 0; int count = 0, slow = 0, with_us = 0;
    std::map<int32_t, VehSeen> seen;
    float my_speed;
    { std::lock_guard<std::mutex> lk(g_state_mutex); my_speed = std::fabs(g_state.truck_data.speed); }
    for (uint32_t k = 0; k < n && k < 128; ++k) {
      if (!hs[k] || hs[k] == me) continue;
      float v = g_vehicles->Veh_GetCurrentSpeed ? g_vehicles->Veh_GetCurrentSpeed(hs[k]) : 0.0f;
      if (!(v == v)) v = 0.0f;
      ++count; sum += std::fabs(v); if (std::fabs(v) < 5.0f) ++slow;
      if (my_speed > 5.0f && std::fabs(std::fabs(v) - my_speed) < 0.25f * my_speed) ++with_us;
      int32_t id = g_vehicles->Veh_GetId ? g_vehicles->Veh_GetId(hs[k]) : -1;
      if (id >= 0) {                              // a fast car losing > 4 m/s in a second: hard braking
        auto it = g_veh_speed.find(id);
        int n_seen = it != g_veh_speed.end() ? it->second.n : 0;
        // it was going about our speed (same lane, right behind us?) and now brakes hard: we cut it off
        // 2026-11-10 (the maintainer: scolded on the CB "chiar daca nu am gresit cu nimic" - all 4 cut-offs of his session
        // false): only a vehicle seen in >= 3 samples, that was going at least our speed (minus 1 m/s - a car behind
        // us closing in, not one ahead / oncoming slowing for its own reasons), and whose own acceleration confirms
        // the braking (<= -3 m/s2) when SPF gives it
        if (n_seen >= 3) {
          float prev = std::fabs(it->second.v);
          bool hard = prev > 12.0f && prev - std::fabs(v) > 4.0f && prev >= my_speed - 1.0f &&
                      std::fabs(prev - my_speed) < 0.3f * my_speed;
          float a = NAN;
          if (hard && g_vehicles->Veh_GetAcceleration) {
            a = g_vehicles->Veh_GetAcceleration(hs[k]);
            if (a == a) hard = a <= -3.0f;        // NaN: no reading, the speed drop decides
          }
          if (hard) {
            ++g_hard_brakes;
            g_hb_from = prev; g_hb_to = std::fabs(v); g_hb_acc = a; g_hb_me = my_speed;
          }
        }
        seen[id] = {v, n_seen + 1};
      }
    }
    g_veh_speed.swap(seen);
    w.hard_brakes = g_hard_brakes;
    w.hb_from = g_hb_from; w.hb_to = g_hb_to; w.hb_acc = g_hb_acc; w.hb_me = g_hb_me;
    w.with_us = with_us;
    w.vehicles = count; w.slow = slow; w.avg_speed = count ? static_cast<float>(sum / count) : 0.0f; w.have_traffic = true;
  }
  if (g_sound && g_sound->SND_IsReady && g_sound->SND_IsReady() && g_sound->SND_GetGlobalParamValue) {
    w.wnd_left = g_sound->SND_GetGlobalParamValue("wnd_left");
    w.wnd_right = g_sound->SND_GetGlobalParamValue("wnd_right");
    w.cabin_out = g_sound->SND_GetGlobalParamValue("cabin_out");
    w.have_cab_snd = std::isfinite(w.wnd_left) && std::isfinite(w.wnd_right) && std::isfinite(w.cabin_out);
  }
  std::lock_guard<std::mutex> lk(g_state_mutex);
  g_world_state = w;
}


#include "commands.hpp"           // the command dispatch (moved 2026-11-10)

std::string bank_json() {
  if (eco_live()) {                    // 0.8.68: SPF 1.2.7's bank is the bank - no search, always confirmed
    std::ostringstream e;
    e << "{\"status\":\"confirmed\",\"source\":\"spf_economy\",\"count\":1,\"log\":\""
      << esc(log_path().c_str()) << "\",\"candidates\":[{\"addr\":\"spf\",\"money\":"
      << g_eco_bal.load() << "}]}";      // 0.8.70: "log" too - the diagnostic zip finds TruckerLifeCore.log by it
    return e.str();
  }
  std::lock_guard<std::mutex> lk(g_bank_mutex);
  std::ostringstream o;
  o << "{\"status\":\"" << g_bank_status << "\",\"scan_ms\":" << g_bank_scan_ms
    << ",\"scanned_mb\":" << g_bank_scanned_mb << ",\"filter\":\"" << g_bank_filter << "\""
    << ",\"offsets\":" << g_bank_offsets_json << ",\"count\":" << g_bank_candidates.size()
    << ",\"pending_checks\":" << g_bank_pending.size() << ",\"last_check\":\"" << g_bank_last_check << "\""
    << ",\"log\":\"" << esc(log_path().c_str()) << "\",\"candidates\":[";
  for (size_t k = 0; k < g_bank_candidates.size() && k < 4; ++k)
    o << (k ? "," : "") << "{\"addr\":\"0x" << std::hex << g_bank_candidates[k] << std::dec
      << "\",\"money\":" << (k < g_bank_cur.size() ? g_bank_cur[k] : 0) << "}";
  o << "]}";
  return o.str();
}

void queue_line(std::string s) {
  std::lock_guard<std::mutex> lk(g_queue_mutex);
  if (g_queue.size() > 32) g_queue.pop_front();
  g_queue.push_back(std::move(s));
  g_queue_cv.notify_one();
}

std::string state_json(const State& s, const char* event, const std::string& event_data = "") {
  std::ostringstream o;
  o << "{";
  o << "\"schema\":" << WIRE_SCHEMA << ",";
  o << "\"game_time\":" << (s.have_game_time ? std::to_string(s.game_time) : "null") << ",";
  o << "\"truck\":{";
  o << "\"id\":\"" << esc(s.have_truck ? s.truck.id : "") << "\",";
  o << "\"brand\":\"" << esc(s.have_truck ? s.truck.brand : "") << "\",";
  o << "\"name\":\"" << esc(s.have_truck ? s.truck.name : "") << "\"},";
  o << "\"fuel\":{";
  o << "\"amount\":" << (s.have_truck_data ? std::to_string(s.truck_data.fuel_amount) : "null") << ",";
  o << "\"capacity\":" << (s.have_truck ? std::to_string(s.truck.fuel_capacity) : "null") << "},";
  o << "\"odometer\":" << (s.have_truck_data ? std::to_string(s.truck_data.odometer) : "null") << ",";
  o << "\"position\":{";
  if (s.have_truck_data) {
    o << "\"x\":" << num(s.truck_data.world_placement.position.x) << ",";
    o << "\"y\":" << num(s.truck_data.world_placement.position.y) << ",";
    o << "\"z\":" << num(s.truck_data.world_placement.position.z) << ",";
    o << "\"h\":" << num(s.truck_data.world_placement.orientation.heading);   // 0.7.3: the map arrow
  } else {
    o << "\"x\":null,\"y\":null,\"z\":null";
  }
  o << "},";
  o << "\"rest_stop\":" << (s.have_rest_stop ? std::to_string(s.next_rest_stop) : "null") << ",";
  o << "\"speed\":" << (s.have_truck_data ? num(s.truck_data.speed) : "null") << ",";
  o << "\"parking_brake\":" << (s.have_truck_data ? boolean(s.truck_data.parking_brake) : "null") << ",";
  o << "\"engine_enabled\":" << (s.have_truck_data ? boolean(s.truck_data.engine_enabled) : "null") << ",";
  o << "\"electric_enabled\":" << (s.have_truck_data ? boolean(s.truck_data.electric_enabled) : "null") << ",";
  o << "\"wipers\":" << (s.have_truck_data ? boolean(s.truck_data.wipers) : "null") << ",";   // 0.4.6: rain hint for the CB
  if (s.have_truck_data) {   // 0.5.3: high beams (blinding people) and blinkers (lane change without signal)
    o << "\"lights\":{\"high\":" << boolean(s.truck_data.light_high_beam) << ",\"low\":" << boolean(s.truck_data.light_low_beam)
      << ",\"left\":" << boolean(s.truck_data.lblinker) << ",\"right\":" << boolean(s.truck_data.rblinker) << "},";
  } else {
    o << "\"lights\":null,";
  }
  // 0.4.7: cruise control (m/s, 0 = off) and the driver's own input, for "cruising on the highway"
  o << "\"cruise\":" << (s.have_truck_data ? num(s.truck_data.cruise_control_speed) : "null") << ",";
  {  // 0.4.9: the world around the truck (null when SPF cannot read it)
    World w;
    { w = g_world_state; }
    o << "\"world\":{\"temp\":" << (w.have_temp ? num(w.temp_c) : "null")
      << ",\"weather\":" << (w.have_weather ? std::to_string(w.weather_mode) : "null")
      << ",\"bad\":" << (w.have_weather ? num(w.bad_factor) : "null")
      << ",\"rain\":" << (w.have_weather ? num(w.rain) : "null")
      << ",\"skyvar\":" << (w.sky_var >= 0 ? std::to_string(w.sky_var) : "null")
      << ",\"vehicles\":" << (w.have_traffic ? std::to_string(w.vehicles) : "null")
      << ",\"slow\":" << (w.have_traffic ? std::to_string(w.slow) : "null")
      << ",\"avg_speed\":" << (w.have_traffic ? num(w.avg_speed) : "null")
      << ",\"hard_brakes\":" << (w.have_traffic ? std::to_string(w.hard_brakes) : "null")
      << ",\"hb_from\":" << num(w.hb_from) << ",\"hb_to\":" << num(w.hb_to)       // 2026-11-10: the last one's
      << ",\"hb_acc\":" << num(w.hb_acc) << ",\"hb_me\":" << num(w.hb_me)         // evidence (null = none yet)
      << ",\"with_us\":" << (w.have_traffic ? std::to_string(w.with_us) : "null")
      << ",\"wnd_l\":" << (w.have_cab_snd ? num(w.wnd_left) : "null")
      << ",\"wnd_r\":" << (w.have_cab_snd ? num(w.wnd_right) : "null")
      << ",\"cab_out\":" << (w.have_cab_snd ? num(w.cabin_out) : "null")
      << ",\"dow\":" << (w.have_day ? std::to_string(w.day_of_week) : "null")
      << ",\"city\":" << (w.city.empty() ? std::string("null") : "\"" + esc(w.city.c_str()) + "\"")
      << ",\"city_dist\":" << (w.city.empty() ? std::string("null") : num(w.city_dist)) << "},";
  }
  if (s.have_controls) {
    o << "\"input\":{\"steering\":" << num(s.controls.userInput.steering) << ",\"throttle\":"
      << num(s.controls.userInput.throttle) << ",\"brake\":" << num(s.controls.userInput.brake) << "},";
  } else {
    o << "\"input\":null,";
  }
  o << "\"paused\":" << (s.have_game_state ? boolean(s.paused) : "null") << ",";
  o << "\"mp\":\"" << mp_name(g_mp.load()) << "\",";   // 0.5.9: multiplayer kill-switch state
  {   // 0.9.58 (the maintainer: "every game version, with a notice for what is not there"): this ATS build, what is off on it
    const wq::Build* b = wq::build();
    o << "\"compat\":{\"build\":\"" << (b ? b->name : std::to_string(wq::exe_stamp()).c_str()) << "\",\"known\":"
      << (b ? "true" : "false") << ",\"off\":[" << (b ? "" : "\"walk_ground\"") << "]},";
  }
  {  // 0.6.0: weather control (capabilities, owner, lease); absent in older probes = no weather support
    std::lock_guard<std::mutex> lk(g_wx_json_mutex);
    o << "\"weather_api\":" << g_wx_json << ",";
  }
  o << "\"road\":{\"bumps\":" << g_bumps.count.load() << ",\"hard\":" << g_bumps.hard_count.load()
    << ",\"last\":" << num(g_bumps.last.load()) << "},";
  o << "\"speed_limit\":" << (s.have_speed_limit ? num(s.speed_limit) : "null") << ",";
  o << "\"nav_distance\":" << (s.have_speed_limit && s.nav_distance >= 0 ? num(s.nav_distance) : "null") << ",";
  o << "\"nav_time\":" << (s.have_speed_limit && s.nav_time >= 0 ? num(s.nav_time) : "null") << ",";
  o << "\"phone\":{\"map\":true,\"arrow\":true,\"open\":" << boolean(g_phone_open.load())
    << ",\"page\":" << g_phone_page.load() << "},";
  if (s.have_job) {
    o << "\"job\":{\"on\":" << boolean(s.on_job);
    if (s.have_job_info && s.on_job) {
      o << ",\"market\":\"" << esc(s.job.job_market) << "\",\"cargo\":\"" << esc(s.job.cargo_name)
        << "\",\"from\":\"" << esc(s.job.source_city) << "\",\"to\":\"" << esc(s.job.destination_city)
        << "\",\"income\":" << s.job.income << ",\"km\":" << s.job.planned_distance_km << ",\"left\":" << s.job_left
        << ",\"mass\":" << num(s.job.cargo_mass) << ",\"cargo_id\":\"" << esc(s.job.cargo_id) << "\""
        << ",\"loaded\":" << boolean(s.job.is_cargo_loaded);   // 0.9.64: the dock's LOAD trigger
    }
    o << "},";
  } else {
    o << "\"job\":null,";
  }
  // 0.5.14: axle positions (meters along the vehicle) for the bridge formula: distinct wheel z of the truck and of
  // the first trailer, and both hook points, so the app can put the trailer behind the truck.
  auto axles = [](const SPF_WheelConstants* w, uint32_t n) {
    std::vector<float> z;
    for (uint32_t i = 0; i < n && i < SPF_TELEMETRY_WHEEL_MAX_COUNT; ++i) {
      float v = std::round(w[i].position.z * 20.0f) / 20.0f;
      bool seen = false;
      for (float x : z) seen = seen || std::fabs(x - v) < 0.06f;
      if (!seen) z.push_back(v);
    }
    std::ostringstream a;
    a << "[";
    for (size_t i = 0; i < z.size(); ++i) a << (i ? "," : "") << z[i];
    a << "]";
    return a.str();
  };
  if (s.have_truck) {
    o << "\"axles\":{\"truck\":" << axles(s.truck.wheels, s.truck.wheel_count) << ",\"truck_hook\":" << num(s.truck.hook_position.z);
    if (s.have_trl_const)
      o << ",\"trailer\":" << axles(s.trl_const.wheels, s.trl_const.wheel_count) << ",\"trailer_hook\":"
        << num(s.trl_const.hook_position.z) << ",\"trailers\":" << s.trailer_count
        << ",\"body\":\"" << esc(s.trl_const.body_type) << "\"";
    o << "},";
  }
  if (s.have_trailer) {
    o << "\"trailer\":{\"body\":" << num(s.trl_body) << ",\"chassis\":" << num(s.trl_chassis)
      << ",\"wheels\":" << num(s.trl_wheels) << ",\"cargo\":" << num(s.trl_cargo) << "},";
  } else {
    o << "\"trailer\":null,";
  }
  if (s.have_truck_data) {
    o << "\"wear\":{\"engine\":" << num(s.truck_data.wear_engine) << ",\"transmission\":" << num(s.truck_data.wear_transmission)
      << ",\"cabin\":" << num(s.truck_data.wear_cabin) << ",\"chassis\":" << num(s.truck_data.wear_chassis)
      << ",\"wheels\":" << num(s.truck_data.wear_wheels) << "},";
  }
  o << "\"cabin\":\"UNKNOWN\",\"chassis\":\"UNKNOWN\",";
  o << "\"source\":\"spf_framework\",";
  o << "\"event\":\"" << esc(event ? event : "heartbeat") << "\"";
  if (!event_data.empty()) o << ",\"event_data\":" << event_data;
  o << ",\"bank\":" << bank_json();
  o << ",\"player\":" << player_json();
  o << ",\"paint\":" << paint_json();        // 0.5.12: read-only paint finder       // 0.5.9: read-only player finder
  o << "}";
  return o.str();
}

void snapshot_and_queue(const char* event, const std::string& event_data = "") {
  State copy;
  {
    std::lock_guard<std::mutex> lk(g_state_mutex);
    copy = g_state;
  }
  queue_line(state_json(copy, event, event_data));
}

void sender_loop() {
#ifdef _WIN32
  WSADATA wsa{};
  WSAStartup(MAKEWORD(2,2), &wsa);
#endif

  while (g_running.load()) {
    log_line("tcp", "connecting to " + std::string(HOST) + ":" + std::to_string(PORT));
    socket_t sock = ::socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (sock == INVALID_SOCK) {
      log_line("tcp", "socket() failed, retrying in 1s");
      std::this_thread::sleep_for(std::chrono::seconds(1));
      continue;
    }

    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_port = htons(PORT);
    inet_pton(AF_INET, HOST, &addr.sin_addr);

    if (::connect(sock, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0) {
      log_line("tcp", "connect() failed (dashboard not listening?), retrying in 1s");
      close_socket(sock);
      std::this_thread::sleep_for(std::chrono::seconds(1));
      continue;
    }

    log_line("tcp", "connected");
    g_app_connected.store(true);
    snapshot_and_queue("connected");

    auto last_heartbeat = std::chrono::steady_clock::now();
    std::string inbox;
    while (g_running.load()) {
      {  // commands from the companion (newline-delimited); never blocks
        fd_set rd; FD_ZERO(&rd); FD_SET(sock, &rd);
        timeval tv{0, 0};
        if (::select(static_cast<int>(sock) + 1, &rd, nullptr, nullptr, &tv) > 0) {
          char rbuf[1024];
          int got = ::recv(sock, rbuf, sizeof(rbuf), 0);
          if (got <= 0) break;  // peer closed: reconnect
          inbox.append(rbuf, got);
          if (inbox.size() > 65536) inbox.clear();
          size_t nl;
          while ((nl = inbox.find('\n')) != std::string::npos) {
            std::string cmd = inbox.substr(0, nl);
            inbox.erase(0, nl + 1);
            if (!cmd.empty() && cmd.back() == '\r') cmd.pop_back();
            handle_command(cmd);
          }
        }
      }
      if (std::chrono::steady_clock::now() - last_heartbeat >= std::chrono::seconds(1)) {
        bank_tick();
        player_tick();
        { std::lock_guard<std::mutex> lk(g_pl_mutex); paint_tick_locked(); }
        snapshot_and_queue("heartbeat");
        last_heartbeat = std::chrono::steady_clock::now();
      }
      std::string line;
      {
        std::unique_lock<std::mutex> lk(g_queue_mutex);
        g_queue_cv.wait_for(lk, std::chrono::milliseconds(200), [] {
          return !g_queue.empty() || !g_running.load();
        });
        if (!g_queue.empty()) {
          line = std::move(g_queue.front());
          g_queue.pop_front();
        }
      }

      if (!line.empty()) {
        line.push_back('\n');
        const char* p = line.data();
        size_t left = line.size();
        while (left) {
          int sent = ::send(sock, p, static_cast<int>(left), 0);
          if (sent <= 0) {
            log_line("tcp", "send() failed, connection lost, will reconnect");
            close_socket(sock);
            sock = INVALID_SOCK;
            break;
          }
          p += sent;
          left -= static_cast<size_t>(sent);
        }
        if (sock == INVALID_SOCK) break;
      }
    }

    if (sock != INVALID_SOCK) close_socket(sock);
    g_app_connected.store(false);               // 0.6.0: the game thread restores the weather it held
  }

#ifdef _WIN32
  WSACleanup();
#endif
}

void on_common(const SPF_CommonData* d, void*) {
  if (!d) return;
  {
    std::lock_guard<std::mutex> lk(g_state_mutex);
    g_state.game_time = d->game_time;
    g_state.have_game_time = true;
    g_skip_game_min = d->game_time;                   // 0.9.64: the waiting screen's clock
    g_state.next_rest_stop = d->next_rest_stop;
    g_state.have_rest_stop = true;
  }
  game_thread_work();
}

// 0.8.71 (the maintainer: no collision with the trailer, the trailer's pre-trip zones nowhere; the log: "trailer pos 0.0,0.0"):
// the trailers callback brought the trailer's world placement as zeros. In order: the callback's value when it is a
// real one, else the telemetry read (Tel_GetTrailers), else the trailer standing straight behind the truck - its hook
// on the truck's fifth wheel (a parked rig at a pre-trip). *src says which one (logged).
SPF_DPlacement trailer_placement(const SPF_DPlacement& tp, const SPF_TruckConstants& tc, const SPF_TrailerConstants& rc,
                                 const SPF_DPlacement& cb, const char** src) {
  auto real = [](const SPF_DPlacement& p) { return std::fabs(p.position.x) + std::fabs(p.position.z) > 1.0; };
  if (real(cb)) { if (src) *src = "telemetry"; return cb; }
  if (g_tel_api && g_tel && g_tel_api->Tel_GetTrailers) {
    SPF_Trailer one[1] = {};
    uint32_t n = 1;
    g_tel_api->Tel_GetTrailers(g_tel, one, sizeof(SPF_Trailer), &n);
    if (n >= 1 && real(one[0].data.world_placement)) { if (src) *src = "read"; return one[0].data.world_placement; }
  }
  const walk::V3 tpos{tp.position.x, tp.position.y, tp.position.z};
  const walk::V3 hook = walk::to_world(tpos, tp.orientation.heading, {tc.hook_position.x, 0.0, tc.hook_position.z});
  const walk::V3 org = walk::to_world(hook, tp.orientation.heading, {-rc.hook_position.x, 0.0, -rc.hook_position.z});
  SPF_DPlacement out = tp;
  out.position.x = org.x; out.position.y = tp.position.y; out.position.z = org.z;
  if (src) *src = "estimated (straight behind)";
  return out;
}

void on_trailers(const SPF_Trailer* trailers, uint32_t count, void*) {
  std::lock_guard<std::mutex> lk(g_state_mutex);
  g_state.have_trailer = trailers && count > 0 && trailers[0].constants.id[0] != '\0';
  g_state.have_trl_const = g_state.have_trailer;
  g_state.trailer_count = g_state.have_trailer ? count : 0;
  if (g_state.have_trailer) {
    g_state.trl_const = trailers[0].constants;
    const SPF_TrailerData& t = trailers[0].data;
    g_state.trl_place = t.world_placement;     // 0.7.11: walk-around phase A (read only)
    g_state.trl_body = t.wear_body; g_state.trl_chassis = t.wear_chassis;
    g_state.trl_wheels = t.wear_wheels; g_state.trl_cargo = t.cargo_damage;
  }
}

void on_navigation(const SPF_NavigationData* d, void*) {
  if (!d) return;
  std::lock_guard<std::mutex> lk(g_state_mutex);
  g_state.speed_limit = d->navigation_speed_limit;
  g_state.nav_distance = d->navigation_distance;
  g_state.nav_time = d->navigation_time;
  g_state.have_speed_limit = true;
}

void on_game_state(const SPF_GameState* d, void*) {
  if (!d) return;
  std::lock_guard<std::mutex> lk(g_state_mutex);
  g_state.paused = d->paused;
  g_state.have_game_state = true;
}

void on_truck_constants(const SPF_TruckConstants* d, void*) {
  if (!d) return;
  {
    std::lock_guard<std::mutex> lk(g_state_mutex);
    g_state.truck = *d;
    g_state.have_truck = true;
  }
  snapshot_and_queue("truck_constants");
}

void on_truck_data(const SPF_TruckData* d, void*) {
  if (!d) return;
  {
    std::lock_guard<std::mutex> lk(g_state_mutex);
    g_state.truck_data = *d;
    g_state.have_truck_data = true;
  }
  capture_view(d);                               // 0.5.6: for the phone in the cab (0.6.3: + head sway)
  {                                              // 0.8.7: a jolt from the road - every frame, the wheels too
    static BumpDetector* bumps = &g_bumps;
    float defl[8];
    unsigned n = 0;
    { std::lock_guard<std::mutex> lk(g_state_mutex);
      if (g_state.have_truck) n = g_state.truck.wheel_count < 8 ? g_state.truck.wheel_count : 8; }
    for (unsigned i = 0; i < n; ++i) defl[i] = d->wheels[i].suspension_deflection;
    bumps->feed(mono_s(), d->speed, d->local_linear_acceleration.y, n ? defl : nullptr, static_cast<int>(n));
  }
}

void on_controls(const SPF_Controls* c, void*) {
  if (!c) return;
  std::lock_guard<std::mutex> lk(g_state_mutex);
  g_state.controls = *c;
  g_state.have_controls = true;
}

void on_job_constants(const SPF_JobConstants* c, void*) {
  if (!c) return;
  std::lock_guard<std::mutex> lk(g_state_mutex);
  g_state.job = *c;
  g_state.have_job_info = true;
}

void on_job_data(const SPF_JobData* d, void*) {
  if (!d) return;
  std::lock_guard<std::mutex> lk(g_state_mutex);
  g_state.on_job = d->on_job;
  g_state.job_left = d->remaining_delivery_minutes;
  g_state.have_job = true;
}

void on_gameplay(const char* event_id, const SPF_GameplayEvents* data, void*) {
  if (!event_id) return;
  {
    std::lock_guard<std::mutex> lk(g_state_mutex);
    g_state.last_event = event_id;
  }
  // Attributes are only valid during this callback; serialise them now.
  const std::string id(event_id);
  if (data) {  // expected money change, used to confirm the bank candidate
    int64_t delta = 0;
    if (id == "player.fined") delta = -(int64_t)data->player_fined.fine_amount;
    else if (id == "player.tollgate.paid") delta = -(int64_t)data->tollgate_paid.pay_amount;
    else if (id == "player.use.ferry") delta = -(int64_t)data->ferry_used.pay_amount;
    else if (id == "player.use.train") delta = -(int64_t)data->train_used.pay_amount;
    else if (id == "job.delivered") delta = (int64_t)data->job_delivered.revenue;
    bank_note_event(delta);
  }
  snapshot_and_queue(event_id, data ? event_data_json(id, *data) : std::string());
}

void OnWorldUnloaded() {
  g_walk_world_loaded.store(false);
  g_walk_world_changed.store(true);
  log_line("lifecycle", "OnWorldUnloaded");
  snapshot_and_queue("world_unloaded");
}

void OnGameWorldReady() {
  g_walk_world_loaded.store(true);
  g_walk_world_changed.store(true);
  log_line("lifecycle", "OnGameWorldReady");
  snapshot_and_queue("world_ready");
  if (!g_eco) start_bank_scan();               // 0.8.68: with SPF 1.2.6+ the framework knows the bank - no memory search
}

void on_world_reload(void*) {
  g_walk_world_changed.store(true);
  g_wx_world_reload.store(true);                // 0.6.0: handled by weather_work on the game thread
  snapshot_and_queue("world_reload");
}

// Start the companion with the game: <probe folder>/autostart.txt holds the program
// path (written by the app's "Start with ATS" setting). Skipped when the app already
// runs (it owns the "Local\ATSDriverExpensesCompanion" mutex). Started minimized
// so it never steals focus from the game.
void maybe_autostart() {
#ifdef _WIN32
  std::string path_file = module_directory() + "\\autostart.txt";
  FILE* f = std::fopen(path_file.c_str(), "rb");
  if (!f) return;
  char buf[1024] = {0};
  size_t n = std::fread(buf, 1, sizeof(buf) - 1, f);
  std::fclose(f);
  std::string program(buf, n);
  while (!program.empty() && (program.back() == '\r' || program.back() == '\n' || program.back() == ' ')) program.pop_back();
  if (program.empty()) return;
  HANDLE existing = OpenMutexW(SYNCHRONIZE, FALSE, L"Local\\ATSDriverExpensesCompanion");
  if (existing) { CloseHandle(existing); log_line("autostart", "companion already running"); return; }
  wchar_t wprog[1024] = {0}, wdir[1024] = {0};
  MultiByteToWideChar(CP_UTF8, 0, program.c_str(), -1, wprog, 1023);
  std::string dir = program.substr(0, program.find_last_of("\\/"));
  MultiByteToWideChar(CP_UTF8, 0, dir.c_str(), -1, wdir, 1023);
  // 0.5.10: never start the companion inside the game's Steam job (it kept the job alive after ATS closed and Steam
  // refused the next Play). First try to break away from the job.
  BOOL in_job = FALSE;
  IsProcessInJob(GetCurrentProcess(), nullptr, &in_job);
  std::wstring cmd = L"cmd.exe /c start \"\" /min \"" + std::wstring(wprog) + L"\"";
  std::vector<wchar_t> cmdline(cmd.begin(), cmd.end());
  cmdline.push_back(0);
  STARTUPINFOW si{}; si.cb = sizeof(si); si.dwFlags = STARTF_USESHOWWINDOW; si.wShowWindow = SW_HIDE;
  PROCESS_INFORMATION pi{};
  const char* how = nullptr;
  if (CreateProcessW(nullptr, cmdline.data(), nullptr, nullptr, FALSE,
                     CREATE_BREAKAWAY_FROM_JOB | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW, nullptr, wdir, &si, &pi)) {
    CloseHandle(pi.hThread); CloseHandle(pi.hProcess);
    how = "detached (breakaway)";
  } else {                       // the job forbids breakaway: start it normally. The app's autostart.txt names
    // start_outside_game.bat, which hands the start to Task Scheduler (outside the job) anyway.
    HINSTANCE r = ShellExecuteW(nullptr, L"open", wprog, nullptr, wdir, SW_SHOWMINNOACTIVE);
    how = (INT_PTR)r > 32 ? "started (in the job; launcher hands over)" : "FAILED";
  }
  log_line("autostart", std::string("start ") + program + " " + how + (in_job ? " (game is in a job)" : ""));
#endif
}

void OnLoad(const SPF_Load_API* load_api) {
  // Opened here (not in a static initializer) so the log always exists as
  // early as SPF is willing to call into us at all -- if OnLoad never
  // fires, no TruckerLifeCore.log will exist next to TruckerLifeCore.dll either, which
  // is itself diagnostic: it means SPF never loaded the plugin (discovery
  // failure), as opposed to loading it but leaving it inactive/disabled
  // (OnLoad runs, OnActivated never does).
  log_open();
  log_line("lifecycle", "OnLoad");
  hold_register(load_api);                      // 0.8.38: the virtual "handbrake (hold)" device
}

void OnActivated(const SPF_Core_API* api) {
  if (api) g_hooks = api->hooks;
#ifdef _WIN32
  phys::install(g_hooks);                        // 0.9.4: observe-only hook on the physics loader
  tyre::install(g_hooks);                        // 0.9.10: observe-only hook on the SDK wheel configuration
  footfuel::install(g_hooks);                    // 0.9.73: the station's Enter (foot_fuel.hpp)
  wq::install(g_hooks);                          // 0.9.5: observe-only hook on the scene's origin shift
#endif
  maybe_autostart();
  log_line("lifecycle", "OnActivated");
  if (!api) {
    log_line("lifecycle", "OnActivated: SPF_Core_API is null, cannot register telemetry");
    return;
  }
  if (!api->telemetry) {
    log_line("lifecycle", "OnActivated: core_api->telemetry is null, cannot register telemetry");
    return;
  }
  g_tel_api = api->telemetry;
  g_console = api->console;
  g_climate = api->climate;
  g_world = api->gameworld;
  g_vehicles = api->vehicle;
  g_sound = api->sound;                       // 0.7.9
  g_cam = api->camera;
  g_env = api->environment;
  if (g_env && g_env->Env_GetContext) g_env_h = g_env->Env_GetContext(PLUGIN_NAME);
  eco_init(api, g_env, g_env_h);                 // 0.8.62: only 1.2.6+ frameworks have the economy API
  if (api->keybinds && api->keybinds->Kbind_GetContext && api->keybinds->Kbind_Register_Ex) {
    SPF_KeyBinds_Handle* kb = api->keybinds->Kbind_GetContext(PLUGIN_NAME);
    g_kbapi = api->keybinds; g_kbh = kb;           // 0.8.48: blocked from the game only in the world (keys_live_tick)
    if (kb) {
      for (const char* kind : CB_REPORTS)
        api->keybinds->Kbind_Register_Ex(kb, (std::string("CB.report_") + kind).c_str(), on_cb_report, nullptr);
      log_line("lifecycle", "OnActivated: CB report keybinds registered");
      api->keybinds->Kbind_Register_Ex(kb, "Phone.toggle", on_phone_kb, nullptr);
      api->keybinds->Kbind_Register_Ex(kb, "Scale.weigh", on_weigh_key, nullptr);
      api->keybinds->Kbind_Register_Ex(kb, "Phone.next", on_phone_kb, nullptr);
      api->keybinds->Kbind_Register_Ex(kb, "Phone.prev", on_phone_kb, nullptr);
    }
  }
  if (api->gamelog && api->gamelog->GLog_GetContext && api->gamelog->GLog_RegisterCallback) {
    SPF_GameLog_Handle* gl = api->gamelog->GLog_GetContext(PLUGIN_NAME);
    if (gl) api->gamelog->GLog_RegisterCallback(gl, on_game_log, nullptr);
  }
  log_line("lifecycle", std::string("OnActivated: climate ") + (g_climate ? "yes" : "no") + ", world " +
           (g_world ? "yes" : "no") + ", vehicles " + (g_vehicles ? "yes" : "no"));
  log_line("lifecycle", std::string("OnActivated: console API ") + (g_console ? "available" : "missing"));
  g_tel = g_tel_api->Tel_GetContext(PLUGIN_NAME);
  if (!g_tel) {
    log_line("lifecycle", "OnActivated: Tel_GetContext(\"" + std::string(PLUGIN_NAME) + "\") returned null");
    return;
  }

  g_tel_api->Tel_RegisterForGameState(g_tel, on_game_state, nullptr);
  g_tel_api->Tel_RegisterForCommonData(g_tel, on_common, nullptr);
  g_tel_api->Tel_RegisterForTruckConstants(g_tel, on_truck_constants, nullptr);
  g_tel_api->Tel_RegisterForTruckData(g_tel, on_truck_data, nullptr);
  if (g_tel_api->Tel_RegisterForTrailers)
    g_tel_api->Tel_RegisterForTrailers(g_tel, on_trailers, nullptr);
  if (g_tel_api->Tel_RegisterForNavigationData)
    g_tel_api->Tel_RegisterForNavigationData(g_tel, on_navigation, nullptr);
  if (g_tel_api->Tel_RegisterForControls)
    g_tel_api->Tel_RegisterForControls(g_tel, on_controls, nullptr);
  if (g_tel_api->Tel_RegisterForJobConstants)
    g_tel_api->Tel_RegisterForJobConstants(g_tel, on_job_constants, nullptr);
  if (g_tel_api->Tel_RegisterForJobData)
    g_tel_api->Tel_RegisterForJobData(g_tel, on_job_data, nullptr);
  g_tel_api->Tel_RegisterForGameplayEvents(g_tel, on_gameplay, nullptr);
  g_tel_api->Tel_RegisterForWorldReload(g_tel, on_world_reload, nullptr);
  log_line("lifecycle", "OnActivated: telemetry callbacks registered (game_state/common/truck_constants/truck_data/gameplay/world_reload), wire schema 2");

  g_running.store(true);
  g_sender = std::thread(sender_loop);
  log_line("lifecycle", "OnActivated: sender thread started");
}

void OnUpdate() {
  if (!g_tel_api || !g_tel) return;

  SPF_CommonData common{};
  SPF_TruckConstants truck{};
  SPF_TruckData truck_data{};

  // SPF explicitly exposes polling getters as a supported alternative to
  // event subscriptions. Use them as a low-rate safety path so the probe
  // still works if a particular telemetry signal is not emitted on the
  // current framework/game state.
  g_tel_api->Tel_GetCommonData(g_tel, &common, sizeof(common));
  g_tel_api->Tel_GetTruckConstants(g_tel, &truck, sizeof(truck));
  g_tel_api->Tel_GetTruckData(g_tel, &truck_data, sizeof(truck_data));
  SPF_Controls controls{};
  const bool got_controls = g_tel_api->Tel_GetControls != nullptr;
  if (got_controls) g_tel_api->Tel_GetControls(g_tel, &controls, sizeof(controls));
  SPF_JobData job_data{};
  const bool got_job = g_tel_api->Tel_GetJobData != nullptr;
  if (got_job) g_tel_api->Tel_GetJobData(g_tel, &job_data, sizeof(job_data));

  {
    std::lock_guard<std::mutex> lk(g_state_mutex);
    g_state.game_time = common.game_time;
    g_state.have_game_time = true;
    g_skip_game_min = common.game_time;               // 0.9.64: the waiting screen's clock (render thread, no lock)
    g_state.next_rest_stop = common.next_rest_stop;
    g_state.have_rest_stop = true;
    g_state.truck = truck;
    g_state.have_truck = true;
    g_state.truck_data = truck_data;
    g_state.have_truck_data = true;
    if (got_controls) {
      g_state.controls = controls;
      g_state.have_controls = true;
    }
    if (got_job) {
      g_state.on_job = job_data.on_job;
      g_state.have_job = true;
    }
  }

  const auto now = std::chrono::steady_clock::now();
  if (g_last_poll_emit.time_since_epoch().count() == 0 ||
      now - g_last_poll_emit >= std::chrono::milliseconds(250)) {
    if (!g_poll_log_written) {
      log_line("telemetry", "OnUpdate polling fallback active (common/truck_constants/truck_data)");
      g_poll_log_written = true;
    }
    snapshot_and_queue("poll");
    g_last_poll_emit = now;
  }
}

void OnUnload() {
  log_line("lifecycle", "OnUnload");
  phone_map_release();
  radio_logo_release();
#if defined(_WIN32) && !defined(TL_BASE)
  post::g_on = false;                            // 0.8.79: our pass off and its objects let go before the hooks leave
  post::release_gpu();
  light::g_on = false;                           // 0.8.83: the live light off, its buffers let go
  light::release();
  clim::g_on = false;                            // 0.8.87: the climate's originals back before we go
  if (g_climate) clim::restore(g_climate);
  tone::g_on = false;                            // 0.8.84: the live tonemap off, its buffers let go
  tone::release();
#endif
#ifdef _WIN32
  screen::uninstall();                           // 0.8.8: our CreateTexture2D wrapper out, the phone texture let go
#endif
#if defined(_WIN32) && !defined(TL_BASE)
  rinv::uninstall();                             // 0.8.77: the render inventory's wrappers out - after the phone's, which
                                                 // may sit on top of ours in the shared device table
#endif
  g_radio3d.off(g_snd);                          // 0.8.16: FMOD must not call our stream reader after we are gone
  g_running.store(false);
  g_queue_cv.notify_all();
  if (g_sender.joinable()) g_sender.join();
  g_tel = nullptr;
  g_tel_api = nullptr;
  log_close();
}

void BuildManifest(SPF_Manifest_Builder_Handle* h, const SPF_Manifest_Builder_API* api) {
  if (!h || !api) return;
  api->Info_SetName(h, PLUGIN_NAME);
  api->Info_SetVersion(h, "0.9.75");
  api->Info_SetMinFrameworkVersion(h, "1.2.5");     // 0.8.14: built on the 1.2.5 API (its sound table moved)
  api->Info_SetAuthor(h, "ATS Trucker Life");
  api->Info_SetDescriptionLiteral(h, "Trucker Life Core - the in-game half of ATS Trucker Life.");
  api->Policy_SetAllowUserConfig(h, true);    // 0.5.3: keybinds can be changed in the SPF menu
  api->Policy_AddRequiredHook(h, "GameConsole");   // 0.4.8: rush-hour traffic (g_traffic only)
  api->Policy_AddRequiredHook(h, "GameLogHook");   // 0.8.45: the game's log lines (spawn results, trigger actions)
  api->Defaults_SetLogging(h, "info", true);
  // 0.5.4: the phone overlay (an invisible host window; everything is drawn on the foreground layer)
  api->Defaults_AddWindow(h, "Phone", true, false, 0, 0, 1, 1, false, false);
  // 0.73.81: the inventory is a real, interactive window - it must be declared here or UI_GetWindowHandle returns null
  // and nothing shows (the game still pauses and the cursor appears). Hidden until opened; it sets its own size/pos.
  api->Defaults_AddWindow(h, "Inventory", false, true, 100, 60, 1200, 800, false, false);
  api->Defaults_AddWindow(h, "Fleet", false, true, 100, 60, 1400, 820, false, false);   // 0.8.61
  api->Defaults_AddWindow(h, "Sleep", false, true, 400, 300, 560, 330, false, false);   // 0.8.63
  api->Defaults_AddWindow(h, "Kitchen", false, true, 700, 300, 480, 360, false, false);  // 0.8.92
  // 0.8.99 (the maintainer: "we use ONLY F, [ ], - =, I, and the rings"): no default SPF keys any more - SPF put them back
  // (3, 4-9, \, Tab, comma, period) whenever the key file differed from these defaults. The actions stay (the rings
  // and the app send them as KEY ...); a player may still bind one in SPF's own keys menu.
}

} // namespace

extern "C" {
SPF_PLUGIN_EXPORT bool SPF_GetManifestAPI(SPF_Manifest_API* out) {
  if (!out) return false;
  out->BuildManifest = BuildManifest;
  return true;
}
SPF_PLUGIN_EXPORT bool SPF_GetPlugin(SPF_Plugin_Exports* out) {
  if (!out) return false;
  out->OnLoad = OnLoad;
  out->OnUnload = OnUnload;
  out->OnUpdate = OnUpdateFrame;                // 0.9.62: the walk's eye on every drawn frame
  out->OnRegisterUI = OnRegisterUI;
  out->OnSettingChanged = nullptr;
  out->OnActivated = OnActivated;
  out->OnGameWorldReady = OnGameWorldReady;
  out->OnLanguageChanged = nullptr;
  out->OnWorldUnloaded = OnWorldUnloaded;
  return true;
}
}
