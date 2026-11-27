// 0.8.83 (F4, "the live climate"): the game's sun pass carries the climate's light in its constants - the sky ambient
// (def_light_ambient_environment @96), the sun (def_light_diffuse @112), the ambient's directional effect strength
// (@32) and a second directional light the engine keeps for the aurora (@64 direction, @80 colour), all in the 1280 B
// region of the constant ring the engine binds at b0 for "def.apply.light.sun.*" (read from its compiled shader:
// R90 diffuse_lighting = diffuse * saturate(N.L) * shadow + ambient * hemisphere + aurora * saturate(N.-dir)).
// We do not touch any climate file: when the sun's draw is about to go, its b0 is swapped for OUR buffer - the game's
// own bytes of this frame (a GPU copy, so the eye-space direction and planes are current) with those fields scaled by
// the app's dials (a GPU copy of a small patch we computed on the CPU from the previous frame's values: the light
// changes slowly, the camera does not). Any weather mod stays underneath; off = the game's own buffer again, nothing
// to restore. The sun's shader is learnt by shape: the first pixel shader bound while two RGBA16F targets of one size
// are set with a depth view, reading attributes_0 (t12, RGBA16F) and attributes_3 (t15, R16G16B16A16_UINT).
#ifndef LIVE_LIGHT_HPP
#define LIVE_LIGHT_HPP
#include <d3d11_1.h>
#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <sstream>
#include <string>

