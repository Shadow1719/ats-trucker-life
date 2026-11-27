// 0.8.85: smoke_tex.hpp on a real D3D11 device (WARP). The "game" makes the smoke sprite texture of our size (as the
// engine does from our mod's DDS: immutable, with its transparent pixels), binds it to a pixel shader and draws; our
// texture must go in its place at that bind, hold the puff tinted as asked, fade to a new colour over a few frames, be
// transparent for "preset off", and step aside for "SMOKE off" (the game's own, transparent texture again).
// Build: cl ... smoke_test.cpp d3d11.lib d3dcompiler.lib   Run: smoke_test.exe -> SMOKE-TEST-OK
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

int fails = 0;
void check(bool ok, const char* what) { std::printf("%s %s\n", ok ? "  ok  " : "  FAIL", what); if (!ok) ++fails; }
ID3D11ShaderResourceView* g_white = nullptr;
void* make_tex(const void*, size_t, int* w, int* h) { g_white->AddRef(); if (w) *w = 1; if (h) *h = 1; return g_white; }
void destroy_tex(void* p) { static_cast<ID3D11ShaderResourceView*>(p)->Release(); }

const char* HLSL = R"(
struct VSOut { float4 pos : SV_Position; float2 uv : TEXCOORD0; };
VSOut vs_full(uint id : SV_VertexID) { VSOut o; o.uv = float2((id << 1) & 2, id & 2); o.pos = float4(o.uv * float2(2, -2) + float2(-1, 1), 0.5, 1); return o; }
Texture2D t0 : register(t0); SamplerState s0 : register(s0);
float4 ps_look(VSOut i) : SV_Target {           // the left pixel samples the puff's centre, the right one its corner
  float2 uv = i.uv.x < 0.5 ? float2(0.5, 0.5) : float2(0.01, 0.01);
  return t0.SampleLevel(s0, uv, 0);
}
)";

struct Px { float r, g, b, a; };
}  // namespace

