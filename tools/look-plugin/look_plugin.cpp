// TruckerLifeLook.dll: see look_passes.hpp. An SPF plugin of its own: spfPlugins/TruckerLifeLook/TruckerLifeLook.dll, with
// look.ini next to it (read again when it changes) and TruckerLifeLook.log. It needs neither the app nor the core.
//   Ctrl+Alt+Insert    all on / off, to compare the FPS (F9 never reached us in game)
//   Ctrl+Alt+PageUp    left half of the screen as the game drew it, right half ours
//   Ctrl+Alt+PageDown  the GPU times into the log
//   Ctrl+Alt+End       the white-out of a flash, to see it without waiting for a driver to flash
//   Ctrl+Alt+Home      the defroster on / off (the app's radial switches it too, through look_weather.txt)
// Three entries of the game's D3D11 context are wrapped: OMSetRenderTargets (where every pass of ours runs) and Draw /
// DrawIndexed (only to copy the sun's and the camera's constants at the two draws that use them; any other draw passes
// straight through). Each is put back over d3d11.dll's own function only, never over another mod's.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <d3d11.h>
#include <d3d11_1.h>
#include <d3dcompiler.h>
#include <SPF/SPF_API/SPF_Plugin.h>
#include <SPF/SPF_API/SPF_Manifest_API.h>
#include <SPF/SPF_API/SPF_UI_API.h>
#include <SPF/SPF_API/SPF_Camera_API.h>
#include <SPF/SPF_API/SPF_Telemetry_API.h>
#include <algorithm>
#include <vector>
#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <ctime>
#include <share.h>
#include <fstream>
#include <mutex>
#include <sstream>
#include <string>

namespace {

const char PLUGIN_NAME[] = "TruckerLifeLook";
const char VERSION[] = "0.3.6";

std::string g_dir;
std::mutex g_log_mu;
FILE* g_log = nullptr;

void log_line(const char* tag, const std::string& msg) {
  std::lock_guard<std::mutex> lk(g_log_mu);
  if (!g_log) return;
  std::time_t now = std::time(nullptr);
  std::tm tmv{};
  localtime_s(&tmv, &now);
  char ts[32];
  std::strftime(ts, sizeof ts, "%H:%M:%S", &tmv);
  std::fprintf(g_log, "%s [%s] %s\n", ts, tag, msg.c_str());
  std::fflush(g_log);
}

#include "look_passes.hpp"

using OMSetFn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, UINT, ID3D11RenderTargetView* const*, ID3D11DepthStencilView*);
using DrawFn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, UINT, UINT);
using DrawIdxFn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, UINT, UINT, INT);
const int SLOT_OM_SET_RT = 33, SLOT_DRAW = 13, SLOT_DRAW_IDX = 12, SLOT_DRAW_IDX_INST = 20, SLOT_PS_SET = 9, SLOT_CREATE_PS = 15, SLOT_PS_SRV = 8;
using DrawIdxInstFn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, UINT, UINT, UINT, INT, UINT);
using PSSetFn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, ID3D11PixelShader*, ID3D11ClassInstance* const*, UINT);
using PSSrvFn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, UINT, UINT, ID3D11ShaderResourceView* const*);
PSSrvFn g_orig_ps_srv = nullptr;
using CreatePSFn = HRESULT(STDMETHODCALLTYPE*)(ID3D11Device*, const void*, SIZE_T, ID3D11ClassLinkage*, ID3D11PixelShader**);
DrawIdxInstFn g_orig_draw_ii = nullptr;
PSSetFn g_orig_ps_set = nullptr;
CreatePSFn g_orig_create_ps = nullptr;
OMSetFn g_orig_om = nullptr;
DrawFn g_orig_draw = nullptr;
DrawIdxFn g_orig_draw_idx = nullptr;
ID3D11DeviceContext* g_ctx = nullptr;
SPF_UI_API* g_ui = nullptr;
SPF_Camera_API* g_cam = nullptr;
SPF_Telemetry_API* g_tel = nullptr;
SPF_Telemetry_Handle* g_tel_h = nullptr;
bool g_hooked = false, g_gave_up = false;
int g_tries = 0;