namespace light {

struct Dials {
  float ambient = 1.0f, ambient_rgb[3] = {1, 1, 1};   // the sky ambient, overall x per channel
  float sun = 1.0f, sun_rgb[3] = {1, 1, 1};           // the sun's diffuse
  float amb_dir = 1.0f;                               // the ambient's directional effect strength (x)
  float fill = 0.0f, fill_rgb[3] = {0.60f, 0.75f, 1.0f};   // a top fill light (the aurora slot): fill x fill_rgb x ambient
};
std::mutex g_mu;
Dials g_d;
std::atomic<bool> g_on{false};
std::atomic<bool> g_dirty{true};
std::atomic<long> g_subs{0};
std::atomic<int> g_logs{0};

// the learner (render thread)
void* g_sun_ps = nullptr;
void* g_last_ps = nullptr;
D3D11_TEXTURE2D_DESC g_t12{}, g_t15{};
bool g_t12_ok = false, g_t15_ok = false;
thread_local bool t_inside = false;

// the game's values, as read back (a frame late): the first 32 floats of the region
float g_game[32] = {};
bool g_game_ok = false;
std::atomic<bool> g_have_game{false};

constexpr UINT REGION = 1280;                         // the sun pass's bound range (80 constants)
constexpr UINT PATCH_A_OFF = 32, PATCH_A_LEN = 16;    // directional effect strength (+ 12 B the shader never reads)
constexpr UINT PATCH_B_OFF = 64, PATCH_B_LEN = 64;    // aurora direction, aurora colour, ambient, diffuse (+ gobo count kept)

struct Gpu {
  ID3D11Device* dev = nullptr;
  ID3D11Buffer* cb = nullptr;                         // ours, DEFAULT, 1280 B, the constant buffer the sun draw gets
  ID3D11Buffer* patch = nullptr;                      // DEFAULT, 80 B, no bind: the fields we change, copied in
  ID3D11Buffer* st[2] = {};                           // staging, 1280 B: the game's bytes read back a frame later
  int st_i = 0;
  bool st_pending[2] = {false, false};
  bool partial_ok = false;                            // the runtime copies into a part of a constant buffer
  bool ready = false, failed = false;
} g_gpu;

template <class T> void rel(T*& p) { if (p) { p->Release(); p = nullptr; } }

void set_device(ID3D11Device* dev) {
  if (!dev || g_gpu.dev == dev) return;
  if (g_gpu.dev) g_gpu.dev->Release();
  g_gpu.dev = dev;
  dev->AddRef();
}

bool make() {
  if (g_gpu.ready) return true;
  if (g_gpu.failed || !g_gpu.dev) return false;
  g_gpu.failed = true;
  D3D11_BUFFER_DESC bd{};
  bd.ByteWidth = REGION; bd.Usage = D3D11_USAGE_DEFAULT; bd.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
  if (FAILED(g_gpu.dev->CreateBuffer(&bd, nullptr, &g_gpu.cb))) return false;
  D3D11_BUFFER_DESC pd{};
  pd.ByteWidth = PATCH_A_LEN + PATCH_B_LEN; pd.Usage = D3D11_USAGE_DEFAULT; pd.BindFlags = 0;
  if (FAILED(g_gpu.dev->CreateBuffer(&pd, nullptr, &g_gpu.patch))) { rel(g_gpu.cb); return false; }
  D3D11_BUFFER_DESC sd{};
  sd.ByteWidth = REGION; sd.Usage = D3D11_USAGE_STAGING; sd.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
  for (auto& s : g_gpu.st)
    if (FAILED(g_gpu.dev->CreateBuffer(&sd, nullptr, &s))) { rel(g_gpu.cb); rel(g_gpu.patch); rel(g_gpu.st[0]); rel(g_gpu.st[1]); return false; }
  D3D11_FEATURE_DATA_D3D11_OPTIONS opt{};
  if (SUCCEEDED(g_gpu.dev->CheckFeatureSupport(D3D11_FEATURE_D3D11_OPTIONS, &opt, sizeof opt)))
    g_gpu.partial_ok = opt.ConstantBufferPartialUpdate != FALSE;
  g_gpu.ready = true;
  g_gpu.failed = false;
  log_line("light", std::string("live light objects made (partial constant-buffer copies: ") + (g_gpu.partial_ok ? "yes)" : "NO - the direction will be a frame late)"));
  return true;
}

void release() {
  rel(g_gpu.cb); rel(g_gpu.patch); rel(g_gpu.st[0]); rel(g_gpu.st[1]); rel(g_gpu.dev);
  g_gpu.ready = false;
  g_gpu.st_pending[0] = g_gpu.st_pending[1] = false;
  g_game_ok = false;
  g_have_game = false;
}

inline bool rgba16f(DXGI_FORMAT f) { return f == DXGI_FORMAT_R16G16B16A16_FLOAT; }
bool tex2d_desc(ID3D11View* v, D3D11_TEXTURE2D_DESC& out) {
  if (!v) return false;
  ID3D11Resource* r = nullptr;
  v->GetResource(&r);
  if (!r) return false;
  D3D11_RESOURCE_DIMENSION dim{};
  r->GetType(&dim);
  bool ok = false;
  if (dim == D3D11_RESOURCE_DIMENSION_TEXTURE2D) {
    ID3D11Texture2D* t = nullptr;
    if (SUCCEEDED(r->QueryInterface(__uuidof(ID3D11Texture2D), reinterpret_cast<void**>(&t))) && t) { t->GetDesc(&out); t->Release(); ok = true; }
  }
  r->Release();
  return ok;
}

// the patch from the game's last values x the dials (CPU, 80 B): [0,16) strength; [16,80) aurora dir, aurora colour,
// ambient, diffuse
void build_patch(float out[20]) {
  Dials d;
  { std::lock_guard<std::mutex> lk(g_mu); d = g_d; }
  const float* g = g_game;
  std::memset(out, 0, 80);
  out[0] = g[8] == -1.0f ? -1.0f : g[8] * d.amb_dir;                   // @32: -1 is the engine's "no directional effect"
  const float* plane = g + 4;                                           // @16 world plane (eye space), xyz = up
  const float* amb = g + 24;                                            // @96
  const float* dif = g + 28;                                            // @112
  if (d.fill > 0.0f) {
    out[4] = -plane[0]; out[5] = -plane[1]; out[6] = -plane[2]; out[7] = 0;   // the light comes from above (the shader uses -dir)
    for (int i = 0; i < 3; ++i) out[8 + i] = d.fill * d.fill_rgb[i] * amb[i];
    out[11] = 1.0f;
  }                                                                     // else zeros: |dir|^2 <= 0.1 switches it off in the shader
  for (int i = 0; i < 3; ++i) out[12 + i] = amb[i] * d.ambient * d.ambient_rgb[i];
  out[15] = amb[3];
  for (int i = 0; i < 3; ++i) out[16 + i] = dif[i] * d.sun * d.sun_rgb[i];
  std::memcpy(&out[19], &g[31], 4);                                     // @124 the gobo count, bits kept as they are
}

// the sun's b0 is bound (the game's buffer, its region): ours in its place for this draw
void substitute(ID3D11DeviceContext* c, ID3D11Buffer* game, UINT first, UINT num) {
  if (!make() || !game) return;
  D3D11_BUFFER_DESC gd{};
  game->GetDesc(&gd);
  const UINT off = first * 16;
  UINT bytes = num ? num * 16 : (gd.ByteWidth > off ? gd.ByteWidth - off : 0);
  if (bytes > REGION) bytes = REGION;
  if (bytes < PATCH_B_OFF + PATCH_B_LEN || off + bytes > gd.ByteWidth) return;   // not the shape we know
  D3D11_BOX box{off, 0, 0, off + bytes, 1, 1};
  // the game's bytes of this frame into ours (whole buffer when the region is whole: no partial rule involved)
  if (bytes == REGION) c->CopySubresourceRegion(g_gpu.cb, 0, 0, 0, 0, game, 0, &box);
  else if (g_gpu.partial_ok) c->CopySubresourceRegion(g_gpu.cb, 0, 0, 0, 0, game, 0, &box);
  else return;
  // the read-back ring: copy now, read the one copied last time
  const int i = g_gpu.st_i;
  c->CopySubresourceRegion(g_gpu.st[i], 0, 0, 0, 0, game, 0, &box);
  g_gpu.st_pending[i] = true;
  const int j = i ^ 1;
  if (g_gpu.st_pending[j]) {
    D3D11_MAPPED_SUBRESOURCE m{};
    if (SUCCEEDED(c->Map(g_gpu.st[j], 0, D3D11_MAP_READ, D3D11_MAP_FLAG_DO_NOT_WAIT, &m)) && m.pData) {
      std::memcpy(g_game, m.pData, sizeof g_game);
      c->Unmap(g_gpu.st[j], 0);
      g_gpu.st_pending[j] = false;
      g_game_ok = true;
      g_have_game = true;
    }
  }
  g_gpu.st_i = j;
  if (g_game_ok) {
    float p[20];
    build_patch(p);
    c->UpdateSubresource(g_gpu.patch, 0, nullptr, p, 0, 0);
    if (g_gpu.partial_ok) {
      D3D11_BOX a{0, 0, 0, PATCH_A_LEN, 1, 1};
      D3D11_BOX b{PATCH_A_LEN, 0, 0, PATCH_A_LEN + PATCH_B_LEN, 1, 1};
      c->CopySubresourceRegion(g_gpu.cb, 0, PATCH_A_OFF, 0, 0, g_gpu.patch, 0, &a);
      c->CopySubresourceRegion(g_gpu.cb, 0, PATCH_B_OFF, 0, 0, g_gpu.patch, 0, &b);
    } else {                                                            // no partial copies: last frame's bytes, patched on the CPU
      static float whole[REGION / 4];
      D3D11_MAPPED_SUBRESOURCE m{};
      // (the staging just read is unmapped; a second read of the same bytes is cheap and keeps the code one-path)
      if (SUCCEEDED(c->Map(g_gpu.st[i ^ 1], 0, D3D11_MAP_READ, D3D11_MAP_FLAG_DO_NOT_WAIT, &m)) && m.pData) {
        std::memcpy(whole, m.pData, REGION);
        c->Unmap(g_gpu.st[i ^ 1], 0);
        std::memcpy(whole + PATCH_A_OFF / 4, p, PATCH_A_LEN);
        std::memcpy(whole + PATCH_B_OFF / 4, p + PATCH_A_LEN / 4, PATCH_B_LEN);
        c->UpdateSubresource(g_gpu.cb, 0, nullptr, whole, 0, 0);
      }
    }
  }
  const long n = ++g_subs;
  if (n <= 3 && g_game_ok) {
    char b[300];
    std::snprintf(b, sizeof b, "the sun's constants swapped (#%ld): game ambient %.3f %.3f %.3f, sun %.3f %.3f %.3f, dir strength %.2f, region %u B @%u",
                  n, g_game[24], g_game[25], g_game[26], g_game[28], g_game[29], g_game[30], g_game[8], bytes, off);
    log_line("light", b);
  }
}

// a bind of b0 while the sun's shader is the one bound: tell the wrapper to hand the draw OUR buffer
// (returns true and fills `ours`; the wrapper substitutes slot 0 of what it passes to the runtime)
bool on_cb(ID3D11DeviceContext* c, UINT start, UINT n, ID3D11Buffer* const* bufs, const UINT* firsts, const UINT* nums, ID3D11Buffer*& ours, UINT& ours_num) {
  if (t_inside || !bufs || start != 0 || n == 0 || !g_on.load(std::memory_order_relaxed)) return false;
  if (!g_sun_ps || g_last_ps != g_sun_ps) return false;
  ID3D11Buffer* b = bufs[0];
  if (!b || b == g_gpu.cb) return false;
  t_inside = true;
  substitute(c, b, firsts ? firsts[0] : 0, nums ? nums[0] : 0);
  t_inside = false;
  if (!g_gpu.ready) return false;
  ours = g_gpu.cb;
  ours_num = REGION / 16;
  return true;
}

// the shader bound before the buffer: the buffer already there is swapped now
void swap_bound(ID3D11DeviceContext* c) {
  ID3D11DeviceContext1* c1 = nullptr;
  c->QueryInterface(__uuidof(ID3D11DeviceContext1), reinterpret_cast<void**>(&c1));
  ID3D11Buffer* b = nullptr; UINT first = 0, num = 0;
  if (c1) c1->PSGetConstantBuffers1(0, 1, &b, &first, &num); else c->PSGetConstantBuffers(0, 1, &b);
  if (b && b != g_gpu.cb) {
    t_inside = true;
    substitute(c, b, first, num);
    t_inside = false;
    if (g_gpu.ready) {                                                // ours, whole, with the 11.1 call like the game's own binds
      ID3D11Buffer* o[1] = {g_gpu.cb};
      const UINT f0 = 0, n0 = REGION / 16;
      if (c1) c1->PSSetConstantBuffers1(0, 1, o, &f0, &n0); else c->PSSetConstantBuffers(0, 1, o);
    }
  }
  rel(b); rel(c1);
}

void on_srv(ID3D11DeviceContext*, UINT start, UINT n, ID3D11ShaderResourceView* const* v) {
  if (t_inside || !v) return;
  for (UINT i = 0; i < n; ++i) {
    const UINT slot = start + i;
    if (slot == 12) g_t12_ok = tex2d_desc(v[i], g_t12);
    else if (slot == 15) g_t15_ok = tex2d_desc(v[i], g_t15);
  }
}
void on_ps(ID3D11DeviceContext* c, ID3D11PixelShader* ps) {
  if (t_inside) return;
  g_last_ps = ps;
  if (ps && ps == g_sun_ps && g_on.load(std::memory_order_relaxed)) swap_bound(c);
}
void on_rt(ID3D11DeviceContext* c, UINT n, ID3D11RenderTargetView* const* v, ID3D11DepthStencilView* d) {
  if (t_inside || n != 2 || !v || !v[0] || !v[1] || !d) return;
  D3D11_TEXTURE2D_DESC a{}, b{};
  if (!tex2d_desc(v[0], a) || !tex2d_desc(v[1], b)) return;
  if (!rgba16f(a.Format) || !rgba16f(b.Format) || a.Width != b.Width || a.Height != b.Height) return;
  if (!g_sun_ps) {
    if (!g_last_ps || !g_t15_ok || g_t15.Format != DXGI_FORMAT_R16G16B16A16_UINT || !g_t12_ok || !rgba16f(g_t12.Format)) return;
    g_sun_ps = g_last_ps;
    char buf[200];
    std::snprintf(buf, sizeof buf, "the sun's pixel shader learnt by shape: %p (two RGBA16F targets %ux%u + depth, attributes_0/3 bound)", g_sun_ps, a.Width, a.Height);
    log_line("light", buf);
  }
  if (g_last_ps == g_sun_ps && g_on.load(std::memory_order_relaxed)) swap_bound(c);
}

void handle(const std::string& a) {
  std::istringstream in(a);
  std::string verb;
  in >> verb;
  if (verb == "on" || verb == "off") {
    if (verb == "on" && !writes_allowed()) { log_line("light", "stays off in multiplayer"); return; }
    g_on = verb == "on";
    log_line("light", std::string("live light ") + (g_on ? "ON" : "off"));
    return;
  }
  std::lock_guard<std::mutex> lk(g_mu);
  if (verb == "set") {
    std::string kv;
    while (in >> kv) {
      const size_t eq = kv.find('=');
      if (eq == std::string::npos) continue;
      const std::string k = kv.substr(0, eq), val = kv.substr(eq + 1);
      auto f = [&](float& dst, float lo, float hi) { dst = (std::max)(lo, (std::min)(hi, (float)std::atof(val.c_str()))); };
      auto rgb = [&](float* dst) { float r = 1, g = 1, b = 1; std::sscanf(val.c_str(), "%f,%f,%f", &r, &g, &b); dst[0] = r; dst[1] = g; dst[2] = b; };
      if (k == "ambient") f(g_d.ambient, 0, 4); else if (k == "sun") f(g_d.sun, 0, 4); else if (k == "amb_dir") f(g_d.amb_dir, 0, 4);
      else if (k == "fill") f(g_d.fill, 0, 2); else if (k == "ambient_rgb") rgb(g_d.ambient_rgb); else if (k == "sun_rgb") rgb(g_d.sun_rgb);
      else if (k == "fill_rgb") rgb(g_d.fill_rgb);
    }
    g_dirty = true;
    char b[240];
    std::snprintf(b, sizeof b, "dials: ambient %.2f (%.2f %.2f %.2f) sun %.2f (%.2f %.2f %.2f) amb_dir %.2f fill %.2f (%.2f %.2f %.2f)",
                  g_d.ambient, g_d.ambient_rgb[0], g_d.ambient_rgb[1], g_d.ambient_rgb[2], g_d.sun, g_d.sun_rgb[0], g_d.sun_rgb[1], g_d.sun_rgb[2],
                  g_d.amb_dir, g_d.fill, g_d.fill_rgb[0], g_d.fill_rgb[1], g_d.fill_rgb[2]);
    log_line("light", b);
    return;
  }
  if (verb == "status") {
    char b[400];
    if (g_have_game)
      std::snprintf(b, sizeof b, "on=%d learnt=%s swaps=%ld partial=%s | game: ambient %.3f %.3f %.3f (w %.2f) sun %.3f %.3f %.3f dir-strength %.2f aurora |d|^2 %.2f",
                    g_on ? 1 : 0, g_sun_ps ? "yes" : "no", g_subs.load(), g_gpu.partial_ok ? "yes" : "no", g_game[24], g_game[25], g_game[26], g_game[27],
                    g_game[28], g_game[29], g_game[30], g_game[8], g_game[16] * g_game[16] + g_game[17] * g_game[17] + g_game[18] * g_game[18]);
    else
      std::snprintf(b, sizeof b, "on=%d learnt=%s swaps=%ld objects=%s | the game's values not read yet", g_on ? 1 : 0, g_sun_ps ? "yes" : "no",
                    g_subs.load(), g_gpu.ready ? "yes" : g_gpu.failed ? "FAILED" : "not yet");
    log_line("light", b);
  }
}

}  // namespace light
#endif
