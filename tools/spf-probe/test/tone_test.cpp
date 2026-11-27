// 0.8.84: live_tone.hpp on a real D3D11 device (WARP). The "game" draws like ATS's tonemap: an sRGB8 target at render
// scale <- (t0) the HDR scene RGBA16F + (t1) the bloom RGBA16F, b0 = a 256 B region of a ring buffer bound with offsets
// (PSSetConstantBuffers1) holding the constants of the in-world capture (dump D31: tonemap_params @96), and a pixel
// shader that writes target_gray x 2, the upper threshold and the mid slope to the target. Our live tonemap must ride
// on the pass's learner (the shader by shape), swap the buffer for the draw (both bind orders), apply the exposure to
// target_gray and the contrast to the curve's rows with the pivot's output and the curve's continuity kept, leave the
// other bytes alone, and stay away while off.
// Build: cl ... tone_test.cpp   Run: tone_test.exe -> TONE-TEST-OK
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <d3d11.h>
#include <d3d11_1.h>
#include <d3dcompiler.h>
#include <SPF/SPF_API/SPF_UI_API.h>
#include <SPF/SPF_API/SPF_Camera_API.h>
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <ctime>
#include <functional>
#include <map>
#include <mutex>
#include <set>
#include <sstream>
#include <string>
#include <thread>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace {
void log_line(const char* tag, const std::string& msg) { std::printf("[%s] %s\n", tag, msg.c_str()); }
bool writes_allowed() { return true; }
struct ImVecRaw { int Size; int Capacity; void* Data; };
struct ImDrawListRaw { ImVecRaw CmdBuffer, IdxBuffer, VtxBuffer; };
struct ImDrawVertRaw { float x, y, u, v; uint32_t col; };
std::atomic<float> g_phone_bright{1.0f};
#include "../render_pass.hpp"
#include "../live_light.hpp"
#include "../live_tone.hpp"
#include "../screen_stream.hpp"
SPF_Camera_API* g_cam = nullptr;
struct {
  bool have_truck_data = false;
  struct { struct { struct { double x = 0, y = 0, z = 0; } position; struct { double heading = 0; } orientation; } world_placement; } truck_data;
  bool have_game_time = false;
  uint32_t game_time = 0;
} g_state;
std::mutex g_state_mutex;
std::string g_out_dir = "C:\\ade\\probe-build\\tone_test_out";
std::string module_directory() { return g_out_dir; }
void snapshot_and_queue(const char*, const std::string&) {}
#include "../render_inventory.hpp"

int fails = 0;
void check(bool ok, const char* what) { std::printf("%s %s\n", ok ? "  ok  " : "  FAIL", what); if (!ok) ++fails; }
ID3D11ShaderResourceView* g_white = nullptr;
void* make_tex(const void*, size_t, int* w, int* h) { g_white->AddRef(); if (w) *w = 1; if (h) *h = 1; return g_white; }
void destroy_tex(void* p) { static_cast<ID3D11ShaderResourceView*>(p)->Release(); }