bool write_slot(void** vt, int slot, void* value);
bool in_d3d11(void* p);
std::atomic<long> g_om_calls{0}, g_om_other{0}, g_om_two{0};
void rewrap_draws(ID3D11DeviceContext* c);
std::atomic<long> g_in_hook{0};                    // calls running inside our wrappers (the dev loader waits for 0)
struct InHook { InHook() { ++g_in_hook; } ~InHook() { --g_in_hook; } };
void STDMETHODCALLTYPE h_om(ID3D11DeviceContext* c, UINT n, ID3D11RenderTargetView* const* v, ID3D11DepthStencilView* d) {
  InHook in_hook;
  ++g_om_calls;
  if (n == 2) ++g_om_two;
  if (c != g_ctx) ++g_om_other;
  if (c == g_ctx) ao::on_rt(c, n, v, d);
  g_orig_om(c, n, v, d);
  // the runtime writes this entry over while the frame runs (seen on the sandbox: one call per frame without this)
  if (c == g_ctx) {
    void** vt = *reinterpret_cast<void***>(c);
    void* cur = vt[SLOT_OM_SET_RT];
    if (cur != reinterpret_cast<void*>(&h_om) && in_d3d11(cur)) {
      g_orig_om = reinterpret_cast<OMSetFn>(cur);
      write_slot(vt, SLOT_OM_SET_RT, reinterpret_cast<void*>(&h_om));
    }
    rewrap_draws(c);   // the runtime puts its own Draw back every frame (seen on the sandbox): ours goes back before the next pass
  }
}

// put our entry back after the runtime wrote its own over it; never over another mod's hook (a ring)
template <class Fn> void rewrap(ID3D11DeviceContext* c, int slot, void* ours, Fn& orig) {
  void** vt = *reinterpret_cast<void***>(c);
  void* cur = vt[slot];
  if (cur != ours && in_d3d11(cur)) {
    orig = reinterpret_cast<Fn>(cur);
    write_slot(vt, slot, ours);
    if (slot == SLOT_DRAW_IDX || slot == SLOT_DRAW_IDX_INST) ++ao::g_missed_slot;
  }
}
void STDMETHODCALLTYPE h_draw(ID3D11DeviceContext* c, UINT n, UINT s) {
  InHook in_hook;
  if (c == g_ctx && ao::g_draw_kind.load(std::memory_order_relaxed)) ao::on_draw(c);
  g_orig_draw(c, n, s);
  if (c == g_ctx && !ao::t_inside && ao::is_glass_ps(ao::scene_ps(c))) ao::glass_redraw(c, [&] { g_orig_draw(c, n, s); }, n, s);
  if (c == g_ctx) rewrap(c, SLOT_DRAW, reinterpret_cast<void*>(&h_draw), g_orig_draw);
}
void STDMETHODCALLTYPE h_draw_idx(ID3D11DeviceContext* c, UINT n, UINT s, INT b) {
  InHook in_hook;
  if (c == g_ctx && ao::g_draw_kind.load(std::memory_order_relaxed)) ao::on_draw(c);
  g_orig_draw_idx(c, n, s, b);
  if (c == g_ctx && !ao::t_inside && ao::g_rframe > 120) ao::glass_census(c, ao::scene_ps(c), n, s, b);
  if (c == g_ctx && !ao::t_inside && ao::is_glass_ps(ao::scene_ps(c))) ao::glass_redraw(c, [&] { g_orig_draw_idx(c, n, s, b); }, n, s);
  if (c == g_ctx) rewrap(c, SLOT_DRAW_IDX, reinterpret_cast<void*>(&h_draw_idx), g_orig_draw_idx);
}
void STDMETHODCALLTYPE h_draw_ii(ID3D11DeviceContext* c, UINT n, UINT inst, UINT s, INT b, UINT si) {
  InHook in_hook;
  if (c == g_ctx && ao::g_draw_kind.load(std::memory_order_relaxed)) ao::on_draw(c);
  g_orig_draw_ii(c, n, inst, s, b, si);
  if (c == g_ctx && !ao::t_inside && ao::g_rframe > 120) ao::glass_census(c, ao::scene_ps(c), n, s, b);
  if (c == g_ctx && !ao::t_inside && ao::is_glass_ps(ao::scene_ps(c))) ao::glass_redraw(c, [&] { g_orig_draw_ii(c, n, inst, s, b, si); }, n, s);
  if (c == g_ctx) rewrap(c, SLOT_DRAW_IDX_INST, reinterpret_cast<void*>(&h_draw_ii), g_orig_draw_ii);
}
// which pixel shader the game draws with (the glass is recognised by it)
void STDMETHODCALLTYPE h_ps_set(ID3D11DeviceContext* c, ID3D11PixelShader* ps, ID3D11ClassInstance* const* ci, UINT n) {
  InHook in_hook;
  if (c == g_ctx) ao::g_cur_ps.store(ps, std::memory_order_relaxed);
  g_orig_ps_set(c, ps, ci, n);
  if (c == g_ctx) rewrap_draws(c);   // the runtime writes its own DrawIndexed back mid-frame: ours goes back before every draw (the flicker)
}
// every window binds its own picture before its draw (the same glass shader stays bound from one window to the next):
// our draw entries go back here too - a window drawn right after the runtime took them back went past us (1.61 flicker)
void STDMETHODCALLTYPE h_ps_srv(ID3D11DeviceContext* c, UINT start, UINT n, ID3D11ShaderResourceView* const* v) {
  InHook in_hook;
  g_orig_ps_srv(c, start, n, v);
  if (c == g_ctx) rewrap_draws(c);
}
// the game's shaders as they are made: the glass's is learnt by its checksum + signature
HRESULT STDMETHODCALLTYPE h_create_ps(ID3D11Device* d, const void* code, SIZE_T len, ID3D11ClassLinkage* l, ID3D11PixelShader** out) {
  InHook in_hook;
  const HRESULT hr = g_orig_create_ps(d, code, len, l, out);
  if (SUCCEEDED(hr) && out && *out && !ao::t_inside) ao::on_create_ps(code, len, *out);
  return hr;
}

