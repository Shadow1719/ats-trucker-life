// 0.8.84 (F4, step 2 - "the live tonemap"): the game's tonemap pass carries the climate's exposure and its whole curve
// in its constants. In the variant ATS binds with the maintainer's settings (def.tonemap.drr - no colour correction, no motion
// blur, no DOF, no sun shafts; read from the in-world capture's constant dump D31 and the DXBC of def.tonemap.*), the
// 256 B region at b0 is: deferred_param0_data float4[3] @0, low_intensity_factors @64, low_intensity_color @80,
// tonemap_params float4[6] @96, drr_strength @192 (= r_drr_strength 8.0; the bytes after it are ring leftovers).
// Other variants keep tonemap_params @80 or @32, so the rows are found by their shape, never assumed.
// tonemap_params: [0].x = target_gray (multiplies the adapted scene: THE exposure), [0].y = the white point (the scene
// luminance that maps to 1), [0].z = W (the clip level), [0].w = the clip desaturation weight; rows [1..5] = the curve,
// three segments on x = log2(L), chosen by two thresholds:
//   Lout = 2^(a + m * 2^c * max(k * x + d, 0)^p)
//   low  (x <  th0): k [1].x  d [1].y  c [1].z  p [1].w  m [2].x  a [2].y
//   mid  (x <= th1): k [2].z  d [2].w  c [3].x  p [3].y  m [3].z  a [3].w   (m = the slope = the climate's contrast)
//   high           : k [4].x  d [4].y  c [4].z  p [4].w  m [5].x  a [5].y   (k -1, m -1, a 0: exactly 1 at the white point)
//   th0 = [5].z, th1 = [5].w;  k = +1 / +1 / -1 by construction - the signature we look for.
// Exposure live = [0].x x the dial (the adaptation loop never reads it: no feedback). Contrast live = the curve's input
// reparametrized around the pivot x0 = log2([0].x x exposure), where the adapted average of the picture lands:
//   x' = x0 + s (x - x0)  ->  k' = k s,  d' = d + k x0 (1 - s),  th' = x0 + (th - x0) / s
// on all three segments and both thresholds: the curve stays continuous, the pivot's output stays where it was, the
// toe and the shoulder move with the slope. The per-channel clip branch reads the same registers, so it stays
// consistent too. No saturation constant exists in this variant (the "col" variants carry colour_correction.w =
// saturation at @192 / @208 - not bound here): live saturation is our pass's job (render_pass.hpp).
// Mechanism as live_light.hpp: at the tonemap's bind (its shader learnt by shape in render_pass.hpp) its b0 is swapped
// for OUR buffer = the game's bytes of this frame (a GPU copy) with the 96 B of tonemap_params replaced by the patched
// rows (CPU, from the previous frame's read-back). Off = the game's own buffer again, nothing to restore.
#ifndef LIVE_TONE_HPP
#define LIVE_TONE_HPP
#include <d3d11_1.h>
#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <sstream>
#include <string>

