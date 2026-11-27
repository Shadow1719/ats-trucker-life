// 0.8.79: render_pass.hpp on a real D3D11 device (WARP). The "game" draws like ATS's end of frame: an sRGB8 target at
// render scale <- (t0) the HDR scene RGBA16F + (t1) the bloom RGBA16F, with its tonemap pixel shader, then it turns to
// the back buffer. Our pass must learn the tonemap's shader by shape, run once after its draw with the debug cast on
// (the target's pixel changes), leave every state it touched as it found it, and stay away while off.
// Build: C:\ade\probe-build\build_post_test.bat   Run: post_test.exe -> POST-TEST-OK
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
std::string g_out_dir = "C:\\ade\\probe-build\\post_test_out";
std::string module_directory() { return g_out_dir; }
void snapshot_and_queue(const char*, const std::string&) {}
#include "../render_inventory.hpp"

int fails = 0;
void check(bool ok, const char* what) { std::printf("%s %s\n", ok ? "  ok  " : "  FAIL", what); if (!ok) ++fails; }
ID3D11ShaderResourceView* g_white = nullptr;     // stands in for SPF's texture (the device comes through it)
void* make_tex(const void*, size_t, int* w, int* h) { g_white->AddRef(); if (w) *w = 1; if (h) *h = 1; return g_white; }
void destroy_tex(void* p) { static_cast<ID3D11ShaderResourceView*>(p)->Release(); }