void rewrap_draws(ID3D11DeviceContext* c) {
  rewrap(c, SLOT_DRAW, reinterpret_cast<void*>(&h_draw), g_orig_draw);
  rewrap(c, SLOT_DRAW_IDX, reinterpret_cast<void*>(&h_draw_idx), g_orig_draw_idx);
  rewrap(c, SLOT_DRAW_IDX_INST, reinterpret_cast<void*>(&h_draw_ii), g_orig_draw_ii);
  rewrap(c, SLOT_PS_SET, reinterpret_cast<void*>(&h_ps_set), g_orig_ps_set);
  if (g_orig_ps_srv) rewrap(c, SLOT_PS_SRV, reinterpret_cast<void*>(&h_ps_srv), g_orig_ps_srv);
}

bool write_slot(void** vt, int slot, void* value) {
  MEMORY_BASIC_INFORMATION mbi{};                  // a context's table on the heap: writable as it is
  if (VirtualQuery(&vt[slot], &mbi, sizeof mbi) && !(mbi.Protect & PAGE_GUARD) &&
      (mbi.Protect & (PAGE_READWRITE | PAGE_EXECUTE_READWRITE | PAGE_WRITECOPY | PAGE_EXECUTE_WRITECOPY))) {
    vt[slot] = value;
    return true;
  }
  DWORD old = 0;
  if (!VirtualProtect(&vt[slot], sizeof(void*), PAGE_READWRITE, &old)) return false;
  vt[slot] = value;
  VirtualProtect(&vt[slot], sizeof(void*), old, &old);
  return true;
}

bool seh_qi(void* p, REFIID iid, void** out) {
  __try { return SUCCEEDED(reinterpret_cast<IUnknown*>(p)->QueryInterface(iid, out)) && *out; }
  __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
}

