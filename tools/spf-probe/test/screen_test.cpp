// 0.8.8: screen_stream.hpp on a real D3D11 device (WARP, no GPU or game needed).
// The "game" creates the phone texture through the wrapped CreateTexture2D, a fake ImGui draw list (both ImDrawCmd
// layouts, 16-bit indices) is captured and rendered, the pixels are read back and checked; other textures must pass
// untouched. Build: cl /std:c++20 /EHsc /I<spf include> screen_test.cpp d3d11.lib   Run: screen_test.exe -> SCREEN-TEST-OK
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <d3d11.h>
#include <SPF/SPF_API/SPF_UI_API.h>
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <map>
#include <mutex>
#include <set>
#include <sstream>
#include <string>
#include <unordered_map>
#include <vector>

namespace {
void log_line(const char* tag, const std::string& msg) { std::printf("[%s] %s\n", tag, msg.c_str()); }
struct ImVecRaw { int Size; int Capacity; void* Data; };
struct ImDrawListRaw { ImVecRaw CmdBuffer, IdxBuffer, VtxBuffer; };
struct ImDrawVertRaw { float x, y, u, v; uint32_t col; };
std::atomic<float> g_phone_bright{1.0f};      // hud_overlay.hpp's brightness slider (full for the pixel checks)
std::atomic<double> g_screen_test_t0{-1.0};   // hud_overlay.hpp's SCREENTEST clock (0.9.2)
double screen_test_now() {
  return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}
bool writes_allowed() { return true; }
#include "../render_pass.hpp"
#include "../live_light.hpp"
#include "../screen_stream.hpp"

ID3D11Device* g_dev = nullptr;
ID3D11ShaderResourceView* g_white = nullptr;     // stands in for the font atlas (a white texture)

void* make_tex(const void*, size_t, int* w, int* h) {    // SPF_UI_API::UI_CreateTextureFromMemory
  g_white->AddRef(); if (w) *w = 1; if (h) *h = 1; return g_white;
}
void destroy_tex(void* p) { static_cast<ID3D11ShaderResourceView*>(p)->Release(); }

int fails = 0;
void check(bool ok, const char* what) { std::printf("%s %s\n", ok ? "  ok  " : "  FAIL", what); if (!ok) ++fails; }

// One fake draw list: a red rectangle (screen top-left quarter) + a green one (bottom-right), one command each,
// laid out like the given ImDrawCmd layout; vertex 0..3 belong to "earlier UI" (must not be captured).
struct FakeList {
  std::vector<char> cmds; std::vector<uint16_t> idx; std::vector<ImDrawVertRaw> vtx; ImDrawListRaw raw{};
  void quad(float x0, float y0, float x1, float y1, uint32_t col) {
    uint16_t b = (uint16_t)vtx.size();
    vtx.push_back({x0, y0, 0.5f, 0.5f, col}); vtx.push_back({x1, y0, 0.5f, 0.5f, col});
    vtx.push_back({x1, y1, 0.5f, 0.5f, col}); vtx.push_back({x0, y1, 0.5f, 0.5f, col});
    for (uint16_t k : {0, 1, 2, 0, 2, 3}) idx.push_back(b + k);
  }
  void cmd(const screen::CmdLayout& L, uint32_t io, uint32_t ec, bool via_texdata, void* texdata_block) {
    std::vector<char> c(L.stride, 0);
    float clip[4] = {0, 0, 4000, 4000};
    std::memcpy(c.data(), clip, 16);
    uint64_t id = reinterpret_cast<uint64_t>(g_white);
    if (L.texref && via_texdata) { uint64_t td = reinterpret_cast<uint64_t>(texdata_block); std::memcpy(c.data() + L.tex, &td, 8); }
    else std::memcpy(c.data() + (L.texref ? L.tex + 8 : L.tex), &id, 8);
    std::memcpy(c.data() + L.idx_off, &io, 4); std::memcpy(c.data() + L.elem, &ec, 4);
    cmds.insert(cmds.end(), c.begin(), c.end());
  }
  void finish(int ncmd) {
    raw.CmdBuffer = {ncmd, ncmd, cmds.data()};
    raw.IdxBuffer = {(int)idx.size(), (int)idx.size(), idx.data()};
    raw.VtxBuffer = {(int)vtx.size(), (int)vtx.size(), vtx.data()};
  }
};

uint32_t pixel(ID3D11DeviceContext* ctx, ID3D11Texture2D* tex, UINT x, UINT y) {
  D3D11_TEXTURE2D_DESC d; tex->GetDesc(&d);
  d.Usage = D3D11_USAGE_STAGING; d.BindFlags = 0; d.CPUAccessFlags = D3D11_CPU_ACCESS_READ; d.MiscFlags = 0;
  ID3D11Texture2D* st = nullptr; g_dev->CreateTexture2D(&d, nullptr, &st);
  ctx->CopyResource(st, tex);
  D3D11_MAPPED_SUBRESOURCE m{}; ctx->Map(st, 0, D3D11_MAP_READ, 0, &m);
  uint32_t v = *reinterpret_cast<const uint32_t*>(static_cast<const char*>(m.pData) + y * m.RowPitch + x * 4);
  ctx->Unmap(st, 0); st->Release();
  return v;                                              // B8G8R8A8 in memory: 0xAARRGGBB
}
}  // namespace