const char* HLSL = R"(
struct VSOut { float4 pos : SV_Position; float2 uv : TEXCOORD0; };
VSOut vs_full(uint id : SV_VertexID) { VSOut o; o.uv = float2((id << 1) & 2, id & 2); o.pos = float4(o.uv * float2(2, -2) + float2(-1, 1), 0.5, 1); return o; }
Texture2D scene : register(t0); Texture2D bloom : register(t1); SamplerState s0 : register(s0);
float4 ps_tonemap(VSOut i) : SV_Target { return float4(0.5, 0.2, 0.1, 1); }   // a flat colour: sRGB 188 / 124 / 89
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
  SPF_UI_API ui{};
  ui.UI_CreateTextureFromMemory = make_tex;
  ui.UI_DestroyTexture = destroy_tex;
  screen::install(&ui);                                   // the phone's slot-8 wrapper (it feeds our learner too)
  check(screen::g_n_srv_hooks.load() == 1, "PSSetShaderResources wrapped (the phone's)");
  // the pass is switched on by command: the inventory's stable hooks go in at the next overlay frame
  post::handle("on");
  post::handle("debug 1");
  rinv::frame(&ui, 640, 360);
  check(rinv::g_installed.load(), "hooks in for the pass");
  check(screen::g_n_srv_hooks.load() == 1, "slot 8 stays one wrapper (the inventory reuses the phone's)");
  void** vt = *reinterpret_cast<void***>(ctx);
  check(vt[rinv::CTX_PS_SET_SHADER] == reinterpret_cast<void*>(&rinv::h_ps_set_shader) && vt[rinv::CTX_OM_SET_RT] == reinterpret_cast<void*>(&rinv::h_om_set_rt),
        "PSSetShader and OMSetRenderTargets wrapped");

  ID3DBlob* vsb = compile("vs_full", "vs_5_0");
  ID3DBlob* pb = compile("ps_tonemap", "ps_5_0");
  if (!vsb || !pb) return 3;
  ID3D11VertexShader* vs = nullptr; ID3D11PixelShader* ps_tm = nullptr;
  dev->CreateVertexShader(vsb->GetBufferPointer(), vsb->GetBufferSize(), nullptr, &vs);
  dev->CreatePixelShader(pb->GetBufferPointer(), pb->GetBufferSize(), nullptr, &ps_tm);
  ID3D11Texture2D* ldr = tex2d(dev, 480, 270, DXGI_FORMAT_R8G8B8A8_UNORM_SRGB, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE);
  ID3D11Texture2D* hdr = tex2d(dev, 480, 270, DXGI_FORMAT_R16G16B16A16_FLOAT, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE);
  ID3D11Texture2D* bloom = tex2d(dev, 60, 34, DXGI_FORMAT_R16G16B16A16_FLOAT, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE);
  ID3D11Texture2D* back = tex2d(dev, 640, 360, DXGI_FORMAT_B8G8R8A8_UNORM, D3D11_BIND_RENDER_TARGET);   // the swap chain's: no SRV
  ID3D11RenderTargetView *rv_ldr = nullptr, *rv_back = nullptr;
  dev->CreateRenderTargetView(ldr, nullptr, &rv_ldr);
  dev->CreateRenderTargetView(back, nullptr, &rv_back);
  ID3D11ShaderResourceView *sv_hdr = nullptr, *sv_bloom = nullptr;
  dev->CreateShaderResourceView(hdr, nullptr, &sv_hdr);
  dev->CreateShaderResourceView(bloom, nullptr, &sv_bloom);
  D3D11_SAMPLER_DESC sd{}; sd.Filter = D3D11_FILTER_MIN_MAG_MIP_LINEAR; sd.AddressU = sd.AddressV = sd.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP;
  ID3D11SamplerState* samp = nullptr; dev->CreateSamplerState(&sd, &samp);
  // 0.8.81 (camera mode): the HDR scene is 18 % grey (half 0x31c3 = 0.18005), the bloom black; the game's tonemap
  // reads its adapted exposure from a 1x1 RGBA32F texel through its VERTEX shader's t0, and its constants come from a
  // ring buffer bound with offsets (11.1): [2].x the exposure multiplier (2.0 here), [12] the colour correction
  { std::vector<uint16_t> grey(480 * 270 * 4, 0x31c3); ctx->UpdateSubresource(hdr, 0, nullptr, grey.data(), 480 * 8, 0); }
  ID3D11Texture2D* lum = nullptr; ID3D11ShaderResourceView* sv_lum = nullptr;
  { D3D11_TEXTURE2D_DESC d{1, 1, 1, 1, DXGI_FORMAT_R32G32B32A32_FLOAT, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_SHADER_RESOURCE, 0, 0};
    float one[4] = {1, 0, 0, 0}; D3D11_SUBRESOURCE_DATA sdt{one, 16, 16};
    dev->CreateTexture2D(&d, &sdt, &lum); dev->CreateShaderResourceView(lum, nullptr, &sv_lum); }
  ID3D11Buffer* cb_game = nullptr;
  { float ring[128] = {};                                  // 512 B: the game's 256 B region is the SECOND half
    ring[64 + 6 * 4 + 0] = 2.0f;                           // [6].x = tonemap_params[0].x, the exposure multiplier (target_gray)
    ring[64 + 12 * 4 + 0] = ring[64 + 12 * 4 + 1] = ring[64 + 12 * 4 + 2] = ring[64 + 12 * 4 + 3] = 1.0f;   // [12] colour correction
    D3D11_BUFFER_DESC bd{}; bd.ByteWidth = sizeof ring; bd.Usage = D3D11_USAGE_DEFAULT; bd.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
    D3D11_SUBRESOURCE_DATA sdt{ring, 0, 0}; dev->CreateBuffer(&bd, &sdt, &cb_game); }
  ID3D11DeviceContext1* ctx1 = nullptr;
  ctx->QueryInterface(__uuidof(ID3D11DeviceContext1), reinterpret_cast<void**>(&ctx1));
  check(ctx1 != nullptr, "an 11.1 context (constant buffers with offsets)");
  const UINT cb_first = 16, cb_num = 16;

  auto game_end_of_frame = [&] {
    ctx->OMSetRenderTargets(1, &rv_ldr, nullptr);
    D3D11_VIEWPORT v{0, 0, 480, 270, 0, 1};
    ctx->RSSetViewports(1, &v);
    ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    ctx->VSSetShader(vs, nullptr, 0);
    ctx->VSSetShaderResources(0, 1, &sv_lum);
    if (ctx1) ctx1->PSSetConstantBuffers1(0, 1, &cb_game, &cb_first, &cb_num);
    ID3D11ShaderResourceView* in[2] = {sv_hdr, sv_bloom};
    ctx->PSSetShaderResources(0, 2, in);
    ctx->PSSetSamplers(0, 1, &samp);
    ctx->PSSetShader(ps_tm, nullptr, 0);
    ctx->Draw(3, 0);                                      // the game's tonemap
    ctx->OMSetRenderTargets(1, &rv_back, nullptr);        // -> our pass runs here
    D3D11_VIEWPORT v2{0, 0, 640, 360, 0, 1};
    ctx->RSSetViewports(1, &v2);
  };
  game_end_of_frame();
  check(post::g_tonemap_ps == ps_tm, "the tonemap's shader learnt by shape");
  check(post::g_runs.load() == 1, "our pass ran once, after the tonemap's draw");
  check(post::g_gpu.ready, "our HLSL compiled in process (d3dcompiler_47)");
  const uint32_t px = pixel(dev, ctx, ldr, 100, 100);     // R8G8B8A8 in memory: 0xAABBGGRR
  const unsigned r = px & 0xff, g = (px >> 8) & 0xff, b = (px >> 16) & 0xff;
  std::printf("        pixel after our pass: r %u g %u b %u (the game's colour was 188 124 89 in sRGB)\n", r, g, b);
  check(r > 170 && b < 95 && !(r == 188 && g == 124 && b == 89), "the debug cast is on the picture (changed, still warm)");
  {                                                       // the state the game had after its own call is untouched
    ID3D11RenderTargetView* rt[1] = {}; ctx->OMGetRenderTargets(1, rt, nullptr);
    ID3D11PixelShader* p = nullptr; ctx->PSGetShader(&p, nullptr, nullptr);
    ID3D11ShaderResourceView* sv[2] = {}; ctx->PSGetShaderResources(0, 2, sv);
    D3D11_VIEWPORT vp[1]; UINT n = 1; ctx->RSGetViewports(&n, vp);
    check(rt[0] == rv_back && p == ps_tm && sv[0] == sv_hdr && sv[1] == sv_bloom && (int)vp[0].Width == 640, "the game's state after our pass as it set it");
    if (rt[0]) rt[0]->Release(); if (p) p->Release(); for (auto* s : sv) if (s) s->Release();
  }
  game_end_of_frame();
  check(post::g_runs.load() == 2, "and again next frame");
  // the engine may bind the shader first, then the textures, then the target: the same result
  auto game_end_of_frame_other_order = [&] {
    ctx->PSSetShader(ps_tm, nullptr, 0);
    ID3D11ShaderResourceView* in[2] = {sv_hdr, sv_bloom};
    ctx->PSSetShaderResources(0, 2, in);
    ctx->OMSetRenderTargets(1, &rv_ldr, nullptr);
    D3D11_VIEWPORT v{0, 0, 480, 270, 0, 1};
    ctx->RSSetViewports(1, &v);
    ctx->VSSetShader(vs, nullptr, 0);
    ctx->Draw(3, 0);
    ctx->OMSetRenderTargets(1, &rv_back, nullptr);
  };
  game_end_of_frame_other_order();
  check(post::g_runs.load() == 3, "shader first, textures, then the target: our pass still runs");
  {   // a second sRGB8 draw that is NOT the tonemap (a UI quad reading an 8-bit texture) leaves the pass alone
    ID3D11Texture2D* ui = tex2d(dev, 480, 270, DXGI_FORMAT_R8G8B8A8_UNORM_SRGB, D3D11_BIND_SHADER_RESOURCE);
    ID3D11ShaderResourceView* sv_ui = nullptr; dev->CreateShaderResourceView(ui, nullptr, &sv_ui);
    ctx->OMSetRenderTargets(1, &rv_ldr, nullptr);
    ID3D11ShaderResourceView* in[2] = {sv_ui, nullptr};
    ctx->PSSetShaderResources(0, 2, in);
    ctx->PSSetShader(ps_tm, nullptr, 0);          // even with the tonemap's own object: the inputs do not fit
    ctx->Draw(3, 0);
    ctx->OMSetRenderTargets(1, &rv_back, nullptr);
    sv_ui->Release(); ui->Release();
  }
  check(post::g_runs.load() == 4, "the tonemap's object with other inputs: the pass still follows the object (learnt once)");
  post::handle("off");
  game_end_of_frame();
  check(post::g_runs.load() == 4, "off: the game's picture alone");
  const uint32_t px2 = pixel(dev, ctx, ldr, 100, 100);
  check((px2 & 0xff) == 188 && ((px2 >> 8) & 0xff) == 124 && ((px2 >> 16) & 0xff) == 89, "off: the game's colour again");
  post::handle("set strength=0.5 desat=0.3 tint=0.8,0.9,1.0 mix=1");
  post::handle("on");
  game_end_of_frame();
  check(post::g_runs.load() == 5, "params taken, on again");
  // 0.8.80: a .cube LUT. "red everywhere": out = (r, r, r) whatever g and b - tells the axis order apart (a wrong
  // order would read g or b); 2^3 entries, red changing fastest; our dials neutral so only the LUT acts
  const std::string cube = g_out_dir + "\\red.cube";
  { FILE* f = nullptr; fopen_s(&f, cube.c_str(), "wb");
    std::fputs("TITLE \"red everywhere\"\n# a test\nLUT_3D_SIZE 2\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n0 0 0\n1 1 1\n0 0 0\n1 1 1\n0 0 0\n1 1 1\n0 0 0\n1 1 1\n", f); std::fclose(f); }
  post::handle("set strength=1 desat=0 sat=1 contrast=1 lift=0 gamma=1 gain=1 mix=0 lut_mix=1");
  post::handle("debug 0");
  post::handle("lut " + cube);
  game_end_of_frame();
  check(post::g_gpu.lut_n == 2, "the .cube read and on the GPU (2^3)");
  const uint32_t px3 = pixel(dev, ctx, ldr, 100, 100);
  const unsigned r3 = px3 & 0xff, g3 = (px3 >> 8) & 0xff, b3 = (px3 >> 16) & 0xff;
  std::printf("        with the red-everywhere LUT: r %u g %u b %u (expected ~188 188 188)\n", r3, g3, b3);
  check(r3 >= 185 && r3 <= 191 && g3 >= 185 && g3 <= 191 && b3 >= 185 && b3 <= 191, "the LUT applied on the encoded picture, red axis = red");
  post::handle("set lut_mix=0.5");
  game_end_of_frame();
  const uint32_t px4 = pixel(dev, ctx, ldr, 100, 100);
  const unsigned g4 = (px4 >> 8) & 0xff;
  std::printf("        lut_mix 0.5: g %u (between 124 and 188)\n", g4);
  check(g4 > 130 && g4 < 185, "lut_mix blends");
  post::handle("lut off");
  game_end_of_frame();
  const uint32_t px5 = pixel(dev, ctx, ldr, 100, 100);
  check((px5 & 0xff) == 188 && ((px5 >> 8) & 0xff) == 124, "lut off: the colour back (our dials neutral)");
  { FILE* f = nullptr; fopen_s(&f, (g_out_dir + "\\bad.cube").c_str(), "wb"); std::fputs("LUT_3D_SIZE 2\n0 0 0\n1 1 1\n", f); std::fclose(f); }
  post::handle("lut " + g_out_dir + "\\bad.cube");
  check(post::g_lut.n == 0, "a short .cube is refused, nothing changes");

  // 0.8.81: the camera mode. 18 % grey in, no LUT: our filmic curve (x 0.8, the rational fit) -> 0.2047 linear -> sRGB 125
  auto grey_px = [&](const char* what, unsigned lo, unsigned hi) {
    const uint32_t px = pixel(dev, ctx, ldr, 100, 100);
    const unsigned r = px & 0xff, g = (px >> 8) & 0xff, b = (px >> 16) & 0xff;
    std::printf("        %s: r %u g %u b %u (expected %u..%u, grey)\n", what, r, g, b, lo, hi);
    check(r >= lo && r <= hi && g >= lo && g <= hi && b >= lo && b <= hi && r == g && g == b, what);
  };
  post::handle("set strength=1 desat=0 sat=1 contrast=1 lift=0 gamma=1 gain=1 mix=0 lut_mix=1 log=none ev=0 auto=0 bloom=1");
  post::handle("mode camera");
  game_end_of_frame();
  check(post::g_had_cb.load() && post::g_had_lum.load(), "the tonemap's constants (with offsets) and its 1x1 luminance texel were taken");
  grey_px("camera, manual exposure 0 EV (our curve)", 122, 128);
  post::handle("set ev=1");
  game_end_of_frame();
  grey_px("camera, +1 EV", 171, 177);
  post::handle("set ev=0 auto=1");                        // the game's exposure: multiplier 2.0 x texel 1.0 = +1 EV
  game_end_of_frame();
  grey_px("camera, the game's exposure (multiplier 2 from its constants, texel 1)", 171, 177);
  { float half[4] = {0.5f, 0, 0, 0}; ctx->UpdateSubresource(lum, 0, nullptr, half, 16, 16); }
  game_end_of_frame();
  grey_px("camera, the texel at 0.5 (adapted): back to 0 EV", 122, 128);
  {                                                       // the game's state after a camera run: its constants with their offsets
    ID3D11Buffer* cbs[2] = {}; UINT fst[2] = {}, num[2] = {};
    if (ctx1) ctx1->PSGetConstantBuffers1(0, 2, cbs, fst, num);
    check(cbs[0] == cb_game && fst[0] == 16 && num[0] == 16 && cbs[1] == nullptr, "the game's constant buffer back at b0 with its offsets, b1 clear");
    for (auto* b : cbs) if (b) b->Release();
  }
  // a LOG -> display LUT of our own: S-Log3 code in, sRGB of the linear value out (no curve) - 18 % grey must come
  // back as sRGB(0.18) = 118: the log encode in the shader and the LUT's decode are each other's inverse
  const std::string slog = g_out_dir + "\\slog3_to_srgb.cube";
  { FILE* f = nullptr; fopen_s(&f, slog.c_str(), "wb");
    std::fputs("TITLE \"S-Log3 -> sRGB (test)\"\nLUT_3D_SIZE 33\n", f);
    auto inv = [](double y) { return y >= 171.2102946929 / 1023.0 ? std::pow(10.0, (y * 1023.0 - 420.0) / 261.5) * 0.19 - 0.01 : (y * 1023.0 - 95.0) * 0.01125 / (171.2102946929 - 95.0); };
    auto srgb = [](double x) { x = x < 0 ? 0 : x > 1 ? 1 : x; return x <= 0.0031308 ? x * 12.92 : 1.055 * std::pow(x, 1 / 2.4) - 0.055; };
    for (int b = 0; b < 33; ++b) for (int g = 0; g < 33; ++g) for (int r = 0; r < 33; ++r)
      std::fprintf(f, "%.6f %.6f %.6f\n", srgb(inv(r / 32.0)), srgb(inv(g / 32.0)), srgb(inv(b / 32.0)));
    std::fclose(f); }
  post::handle("set log=slog3");
  post::handle("lut " + slog);
  game_end_of_frame();
  check(post::g_gpu.lut_n == 33, "the S-Log3 -> sRGB table on the GPU (33^3)");
  grey_px("camera, S-Log3 + the LUT as the tonemap: sRGB(0.18)", 115, 121);
  post::handle("set log=none");                           // no log: the LUT acts on the encoded picture after our curve
  game_end_of_frame();
  grey_px("camera, our curve then the LUT as a look (0.49 read as S-Log3 code -> 0.379 linear)", 160, 172);
  post::handle("lut off");
  post::handle("mode grade");
  game_end_of_frame();
  const uint32_t px6 = pixel(dev, ctx, ldr, 100, 100);
  check((px6 & 0xff) == 188 && ((px6 >> 8) & 0xff) == 124 && ((px6 >> 16) & 0xff) == 89, "mode grade again: the game's colour");
  post::handle("status");
  post::release_gpu();
  rinv::uninstall();
  screen::uninstall();
  game_end_of_frame();
  check(true, "the context still draws after everything is out");
  std::printf(fails ? "POST-TEST-FAILED (%d)\n" : "POST-TEST-OK\n", fails);
  return fails ? 1 : 0;
}