const unsigned char PNG_1X1[] = {   // a white pixel: SPF makes a texture of it, we only want its device
  0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0x00, 0x00, 0x00, 0x0d, 0x49, 0x48, 0x44, 0x52, 0x00, 0x00, 0x00, 0x01,
  0x00, 0x00, 0x00, 0x01, 0x08, 0x06, 0x00, 0x00, 0x00, 0x1f, 0x15, 0xc4, 0x89, 0x00, 0x00, 0x00, 0x0d, 0x49, 0x44, 0x41,
  0x54, 0x78, 0x9c, 0x63, 0xf8, 0xff, 0xff, 0xff, 0x7f, 0x00, 0x09, 0xfb, 0x03, 0xfd, 0x2a, 0x86, 0xe3, 0x8a, 0x00, 0x00,
  0x00, 0x00, 0x49, 0x45, 0x4e, 0x44, 0xae, 0x42, 0x60, 0x82};

// the game's device, by the way SPF's own textures are made, then our one wrapper on its immediate context
void try_hook() {
  if (g_hooked || g_gave_up || !g_ui || !g_ui->UI_CreateTextureFromMemory) return;
  if (++g_tries > 600) { g_gave_up = true; log_line("look", "no D3D11 device from SPF: off (DX12 / OpenGL?)"); return; }
  int w = 0, h = 0;
  void* id = g_ui->UI_CreateTextureFromMemory(PNG_1X1, sizeof PNG_1X1, &w, &h);
  if (!id) return;
  ID3D11ShaderResourceView* srv = nullptr;
  ID3D11Device* dev = nullptr;
  if (seh_qi(id, __uuidof(ID3D11ShaderResourceView), reinterpret_cast<void**>(&srv))) {
    srv->GetDevice(&dev);
    srv->Release();
  }
  if (g_ui->UI_DestroyTexture) g_ui->UI_DestroyTexture(id);
  if (!dev) { g_gave_up = true; log_line("look", "SPF's textures are not D3D11 here: off"); return; }
  dev->GetImmediateContext(&g_ctx);
  void** vt = g_ctx ? *reinterpret_cast<void***>(g_ctx) : nullptr;
  if (!vt) { dev->Release(); g_gave_up = true; return; }
  g_orig_om = reinterpret_cast<OMSetFn>(vt[SLOT_OM_SET_RT]);
  g_orig_draw = reinterpret_cast<DrawFn>(vt[SLOT_DRAW]);
  g_orig_draw_idx = reinterpret_cast<DrawIdxFn>(vt[SLOT_DRAW_IDX]);
  if (!write_slot(vt, SLOT_OM_SET_RT, reinterpret_cast<void*>(&h_om))) {
    dev->Release();
    g_gave_up = true;
    log_line("look", "the context's table could not be written: off");
    return;
  }
  if (!write_slot(vt, SLOT_DRAW, reinterpret_cast<void*>(&h_draw)) || !write_slot(vt, SLOT_DRAW_IDX, reinterpret_cast<void*>(&h_draw_idx)))
    log_line("look", "Draw could not be wrapped: the sun and the camera stay unknown (no atmosphere, TAA / motion blur without the camera's move)");
  g_orig_draw_ii = reinterpret_cast<DrawIdxInstFn>(vt[SLOT_DRAW_IDX_INST]);
  g_orig_ps_set = reinterpret_cast<PSSetFn>(vt[SLOT_PS_SET]);
  if (!write_slot(vt, SLOT_DRAW_IDX_INST, reinterpret_cast<void*>(&h_draw_ii)) || !write_slot(vt, SLOT_PS_SET, reinterpret_cast<void*>(&h_ps_set)))
    log_line("look", "PSSetShader could not be wrapped: nothing is drawn on the glass");
  g_orig_ps_srv = reinterpret_cast<PSSrvFn>(vt[SLOT_PS_SRV]);
  if (!write_slot(vt, SLOT_PS_SRV, reinterpret_cast<void*>(&h_ps_srv))) { g_orig_ps_srv = nullptr; log_line("look", "PSSetShaderResources could not be wrapped: a window may miss a frame"); }
  {                                                  // the device's table (read-only memory): CreatePixelShader
    void** dvt = *reinterpret_cast<void***>(dev);
    g_orig_create_ps = reinterpret_cast<CreatePSFn>(dvt[SLOT_CREATE_PS]);
    if (!write_slot(dvt, SLOT_CREATE_PS, reinterpret_cast<void*>(&h_create_ps))) log_line("look", "CreatePixelShader could not be wrapped: the glass is not recognised");
  }
  ao::set_device(dev);
  dev->Release();
  g_hooked = true;
  log_line("look", "in the game's frame");
}

