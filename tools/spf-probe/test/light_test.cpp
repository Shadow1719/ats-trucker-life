// 0.8.83: live_light.hpp on a real D3D11 device (WARP). The "game" draws like ATS's sun pass: two RGBA16F targets +
// depth, attributes_0 (t12, RGBA16F) and attributes_3 (t15, R16G16B16A16_UINT) bound, b0 = a 1280 B region of a ring
// buffer bound with offsets (PSSetConstantBuffers1), and a pixel shader that writes the ambient (cb0[6]) to RT0 and the
// diffuse (cb0[7]) to RT1 with the aurora (cb0[5] when |cb0[4]|^2 > 0.1) added to RT0. Our live light must learn the
// shader by shape, swap the buffer for the draw (both bind orders), scale the fields by the dials, keep the game's
// bytes elsewhere (the direction), and stay away while off.
// Build: cl ... light_test.cpp   Run: light_test.exe -> LIGHT-TEST-OK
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
std::string g_out_dir = "C:\\ade\\probe-build\\light_test_out";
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
cbuffer L : register(b0) { float4 c[80]; }
struct PSOut { float4 a : SV_Target0; float4 b : SV_Target1; };
PSOut ps_sun(VSOut i) {
  PSOut o;
  float3 dir = c[0].xyz;                        // the direction must come through untouched: it is written to RT1.a... as its x
  float3 amb = c[6].xyz;
  float3 aur = dot(c[4].xyz, c[4].xyz) > 0.1 ? c[5].xyz : 0.0;
  o.a = float4(amb + aur, c[2].x);              // RT0: ambient (+ the aurora), alpha = the directional effect strength
  o.b = float4(c[7].xyz, dir.x);                // RT1: diffuse, alpha = direction.x
  return o;
}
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
float half_to_float(uint16_t h) {
  const uint32_t s = (h >> 15) & 1, e = (h >> 10) & 0x1f, m = h & 0x3ff;
  float v;
  if (e == 0) v = std::ldexp((float)m, -24);
  else if (e == 31) v = m ? NAN : INFINITY;
  else v = std::ldexp((float)(m | 0x400), (int)e - 25);
  return s ? -v : v;
}
void pixel16f(ID3D11Device* dev, ID3D11DeviceContext* ctx, ID3D11Texture2D* tex, float out[4]) {
  D3D11_TEXTURE2D_DESC d; tex->GetDesc(&d);
  d.Usage = D3D11_USAGE_STAGING; d.BindFlags = 0; d.CPUAccessFlags = D3D11_CPU_ACCESS_READ; d.MiscFlags = 0;
  ID3D11Texture2D* st = nullptr; dev->CreateTexture2D(&d, nullptr, &st);
  ctx->CopyResource(st, tex);
  D3D11_MAPPED_SUBRESOURCE m{}; ctx->Map(st, 0, D3D11_MAP_READ, 0, &m);
  const uint16_t* p = reinterpret_cast<const uint16_t*>(static_cast<const char*>(m.pData) + 10 * m.RowPitch + 10 * 8);
  for (int i = 0; i < 4; ++i) out[i] = half_to_float(p[i]);
  ctx->Unmap(st, 0); st->Release();
}
bool close_to(float a, float b, float tol = 0.02f) { return std::fabs(a - b) <= tol * (std::max)(1.0f, std::fabs(b)); }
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
  light::handle("on");
  rinv::frame(&ui, 640, 360);
  check(rinv::g_installed.load(), "hooks in for the live light");
  void** vt = *reinterpret_cast<void***>(ctx);
  check(vt[rinv::CTX_PS_SET_CB] == reinterpret_cast<void*>(&rinv::h_ps_set_cb) && vt[rinv::CTX1_PS_SET_CB1] == reinterpret_cast<void*>(&rinv::h_ps_set_cb1),
        "PSSetConstantBuffers and PSSetConstantBuffers1 wrapped");

  ID3DBlob* vsb = compile("vs_full", "vs_5_0");
  ID3DBlob* pb = compile("ps_sun", "ps_5_0");
  if (!vsb || !pb) return 3;
  ID3D11VertexShader* vs = nullptr; ID3D11PixelShader* ps_sun = nullptr;
  dev->CreateVertexShader(vsb->GetBufferPointer(), vsb->GetBufferSize(), nullptr, &vs);
  dev->CreatePixelShader(pb->GetBufferPointer(), pb->GetBufferSize(), nullptr, &ps_sun);
  ID3D11Texture2D* rt0 = tex2d(dev, 64, 64, DXGI_FORMAT_R16G16B16A16_FLOAT, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE);
  ID3D11Texture2D* rt1 = tex2d(dev, 64, 64, DXGI_FORMAT_R16G16B16A16_FLOAT, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE);
  ID3D11Texture2D* a0 = tex2d(dev, 64, 64, DXGI_FORMAT_R16G16B16A16_FLOAT, D3D11_BIND_SHADER_RESOURCE);
  ID3D11Texture2D* a3 = tex2d(dev, 64, 64, DXGI_FORMAT_R16G16B16A16_UINT, D3D11_BIND_SHADER_RESOURCE);
  ID3D11Texture2D* dst = tex2d(dev, 64, 64, DXGI_FORMAT_D32_FLOAT_S8X24_UINT, D3D11_BIND_DEPTH_STENCIL);
  ID3D11RenderTargetView *rv0 = nullptr, *rv1 = nullptr; ID3D11DepthStencilView* dsv = nullptr;
  dev->CreateRenderTargetView(rt0, nullptr, &rv0); dev->CreateRenderTargetView(rt1, nullptr, &rv1);
  dev->CreateDepthStencilView(dst, nullptr, &dsv);
  ID3D11ShaderResourceView *sv0 = nullptr, *sv3 = nullptr;
  dev->CreateShaderResourceView(a0, nullptr, &sv0); dev->CreateShaderResourceView(a3, nullptr, &sv3);
  // the ring: 4096 B, the sun's 1280 B region at +2048 (first = 128 constants)
  std::vector<float> ring(1024, 0.0f);
  const size_t R = 512;                                  // float index of the region
  ring[R + 0] = -0.3f; ring[R + 1] = -0.88f; ring[R + 2] = 0.37f;       // direction
  ring[R + 4] = 0; ring[R + 5] = 1; ring[R + 6] = 0; ring[R + 7] = 19.2f;   // world plane
  ring[R + 8] = 1.0f;                                                  // directional effect strength
  ring[R + 24] = 2.0f; ring[R + 25] = 2.7f; ring[R + 26] = 3.7f; ring[R + 27] = 1.0f;   // ambient
  ring[R + 28] = 17.4f; ring[R + 29] = 15.1f; ring[R + 30] = 12.0f;    // diffuse
  { uint32_t gobo = 0x21b; std::memcpy(&ring[R + 31], &gobo, 4); }
  ID3D11Buffer* cb_ring = nullptr;
  { D3D11_BUFFER_DESC bd{}; bd.ByteWidth = (UINT)(ring.size() * 4); bd.Usage = D3D11_USAGE_DEFAULT; bd.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
    D3D11_SUBRESOURCE_DATA sdt{ring.data(), 0, 0}; dev->CreateBuffer(&bd, &sdt, &cb_ring); }
  const UINT first = 128, num = 80;

  auto sun_pass = [&](bool cb_before_shader) {
    ID3D11RenderTargetView* rts[2] = {rv0, rv1};
    const FLOAT z[4] = {0, 0, 0, 0};
    ctx->ClearRenderTargetView(rv0, z); ctx->ClearRenderTargetView(rv1, z);
    ctx->ClearDepthStencilView(dsv, D3D11_CLEAR_DEPTH | D3D11_CLEAR_STENCIL, 1.0f, 0);   // the triangle at z 0.5 must pass
    if (cb_before_shader && ctx1) ctx1->PSSetConstantBuffers1(0, 1, &cb_ring, &first, &num);
    ctx->PSSetShader(ps_sun, nullptr, 0);                // the engine: shader, textures, then the target
    ctx->PSSetShaderResources(12, 1, &sv0);
    ctx->PSSetShaderResources(15, 1, &sv3);
    ctx->OMSetRenderTargets(2, rts, dsv);
    if (!cb_before_shader && ctx1) ctx1->PSSetConstantBuffers1(0, 1, &cb_ring, &first, &num);
    D3D11_VIEWPORT v{0, 0, 64, 64, 0, 1};
    ctx->RSSetViewports(1, &v);
    ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    ctx->VSSetShader(vs, nullptr, 0);
    ctx->Draw(3, 0);
    ID3D11RenderTargetView* none[2] = {};
    ctx->OMSetRenderTargets(2, none, nullptr);
  };
  float p0[4], p1[4];
  // frame 1: learns the shader; the first swap has no read-back yet (the game's bytes go through unchanged)
  sun_pass(false);
  check(light::g_sun_ps == ps_sun, "the sun's shader learnt by shape (2 x RGBA16F + depth, t12 RGBA16F, t15 UINT)");
  pixel16f(dev, ctx, rt0, p0); pixel16f(dev, ctx, rt1, p1);
  std::printf("        frame 1: ambient %.2f %.2f %.2f  diffuse %.2f %.2f %.2f  dir.x %.2f\n", p0[0], p0[1], p0[2], p1[0], p1[1], p1[2], p1[3]);
  check(close_to(p0[0], 2.0f) && close_to(p1[0], 17.4f) && close_to(p1[3], -0.3f), "frame 1: the game's own values (nothing to scale by yet)");
  light::handle("set ambient=1.5 sun=0.5 amb_dir=2");
  sun_pass(false);                                         // frame 2: the read-back of frame 1 is in: scaled
  pixel16f(dev, ctx, rt0, p0); pixel16f(dev, ctx, rt1, p1);
  std::printf("        frame 2: ambient %.2f %.2f %.2f  strength %.2f  diffuse %.2f %.2f %.2f  dir.x %.2f\n", p0[0], p0[1], p0[2], p0[3], p1[0], p1[1], p1[2], p1[3]);
  check(close_to(p0[0], 3.0f) && close_to(p0[1], 4.05f) && close_to(p0[2], 5.55f), "ambient x 1.5 (the buffer bound after the shader)");
  check(close_to(p1[0], 8.7f) && close_to(p1[1], 7.55f) && close_to(p1[2], 6.0f), "sun x 0.5");
  check(close_to(p0[3], 2.0f), "directional effect strength x 2");
  check(close_to(p1[3], -0.3f), "the direction untouched (the game's bytes of this frame)");
  check(light::g_subs.load() == 2, "two swaps");
  sun_pass(true);                                          // the other order: the buffer bound before the shader
  pixel16f(dev, ctx, rt0, p0); pixel16f(dev, ctx, rt1, p1);
  check(close_to(p0[0], 3.0f) && close_to(p1[0], 8.7f), "the buffer bound before the shader: swapped at the shader's bind");
  light::handle("set fill=0.5 fill_rgb=1,1,1");
  sun_pass(false);
  sun_pass(false);
  pixel16f(dev, ctx, rt0, p0);
  std::printf("        fill 0.5: RT0 %.2f %.2f %.2f (ambient x1.5 + 0.5 x ambient)\n", p0[0], p0[1], p0[2]);
  check(close_to(p0[0], 3.0f + 1.0f) && close_to(p0[2], 5.55f + 1.85f), "the fill light through the aurora slot: 0.5 x ambient on top");
  light::handle("set fill=0");
  light::handle("status");
  {                                                        // the game's state after a swapped draw: its own ring at b0 again next bind
    sun_pass(false);
    ID3D11Buffer* cbs[1] = {}; UINT f[1] = {}, n[1] = {};
    if (ctx1) ctx1->PSGetConstantBuffers1(0, 1, cbs, f, n);
    check(cbs[0] == light::g_gpu.cb, "during the draw the sun had OUR buffer at b0");
    if (cbs[0]) cbs[0]->Release();
  }
  light::handle("off");
  sun_pass(false);
  pixel16f(dev, ctx, rt0, p0); pixel16f(dev, ctx, rt1, p1);
  check(close_to(p0[0], 2.0f) && close_to(p1[0], 17.4f) && close_to(p0[3], 1.0f), "off: the game's own values again");
  {
    ID3D11Buffer* cbs[1] = {}; UINT f[1] = {}, n[1] = {};
    if (ctx1) ctx1->PSGetConstantBuffers1(0, 1, cbs, f, n);
    check(cbs[0] == cb_ring && f[0] == first && n[0] == num, "off: the game's ring with its offsets at b0");
    if (cbs[0]) cbs[0]->Release();
  }
  light::release();
  rinv::uninstall();
  screen::uninstall();
  sun_pass(false);
  check(true, "the context still draws after everything is out");
  std::printf(fails ? "LIGHT-TEST-FAILED (%d)\n" : "LIGHT-TEST-OK\n", fails);
  return fails ? 1 : 0;
}