const char* HLSL = R"(
struct VSOut { float4 pos : SV_Position; float2 uv : TEXCOORD0; };
VSOut vs_full(uint id : SV_VertexID) { VSOut o; o.uv = float2((id << 1) & 2, id & 2); o.pos = float4(o.uv * float2(2, -2) + float2(-1, 1), 0.5, 1); return o; }
Texture2D scene : register(t0); Texture2D bloom : register(t1); SamplerState s0 : register(s0);
cbuffer T : register(b0) { float4 c[16]; }
float4 ps_tonemap(VSOut i) : SV_Target { return float4(c[6].x * 2.0, (c[11].w + 2.0) * 0.5, c[9].z * 0.5, 1); }
)";
ID3DBlob* compile(const char* entry, const char* target) {
  ID3DBlob *code = nullptr, *err = nullptr;
  if (FAILED(D3DCompile(HLSL, std::strlen(HLSL), nullptr, nullptr, nullptr, entry, target, 0, 0, &code, &err)))
    std::printf("compile %s: %s\n", entry, err ? (const char*)err->GetBufferPointer() : "?");
  if (err) err->Release();
  return code;
}
ID3D11Texture2D* tex2d(ID3D11Device* dev, UINT w, UINT h, DXGI_FORMAT f, UINT bind) {
  D3D11_TEXTURE2D_DESC d{};
  d.Width = w; d.Height = h; d.MipLevels = 1; d.ArraySize = 1; d.Format = f; d.SampleDesc.Count = 1; d.Usage = D3D11_USAGE_DEFAULT; d.BindFlags = bind;
  ID3D11Texture2D* t = nullptr;
  dev->CreateTexture2D(&d, nullptr, &t);
  return t;
}
uint32_t pixel(ID3D11Device* dev, ID3D11DeviceContext* ctx, ID3D11Texture2D* tex, UINT x, UINT y) {
  D3D11_TEXTURE2D_DESC d; tex->GetDesc(&d);
  d.Usage = D3D11_USAGE_STAGING; d.BindFlags = 0; d.CPUAccessFlags = D3D11_CPU_ACCESS_READ; d.MiscFlags = 0;
  ID3D11Texture2D* st = nullptr; dev->CreateTexture2D(&d, nullptr, &st);
  ctx->CopyResource(st, tex);
  D3D11_MAPPED_SUBRESOURCE m{}; ctx->Map(st, 0, D3D11_MAP_READ, 0, &m);
  uint32_t v = *reinterpret_cast<const uint32_t*>(static_cast<const char*>(m.pData) + y * m.RowPitch + x * 4);
  ctx->Unmap(st, 0); st->Release();
  return v;
}
int srgb8(double lin) {                           // what an sRGB8 target stores for a linear value
  lin = (std::max)(0.0, (std::min)(1.0, lin));
  const double e = lin <= 0.0031308 ? lin * 12.92 : 1.055 * std::pow(lin, 1.0 / 2.4) - 0.055;
  return (int)std::lround(e * 255.0);
}
bool near_px(int a, int b) { return std::abs(a - b) <= 2; }
bool close_to(float a, float b, float tol = 1e-4f) { return std::fabs(a - b) <= tol * (std::max)(1.0f, std::fabs(b)); }
// the game's curve from its rows (the formula read from def.tonemap.*'s DXBC), for the maths checks
double curve(const float* r, double x) {
  const int seg = x < r[22] ? 0 : x <= r[23] ? 1 : 2;
  const int i = seg == 0 ? 4 : seg == 1 ? 10 : 16;
  const double k = r[i], d = r[i + 1], c = r[i + 2], p = r[i + 3], m = r[i + 4], a = r[i + 5];
  const double u = (std::max)(k * x + d, 0.0);
  return std::pow(2.0, a + m * std::pow(2.0, c) * std::pow(u, p));
}
// our buffer's bytes, after a draw
void read_cb(ID3D11Device* dev, ID3D11DeviceContext* ctx, ID3D11Buffer* cb, float out[64]) {
  D3D11_BUFFER_DESC d{}; cb->GetDesc(&d);
  d.Usage = D3D11_USAGE_STAGING; d.BindFlags = 0; d.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
  ID3D11Buffer* st = nullptr; dev->CreateBuffer(&d, nullptr, &st);
  ctx->CopyResource(st, cb);
  D3D11_MAPPED_SUBRESOURCE m{}; ctx->Map(st, 0, D3D11_MAP_READ, 0, &m);
  std::memcpy(out, m.pData, 256);
  ctx->Unmap(st, 0); st->Release();
}
}  // namespace