// look.ini: "key = value" lines, '#' or ';' comments, [sections] ignored
FILETIME g_ini_time{};
void read_ini(bool force) {
  const std::string path = g_dir + "\\look.ini";
  WIN32_FILE_ATTRIBUTE_DATA a{};
  if (!GetFileAttributesExA(path.c_str(), GetFileExInfoStandard, &a)) return;
  if (!force && CompareFileTime(&a.ftLastWriteTime, &g_ini_time) == 0) return;
  g_ini_time = a.ftLastWriteTime;
  std::ifstream in(path);
  std::string line, set = "set";
  bool enabled = true;
  while (std::getline(in, line)) {
    const size_t c = line.find_first_of("#;");
    if (c != std::string::npos) line.resize(c);
    const size_t eq = line.find('=');
    if (eq == std::string::npos) continue;
    auto trim = [](std::string s) {
      const size_t x = s.find_first_not_of(" \t\r");
      if (x == std::string::npos) return std::string();
      return s.substr(x, s.find_last_not_of(" \t\r") - x + 1);
    };
    const std::string k = trim(line.substr(0, eq)), v = trim(line.substr(eq + 1));
    if (k == "enabled") enabled = std::atoi(v.c_str()) != 0;
    else if (!k.empty() && !v.empty()) set += " " + k + "=" + v;
  }
  ao::handle(set);
  ao::handle(enabled ? "on" : "off");
}

bool g_key_down[5] = {};
bool edge(int i, int vk) {
  const bool d = (GetAsyncKeyState(vk) & 0x8000) != 0;
  const bool hit = d && !g_key_down[i];
  g_key_down[i] = d;
  return hit;
}
bool foreground_is_game() {
  DWORD pid = 0;
  GetWindowThreadProcessId(GetForegroundWindow(), &pid);
  return pid == GetCurrentProcessId();
}

// The context's table can change under us (a new table, or our entry written over): every frame ours goes back, but only
// over d3d11.dll's own function. A hook of another mod stays in front of it (ours behind it would call it back: a ring).
bool in_d3d11(void* p) {
  static uintptr_t lo = 0, hi = 0;
  if (!lo) {
    HMODULE m = GetModuleHandleA("d3d11.dll");
    if (!m) return false;
    const auto* dos = reinterpret_cast<const IMAGE_DOS_HEADER*>(m);
    const auto* nt = reinterpret_cast<const IMAGE_NT_HEADERS*>(reinterpret_cast<const uint8_t*>(m) + dos->e_lfanew);
    lo = reinterpret_cast<uintptr_t>(m);
    hi = lo + nt->OptionalHeader.SizeOfImage;
  }
  const uintptr_t a = reinterpret_cast<uintptr_t>(p);
  return a >= lo && a < hi;
}
void keep_hook() {
  static void** last_vt = nullptr;
  static int logs = 0;
  static bool told_foreign = false;
  void** vt = *reinterpret_cast<void***>(g_ctx);
  if (vt != last_vt) {
    if (last_vt && logs < 8) { ++logs; log_line("look", "the context has a new method table"); }
    last_vt = vt;
  }
  rewrap(g_ctx, SLOT_DRAW, reinterpret_cast<void*>(&h_draw), g_orig_draw);
  rewrap(g_ctx, SLOT_DRAW_IDX, reinterpret_cast<void*>(&h_draw_idx), g_orig_draw_idx);
  void* cur = vt[SLOT_OM_SET_RT];
  if (cur == reinterpret_cast<void*>(&h_om)) return;
  if (!in_d3d11(cur)) {
    if (!told_foreign) { told_foreign = true; log_line("look", "another mod's hook holds OMSetRenderTargets: we stay out of the way"); }
    return;
  }
  g_orig_om = reinterpret_cast<OMSetFn>(cur);
  if (write_slot(vt, SLOT_OM_SET_RT, reinterpret_cast<void*>(&h_om)) && logs < 8) { ++logs; log_line("look", "our hook put back"); }
}