int main() {
  ID3D11Device* dev = nullptr;
  ID3D11DeviceContext* ctx = nullptr;
  D3D_FEATURE_LEVEL want[] = {D3D_FEATURE_LEVEL_11_1, D3D_FEATURE_LEVEL_11_0};
  if (FAILED(D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_WARP, nullptr, 0, want, 2, D3D11_SDK_VERSION, &dev, nullptr, &ctx))) { std::printf("no WARP\n"); return 2; }
  {
    D3D11_TEXTURE2D_DESC wd{1, 1, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D11_USAGE_IMMUTABLE, D3D11_BIND_SHADER_RESOURCE, 0, 0};
    uint32_t px = 0xffffffff;
    D3D11_SUBRESOURCE_DATA sd{&px, 4, 4};
    ID3D11Texture2D* wt = nullptr;
    if (FAILED(dev->CreateTexture2D(&wd, &sd, &wt)) || FAILED(dev->CreateShaderResourceView(wt, nullptr, &g_white))) { std::printf("no white\n"); return 2; }
    wt->Release();
  }
  SPF_UI_API ui{};
  ui.UI_CreateTextureFromMemory = make_tex;
  ui.UI_DestroyTexture = destroy_tex;
  screen::install(&ui);                            // wraps CreateTexture2D / CreateShaderResourceView, hooks the context's binds
  check(screen::g_vtbl != nullptr, "the device's CreateTexture2D is wrapped");

  // the "game" loads our mod's sprite texture: immutable, transparent pixels, our size
  std::vector<uint32_t> clear((size_t)smoke::W * smoke::H, 0u);
  D3D11_TEXTURE2D_DESC gd{smoke::W, smoke::H, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D11_USAGE_IMMUTABLE, D3D11_BIND_SHADER_RESOURCE, 0, 0};
  D3D11_SUBRESOURCE_DATA gsd{clear.data(), smoke::W * 4, 0};
  ID3D11Texture2D* game = nullptr;
  check(SUCCEEDED(dev->CreateTexture2D(&gd, &gsd, &game)) && game, "the game made its sprite texture through our wrapper");
  check(smoke::g_game.load() == static_cast<ID3D11Resource*>(game), "our slot adopted the game's sprite texture");
  check(smoke::g_ours.load() != nullptr && smoke::g_gen.load() == 1, "our live texture + view exist (#1)");
  ID3D11ShaderResourceView* gsrv = nullptr;
  check(SUCCEEDED(dev->CreateShaderResourceView(game, nullptr, &gsrv)) && gsrv, "the game's view of its texture");

  // a tiny pipeline that samples whatever is bound at t0 into a 2 x 2 target
  ID3DBlob *vsb = nullptr, *psb = nullptr, *err = nullptr;
  check(SUCCEEDED(D3DCompile(HLSL, std::strlen(HLSL), "t", nullptr, nullptr, "vs_full", "vs_5_0", 0, 0, &vsb, &err)), "vs compiles");
  if (err) { std::printf("%s\n", (char*)err->GetBufferPointer()); err->Release(); err = nullptr; }
  check(SUCCEEDED(D3DCompile(HLSL, std::strlen(HLSL), "t", nullptr, nullptr, "ps_look", "ps_5_0", 0, 0, &psb, &err)), "ps compiles");
  if (err) { std::printf("%s\n", (char*)err->GetBufferPointer()); err->Release(); err = nullptr; }
  if (fails) return 1;
  ID3D11VertexShader* vs = nullptr; ID3D11PixelShader* ps = nullptr;
  dev->CreateVertexShader(vsb->GetBufferPointer(), vsb->GetBufferSize(), nullptr, &vs);
  dev->CreatePixelShader(psb->GetBufferPointer(), psb->GetBufferSize(), nullptr, &ps);
  D3D11_TEXTURE2D_DESC rd{2, 2, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_RENDER_TARGET, 0, 0};
  ID3D11Texture2D* rt = nullptr; ID3D11RenderTargetView* rtv = nullptr;
  dev->CreateTexture2D(&rd, nullptr, &rt); dev->CreateRenderTargetView(rt, nullptr, &rtv);
  D3D11_TEXTURE2D_DESC sd = rd; sd.Usage = D3D11_USAGE_STAGING; sd.BindFlags = 0; sd.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
  ID3D11Texture2D* st = nullptr;
  dev->CreateTexture2D(&sd, nullptr, &st);
  D3D11_SAMPLER_DESC smp{};
  smp.Filter = D3D11_FILTER_MIN_MAG_MIP_LINEAR; smp.AddressU = smp.AddressV = smp.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP;
  ID3D11SamplerState* samp = nullptr;
  dev->CreateSamplerState(&smp, &samp);

  auto frame = [&](Px& centre, Px& corner) {       // the game draws: bind its sprite view (hooked), draw, read the two pixels
    ctx->OMSetRenderTargets(1, &rtv, nullptr);
    D3D11_VIEWPORT vp{0, 0, 2, 2, 0, 1};
    ctx->RSSetViewports(1, &vp);
    ctx->IASetInputLayout(nullptr);
    ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    ctx->VSSetShader(vs, nullptr, 0); ctx->PSSetShader(ps, nullptr, 0);
    ctx->PSSetSamplers(0, 1, &samp);
    ctx->PSSetShaderResources(0, 1, &gsrv);
    ctx->Draw(3, 0);
    ID3D11ShaderResourceView* none[1] = {};
    ctx->PSSetShaderResources(0, 1, none);
    ctx->CopyResource(st, rt);
    D3D11_MAPPED_SUBRESOURCE m{};
    if (SUCCEEDED(ctx->Map(st, 0, D3D11_MAP_READ, 0, &m))) {
      const uint8_t* p = static_cast<const uint8_t*>(m.pData);
      centre = {p[0] / 255.0f, p[1] / 255.0f, p[2] / 255.0f, p[3] / 255.0f};
      corner = {p[4] / 255.0f, p[5] / 255.0f, p[6] / 255.0f, p[7] / 255.0f};
      ctx->Unmap(st, 0);
    }
  };
  auto settle = [&](int n, Px& c, Px& k) { for (int i = 0; i < n; ++i) frame(c, k); };
  auto close_to = [](float a, float b, float tol) { return std::fabs(a - b) <= tol; };   // ("near" is a Windows macro)
  Px c{}, k{};

  smoke::handle("preset blue");
  settle(80, c, k);
  std::printf("  blue: centre %.3f %.3f %.3f a %.3f, corner a %.3f\n", c.r, c.g, c.b, c.a, k.a);
  check(close_to(c.r, 0.55f, 0.03f) && close_to(c.g, 0.62f, 0.03f) && close_to(c.b, 0.78f, 0.03f), "blue preset: the puff's colour at the centre");
  check(close_to(c.a, 0.35f, 0.03f), "blue preset: its opacity at the centre");
  check(k.a < 0.01f, "the puff's corner is transparent");
  check(smoke::g_binds.load() > 0 && smoke::g_writes.load() > 0, "binds were swapped and pixels written");

  frame(c, k);
  smoke::handle("set r=1 g=1 b=1 a=0.6");
  frame(c, k);
  const float a1 = c.a;
  settle(80, c, k);
  std::printf("  white: first frame a %.3f, settled %.3f %.3f %.3f a %.3f\n", a1, c.r, c.g, c.b, c.a);
  check(a1 > 0.35f && a1 < 0.55f, "a change fades over frames (the first frame is part way)");
  check(close_to(c.r, 1.0f, 0.02f) && close_to(c.g, 1.0f, 0.02f) && close_to(c.a, 0.6f, 0.03f), "set r g b a: the colour and opacity asked");

  smoke::handle("preset off");
  settle(80, c, k);
  check(c.a < 0.01f, "preset off: no smoke at all");

  smoke::handle("preset black");
  settle(80, c, k);
  check(close_to(c.r, 0.1f, 0.02f) && close_to(c.a, 0.55f, 0.03f), "preset black: charcoal");

  smoke::handle("off");
  frame(c, k);
  std::printf("  swap off: centre %.3f %.3f %.3f a %.3f\n", c.r, c.g, c.b, c.a);
  check(c.a < 0.01f && c.r < 0.01f, "SMOKE off: the game's own transparent texture is drawn");
  smoke::handle("on");
  frame(c, k);
  check(c.a > 0.4f, "SMOKE on: ours again at once");
  smoke::handle("status");

  screen::uninstall();
  check(smoke::g_game.load() == nullptr && smoke::g_ours.load() == nullptr, "uninstall lets go of both");
  gsrv->Release(); game->Release(); samp->Release(); st->Release(); rtv->Release(); rt->Release(); vs->Release(); ps->Release();
  vsb->Release(); psb->Release();
  std::printf("%s (%d fails)\n", fails ? "SMOKE-TEST-FAILED" : "SMOKE-TEST-OK", fails);
  return fails ? 1 : 0;
}