int main() {
  std::setvbuf(stdout, nullptr, _IONBF, 0);
  CreateDirectoryA(g_out_dir.c_str(), nullptr);
  CreateDirectoryA((g_out_dir + "\\logs").c_str(), nullptr);
  ID3D11Device* dev = nullptr;
  ID3D11DeviceContext* ctx = nullptr;
  D3D_FEATURE_LEVEL want[] = {D3D_FEATURE_LEVEL_11_1, D3D_FEATURE_LEVEL_11_0};
  if (FAILED(D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_WARP, nullptr, 0, want, 2, D3D11_SDK_VERSION, &dev, nullptr, &ctx))) { std::printf("no WARP\n"); return 2; }
  {
    D3D11_TEXTURE2D_DESC d{1, 1, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_SHADER_RESOURCE, 0, 0};
    uint32_t white = 0xffffffff; D3D11_SUBRESOURCE_DATA sdt{&white, 4, 4};
    ID3D11Texture2D* t = nullptr; dev->CreateTexture2D(&d, &sdt, &t);
    dev->CreateShaderResourceView(t, nullptr, &g_white); t->Release();
  }
  ID3D11DeviceContext1* ctx1 = nullptr;
  ctx->QueryInterface(__uuidof(ID3D11DeviceContext1), reinterpret_cast<void**>(&ctx1));
  check(ctx1 != nullptr, "an 11.1 context");
  SPF_UI_API ui{};
  ui.UI_CreateTextureFromMemory = make_tex;
  ui.UI_DestroyTexture = destroy_tex;
  screen::install(&ui);
  tone::handle("on");                                     // the pass itself stays OFF: the learner alone serves us
  rinv::frame(&ui, 640, 360);
  check(rinv::g_installed.load(), "hooks in for the live tonemap (the pass off)");
  check(!post::g_on.load(), "our pass is off");

  ID3DBlob* vsb = compile("vs_full", "vs_5_0");
  ID3DBlob* pb = compile("ps_tonemap", "ps_5_0");
  if (!vsb || !pb) return 3;
  ID3D11VertexShader* vs = nullptr; ID3D11PixelShader* ps_tm = nullptr;
  dev->CreateVertexShader(vsb->GetBufferPointer(), vsb->GetBufferSize(), nullptr, &vs);
  dev->CreatePixelShader(pb->GetBufferPointer(), pb->GetBufferSize(), nullptr, &ps_tm);
  ID3D11Texture2D* ldr = tex2d(dev, 480, 270, DXGI_FORMAT_R8G8B8A8_UNORM_SRGB, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE);
  ID3D11Texture2D* hdr = tex2d(dev, 480, 270, DXGI_FORMAT_R16G16B16A16_FLOAT, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE);
  ID3D11Texture2D* bloom = tex2d(dev, 60, 34, DXGI_FORMAT_R16G16B16A16_FLOAT, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE);
  ID3D11Texture2D* back = tex2d(dev, 640, 360, DXGI_FORMAT_B8G8R8A8_UNORM, D3D11_BIND_RENDER_TARGET);
  ID3D11RenderTargetView *rv_ldr = nullptr, *rv_back = nullptr;
  dev->CreateRenderTargetView(ldr, nullptr, &rv_ldr);
  dev->CreateRenderTargetView(back, nullptr, &rv_back);
  ID3D11ShaderResourceView *sv_hdr = nullptr, *sv_bloom = nullptr;
  dev->CreateShaderResourceView(hdr, nullptr, &sv_hdr);
  dev->CreateShaderResourceView(bloom, nullptr, &sv_bloom);
  // the ring: 512 B, the game's 256 B region is the SECOND half, with the in-world capture's constants (dump D31)
  float ring[128] = {};
  float* R = ring + 64;
  const float d31[64] = {
      1, 1, 1, 1, 1200, 680, 1, 1, 1.96707f, 2.68794f, 3.67979f, 0, 0, 0, 0, 0,
      1.90735e-09f, 10000, 1, 0, 1, 1, 1, 0,
      0.261636f, 11.52f, 1, 8.61821e-05f,                    // [6]  tonemap_params[0]
      1, 17.2877f, -2.44251f, 1.71011f,                      // [7]  low: k d c p
      1, -17.2877f, 1, 10.3903f,                             // [8]  low: m a | mid: k d
      0, 1, 1.23968f, -12.2877f,                             // [9]  mid: c p m a
      -1, 3.52607f, -10.925f, 4.83646f,                      // [10] high: k d c p
      -1, 0, -10.3903f, -1.52207f,                           // [11] high: m a | th0 th1
      8, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0};       // [12] drr_strength, then ring leftovers
  std::memcpy(R, d31, sizeof d31);
  ID3D11Buffer* cb_ring = nullptr;
  { D3D11_BUFFER_DESC bd{}; bd.ByteWidth = sizeof ring; bd.Usage = D3D11_USAGE_DEFAULT; bd.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
    D3D11_SUBRESOURCE_DATA sdt{ring, 0, 0}; dev->CreateBuffer(&bd, &sdt, &cb_ring); }
  const UINT cb_first = 16, cb_num = 16;

  auto game_frame = [&](bool cb_before_shader) {
    if (cb_before_shader && ctx1) ctx1->PSSetConstantBuffers1(0, 1, &cb_ring, &cb_first, &cb_num);
    ctx->PSSetShader(ps_tm, nullptr, 0);                  // the engine: shader, textures, then the target
    ID3D11ShaderResourceView* in[2] = {sv_hdr, sv_bloom};
    ctx->PSSetShaderResources(0, 2, in);
    ctx->OMSetRenderTargets(1, &rv_ldr, nullptr);
    if (!cb_before_shader && ctx1) ctx1->PSSetConstantBuffers1(0, 1, &cb_ring, &cb_first, &cb_num);
    D3D11_VIEWPORT v{0, 0, 480, 270, 0, 1};
    ctx->RSSetViewports(1, &v);
    ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    ctx->VSSetShader(vs, nullptr, 0);
    ctx->Draw(3, 0);
    ctx->OMSetRenderTargets(1, &rv_back, nullptr);
  };
  auto rgb = [&](unsigned& r, unsigned& g, unsigned& b) {
    const uint32_t px = pixel(dev, ctx, ldr, 100, 100);
    r = px & 0xff; g = (px >> 8) & 0xff; b = (px >> 16) & 0xff;
  };
  unsigned r, g, b;
  const int game_r = srgb8(0.261636 * 2), game_g = srgb8((-1.52207 + 2) * 0.5), game_b = srgb8(1.23968 * 0.5);
  // frame 1: the pass's learner learns the shader; the first swap has no read-back yet (the game's bytes go through)
  game_frame(false);
  check(post::g_tonemap_ps == ps_tm, "the tonemap's shader learnt by shape (the pass's learner, the pass off)");
  rgb(r, g, b);
  std::printf("        frame 1: r %u g %u b %u (the game's own: %d %d %d)\n", r, g, b, game_r, game_g, game_b);
  check(near_px(r, game_r) && near_px(g, game_g) && near_px(b, game_b), "frame 1: the game's own values (nothing to patch by yet)");
  check(tone::g_subs.load() == 1, "one swap");
  tone::handle("set exposure=0.82 contrast=1.05");
  game_frame(false);                                      // frame 2: the read-back of frame 1 is in: patched
  check(tone::g_off == 96, "the rows found @96 by their signature");
  float ours[64] = {};
  read_cb(dev, ctx, tone::g_gpu.cb, ours);
  float rows[24];
  tone::patch_rows(d31 + 24, 0.82f, 1.05f, rows);
  bool rows_ok = true;
  for (int i = 0; i < 24; ++i) rows_ok = rows_ok && close_to(ours[24 + i], rows[i]);
  check(rows_ok, "the 24 floats of tonemap_params patched as computed (exposure 0.82, contrast 1.05)");
  check(close_to(ours[24], 0.261636f * 0.82f), "target_gray x 0.82");
  check(close_to(ours[24 + 14], 1.23968f) && close_to(ours[24 + 10], 1.05f), "the mid slope kept, the mid k x 1.05");
  bool rest_ok = true;
  for (int i = 0; i < 24; ++i) rest_ok = rest_ok && close_to(ours[i], d31[i]);
  for (int i = 48; i < 64; ++i) rest_ok = rest_ok && close_to(ours[i], d31[i]);
  check(rest_ok, "the bytes before and after the rows are the game's own (param0, low intensity, drr strength)");
  rgb(r, g, b);
  std::printf("        frame 2: r %u g %u b %u (expected %d %d %d)\n", r, g, b, srgb8(rows[0] * 2), srgb8((rows[23] + 2) * 0.5), srgb8(rows[14] * 0.5));
  check(near_px(r, srgb8(rows[0] * 2)) && near_px(g, srgb8((rows[23] + 2) * 0.5)) && near_px(b, srgb8(rows[14] * 0.5)),
        "the draw used our buffer (target_gray, the upper threshold and the slope on the target)");
  {                                                       // the maths: pivot kept, continuity kept, the slope steeper
    const float* game = d31 + 24;
    const double x0 = std::log2(0.261636 * 0.82);
    const double at_pivot_game = curve(game, x0), at_pivot_ours = curve(rows, x0);
    std::printf("        curve at the pivot: game %.5f ours %.5f\n", at_pivot_game, at_pivot_ours);
    check(std::fabs(at_pivot_game - at_pivot_ours) < 1e-4 * at_pivot_game, "contrast: the pivot's output unchanged");
    const double th1 = rows[23];
    const double left = curve(rows, th1 - 1e-6), right = curve(rows, th1 + 1e-6);
    check(std::fabs(left - right) < 2e-3 * left, "contrast: the curve continuous at the moved upper threshold");
    const double th0 = rows[22];
    const double l0 = curve(rows, th0 - 1e-6), r0 = curve(rows, th0 + 1e-6);
    check(std::fabs(l0 - r0) < 2e-3 * (std::max)(l0, 1e-9), "contrast: and at the moved lower threshold");
    check(curve(rows, x0 + 1) > curve(game, x0 + 1) && curve(rows, x0 - 1) < curve(game, x0 - 1), "contrast 1.05: brighter above the pivot, darker below");
    float flat[24];
    tone::patch_rows(game, 1.0f, 1.0f, flat);
    bool same = true;
    for (int i = 0; i < 24; ++i) same = same && close_to(flat[i], game[i]);
    check(same, "exposure 1 / contrast 1 = the game's rows exactly");
  }
  game_frame(true);                                       // the other order: the buffer bound before the shader
  rgb(r, g, b);
  check(near_px(r, srgb8(rows[0] * 2)), "the buffer bound before the shader: swapped at the shader's bind");
  tone::handle("status");
  {
    ID3D11Buffer* cbs[1] = {}; UINT f[1] = {}, n[1] = {};
    if (ctx1) ctx1->PSGetConstantBuffers1(0, 1, cbs, f, n);
    check(cbs[0] == tone::g_gpu.cb && n[0] == 16, "during the draw the tonemap had OUR buffer at b0 (16 constants)");
    if (cbs[0]) cbs[0]->Release();
  }
  tone::handle("off");
  game_frame(false);
  rgb(r, g, b);
  check(near_px(r, game_r) && near_px(g, game_g) && near_px(b, game_b), "off: the game's own values again");
  {
    ID3D11Buffer* cbs[1] = {}; UINT f[1] = {}, n[1] = {};
    if (ctx1) ctx1->PSGetConstantBuffers1(0, 1, cbs, f, n);
    check(cbs[0] == cb_ring && f[0] == cb_first && n[0] == cb_num, "off: the game's ring with its offsets at b0");
    if (cbs[0]) cbs[0]->Release();
  }
  tone::release();
  rinv::uninstall();
  screen::uninstall();
  game_frame(false);
  check(true, "the context still draws after everything is out");
  std::printf(fails ? "TONE-TEST-FAILED (%d)\n" : "TONE-TEST-OK\n", fails);
  return fails ? 1 : 0;
}