// SPF's camera position and the truck's lights, for the camera's move and the flash's gate
unsigned long g_frame = 0;
void feed_tick() {
  ao::Feed f;
  if (g_cam && g_cam->Cam_GetCameraWorldCoordinates) {
    float x = 0, y = 0, z = 0;
    f.cam = g_cam->Cam_GetCameraWorldCoordinates(&x, &y, &z);
    f.pos[0] = x; f.pos[1] = y; f.pos[2] = z;
    SPF_CameraType t = SPF_CAMERA_BEHIND;
    if (g_cam->Cam_GetCurrentCamera && g_cam->Cam_GetCurrentCamera(&t)) f.interior = t == SPF_CAMERA_INTERIOR || t == SPF_CAMERA_WINDOW;
    float yaw = 0, pitch = 0;
    if (f.interior && g_cam->Cam_GetInteriorHeadRot && g_cam->Cam_GetInteriorHeadRot(&yaw, &pitch)) {
      f.head = true; f.head_yaw = yaw; f.head_pitch = pitch;
      static int told = 0;                         // the units, for the first test
      if ((std::fabs(yaw) > 0.3f || std::fabs(pitch) > 0.3f) && told < 3) { ++told; log_line("look", "head turn from SPF: yaw " + std::to_string(yaw) + ", pitch " + std::to_string(pitch)); }
    }
  }
  if (g_tel && !g_tel_h && g_tel->Tel_GetContext) g_tel_h = g_tel->Tel_GetContext(PLUGIN_NAME);
  if (g_tel && g_tel_h && g_tel->Tel_GetTruckData) {
    SPF_TruckData d{};
    g_tel->Tel_GetTruckData(g_tel_h, &d, sizeof d);
    f.tel = true; f.high_beam = d.light_high_beam; f.speed = std::fabs(d.speed);
    f.engine_on = d.engine_enabled || d.engine_rpm > 200;
    f.truck = true; f.heading = d.world_placement.orientation.heading;
    f.truck_pos[0] = d.world_placement.position.x; f.truck_pos[1] = d.world_placement.position.y; f.truck_pos[2] = d.world_placement.position.z;
    static bool volvo = false; static unsigned long asked = 0;
    if (g_tel->Tel_GetTruckConstants && g_frame - asked > 600) {   // the brand, now and then (a truck change)
      asked = g_frame;
      SPF_TruckConstants tc{}; g_tel->Tel_GetTruckConstants(g_tel_h, &tc, sizeof tc);
      volvo = std::strncmp(tc.brand_id, "volvo", 5) == 0;
    }
    f.heated_glass = volvo;   // the flag alone stayed off with a running engine (sandbox) f.wipers = d.wipers; f.water_c = d.water_temperature;
    if (g_tel->Tel_GetCommonData) { SPF_CommonData cd{}; g_tel->Tel_GetCommonData(g_tel_h, &cd, sizeof cd); f.game_min = cd.game_time; }
    if (g_tel->Tel_GetGameState) { SPF_GameState gs{}; g_tel->Tel_GetGameState(g_tel_h, &gs, sizeof gs); f.paused = gs.paused; }
  }
  ao::set_feed(f);
  ao::Params p;
  { std::lock_guard<std::mutex> lk(ao::g_mu); p = ao::g_p; }
  ao::glass_tick(f, p, g_dir, g_frame);
  if (p.flash_on) ao::traffic_tick(f, ao::now_s());
}