namespace tone {

struct Dials {
  float exposure = 1.0f;   // x target_gray
  float contrast = 1.0f;   // the slope of the curve around the picture's middle grey
};
std::mutex g_mu;
Dials g_d;
std::atomic<bool> g_on{false};
std::atomic<long> g_subs{0};
std::atomic<int> g_layout_logs{0};
void* g_last_ps = nullptr;                      // render thread
thread_local bool t_inside = false;

constexpr UINT REGION = 256;                    // the tonemap's bound range (16 constants)
constexpr UINT ROWS = 24;                       // tonemap_params: 6 float4
constexpr UINT PATCH_LEN = ROWS * 4;            // 96 B
float g_game[REGION / 4] = {};                  // the game's region, as read back (a frame late)
bool g_game_ok = false;
std::atomic<bool> g_have_game{false};
int g_off = -1;                                 // byte offset of tonemap_params in the region, found by signature

struct Gpu {
  ID3D11Device* dev = nullptr;
  ID3D11Buffer* cb = nullptr;                   // ours, DEFAULT, 256 B: what the tonemap's draw gets at b0
  ID3D11Buffer* patch = nullptr;                // DEFAULT, 96 B, no bind: the rows we change, copied in
  ID3D11Buffer* st[2] = {};                     // staging, 256 B: the game's bytes read back a frame later
  int st_i = 0;
  bool st_pending[2] = {false, false};
  bool partial_ok = false;                      // the runtime copies into a part of a constant buffer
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
  pd.ByteWidth = PATCH_LEN; pd.Usage = D3D11_USAGE_DEFAULT; pd.BindFlags = 0;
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
  log_line("tone", std::string("live tonemap objects made (partial constant-buffer copies: ") + (g_gpu.partial_ok ? "yes)" : "no - whole CPU copies)"));
  return true;
}

void release() {
  rel(g_gpu.cb); rel(g_gpu.patch); rel(g_gpu.st[0]); rel(g_gpu.st[1]); rel(g_gpu.dev);
  g_gpu.ready = false;
  g_gpu.st_pending[0] = g_gpu.st_pending[1] = false;
  g_game_ok = false;
  g_have_game = false;
  g_off = -1;
}

// the rows' signature at a byte offset of the region: k = +1 (low), +1 (mid), -1 (high); m = -1 and a = 0 (high);
// th0 < th1; a target grey between 0.01 and 2 with the white point above it
bool rows_at(const float* f, UINT off) {
  if (off + PATCH_LEN > REGION) return false;
  const float* r = f + off / 4;
  auto is = [](float v, float want) { return std::fabs(v - want) < 1e-4f; };
  return is(r[4], 1.0f) && is(r[10], 1.0f) && is(r[16], -1.0f) && is(r[20], -1.0f) && is(r[21], 0.0f) &&
         r[22] < r[23] && r[0] > 0.01f && r[0] < 2.0f && r[1] > r[0];
}
int find_rows(const float* f) {
  static const UINT cand[] = {96, 80, 32, 0};
  for (UINT o : cand) if (rows_at(f, o)) return (int)o;
  return -1;
}

// the patch: the game's rows (last read-back) with the exposure and the contrast applied (CPU, 96 B)
void patch_rows(const float* r, float e, float s, float out[ROWS]) {
  std::memcpy(out, r, PATCH_LEN);
  out[0] = r[0] * e;
  const float x0 = std::log2((std::max)(r[0] * e, 1e-6f));           // the pivot: where the adapted average lands
  const int kd[3][2] = {{4, 5}, {10, 11}, {16, 17}};
  for (const auto& p : kd) {
    const float k = r[p[0]], d = r[p[1]];
    out[p[0]] = k * s;
    out[p[1]] = d + k * x0 * (1.0f - s);
  }
  out[22] = x0 + (r[22] - x0) / s;
  out[23] = x0 + (r[23] - x0) / s;
}
void build_patch(float out[ROWS]) {
  Dials d;
  { std::lock_guard<std::mutex> lk(g_mu); d = g_d; }
  patch_rows(g_game + g_off / 4, d.exposure, d.contrast, out);
}

// the tonemap's b0 is bound (the game's ring, its region): ours in its place for this draw
void substitute(ID3D11DeviceContext* c, ID3D11Buffer* game, UINT first, UINT num) {
  if (!make() || !game) return;
  D3D11_BUFFER_DESC gd{};
  game->GetDesc(&gd);
  const UINT off = first * 16;
  UINT bytes = num ? num * 16 : (gd.ByteWidth > off ? gd.ByteWidth - off : 0);
  if (bytes > REGION) bytes = REGION;
  if (bytes < 128 || off + bytes > gd.ByteWidth) return;             // not a shape we know
  D3D11_BOX box{off, 0, 0, off + bytes, 1, 1};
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
      if (g_off < 0 || !rows_at(g_game, (UINT)g_off)) {
        g_off = find_rows(g_game);
        if (g_off >= 0) {
          char b[200];
          std::snprintf(b, sizeof b, "the tonemap's rows found @%d: target_gray %.4f white %.2f slope %.3f thresholds %.2f / %.2f",
                        g_off, g_game[g_off / 4], g_game[g_off / 4 + 1], g_game[g_off / 4 + 14], g_game[g_off / 4 + 22], g_game[g_off / 4 + 23]);
          log_line("tone", b);
        } else if (g_layout_logs.fetch_add(1) < 2) {
          log_line("tone", "the tonemap's rows not found in its region (another variant?) - the game's bytes go through unchanged");
        }
      }
    }
  }
  g_gpu.st_i = j;
  if (g_game_ok && g_off >= 0 && (UINT)g_off + PATCH_LEN <= bytes) {
    float p[ROWS];
    build_patch(p);
    c->UpdateSubresource(g_gpu.patch, 0, nullptr, p, 0, 0);
    if (g_gpu.partial_ok) {
      D3D11_BOX pb{0, 0, 0, PATCH_LEN, 1, 1};
      c->CopySubresourceRegion(g_gpu.cb, 0, (UINT)g_off, 0, 0, g_gpu.patch, 0, &pb);
    } else {                                                          // no partial copies: last frame's bytes, patched on the CPU
      static float whole[REGION / 4];
      std::memcpy(whole, g_game, sizeof whole);
      std::memcpy(whole + g_off / 4, p, PATCH_LEN);
      c->UpdateSubresource(g_gpu.cb, 0, nullptr, whole, 0, 0);
    }
  }
  const long n = ++g_subs;
  if (n <= 3 && g_game_ok && g_off >= 0) {
    char b[200];
    std::snprintf(b, sizeof b, "the tonemap's constants swapped (#%ld): game target_gray %.4f -> %.4f, region %u B @%u", n,
                  g_game[g_off / 4], g_game[g_off / 4] * g_d.exposure, bytes, off);
    log_line("tone", b);
  }
}