int main() {
  std::setvbuf(stdout, nullptr, _IONBF, 0);
  ID3D11DeviceContext* ctx = nullptr;
  if (FAILED(D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_WARP, nullptr, 0, nullptr, 0, D3D11_SDK_VERSION, &g_dev, nullptr, &ctx))) {
    std::printf("no WARP device\n"); return 2;
  }
  {   // the "font atlas": 1x1 white
    D3D11_TEXTURE2D_DESC d{1, 1, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_SHADER_RESOURCE, 0, 0};
    uint32_t white = 0xffffffff; D3D11_SUBRESOURCE_DATA s{&white, 4, 4};
    ID3D11Texture2D* t = nullptr; g_dev->CreateTexture2D(&d, &s, &t);
    g_dev->CreateShaderResourceView(t, nullptr, &g_white); t->Release();
  }
  SPF_UI_API ui{};
  ui.UI_CreateTextureFromMemory = make_tex;
  ui.UI_DestroyTexture = destroy_tex;
  screen::install(&ui);
  check(screen::g_vtbl != nullptr, "device found and CreateTexture2D wrapped");
  check(!screen::active(), "not active before the game makes the phone texture");

  // the game: some other texture, then our phone screen (immutable, sRGB, one level, from the DDS)
  std::vector<uint32_t> init(screen::TEX_W * screen::TEX_H, 0xff102030);
  D3D11_SUBRESOURCE_DATA sd{init.data(), screen::TEX_W * 4, 0};
  D3D11_TEXTURE2D_DESC other{512, 512, 1, 1, DXGI_FORMAT_B8G8R8A8_UNORM_SRGB, {1, 0}, D3D11_USAGE_IMMUTABLE, D3D11_BIND_SHADER_RESOURCE, 0, 0};
  ID3D11Texture2D* o = nullptr;
  g_dev->CreateTexture2D(&other, init.data() ? &sd : nullptr, &o);
  D3D11_TEXTURE2D_DESC od; o->GetDesc(&od);
  check(od.Usage == D3D11_USAGE_IMMUTABLE && !(od.BindFlags & D3D11_BIND_RENDER_TARGET), "other textures untouched");
  check(!screen::active(), "still waiting after another texture");
  D3D11_TEXTURE2D_DESC pd{screen::TEX_W, screen::TEX_H, 1, 1, DXGI_FORMAT_B8G8R8A8_UNORM_SRGB, {1, 0}, D3D11_USAGE_IMMUTABLE,
                          D3D11_BIND_SHADER_RESOURCE, 0, 0};
  ID3D11Texture2D* phone = nullptr;
  HRESULT hr = g_dev->CreateTexture2D(&pd, &sd, &phone);
  check(SUCCEEDED(hr) && phone, "the game's phone texture created");
  D3D11_TEXTURE2D_DESC got; phone->GetDesc(&got);
  check(got.Usage == D3D11_USAGE_DEFAULT && got.BindFlags == D3D11_BIND_SHADER_RESOURCE, "copyable, its bind flags untouched");
  check(screen::active(), "active");
  ID3D11ShaderResourceView* game_srv = nullptr;
  check(SUCCEEDED(g_dev->CreateShaderResourceView(phone, nullptr, &game_srv)), "the game can still sample it");

  char texdata[64] = {};                                  // ImTextureData: TexID at +16
  uint64_t white_id = reinterpret_cast<uint64_t>(g_white);
  std::memcpy(texdata + 16, &white_id, 8);
  for (int li = 0; li < 3; ++li) {
    const auto& L = screen::LAYOUTS[li];
    for (int via = 0; via < (L.texref ? 2 : 1); ++via) {
      FakeList fl;
      fl.quad(3000, 3000, 3010, 3010, 0xffffffff);        // earlier UI on the monitor (not ours)
      int v0 = (int)fl.vtx.size(), i0 = (int)fl.idx.size();
      fl.quad(0, 0, 282, 582, 0xff0000ff);                // ImGui ABGR: red, top-left quarter
      fl.quad(282, 582, 564, 1164, 0xff00ff00);           // green, bottom-right quarter
      fl.cmd(L, 0, (uint32_t)i0, via == 1, texdata);
      fl.cmd(L, (uint32_t)i0, (uint32_t)(fl.idx.size() - i0), via == 1, texdata);
      fl.finish(2);
      screen::g_layout = -1;
      screen::submit(&fl.raw, v0, i0, true);
      std::string name = std::string(L.name) + (via ? " via ImTextureData" : "");
      check(screen::g_layout == li, (name + ": layout detected").c_str());
      uint32_t tl = pixel(ctx, phone, 100, 100), br = pixel(ctx, phone, 500, 1100), mid = pixel(ctx, phone, 100, 1100);
      std::printf("        pixels: red area %08x  green area %08x  empty %08x\n", tl, br, mid);
      check((tl & 0x00ffffff) == 0x00ff0000, (name + ": red where drawn").c_str());
      check((br & 0x00ffffff) == 0x0000ff00, (name + ": green where drawn").c_str());
      check((mid & 0x00ffffff) == 0, (name + ": black elsewhere").c_str());
      check((fl.vtx[v0].col >> 24) == 0 && (fl.vtx[0].col >> 24) == 0xff, (name + ": hidden on the monitor, earlier UI kept").c_str());
    }
  }
  {   // the brightness slider scales the light (linear): 50 % of a red that is 255 when full
    FakeList fl;
    fl.quad(0, 0, 564, 1164, 0xff0000ff);
    fl.cmd(screen::LAYOUTS[0], 0, (uint32_t)fl.idx.size(), false, texdata);
    fl.finish(1);
    screen::g_layout = -1;
    g_phone_bright = 0.5f;
    screen::submit(&fl.raw, 0, 0, true);
    g_phone_bright = 1.0f;
    uint32_t px = pixel(ctx, phone, 100, 100), r = (px >> 16) & 0xff;
    std::printf("        pixel at 50 %%: %08x\n", px);
    check(r > 150 && r < 230 && (px & 0xffff) == 0, "brightness 50 %: dimmer red (sRGB of 0.5 linear ~ 188)");
  }
  {   // nonsense commands: skipped, no crash, still hidden
    FakeList fl;
    fl.quad(0, 0, 10, 10, 0xff0000ff);
    fl.cmds.assign(72, (char)0x7f);
    fl.finish(1);
    screen::g_layout = -1;
    screen::submit(&fl.raw, 0, 0, true);
    check(screen::g_layout == -1 && (fl.vtx[0].col >> 24) == 0, "garbage commands: frame skipped safely");
  }
  {   // 0.8.18 / 0.8.74: mod 0.6's DXT5 screen - made empty by the game, which KEEPS it; ours is a separate live dynamic
      // RGBA texture written each frame, bound in its place when the game binds the game's (PSSetShaderResources)
    D3D11_TEXTURE2D_DESC bd = pd;
    bd.Format = DXGI_FORMAT_BC3_UNORM_SRGB; bd.Usage = D3D11_USAGE_DEFAULT; bd.BindFlags = D3D11_BIND_SHADER_RESOURCE;
    ID3D11Texture2D* bc = nullptr;
    check(SUCCEEDED(g_dev->CreateTexture2D(&bd, nullptr, &bc)) && bc, "the game's compressed phone texture made");
    D3D11_TEXTURE2D_DESC got2{}; if (bc) bc->GetDesc(&got2);
    check(got2.Format == DXGI_FORMAT_BC3_UNORM_SRGB, "the game keeps its own compressed texture");
    D3D11_TEXTURE2D_DESC ours_d{};
    { std::lock_guard<std::mutex> lk(screen::g_mu); if (screen::g_tex) screen::g_tex->GetDesc(&ours_d); }
    check(ours_d.Format == DXGI_FORMAT_R8G8B8A8_UNORM_SRGB && ours_d.Usage == D3D11_USAGE_DYNAMIC &&
          ours_d.CPUAccessFlags == D3D11_CPU_ACCESS_WRITE, "ours: a live dynamic RGBA texture beside it");
    ID3D11ShaderResourceView* bsrv = nullptr;
    check(bc && SUCCEEDED(g_dev->CreateShaderResourceView(bc, nullptr, &bsrv)), "the game can sample its own");
    if (bsrv) {                                            // the game binds its screen: ours goes in its place
      ctx->PSSetShaderResources(3, 1, &bsrv);
      ID3D11ShaderResourceView* bound = nullptr;
      ctx->PSGetShaderResources(3, 1, &bound);
      check(bound && bound == screen::g_our_srv.load(), "bound at draw time: OUR live texture in its place");
      if (bound) bound->Release();
    }
    for (int k = 0; k < 4; ++k) {                          // staged: written one frame late, ~30 times a second
      FakeList fl;
      fl.quad(0, 0, 282, 582, 0xff0000ff);
      fl.quad(282, 582, 564, 1164, 0xff00ff00);
      fl.cmd(screen::LAYOUTS[0], 0, (uint32_t)fl.idx.size(), false, texdata);
      fl.finish(1);
      screen::g_layout = -1;
      screen::submit(&fl.raw, 0, 0, true);
      Sleep(40);
    }
    ID3D11Texture2D* live = nullptr;
    { std::lock_guard<std::mutex> lk(screen::g_mu); live = screen::g_tex; if (live) live->AddRef(); }
    if (live) {
      uint32_t tl = pixel(ctx, live, 100, 100), br = pixel(ctx, live, 500, 1100);   // R8G8B8A8 in memory: 0xAABBGGRR
      std::printf("        live texture: red area %08x  green area %08x\n", tl, br);
      check((tl & 0x00ffffff) == 0x000000ff && (br & 0x00ffffff) == 0x0000ff00, "the phone landed in the live texture");
      // 0.9.2 SCREENTEST: step 1 = pink straight into ours (swapped in), step 2 = the game's own bound (no swap)
      g_screen_test_t0 = screen_test_now() - 0.5;
      check(screen::test_stage() == 1, "screen test: step 1 first");
      FakeList fp;
      fp.quad(0, 0, 564, 1164, 0xff00ff00);
      fp.cmd(screen::LAYOUTS[0], 0, (uint32_t)fp.idx.size(), false, texdata);
      fp.finish(1);
      screen::g_layout = -1;
      screen::submit(&fp.raw, 0, 0, true);
      uint32_t pk = pixel(ctx, live, 300, 600);
      check((pk & 0x00ffffff) == 0x00ff00ff, "screen test step 1: our texture is pink");
      if (bsrv) {
        ID3D11ShaderResourceView* bound = nullptr;
        ctx->PSSetShaderResources(3, 1, &bsrv); ctx->PSGetShaderResources(3, 1, &bound);
        check(bound == screen::g_our_srv.load(), "screen test step 1: ours bound");
        if (bound) bound->Release();
        g_screen_test_t0 = screen_test_now() - 4.5;
        check(screen::test_stage() == 2, "screen test: step 2 after 4 s");
        bound = nullptr;
        ctx->PSSetShaderResources(3, 1, &bsrv); ctx->PSGetShaderResources(3, 1, &bound);
        check(bound == bsrv, "screen test step 2: the game's own texture bound (no swap)");
        if (bound) bound->Release();
      }
      g_screen_test_t0 = screen_test_now() - 30.0;
      check(screen::test_stage() == 0 && g_screen_test_t0.load() < 0, "screen test: over after 24 s");
      live->Release();
    }
    if (bc) {                                              // 0.9.2: the game's view as an array of one - ours copies it
      D3D11_SHADER_RESOURCE_VIEW_DESC ad{};
      ad.Format = DXGI_FORMAT_BC3_UNORM_SRGB; ad.ViewDimension = D3D11_SRV_DIMENSION_TEXTURE2DARRAY;
      ad.Texture2DArray.MipLevels = 1; ad.Texture2DArray.ArraySize = 1;
      ID3D11ShaderResourceView* asrv = nullptr;
      check(SUCCEEDED(g_dev->CreateShaderResourceView(bc, &ad, &asrv)) && asrv, "the game's array view of its own made");
      D3D11_SHADER_RESOURCE_VIEW_DESC od{};
      if (ID3D11ShaderResourceView* o = screen::g_our_srv.load()) o->GetDesc(&od);
      check(od.ViewDimension == D3D11_SRV_DIMENSION_TEXTURE2DARRAY && od.Format == DXGI_FORMAT_R8G8B8A8_UNORM_SRGB,
            "ours made the same way (an array of one, our format)");
      if (asrv) asrv->Release();
    }
    // 0.9.3: phone mod 0.7 - the game draws our picture (its phone_screen texture, bound) into ITS phone screen (a
    // 512 x 1024 render target, the drawable); the vent phone shows that drawable
    auto make_drawable = [&](ID3D11Texture2D** t, ID3D11RenderTargetView** rv, ID3D11ShaderResourceView** sv) {
      D3D11_TEXTURE2D_DESC dd{512, 1024, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM_SRGB, {1, 0}, D3D11_USAGE_DEFAULT,
                              D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE, 0, 0};
      g_dev->CreateTexture2D(&dd, nullptr, t);
      if (*t) { g_dev->CreateRenderTargetView(*t, nullptr, rv); g_dev->CreateShaderResourceView(*t, nullptr, sv); }
    };
    auto run_frames = [&](int frames) {
      for (int k = 0; k < frames; ++k) {
        FakeList fl;
        fl.quad(0, 0, 282, 582, 0xff0000ff);
        fl.quad(282, 582, 564, 1164, 0xff00ff00);
        fl.cmd(screen::LAYOUTS[0], 0, (uint32_t)fl.idx.size(), false, texdata);
        fl.finish(1);
        screen::g_layout = -1;
        screen::submit(&fl.raw, 0, 0, true);
        ctx->Flush();
      }
    };
    if (bsrv) {
      ID3D11Texture2D* drv = nullptr; ID3D11RenderTargetView* drv_rtv = nullptr; ID3D11ShaderResourceView* drv_srv = nullptr;
      make_drawable(&drv, &drv_rtv, &drv_srv);
      ID3D11RenderTargetView* big_rtv = nullptr;            // first into a frame-sized target: not a phone screen
      {
        D3D11_TEXTURE2D_DESC fd{1600, 900, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_RENDER_TARGET, 0, 0};
        ID3D11Texture2D* ft = nullptr;
        g_dev->CreateTexture2D(&fd, nullptr, &ft);
        if (ft) { g_dev->CreateRenderTargetView(ft, nullptr, &big_rtv); ft->Release(); }
      }
      ctx->OMSetRenderTargets(1, &big_rtv, nullptr);
      ctx->PSSetShaderResources(3, 1, &bsrv);
      check(screen::g_ui_res.load() == nullptr, "drawable: a frame-sized target is not taken for the phone screen");
      ctx->OMSetRenderTargets(1, &drv_rtv, nullptr);         // the game's UI pass: our picture into its phone screen
      ctx->PSSetShaderResources(3, 1, &bsrv);
      check(screen::g_ui_res.load() == drv, "drawable: learnt when the game draws our picture into it");
      ID3D11RenderTargetView* none = nullptr;
      ctx->OMSetRenderTargets(1, &none, nullptr);
      const float dark[4] = {0, 0, 0, 1};
      ctx->ClearRenderTargetView(drv_rtv, dark);             // the game's picture of it stayed dark (our picture read black)
      run_frames(400);
      check(screen::g_ui_direct.load(), "drawable stays dark: 'direct' switched on");
      ctx->PSSetShaderResources(4, 1, &drv_srv);             // the 3D phone samples it: our phone copied in first
      uint32_t top = pixel(ctx, drv, 100, 200), bottom = pixel(ctx, drv, 450, 950);
      std::printf("        the game's phone screen: top %08x  bottom %08x\n", top, bottom);
      check((top & 0x00ffffff) == 0x000000ff && (bottom & 0x00ffffff) == 0x0000ff00,
            "direct: our phone in the game's phone screen, stretched to its size");
      // the other case: the game's own drawing of our picture lands (the drawable is bright) - nothing copied
      screen::ui_release();
      ID3D11Texture2D* drv2 = nullptr; ID3D11RenderTargetView* drv2_rtv = nullptr; ID3D11ShaderResourceView* drv2_srv = nullptr;
      make_drawable(&drv2, &drv2_rtv, &drv2_srv);
      ctx->OMSetRenderTargets(1, &drv2_rtv, nullptr);
      ctx->PSSetShaderResources(3, 1, &bsrv);
      check(screen::g_ui_res.load() == drv2, "drawable: a new one learnt (another truck)");
      ctx->OMSetRenderTargets(1, &none, nullptr);
      const float blue[4] = {0.1f, 0.2f, 0.9f, 1};
      ctx->ClearRenderTargetView(drv2_rtv, blue);
      run_frames(200);
      check(screen::g_gpu.ui_decided && !screen::g_ui_direct.load(), "the game draws our picture itself: no 'direct'");
      ctx->PSSetShaderResources(4, 1, &drv2_srv);
      check((pixel(ctx, drv2, 100, 200) & 0x00ffffff) == (pixel(ctx, drv2, 450, 950) & 0x00ffffff), "and nothing copied over it");
      for (IUnknown* u : std::initializer_list<IUnknown*>{drv, drv_rtv, drv_srv, drv2, drv2_rtv, drv2_srv, big_rtv})
        if (u) u->Release();
    }
    if (bsrv) bsrv->Release();
    if (bc) bc->Release();
  }
  {   // 0.8.78: ATS draws the world - the phone with it - on another device than SPF's (the "DXGI display backend"):
      // the device that makes the phone texture gets the bind wrapper on its own context, with its own original
    ID3D11Device* rdev = nullptr;
    ID3D11DeviceContext* rctx = nullptr;
    check(SUCCEEDED(D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_WARP, nullptr, 0, nullptr, 0, D3D11_SDK_VERSION, &rdev, nullptr, &rctx)),
          "the renderer's device");
    void** rvt = *reinterpret_cast<void***>(rctx);
    void* const r_orig = rvt[8];
    D3D11_TEXTURE2D_DESC bd = pd;
    bd.Format = DXGI_FORMAT_BC3_UNORM_SRGB; bd.Usage = D3D11_USAGE_DEFAULT; bd.BindFlags = D3D11_BIND_SHADER_RESOURCE;
    ID3D11Texture2D* bc = nullptr;
    check(SUCCEEDED(rdev->CreateTexture2D(&bd, nullptr, &bc)) && bc, "the renderer makes the phone texture");
    check(rvt[8] == reinterpret_cast<void*>(&screen::ps_set_srv), "the renderer's context got the bind wrapper");
    check(screen::g_n_srv_hooks.load() == 2 && screen::g_srv_hooks[1].orig == reinterpret_cast<screen::PSSetSRV>(r_orig),
          "its own original kept (two contexts)");
    ID3D11ShaderResourceView* rsrv = nullptr;
    rdev->CreateShaderResourceView(bc, nullptr, &rsrv);
    const long before = screen::g_bind_hits.load();
    if (rsrv) {
      rctx->PSSetShaderResources(0, 1, &rsrv);
      ID3D11ShaderResourceView* bound = nullptr;
      rctx->PSGetShaderResources(0, 1, &bound);
      check(bound && bound == screen::g_our_srv.load(), "the renderer's bind swapped to OUR live texture");
      if (bound) bound->Release();
      ID3D11ShaderResourceView* other_srv = nullptr;   // an ordinary texture on the renderer: untouched
      g_dev->CreateShaderResourceView(o, nullptr, &other_srv);
      ctx->PSSetShaderResources(0, 1, &other_srv);
      ctx->PSGetShaderResources(0, 1, &bound);
      check(bound == other_srv, "the display's ordinary binds untouched");
      if (bound) bound->Release();
      if (other_srv) other_srv->Release();
      rsrv->Release();
    }
    check(screen::g_bind_hits.load() > before, "the swap counted (the log line in the game)");
    screen::uninstall();
    check(rvt[8] == r_orig, "after uninstall the renderer's context is as before");
    if (bc) bc->Release();
    rctx->Release();
    rdev->Release();
  }
  ID3D11Texture2D* again = nullptr;
  g_dev->CreateTexture2D(&pd, &sd, &again);
  D3D11_TEXTURE2D_DESC ad; again->GetDesc(&ad);
  check(ad.Usage == D3D11_USAGE_IMMUTABLE, "after uninstall the device is as before");
  again->Release(); game_srv->Release(); phone->Release(); o->Release();
  std::printf(fails ? "SCREEN-TEST-FAILED (%d)\n" : "SCREEN-TEST-OK\n", fails);
  return fails ? 1 : 0;
}