// which module holds an entry of the context's table
int g_frame_log_left = 40;
std::string owner(void* p) {
  HMODULE m = nullptr;
  char name[MAX_PATH] = "?";
  if (GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, reinterpret_cast<LPCSTR>(p), &m) && m) {
    GetModuleFileNameA(m, name, MAX_PATH);
    const char* s = std::strrchr(name, '\\');
    if (s) return s + 1;
  }
  return name;
}
void log_table() {
  void** vt = *reinterpret_cast<void***>(g_ctx);
  static const struct { int slot; const char* name; } E[] = {{8, "PSSetSRV"}, {9, "PSSetShader"}, {13, "Draw"}, {12, "DrawIndexed"}, {16, "PSSetCB"}, {33, "OMSetRT"}, {34, "OMSetRTUAV"}};
  std::string s = "table " + std::to_string(reinterpret_cast<uintptr_t>(vt)) + ":";
  for (const auto& e : E) s += std::string(" ") + e.name + "=" + owner(vt[e.slot]);
  static std::string last;
  if (s != last && g_frame_log_left > 0) { --g_frame_log_left; last = s; log_line("look", s); }
}

void OnUpdate() {
  try_hook();
  if (g_hooked) { log_table(); keep_hook(); feed_tick(); }
  ++g_frame;
  if (g_frame % 120 == 0) read_ini(false);
  if (g_frame % 36000 == 0) ao::handle("status");    // about every ten minutes at 60 fps
  if (ao::g_rframe > 600) ao::glass_census_report();
  if (g_frame == 300 || g_frame == 1800 || g_frame == 7200) {
    log_line("look", "frame " + std::to_string(g_frame) + ": target changes " + std::to_string(g_om_calls.load()) + ", with two targets " + std::to_string(g_om_two.load()) +
                     ", on another context " + std::to_string(g_om_other.load()));
    ao::handle("status");
  }
  if (!foreground_is_game() || !(GetAsyncKeyState(VK_CONTROL) & 0x8000) || !(GetAsyncKeyState(VK_MENU) & 0x8000)) {
    g_key_down[0] = g_key_down[1] = g_key_down[2] = g_key_down[3] = g_key_down[4] = false;
    return;
  }
  if (edge(3, VK_END)) ao::handle("flash");
  if (edge(4, VK_HOME)) ao::toggle_defrost();
  if (edge(0, VK_INSERT)) ao::handle(ao::g_on ? "off" : "on");
  if (edge(1, VK_PRIOR)) {
    bool split;
    { std::lock_guard<std::mutex> lk(ao::g_mu); split = ao::g_p.split != 0; }
    ao::handle(split ? "set split=0" : "set split=1");
  }
  if (edge(2, VK_NEXT)) ao::handle("status");
}

void OnLoad(const SPF_Load_API*) {
  char path[MAX_PATH] = {};
  HMODULE self = nullptr;
  GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, reinterpret_cast<LPCSTR>(&log_line), &self);
  GetModuleFileNameA(self, path, MAX_PATH);
  g_dir = path;
  g_dir.resize(g_dir.find_last_of("\\/"));
  #ifdef LOOK_IMPL
  g_log = _fsopen((g_dir + "\\TruckerLifeLook.log").c_str(), "ab", _SH_DENYNO);   // reloaded live: one log
#else
  g_log = _fsopen((g_dir + "\\TruckerLifeLook.log").c_str(), "wb", _SH_DENYNO);