// the tonemap's target is current: the sRGB8 render-scale target with an SRV bind (the back buffer has none), as the
// pass's learner tracks it at every OMSetRenderTargets. A swap happens only while that target is bound - never for a
// buffer the NEXT pass binds while the tonemap's shader is still the current one (after its draw the engine turns to
// the back buffer first)
bool target_is_tonemaps() {
  return post::g_rt0_ok && post::srgb8(post::g_rt0_desc.Format) && (post::g_rt0_desc.BindFlags & D3D11_BIND_SHADER_RESOURCE) != 0;
}

// a bind of b0 while the tonemap's shader is the one bound and its target is current: tell the wrapper to hand the
// draw OUR buffer
bool on_cb(ID3D11DeviceContext* c, UINT start, UINT n, ID3D11Buffer* const* bufs, const UINT* firsts, const UINT* nums,
           ID3D11Buffer*& ours, UINT& ours_num) {
  if (t_inside || !bufs || start != 0 || n == 0 || !g_on.load(std::memory_order_relaxed)) return false;
  if (!post::g_tonemap_ps || g_last_ps != post::g_tonemap_ps || !target_is_tonemaps()) return false;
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

// the shader bound after the buffer: the buffer already there is swapped now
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

void on_ps(ID3D11DeviceContext* c, ID3D11PixelShader* ps) {
  if (t_inside) return;
  g_last_ps = ps;
  if (ps && ps == post::g_tonemap_ps && g_on.load(std::memory_order_relaxed) && target_is_tonemaps()) swap_bound(c);
}
// the targets change (the tonemap's own is being set, or the learner has just learnt its shader): if the tonemap's
// shader is the one bound and its buffer is still the game's, swap now
void on_rt(ID3D11DeviceContext* c) {
  if (t_inside || !g_on.load(std::memory_order_relaxed)) return;
  if (!post::g_tonemap_ps || g_last_ps != post::g_tonemap_ps || !target_is_tonemaps()) return;   // post::on_rt ran first: the new target
  swap_bound(c);
}

void handle(const std::string& a) {
  std::istringstream in(a);
  std::string verb;
  in >> verb;
  if (verb == "on" || verb == "off") {
    if (verb == "on" && !writes_allowed()) { log_line("tone", "stays off in multiplayer"); return; }
    g_on = verb == "on";
    log_line("tone", std::string("live tonemap ") + (g_on ? "ON" : "off"));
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
      if (k == "exposure") f(g_d.exposure, 0.1f, 4.0f); else if (k == "contrast") f(g_d.contrast, 0.25f, 4.0f);
    }
    char b[120];
    std::snprintf(b, sizeof b, "dials: exposure %.2f contrast %.2f", g_d.exposure, g_d.contrast);
    log_line("tone", b);
    return;
  }
  if (verb == "status") {
    char b[400];
    if (g_have_game && g_off >= 0) {
      const float* r = g_game + g_off / 4;
      std::snprintf(b, sizeof b, "on=%d learnt=%s swaps=%ld rows@%d partial=%s | game: target_gray %.4f white %.2f slope %.3f thresholds %.2f / %.2f | dials exposure %.2f contrast %.2f",
                    g_on ? 1 : 0, post::g_tonemap_ps ? "yes" : "no", g_subs.load(), g_off, g_gpu.partial_ok ? "yes" : "no",
                    r[0], r[1], r[14], r[22], r[23], g_d.exposure, g_d.contrast);
    } else {
      std::snprintf(b, sizeof b, "on=%d learnt=%s swaps=%ld objects=%s | the game's rows not read yet%s", g_on ? 1 : 0,
                    post::g_tonemap_ps ? "yes" : "no", g_subs.load(), g_gpu.ready ? "yes" : g_gpu.failed ? "FAILED" : "not yet",
                    g_have_game ? " (region read, rows not recognized)" : "");
    }
    log_line("tone", b);
  }
}

}  // namespace tone
#endif