#endif   // readable while the game runs
  log_line("look", std::string("loaded, version ") + VERSION);
  {   // a proxy beside the game (ReShade, another graphics mod) stands between the game and D3D11: our hook sees nothing
    char exe[MAX_PATH] = {};
    GetModuleFileNameA(nullptr, exe, MAX_PATH);
    std::string bin = exe;
    bin.resize(bin.find_last_of("\\/"));
    for (const char* f : {"dxgi.dll", "d3d11.dll"})
      if (GetFileAttributesA((bin + "\\" + f).c_str()) != INVALID_FILE_ATTRIBUTES)
        log_line("look", std::string("WARNING: ") + f + " is in the game's folder (ReShade or another graphics mod): move it out, or our passes will not run");
  }
  read_ini(true);
}
void OnActivated(const SPF_Core_API* core) {
  if (!core) return;
  g_cam = core->camera;
  g_tel = core->telemetry;
  log_line("look", std::string("SPF camera ") + (g_cam ? "yes" : "no") + ", telemetry " + (g_tel ? "yes" : "no"));
}
void OnRegisterUI(SPF_UI_API* ui) { g_ui = ui; }
void OnUnload() {
  ao::g_on = false;
  ao::handle("status");
  if (g_hooked && g_ctx) {
    void** vt = *reinterpret_cast<void***>(g_ctx);
    if (vt && vt[SLOT_OM_SET_RT] == reinterpret_cast<void*>(&h_om)) write_slot(vt, SLOT_OM_SET_RT, reinterpret_cast<void*>(g_orig_om));
    if (vt && vt[SLOT_DRAW] == reinterpret_cast<void*>(&h_draw)) write_slot(vt, SLOT_DRAW, reinterpret_cast<void*>(g_orig_draw));
    if (vt && vt[SLOT_DRAW_IDX] == reinterpret_cast<void*>(&h_draw_idx)) write_slot(vt, SLOT_DRAW_IDX, reinterpret_cast<void*>(g_orig_draw_idx));
    if (vt && vt[SLOT_DRAW_IDX_INST] == reinterpret_cast<void*>(&h_draw_ii)) write_slot(vt, SLOT_DRAW_IDX_INST, reinterpret_cast<void*>(g_orig_draw_ii));
    if (vt && vt[SLOT_PS_SET] == reinterpret_cast<void*>(&h_ps_set)) write_slot(vt, SLOT_PS_SET, reinterpret_cast<void*>(g_orig_ps_set));
    if (vt && g_orig_ps_srv && vt[SLOT_PS_SRV] == reinterpret_cast<void*>(&h_ps_srv)) write_slot(vt, SLOT_PS_SRV, reinterpret_cast<void*>(g_orig_ps_srv));
    if (ao::g_gpu.dev) {
      void** dvt = *reinterpret_cast<void***>(ao::g_gpu.dev);
      if (dvt[SLOT_CREATE_PS] == reinterpret_cast<void*>(&h_create_ps)) write_slot(dvt, SLOT_CREATE_PS, reinterpret_cast<void*>(g_orig_create_ps));
    }
    for (int i = 0; i < 200 && g_in_hook.load() > 0; ++i) Sleep(5);   // a draw still inside one of ours: let it leave
    ao::release_gpu();
    if (g_ctx) { g_ctx->Release(); g_ctx = nullptr; }
    g_hooked = false;
  }
  log_line("look", "unloaded");
  std::lock_guard<std::mutex> lk(g_log_mu);
  if (g_log) { std::fclose(g_log); g_log = nullptr; }
}

void BuildManifest(SPF_Manifest_Builder_Handle* h, const SPF_Manifest_Builder_API* api) {
  if (!h || !api) return;
  api->Info_SetName(h, PLUGIN_NAME);
  api->Info_SetVersion(h, VERSION);
  api->Info_SetMinFrameworkVersion(h, "1.2.5");
  api->Info_SetAuthor(h, "ATS Trucker Life");
  api->Info_SetDescriptionLiteral(h, "Trucker Life Look - ambient occlusion, light in the air, TAA, motion blur and colour, drawn in the game's own frame.");
  api->Defaults_SetLogging(h, "info", false);
}

}  // namespace

#ifdef LOOK_IMPL
// built as look_impl.dll for the dev loader (look_loader.cpp): the same plugin, reloaded while the game runs
extern "C" __declspec(dllexport) bool LookImpl_Get(SPF_Plugin_Exports* out) {
  if (!out) return false;
  out->OnLoad = OnLoad; out->OnUnload = OnUnload; out->OnUpdate = OnUpdate; out->OnRegisterUI = OnRegisterUI; out->OnActivated = OnActivated;
  return true;
}
#else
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
  out->OnUpdate = OnUpdate;
  out->OnRegisterUI = OnRegisterUI;
  out->OnSettingChanged = nullptr;
  out->OnActivated = OnActivated;
  out->OnGameWorldReady = nullptr;
  out->OnLanguageChanged = nullptr;
  out->OnWorldUnloaded = nullptr;
  return true;
}
}
#endif
