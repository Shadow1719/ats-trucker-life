// 0.8.8: the phone UI on a real screen in the cab (REQ_052, proof of concept). Written from scratch.
// Included by hud_overlay.hpp (inside probe_plugin.cpp's anonymous namespace, after log_line); <d3d11.h> comes from the
// top of probe_plugin.cpp.
//
// Our mod's phone accessory (zz_trucker_life_phone) samples /vehicle/truck/share/trucker_life/phone_screen.tobj: a
// 564x1164, one-level, uncompressed texture - a size nothing else in the game uses. Here:
//  1. the D3D11 device comes from a 1x1 texture SPF creates for us (on DX11 its id is an ID3D11ShaderResourceView*;
//     checked with QueryInterface before use - on another renderer we stop and say so in the log);
//  2. the device's CreateTexture2D is wrapped: a texture of exactly that size is created as a render target (usage
//     default) - every other texture passes untouched;
//  3. every frame the phone is drawn by the same code as the overlay into SPF's draw list at (0,0), scale 2; its
//     vertices / indices / commands are copied, rendered into the texture by a tiny renderer of our own, and made
//     invisible on screen (alpha 0).
// Dear ImGui's ImDrawCmd differs between versions (SPF builds the docking branch): the layout is detected and checked
// every frame and memory is only read through guarded copies; when anything does not add up the frame is skipped and
// logged. Only our own texture is ever written.
#ifdef _WIN32
#include "smoke_tex.hpp"                       // 0.8.85: the engine smoke's sprite texture, swapped the same way
namespace screen {

constexpr UINT TEX_W = 564, TEX_H = 1164;   // the phone's screen area (282 x 582 phone units) at 2 px per unit
constexpr float SCALE = 2.0f;

using CreateTex2D = HRESULT(STDMETHODCALLTYPE*)(ID3D11Device*, const D3D11_TEXTURE2D_DESC*, const D3D11_SUBRESOURCE_DATA*,
                                                ID3D11Texture2D**);

std::mutex g_mu;                             // the captured texture: set on whatever thread the game loads on
ID3D11Texture2D* g_tex = nullptr;           // the game's phone screen (we hold one reference)
DXGI_FORMAT g_fmt = DXGI_FORMAT_UNKNOWN;
bool g_dyn = false;                          // 0.8.18: our own dynamic texture in place of the game's (written by Map)
std::atomic<int> g_gen{0};
ID3D11Device* g_dev = nullptr;
void** g_vtbl = nullptr;
CreateTex2D g_orig = nullptr;
// 0.8.20: the game makes its view of the screen with the format it asked for (BC3) - on our RGBA texture that view is
// refused and the phone shows its stand-in picture. CreateShaderResourceView (vtable slot 7) is wrapped too: a view of
// our texture gets our format.
using CreateSrv = HRESULT(STDMETHODCALLTYPE*)(ID3D11Device*, ID3D11Resource*, const D3D11_SHADER_RESOURCE_VIEW_DESC*,
                                              ID3D11ShaderResourceView**);
CreateSrv g_orig_srv = nullptr;
std::atomic<int> g_srv_logs{0};
std::atomic<int> g_dyn_logs{0};
std::atomic<int> g_shape_logs{0};
int g_tries = 0;
bool g_off = false;                          // gave up for this session (not D3D11 / no device)
// 0.8.74 (the maintainer: "replicate snowymoon's technique" - the screen stayed black since 0.73.29): the game KEEPS its own
// phone texture; ours is a separate dynamic one, and at draw time, when the engine binds the game's screen texture to
// a pixel shader (ID3D11DeviceContext::PSSetShaderResources, vtable slot 8), ours goes in its place. Replacing the
// texture at creation never reached the picture - the engine drew another copy.
std::atomic<ID3D11Resource*> g_game_res{nullptr};          // the game's phone screen texture (we hold one reference)
std::atomic<ID3D11ShaderResourceView*> g_our_srv{nullptr};  // our live screen's view
using PSSetSRV = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, UINT, UINT, ID3D11ShaderResourceView* const*);
PSSetSRV g_orig_ps_srv = nullptr;
void** g_ctx_vtbl = nullptr;
std::atomic<long> g_bind_hits{0};
// 0.9.3 (phone mod 0.7 - the maintainer: "do it like Prism, it has to work"): the vent phone is a real game screen now, made
// like the game's own cellphone GPS (accessory_addon_int_ui_data): the game renders our UI script - one image of
// phone_screen.tobj, which the swap above makes our live phone - into ITS screen texture (the "drawable"), and the
// phone's screen shows that texture, the way every working screen in the game does. The drawable is learnt when the
// game draws our picture into it (the render target bound while our picture is bound). render() then looks into it
// now and then: when it holds no picture of ours, the phone is copied straight into it before the game samples it
// ("direct").
std::atomic<ID3D11Resource*> g_ui_res{nullptr};     // the game's screen texture of our phone (one reference)
std::atomic<ID3D11Resource*> g_ui_copy{nullptr};    // our phone in the drawable's shape (render()'s, for "direct")
std::atomic<bool> g_ui_direct{false};
std::atomic<unsigned> g_present_n{0};               // one per frame (render()), so "direct" copies once a frame
std::atomic<int> g_ui_skip_logs{0};
// 0.9.66 (2026-11-07, the lesson of a public in-cab screen mod - ideas only; phone mod 0.8: the live picture is an
// UNCOMPRESSED B8G8R8A8 sRGB texture, one mip): the game keeps its texture exactly as it made it, and our phone is
// copied INTO it right when the game binds it for drawing, on the context of the device that made it. ATS draws on
// another device than SPF's (0.8.78): a copy between two devices' textures is undefined - the likely black of every
// earlier try. So our picture is drawn on SPF's device into a texture SHARED with the game's device (keyed mutex:
// we write with key 0 and hand over key 1; the bind takes key 1 without waiting, copies, gives key 0 back - a frame
// not ready keeps the last picture). One device for both: the copy is direct.
std::atomic<ID3D11Resource*> g_copy_tex{nullptr};   // the game's (uncompressed) phone texture (one reference)
std::atomic<ID3D11Device*> g_copy_dev{nullptr};     // the device that made it (one reference)
std::atomic<ID3D11Texture2D*> g_share_dst{nullptr};  // our picture as the game's device sees it (opened shared)
std::atomic<IDXGIKeyedMutex*> g_share_km{nullptr};   // its keyed mutex on the game's device
std::atomic<unsigned> g_copy_done_at{~0u};
std::atomic<long> g_copy_hits{0};
// 0.8.78: ATS draws the world - the cab phone with it - on another D3D11 device than the one SPF hands us ("DXGI display
// backend", render_inventory.hpp): wrapping only that device's context, the swap never saw the phone being drawn. The
// wrapper goes on the immediate context of the device that makes the phone texture too. Every context has its own
// table (test/two_devices_probe.cpp) with its own PSSetShaderResources in it, and is used from one thread: each gets
// its own original and its own view -> resource cache.
struct SrvHook { void** vt = nullptr; PSSetSRV orig = nullptr; };
constexpr int MAX_SRV_HOOKS = 4;
SrvHook g_srv_hooks[MAX_SRV_HOOKS];
std::atomic<int> g_n_srv_hooks{0};
std::mutex g_srv_hook_mu;
bool hook_srv(ID3D11DeviceContext* ctx, const char* why);   // below
inline int srv_hook_of(ID3D11DeviceContext* c) {
  void** vt = *reinterpret_cast<void***>(c);
  const int n = g_n_srv_hooks.load(std::memory_order_acquire);
  for (int i = 0; i < n; ++i)
    if (g_srv_hooks[i].vt == vt) return i;
  return -1;
}

// 0.9.2: SCREENTEST (hud_overlay.hpp) - 1 = our texture filled pink and swapped in, 2 = no swap (the game's own
// picture: the mod's dark stand-in with a blue bar on top, if the game ever filled it), 3 = the phone as usual; 4 s
// each, twice. 0 = no test.
constexpr double TEST_STEP_S = 4.0;
constexpr int TEST_STEPS = 6;
std::atomic<int> g_test_logged{0};
inline int test_stage() {
  const double t0 = g_screen_test_t0.load(std::memory_order_relaxed);
  if (t0 < 0) return 0;
  const int k = (int)((screen_test_now() - t0) / TEST_STEP_S);
  if (k < 0 || k >= TEST_STEPS) {
    g_screen_test_t0 = -1.0;
    if (g_test_logged.exchange(0) != 0) log_line("screen", "screen test over");
    return 0;
  }
  const int st = 1 + k % 3;
  if (g_test_logged.exchange(k + 1) != k + 1)
    log_line("screen", std::string("screen test step ") + std::to_string(k + 1) + ": " +
                       (st == 1 ? "pink (our texture, swapped in)" : st == 2 ? "the game's own picture (no swap)" : "the phone"));
  return st;
}

ULONG refs(IUnknown* u) { u->AddRef(); return u->Release() - 1; }   // minus the reference render() holds
std::string hexs(long v) { char b[16]; std::snprintf(b, sizeof b, "0x%08lx", (unsigned long)v); return b; }

std::atomic<int> g_game_view_logs{0};

// 0.9.2: the game's own view of its phone screen - how it looks is logged, and when it is not a plain 2D view (an
// array, other mips) ours is made the same way: a shader that reads an array through a plain 2D view reads black
void mirror_game_view(ID3D11Device* self, const D3D11_SHADER_RESOURCE_VIEW_DESC* d, HRESULT hr) {
  if (g_game_view_logs.fetch_add(1) < 3) {
    std::string s = "the game's own view of its phone screen: ";
    if (!d) s += "no description (a plain 2D view)";
    else
      s += "dimension " + std::to_string((int)d->ViewDimension) + ", format " + std::to_string((int)d->Format) +
           (d->ViewDimension == D3D11_SRV_DIMENSION_TEXTURE2D
                ? ", mips " + std::to_string((int)d->Texture2D.MostDetailedMip) + "+" + std::to_string((int)d->Texture2D.MipLevels)
                : d->ViewDimension == D3D11_SRV_DIMENSION_TEXTURE2DARRAY
                      ? ", array " + std::to_string((int)d->Texture2DArray.FirstArraySlice) + "+" + std::to_string((int)d->Texture2DArray.ArraySize)
                      : std::string());
    log_line("screen", s + (SUCCEEDED(hr) ? "" : " (refused " + hexs(hr) + ")"));
  }
  if (!d || FAILED(hr) || d->ViewDimension == D3D11_SRV_DIMENSION_TEXTURE2D) return;
  ID3D11Texture2D* ours = nullptr;
  DXGI_FORMAT fmt = DXGI_FORMAT_UNKNOWN;
  {
    std::lock_guard<std::mutex> lk(g_mu);
    if (!g_dyn || !g_tex) return;
    ours = g_tex; ours->AddRef(); fmt = g_fmt;
  }
  D3D11_SHADER_RESOURCE_VIEW_DESC m{};
  m.Format = fmt;
  if (d->ViewDimension == D3D11_SRV_DIMENSION_TEXTURE2DARRAY) {
    m.ViewDimension = D3D11_SRV_DIMENSION_TEXTURE2DARRAY;
    m.Texture2DArray.MostDetailedMip = 0; m.Texture2DArray.MipLevels = 1;
    m.Texture2DArray.FirstArraySlice = 0; m.Texture2DArray.ArraySize = 1;
  } else {
    ours->Release();
    log_line("screen", "the game's view is of a kind ours cannot copy: ours stays a plain 2D view");
    return;
  }
  ID3D11ShaderResourceView* v = nullptr;
  if (SUCCEEDED(g_orig_srv(self, ours, &m, &v)) && v) {
    if (ID3D11ShaderResourceView* old = g_our_srv.exchange(v)) old->Release();
    log_line("screen", "our view now made like the game's (a texture array of one)");
  }
  ours->Release();
}

HRESULT STDMETHODCALLTYPE create_srv(ID3D11Device* self, ID3D11Resource* res, const D3D11_SHADER_RESOURCE_VIEW_DESC* d,
                                     ID3D11ShaderResourceView** out) {
  if (res && res == g_game_res.load()) {              // 0.9.2: the game's own view of its phone screen
    HRESULT hr = g_orig_srv(self, res, d, out);
    mirror_game_view(self, d, hr);
    return hr;
  }
  DXGI_FORMAT fmt = DXGI_FORMAT_UNKNOWN;
  {
    std::lock_guard<std::mutex> lk(g_mu);
    if (g_dyn && g_tex && res == static_cast<ID3D11Resource*>(g_tex)) fmt = g_fmt;
  }
  if (fmt == DXGI_FORMAT_UNKNOWN) return g_orig_srv(self, res, d, out);
  if (!d || d->Format == fmt) {
    HRESULT hr = g_orig_srv(self, res, d, out);
    if (g_srv_logs.fetch_add(1) < 4)
      log_line("screen", std::string("the game's view of the phone screen: ") + (d ? "our format" : "no description") +
                         (SUCCEEDED(hr) ? " (ok)" : " (refused " + hexs(hr) + ")"));
    return hr;
  }
  D3D11_SHADER_RESOURCE_VIEW_DESC m = *d;
  m.Format = fmt;
  if (m.ViewDimension == D3D11_SRV_DIMENSION_TEXTURE2D) { m.Texture2D.MostDetailedMip = 0; m.Texture2D.MipLevels = 1; }
  HRESULT hr = g_orig_srv(self, res, &m, out);
  if (g_srv_logs.fetch_add(1) < 4)
    log_line("screen", "the game's view of the phone screen: format " + std::to_string((int)d->Format) + " -> " +
                       std::to_string((int)fmt) + (SUCCEEDED(hr) ? " (ok)" : " (refused " + hexs(hr) + ")"));
  return hr;
}

HRESULT STDMETHODCALLTYPE create_tex2d(ID3D11Device* self, const D3D11_TEXTURE2D_DESC* d, const D3D11_SUBRESOURCE_DATA* init,
                                       ID3D11Texture2D** out) {
  // 0.8.85: the engine smoke's sprite texture (smoke_tex.hpp): the game's own is made as it asked, ours next to it
  if (d && out && d->Width == smoke::W && d->Height == smoke::H && d->ArraySize == 1 && d->SampleDesc.Count == 1 &&
      d->Usage != D3D11_USAGE_STAGING && !d->CPUAccessFlags && (d->BindFlags & D3D11_BIND_SHADER_RESOURCE)) {
    HRESULT hr = g_orig(self, d, init, out);
    if (SUCCEEDED(hr) && *out && g_orig_ps_srv && smoke::adopt(self, d, *out, g_orig, g_orig_srv)) {
      ID3D11DeviceContext* ic = nullptr;               // the device that made it draws it: its context gets the swap
      self->GetImmediateContext(&ic);
      if (ic) { hook_srv(ic, self == g_dev ? "SPF's device" : "the device that made the smoke texture (the renderer)"); ic->Release(); }
    }
    return hr;
  }
  // 0.8.22 diagnostics (the live texture gets the phone, yet the vent phone stays black): every other texture with the
  // phone screen's shape (any size, mips, usage) is logged - the game may draw another one than the one we replace
  if (d && out && d->Width && d->Height && (uint64_t)d->Width * TEX_H == (uint64_t)d->Height * TEX_W &&
      !(d->Width == TEX_W && d->Height == TEX_H && d->MipLevels == 1 && d->Usage != D3D11_USAGE_STAGING && !d->CPUAccessFlags) &&
      g_shape_logs.fetch_add(1) < 16)
    log_line("screen", "another texture of the phone's shape: " + std::to_string(d->Width) + "x" + std::to_string(d->Height) +
                       ", format " + std::to_string((int)d->Format) + ", mips " + std::to_string(d->MipLevels) + ", usage " +
                       std::to_string((int)d->Usage) + ", bind " + std::to_string(d->BindFlags) + ", cpu " +
                       std::to_string(d->CPUAccessFlags) + (init ? ", with data" : ", empty"));
  if (!d || !out || d->Width != TEX_W || d->Height != TEX_H || d->ArraySize != 1 || d->MipLevels != 1 || d->SampleDesc.Count != 1 ||
      d->Usage == D3D11_USAGE_STAGING || d->CPUAccessFlags || !(d->BindFlags & D3D11_BIND_SHADER_RESOURCE))
    return g_orig(self, d, init, out);                // only a texture the game samples (not a copy someone reads back)
  // 0.8.18 (mod 0.6: the screen is DXT5 now): a compressed texture the game makes EMPTY and fills later from its
  // texture streamer - the step that left our screen black. It gets a dynamic RGBA texture of ours instead: the game's
  // later upload cannot land in a dynamic texture, our Map(WRITE_DISCARD) every frame does. (The lesson of
  // PrismTextureStreamer, read only - no code of it here.)
  const DXGI_FORMAT bf = d->Format;
  const bool bc = bf == DXGI_FORMAT_BC3_UNORM || bf == DXGI_FORMAT_BC3_UNORM_SRGB || bf == DXGI_FORMAT_BC1_UNORM ||
                  bf == DXGI_FORMAT_BC1_UNORM_SRGB || bf == DXGI_FORMAT_BC7_UNORM || bf == DXGI_FORMAT_BC7_UNORM_SRGB;
  if (bc && d->Usage == D3D11_USAGE_DEFAULT) {
    const bool srgb = bf == DXGI_FORMAT_BC3_UNORM_SRGB || bf == DXGI_FORMAT_BC1_UNORM_SRGB || bf == DXGI_FORMAT_BC7_UNORM_SRGB;
    HRESULT hr = g_orig(self, d, init, out);             // 0.8.74: the game's own texture, as it asked
    if (FAILED(hr) || !*out || !g_orig_ps_srv) return hr;  // no draw-time swap available: the game's picture stays
    D3D11_TEXTURE2D_DESC m = *d;
    m.Format = srgb ? DXGI_FORMAT_R8G8B8A8_UNORM_SRGB : DXGI_FORMAT_R8G8B8A8_UNORM;
    m.Usage = D3D11_USAGE_DYNAMIC; m.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
    m.BindFlags = D3D11_BIND_SHADER_RESOURCE; m.MiscFlags = 0;
    ID3D11Texture2D* ours = nullptr;
    ID3D11ShaderResourceView* view = nullptr;
    if (FAILED(g_orig(self, &m, nullptr, &ours)) || !ours ||
        FAILED((g_orig_srv ? g_orig_srv(self, ours, nullptr, &view) : self->CreateShaderResourceView(ours, nullptr, &view))) || !view) {
      if (ours) ours->Release();
      log_line("screen", "our live phone texture could not be made: the game's own picture stays");
      return hr;
    }
    (*out)->AddRef();
    {
      std::lock_guard<std::mutex> lk(g_mu);
      if (g_tex) g_tex->Release();
      g_tex = ours; g_fmt = m.Format; g_dyn = true;
    }
    if (ID3D11Resource* old = g_game_res.exchange(*out)) old->Release();
    if (ID3D11ShaderResourceView* old = g_our_srv.exchange(view)) old->Release();
    int gen = ++g_gen;
    log_line("screen", "phone screen (#" + std::to_string(gen) + "): the game keeps its texture (format " +
                       std::to_string((int)bf) + (init ? ", with data" : ", empty") + "); ours (format " +
                       std::to_string((int)m.Format) + ", dynamic) is bound in its place at draw time");
    ID3D11DeviceContext* ic = nullptr;                   // 0.8.78: the device that made it draws it - its context too
    self->GetImmediateContext(&ic);
    if (ic) {
      hook_srv(ic, self == g_dev ? "SPF's device" : "the device that made the phone texture (the renderer)");
      ic->Release();
    }
    return hr;
  }
  // 0.8.12: the game's texture keeps the description it asked for (0.8.8-0.8.11 made it a render target: the drawing
  // landed in it, yet the game showed it black). We draw into our own target and copy over it; only an immutable
  // texture becomes default, since nothing can be copied into an immutable one.
  D3D11_TEXTURE2D_DESC m = *d;
  if (m.Usage == D3D11_USAGE_IMMUTABLE) m.Usage = D3D11_USAGE_DEFAULT;
  HRESULT hr = g_orig(self, &m, init, out);
  if (FAILED(hr) || !*out) {
    log_line("screen", "our phone texture could not be made copyable (format " + std::to_string((int)d->Format) +
                       ", " + hexs(hr) + "): left as the game made it");
    return g_orig(self, d, init, out);
  }
  (*out)->AddRef();
  {
    std::lock_guard<std::mutex> lk(g_mu);
    if (g_tex) g_tex->Release();
    g_tex = *out;
    g_fmt = m.Format;
    g_dyn = false;
  }
  // 0.9.66: copied in at bind time, on the context of the device that made it (its own device - see g_copy_tex)
  (*out)->AddRef();
  if (ID3D11Resource* old = g_copy_tex.exchange(*out)) old->Release();
  self->AddRef();
  if (ID3D11Device* old = g_copy_dev.exchange(self)) old->Release();
  if (ID3D11Texture2D* old = g_share_dst.exchange(nullptr)) old->Release();   // made again for the new texture
  if (IDXGIKeyedMutex* old = g_share_km.exchange(nullptr)) old->Release();
  {
    ID3D11DeviceContext* ic = nullptr;
    self->GetImmediateContext(&ic);
    if (ic) { hook_srv(ic, self == g_dev ? "SPF's device" : "the device that made the phone texture (the renderer)"); ic->Release(); }
  }
  int gen = ++g_gen;
  log_line("screen", "phone screen texture created by the game (#" + std::to_string(gen) + ", format " +
                     std::to_string((int)m.Format) + ", usage " + std::to_string((int)d->Usage) + " -> " + std::to_string((int)m.Usage) + ", bind " +
                     std::to_string((int)d->BindFlags) + " kept): live");
  return hr;
}

// 0.9.3: our picture is being drawn - into the game's screen of our phone, when the target is phone-shaped (1 : 2,
// the mod's 512 x 1024). Anything else (the old plain-material phone draws into the frame itself) is left alone.
void learn_drawable(ID3D11DeviceContext* c) {
  ID3D11RenderTargetView* rtv = nullptr;
  c->OMGetRenderTargets(1, &rtv, nullptr);
  if (!rtv) return;
  ID3D11Resource* r = nullptr;
  rtv->GetResource(&r);
  rtv->Release();
  if (!r) return;
  if (r == g_ui_res.load()) { r->Release(); return; }
  ID3D11Texture2D* t = nullptr;
  D3D11_TEXTURE2D_DESC d{};
  if (FAILED(r->QueryInterface(__uuidof(ID3D11Texture2D), reinterpret_cast<void**>(&t))) || !t) { r->Release(); return; }
  t->GetDesc(&d);
  t->Release();
  ID3D11Device* dc = nullptr;
  c->GetDevice(&dc);
  const bool same = dc == g_dev;
  if (dc) dc->Release();
  if (d.Height != 2 * d.Width || d.Width < 64 || d.Width > 2048 || d.ArraySize != 1 || d.SampleDesc.Count != 1 || !same) {
    if (g_ui_skip_logs.fetch_add(1) < 3)
      log_line("screen", "our picture drawn into a " + std::to_string(d.Width) + "x" + std::to_string(d.Height) +
                         (same ? "" : " (another device)") + " target - not a phone screen (the old phone mod?)");
    r->Release();
    return;
  }
  if (ID3D11Resource* old = g_ui_res.exchange(r)) old->Release();
  log_line("screen", "the game draws our picture into its phone screen: " + std::to_string(d.Width) + "x" +
                     std::to_string(d.Height) + ", format " + std::to_string((int)d.Format) + ", mips " +
                     std::to_string(d.MipLevels) + ", bind " + std::to_string(d.BindFlags) + ", misc " +
                     std::to_string(d.MiscFlags) + " - the vent phone shows that texture");
}

// 0.8.74: every pixel-shader texture bind - the game's phone screen becomes ours. Each wrapped context is used from its
// own thread; a view -> resource cache per context, cleared when the game makes a new phone texture.
void STDMETHODCALLTYPE ps_set_srv(ID3D11DeviceContext* c, UINT start, UINT n, ID3D11ShaderResourceView* const* v) {
#ifndef TL_BASE                                  // 0.9.47: the Base core has no light passes
  post::on_srv(c, start, n, v);                  // 0.8.79: our pass learns the tonemap's inputs here
  light::on_srv(c, start, n, v);                 // 0.8.83: the live light learns the sun pass's inputs here
#endif
  const int hk = srv_hook_of(c);
  const PSSetSRV orig = hk >= 0 ? g_srv_hooks[hk].orig : g_orig_ps_srv;   // a table we do not know: never expected
  ID3D11Resource* game = g_game_res.load();
  ID3D11ShaderResourceView* ours = g_our_srv.load();
  if (!game || !ours) game = nullptr;                   // the phone pair, only when complete
  if (game && g_screen_test_t0.load(std::memory_order_relaxed) >= 0 && test_stage() == 2) game = nullptr;   // 0.9.2
  ID3D11Resource* sgame = smoke::g_on.load() ? smoke::g_game.load() : nullptr;   // 0.8.85: the smoke pair
  ID3D11ShaderResourceView* sours = smoke::g_ours.load();
  if (!sgame || !sours) sgame = nullptr;
  ID3D11Resource* ui = g_ui_direct.load() ? g_ui_res.load() : nullptr;   // 0.9.3: the game's phone screen, "direct"
  ID3D11Resource* copyt = g_share_dst.load() ? g_copy_tex.load() : nullptr;   // 0.9.66: copied in at bind
  if ((!game && !sgame && !ui && !copyt) || !v || n == 0 || n > 128) return orig(c, start, n, v);
  static int seen_gen[MAX_SRV_HOOKS] = {-1, -1, -1, -1};
  static std::unordered_map<void*, void*> caches[MAX_SRV_HOOKS];   // thousands of binds a frame: a hash, not a tree
  const int gen = g_gen.load() * 1000 + smoke::g_gen.load();       // either texture remade: the caches start over
  if (hk >= 0 && gen != seen_gen[hk]) { caches[hk].clear(); seen_gen[hk] = gen; }
  ID3D11ShaderResourceView* tmp[128];
  bool hit = false, shit = false, uihit = false, copyhit = false;
  UINT hit_slot = 0;
  for (UINT i = 0; i < n; ++i) {
    ID3D11ShaderResourceView* sv = v[i];
    tmp[i] = sv;
    if (!sv || sv == ours || sv == sours) continue;
    void* res = nullptr;
    if (hk < 0) {                                  // no cache of ours for it
      ID3D11Resource* r = nullptr;
      sv->GetResource(&r);
      res = r;
      if (r) r->Release();
    } else {
      auto& cache = caches[hk];
      auto it = cache.find(sv);
      if (it == cache.end()) {
        ID3D11Resource* r = nullptr;
        sv->GetResource(&r);
        res = r;
        if (r) r->Release();
        if (cache.size() > 20000) cache.clear();
        cache[sv] = res;
      } else {
        res = it->second;
      }
    }
    if (game && res == game) { tmp[i] = ours; hit = true; hit_slot = start + i; }
    else if (sgame && res == sgame) { tmp[i] = sours; shit = true; }
    else if (ui && res == ui) uihit = true;
    else if (copyt && res == copyt) copyhit = true;
  }
  if (copyhit) {                                   // 0.9.66: our phone into the game's texture, once a frame
    const unsigned pn = g_present_n.load();
    ID3D11Texture2D* src = g_share_dst.load();
    IDXGIKeyedMutex* km = g_share_km.load();
    ID3D11Device* cd = nullptr;
    c->GetDevice(&cd);
    const bool own = cd && cd == g_copy_dev.load();  // only the device that owns both textures may copy
    if (cd) cd->Release();
    if (own && src && km && g_copy_done_at.load() != pn && km->AcquireSync(1, 0) == S_OK) {
      c->CopyResource(copyt, src);
      km->ReleaseSync(0);
      g_copy_done_at = pn;
      const long k = g_copy_hits.fetch_add(1);
      if (k == 0 || (k + 1) % 3600 == 0)
        log_line("screen", "our phone copied into the game's own phone texture as it was bound (#" + std::to_string(k + 1) +
                           ", context " + std::to_string(hk + 1) + ")");
    }
  }
  if (uihit) {                                     // 0.9.3: about to be sampled - our phone straight in, once a frame
    static unsigned copied_at = ~0u;
    const unsigned pn = g_present_n.load();
    ID3D11Resource* src = g_ui_copy.load();
    if (src && copied_at != pn) { c->CopyResource(ui, src); copied_at = pn; }
  }
  if (!hit && !shit) return orig(c, start, n, v);
  if (hit) {
    learn_drawable(c);                             // 0.9.3: the target it is drawn into = the game's phone screen
    const long k = g_bind_hits.fetch_add(1);
    if (k == 0 || (k + 1) % 3600 == 0)
      log_line("screen", "the game drew its phone screen with OUR texture (#" + std::to_string(k + 1) + ", context " +
                         std::to_string(hk + 1) + ")");
    if (k < 6) {                                   // 0.9.2: where it goes - the slot and the shader it is drawn with
      ID3D11PixelShader* ps = nullptr;
      c->PSGetShader(&ps, nullptr, nullptr);
      log_line("screen", "  bound at pixel shader slot t" + std::to_string(hit_slot) + " (" + std::to_string(n) +
                         " views from t" + std::to_string(start) + "), shader " + hexs((long)(intptr_t)ps));
      if (ps) ps->Release();
    }
  }
  if (shit) {                                      // 0.8.85: the smoke's pixels, on the context that draws them
    smoke::write(c);
    const long k = smoke::g_binds.fetch_add(1);
    if (k == 0 || (k + 1) % 3600 == 0)
      log_line("smoke", "the game drew the smoke with OUR texture (#" + std::to_string(k + 1) + ", context " + std::to_string(hk + 1) + ")");
  }
  orig(c, start, n, tmp);
}

// 0.8.78: the bind wrapper onto a context's own table (slot 8 - the runtime never rewrites it), its original kept.
// Any thread: the entry is published before the table points at us.
bool hook_srv(ID3D11DeviceContext* ctx, const char* why) {
  if (!ctx) return false;
  std::lock_guard<std::mutex> lk(g_srv_hook_mu);
  void** vt = *reinterpret_cast<void***>(ctx);
  const int n = g_n_srv_hooks.load();
  for (int i = 0; i < n; ++i)
    if (g_srv_hooks[i].vt == vt) return true;
  if (n >= MAX_SRV_HOOKS) return false;
  void* cur = vt[8];
  if (cur == reinterpret_cast<void*>(&ps_set_srv)) return true;
  g_srv_hooks[n].vt = vt;
  g_srv_hooks[n].orig = reinterpret_cast<PSSetSRV>(cur);
  if (!g_orig_ps_srv) g_orig_ps_srv = g_srv_hooks[n].orig;
  g_n_srv_hooks.store(n + 1, std::memory_order_release);
  DWORD old = 0;
  if (!VirtualProtect(&vt[8], sizeof(void*), PAGE_READWRITE, &old)) {
    log_line("screen", std::string("PSSetShaderResources could not be wrapped on ") + why);
    return false;
  }
  vt[8] = reinterpret_cast<void*>(&ps_set_srv);
  VirtualProtect(&vt[8], sizeof(void*), old, &old);
  log_line("screen", std::string("PSSetShaderResources wrapped on ") + why + " (context " + std::to_string(n + 1) + ")");
  return true;
}

// --- guarded reads (a wrong guess about ImGui's layout must never crash the game) ----------------------------------
bool seh_copy(void* dst, const void* src, size_t n) {
  __try { std::memcpy(dst, src, n); return true; }
  __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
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

// The render thread, from the draw callback: find the device and wrap its CreateTexture2D (vtable slot 5).
void install(SPF_UI_API* ui) {
  if (g_vtbl || g_off || !ui || !ui->UI_CreateTextureFromMemory) return;
  if (++g_tries > 3) { g_off = true; log_line("screen", "no device after 3 tries: the cab screen is off this session"); return; }
  int w = 0, h = 0;
  void* id = ui->UI_CreateTextureFromMemory(PNG_1X1, sizeof PNG_1X1, &w, &h);
  if (!id) { log_line("screen", "SPF could not make the probe texture (try " + std::to_string(g_tries) + ")"); return; }
  ID3D11ShaderResourceView* srv = nullptr;
  bool dx11 = seh_qi(id, __uuidof(ID3D11ShaderResourceView), reinterpret_cast<void**>(&srv));
  ID3D11Device* dev = nullptr;
  if (dx11) { srv->GetDevice(&dev); srv->Release(); }
  if (ui->UI_DestroyTexture) ui->UI_DestroyTexture(id);
  if (!dx11 || !dev) {
    g_off = true;
    log_line("screen", "the game does not render with D3D11 here (DX12 / OpenGL?): the cab screen needs D3D11 - off");
    return;
  }
  void** vt = *reinterpret_cast<void***>(dev);
  DWORD old = 0;
  if (!VirtualProtect(&vt[5], sizeof(void*), PAGE_EXECUTE_READWRITE, &old)) {
    dev->Release(); g_off = true;
    log_line("screen", "could not wrap CreateTexture2D (VirtualProtect " + std::to_string(GetLastError()) + ") - off");
    return;
  }
  g_orig = reinterpret_cast<CreateTex2D>(vt[5]);
  vt[5] = reinterpret_cast<void*>(&create_tex2d);
  VirtualProtect(&vt[5], sizeof(void*), old, &old);
  if (VirtualProtect(&vt[7], sizeof(void*), PAGE_EXECUTE_READWRITE, &old)) {
    g_orig_srv = reinterpret_cast<CreateSrv>(vt[7]);
    vt[7] = reinterpret_cast<void*>(&create_srv);
    VirtualProtect(&vt[7], sizeof(void*), old, &old);
  }
  {                                             // 0.8.74: the draw-time swap on the immediate context
    ID3D11DeviceContext* ctx = nullptr;
    dev->GetImmediateContext(&ctx);
    if (ctx) {
      if (hook_srv(ctx, "SPF's device")) g_ctx_vtbl = *reinterpret_cast<void***>(ctx);   // 0.8.78: per context
      ctx->Release();
    }
    log_line("screen", g_ctx_vtbl ? "PSSetShaderResources wrapped: the phone screen is swapped at draw time"
                                   : "PSSetShaderResources not wrapped: the old way (replaced at creation)");
  }
  g_dev = dev;                                  // keep the reference: the renderer uses it
  g_vtbl = vt;
  log_line("screen", "D3D11 device found, CreateTexture2D wrapped: waiting for the phone accessory's screen (" +
                     std::to_string(TEX_W) + "x" + std::to_string(TEX_H) + ")");
}

bool active() {
  std::lock_guard<std::mutex> lk(g_mu);
  return g_tex != nullptr;
}

// --- reading what ImGui drew -----------------------------------------------------------------------------------------
struct CmdLayout { int stride, tex, vtx_off, idx_off, elem, cb; bool texref; const char* name; };
const CmdLayout LAYOUTS[] = {
  {72, 16, 32, 36, 40, 48, true, "ImGui 1.92+ (ImTextureRef)"},
  {64, 16, 24, 28, 32, 40, false, "ImGui 1.91"},
  {56, 16, 24, 28, 32, 40, false, "ImGui 1.90 or older"},
};
int g_layout = -1, g_idx_size = 0;

uint32_t u32at(const std::vector<char>& b, size_t off) { uint32_t v = 0; std::memcpy(&v, b.data() + off, 4); return v; }

// The last n commands, copied raw with a guessed stride: do they tile the index buffer up to its end?
bool layout_fits(const ImDrawListRaw* r, const CmdLayout& L, int from, std::vector<char>& cmds) {
  int n = r->CmdBuffer.Size;
  if (n <= 0 || !r->CmdBuffer.Data || from < 0 || from >= n) return false;
  cmds.resize((size_t)(n - from) * L.stride);
  if (!seh_copy(cmds.data(), static_cast<const char*>(r->CmdBuffer.Data) + (size_t)from * L.stride, cmds.size())) return false;
  for (int i = 0; i < n - from; ++i) {
    size_t c = (size_t)i * L.stride;
    float cr[4];
    std::memcpy(cr, cmds.data() + c, 16);
    for (float f : cr) if (!std::isfinite(f) || std::fabs(f) > 1e6f) return false;
    uint32_t end = u32at(cmds, c + L.idx_off) + u32at(cmds, c + L.elem);
    if (i + 1 < n - from ? end != u32at(cmds, c + L.stride + L.idx_off) : end != (uint32_t)r->IdxBuffer.Size) return false;
  }
  return true;
}

struct Seg { ID3D11ShaderResourceView* srv; float clip[4]; UINT first, count; };
struct Frame { std::vector<ImDrawVertRaw> vtx; std::vector<uint32_t> idx; std::vector<Seg> segs; };
int g_fail_logs = 0, g_frames = 0;

void fail(const std::string& why) {
  ++g_fail_logs;
  if (g_fail_logs <= 5 || g_fail_logs % 600 == 0) log_line("screen", "frame skipped: " + why + " (#" + std::to_string(g_fail_logs) + ")");
}

// 0.9.49 (the maintainer's crash in AMDXX64.DLL 1 s after getting out, 2026-11-04): a pointer once seen as a view was trusted
// for ever - ImGui then grew its font atlas (512x256 -> 512x512), freed the old view, and we drew with it. Every
// pointer is asked again each time now (a few per frame); nothing is remembered as good or bad.
bool is_srv(void* p) {
  if (!p) return false;
  ID3D11ShaderResourceView* s = nullptr;
  if (!seh_qi(p, __uuidof(ID3D11ShaderResourceView), reinterpret_cast<void**>(&s))) return false;
  s->Release();
  return true;
}

// 0.8.9: ImTextureData* -> where its SRV sits inside it (the word index). 0.9.49: the place is remembered, never the
// view - ImGui swaps the view in the same ImTextureData when the atlas grows, so it is read again at every frame.
std::map<uint64_t, int> g_texdata_word;

ID3D11ShaderResourceView* srv_of(const char* cmd, const CmdLayout& L, std::string& why) {
  uint64_t id = 0, td = 0;
  if (!L.texref) std::memcpy(&id, cmd + L.tex, 8);
  else {
    std::memcpy(&td, cmd + L.tex, 8);                           // ImTextureRef::_TexData
    std::memcpy(&id, cmd + L.tex + 8, 8);                       // ImTextureRef::_TexID
  }
  if (id && is_srv(reinterpret_cast<void*>(id))) return reinterpret_cast<ID3D11ShaderResourceView*>(id);
  if (td) {                                                     // a managed texture (the font atlas): its TexID lives
    uint64_t words[16] = {};                                    // in ImTextureData - found by looking, not by offset
    if (seh_copy(words, reinterpret_cast<const void*>(td), sizeof words)) {
      auto it = g_texdata_word.find(td);
      if (it != g_texdata_word.end()) {
        void* now = reinterpret_cast<void*>(words[it->second]);           // the view it holds THIS frame
        if (words[it->second] > 0x10000 && is_srv(now)) return static_cast<ID3D11ShaderResourceView*>(now);
      }
      for (int k = 0; k < 16; ++k)
        if (words[k] > 0x10000 && (words[k] & 7) == 0 && is_srv(reinterpret_cast<void*>(words[k]))) {
          if (!g_texdata_word.count(td))
            log_line("screen", "font texture found inside ImTextureData at +" + std::to_string(k * 8));
          g_texdata_word[td] = k;
          return reinterpret_cast<ID3D11ShaderResourceView*>(words[k]);
        }
    }
  }
  char b[96];
  std::snprintf(b, sizeof b, "no texture: id %llx, texdata %llx", (unsigned long long)id, (unsigned long long)td);
  why = b;
  return nullptr;
}

// What was drawn since (v0, i0): copy it into f (indices made absolute and 0-based). The caller hides it on screen.
bool capture(const ImDrawListRaw* r, int v0, int i0, Frame& f) {
  int v1 = r->VtxBuffer.Size, i1 = r->IdxBuffer.Size;
  if (v1 <= v0 || i1 <= i0) { fail("nothing drawn"); return false; }
  int n = r->CmdBuffer.Size;
  std::vector<char> cmds;
  int from = (std::max)(0, n - 64);
  if (g_layout < 0 || !layout_fits(r, LAYOUTS[g_layout], from, cmds)) {
    int was = g_layout;
    g_layout = -1;
    for (int k = 0; k < 3 && g_layout < 0; ++k)
      if (layout_fits(r, LAYOUTS[k], from, cmds)) g_layout = k;
    if (g_layout < 0) { fail("unknown ImDrawCmd layout"); return false; }
    if (g_layout != was) log_line("screen", std::string("draw commands read as ") + LAYOUTS[g_layout].name);
  }
  const CmdLayout& L = LAYOUTS[g_layout];
  f.vtx.resize((size_t)(v1 - v0));
  if (!seh_copy(f.vtx.data(), static_cast<const ImDrawVertRaw*>(r->VtxBuffer.Data) + v0, f.vtx.size() * sizeof(ImDrawVertRaw))) {
    fail("vertices unreadable"); return false;
  }
  std::string why;
  for (int es : {2, 4}) {                                      // ImDrawIdx: 16-bit unless SPF built it 32-bit
    if (g_idx_size && es != g_idx_size) continue;
    std::vector<unsigned char> raw((size_t)(i1 - i0) * es);
    if (!seh_copy(raw.data(), static_cast<const unsigned char*>(r->IdxBuffer.Data) + (size_t)i0 * es, raw.size())) continue;
    f.idx.clear(); f.segs.clear();
    bool ok = true;
    for (int c = 0; c < n - from && ok; ++c) {
      const char* cmd = cmds.data() + (size_t)c * L.stride;
      uint32_t io, ec, vo;
      std::memcpy(&io, cmd + L.idx_off, 4); std::memcpy(&ec, cmd + L.elem, 4); std::memcpy(&vo, cmd + L.vtx_off, 4);
      uint32_t s = (std::max)(io, (uint32_t)i0), e = (std::min)(io + ec, (uint32_t)i1);
      if (e <= s) continue;
      uint64_t cb = 0;
      std::memcpy(&cb, cmd + L.cb, 8);
      if (cb) { ok = false; why = "a render callback in the range"; break; }   // not ours
      Seg sg{};
      sg.srv = srv_of(cmd, L, why);
      if (!sg.srv) { ok = false; break; }
      std::memcpy(sg.clip, cmd, 16);
      sg.first = (UINT)f.idx.size();
      sg.count = e - s;
      for (uint32_t k = s; k < e; ++k) {
        size_t at = (size_t)(k - i0) * es;
        uint32_t ix = es == 2 ? (uint32_t)(raw[at] | raw[at + 1] << 8) : (uint32_t)(raw[at] | raw[at + 1] << 8 | raw[at + 2] << 16 | raw[at + 3] << 24);
        int64_t a = (int64_t)ix + vo - v0;
        if (a < 0 || a >= (int64_t)f.vtx.size()) {
          ok = false;
          why = std::to_string(es * 8) + "-bit index " + std::to_string(ix) + " + offset " + std::to_string(vo) +
                " outside vertices " + std::to_string(v0) + ".." + std::to_string(v1);
          break;
        }
        f.idx.push_back((uint32_t)a);
      }
      f.segs.push_back(sg);
    }
    if (ok && !f.idx.empty()) {
      if (!g_idx_size) log_line("screen", "indices are " + std::to_string(es * 8) + "-bit");
      g_idx_size = es;
      return true;
    }
  }
  fail("indices / textures did not add up: " + why + " (" + std::to_string(n - from) + " commands, " +
       std::to_string(i1 - i0) + " indices)");
  return false;
}

// --- our renderer ----------------------------------------------------------------------------------------------------
using D3DCompileFn = HRESULT(WINAPI*)(LPCVOID, SIZE_T, LPCSTR, const D3D_SHADER_MACRO*, ID3DInclude*, LPCSTR, LPCSTR, UINT, UINT,
                                       ID3DBlob**, ID3DBlob**);
const char* SHADER = R"(
cbuffer C : register(b0) { float4x4 P; float4 F; };
struct I { float2 p : POSITION; float2 t : TEXCOORD0; float4 c : COLOR0; };
struct O { float4 p : SV_POSITION; float4 c : COLOR0; float2 t : TEXCOORD0; };
Texture2D T : register(t0);
SamplerState S : register(s0);
O vs(I i) { O o; o.p = mul(P, float4(i.p, 0, 1)); o.c = i.c; o.t = i.t; return o; }
float4 ps(O o) : SV_Target {
  float4 c = o.c * T.Sample(S, o.t);
  if (F.x > 0.5) c.rgb = pow(abs(c.rgb), 2.2);   // an sRGB target: ImGui's colours are sRGB already
  c.rgb *= F.y;                                   // the brightness slider (linear light)
  return c;
}
)";

struct Gpu {
  ID3D11VertexShader* vs = nullptr; ID3D11PixelShader* ps = nullptr; ID3D11InputLayout* il = nullptr;
  ID3D11Buffer *cb = nullptr, *vb = nullptr, *ib = nullptr; UINT vb_cap = 0, ib_cap = 0;
  ID3D11SamplerState* samp = nullptr; ID3D11BlendState* blend = nullptr; ID3D11RasterizerState* rs = nullptr;
  ID3D11DepthStencilState* dss = nullptr; ID3D11RenderTargetView* rtv = nullptr; int rtv_gen = -1;
  ID3D11ShaderResourceView* white = nullptr;   // 0.8.11: our own white pixel (the diagnostic corner mark)
  ID3D11Texture2D* rt = nullptr;               // 0.8.12: our own target (the game's format), copied over the game's texture
  IDXGIKeyedMutex* km = nullptr;               // 0.9.66: rt shared with the game's device (rt UNORM, keyed mutex)
  bool shared = false;
  ID3D11Texture2D* stage[2] = {nullptr, nullptr};   // 0.8.18: the CPU copies for the live (dynamic) texture
  int stage_gen = -1, stage_n = 0;
  std::chrono::steady_clock::time_point stage_at{};
  bool ready = false, failed = false;
  // 0.9.3: the game's phone screen (the drawable): our copy of its shape, its views, a look into it now and then
  ID3D11Resource* ui_of = nullptr;
  ID3D11Texture2D* ui_rt = nullptr; ID3D11RenderTargetView* ui_rtv = nullptr; ID3D11ShaderResourceView* ui_srv = nullptr;
  ID3D11Texture2D* ui_stage = nullptr;
  UINT ui_w = 0, ui_h = 0, ui_mips = 1; DXGI_FORMAT ui_fmt = DXGI_FORMAT_UNKNOWN;
  bool ui_pending = false, ui_decided = false; int ui_dark = 0;
} g_gpu;

template <class T> void rel(T*& p) { if (p) { p->Release(); p = nullptr; } }

bool gpu_init() {
  Gpu& g = g_gpu;
  if (g.ready || g.failed) return g.ready;
  g.failed = true;                                             // until the end proves otherwise
  HMODULE dc = LoadLibraryW(L"d3dcompiler_47.dll");
  auto compile = dc ? reinterpret_cast<D3DCompileFn>(GetProcAddress(dc, "D3DCompile")) : nullptr;
  if (!compile) { log_line("screen", "d3dcompiler_47.dll not found: no renderer"); return false; }
  ID3DBlob *vsb = nullptr, *psb = nullptr, *err = nullptr;
  if (FAILED(compile(SHADER, std::strlen(SHADER), "tl_screen", nullptr, nullptr, "vs", "vs_4_0", 0, 0, &vsb, &err)) ||
      FAILED(compile(SHADER, std::strlen(SHADER), "tl_screen", nullptr, nullptr, "ps", "ps_4_0", 0, 0, &psb, &err))) {
    log_line("screen", std::string("shader: ") + (err ? static_cast<const char*>(err->GetBufferPointer()) : "?"));
    rel(err); rel(vsb); rel(psb);
    return false;
  }
  D3D11_INPUT_ELEMENT_DESC el[] = {
    {"POSITION", 0, DXGI_FORMAT_R32G32_FLOAT, 0, 0, D3D11_INPUT_PER_VERTEX_DATA, 0},
    {"TEXCOORD", 0, DXGI_FORMAT_R32G32_FLOAT, 0, 8, D3D11_INPUT_PER_VERTEX_DATA, 0},
    {"COLOR", 0, DXGI_FORMAT_R8G8B8A8_UNORM, 0, 16, D3D11_INPUT_PER_VERTEX_DATA, 0}};
  bool ok = SUCCEEDED(g_dev->CreateVertexShader(vsb->GetBufferPointer(), vsb->GetBufferSize(), nullptr, &g.vs)) &&
            SUCCEEDED(g_dev->CreatePixelShader(psb->GetBufferPointer(), psb->GetBufferSize(), nullptr, &g.ps)) &&
            SUCCEEDED(g_dev->CreateInputLayout(el, 3, vsb->GetBufferPointer(), vsb->GetBufferSize(), &g.il));
  rel(vsb); rel(psb); rel(err);
  D3D11_BUFFER_DESC cbd{};
  cbd.ByteWidth = 80; cbd.Usage = D3D11_USAGE_DYNAMIC; cbd.BindFlags = D3D11_BIND_CONSTANT_BUFFER; cbd.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
  ok = ok && SUCCEEDED(g_dev->CreateBuffer(&cbd, nullptr, &g.cb));
  D3D11_SAMPLER_DESC sd{};
  sd.Filter = D3D11_FILTER_MIN_MAG_MIP_LINEAR;
  sd.AddressU = sd.AddressV = sd.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP;
  sd.ComparisonFunc = D3D11_COMPARISON_ALWAYS;
  ok = ok && SUCCEEDED(g_dev->CreateSamplerState(&sd, &g.samp));
  D3D11_BLEND_DESC bd{};
  auto& rt = bd.RenderTarget[0];
  rt.BlendEnable = TRUE; rt.SrcBlend = D3D11_BLEND_SRC_ALPHA; rt.DestBlend = D3D11_BLEND_INV_SRC_ALPHA; rt.BlendOp = D3D11_BLEND_OP_ADD;
  rt.SrcBlendAlpha = D3D11_BLEND_ONE; rt.DestBlendAlpha = D3D11_BLEND_INV_SRC_ALPHA; rt.BlendOpAlpha = D3D11_BLEND_OP_ADD;
  rt.RenderTargetWriteMask = D3D11_COLOR_WRITE_ENABLE_ALL;
  ok = ok && SUCCEEDED(g_dev->CreateBlendState(&bd, &g.blend));
  D3D11_RASTERIZER_DESC rd{};
  rd.FillMode = D3D11_FILL_SOLID; rd.CullMode = D3D11_CULL_NONE; rd.ScissorEnable = TRUE; rd.DepthClipEnable = TRUE;
  ok = ok && SUCCEEDED(g_dev->CreateRasterizerState(&rd, &g.rs));
  D3D11_DEPTH_STENCIL_DESC dd{};
  dd.DepthEnable = FALSE; dd.DepthWriteMask = D3D11_DEPTH_WRITE_MASK_ALL; dd.DepthFunc = D3D11_COMPARISON_ALWAYS;
  dd.FrontFace.StencilFailOp = dd.FrontFace.StencilDepthFailOp = dd.FrontFace.StencilPassOp = D3D11_STENCIL_OP_KEEP;
  dd.FrontFace.StencilFunc = D3D11_COMPARISON_ALWAYS;
  dd.BackFace = dd.FrontFace;
  ok = ok && SUCCEEDED(g_dev->CreateDepthStencilState(&dd, &g.dss));
  if (!ok) { log_line("screen", "renderer objects could not be created"); return false; }
  {
    D3D11_TEXTURE2D_DESC wd{1, 1, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D11_USAGE_IMMUTABLE, D3D11_BIND_SHADER_RESOURCE, 0, 0};
    uint32_t px = 0xffffffff;
    D3D11_SUBRESOURCE_DATA wsd{&px, 4, 4};
    ID3D11Texture2D* wt = nullptr;
    if (SUCCEEDED(g_dev->CreateTexture2D(&wd, &wsd, &wt))) { g_dev->CreateShaderResourceView(wt, nullptr, &g.white); wt->Release(); }
  }
  g.failed = false; g.ready = true;
  log_line("screen", "renderer ready");
  return true;
}

bool grow(ID3D11Buffer*& b, UINT& cap, UINT need, UINT bind) {
  if (b && cap >= need) return true;
  rel(b);
  cap = need + need / 2 + 1024;
  D3D11_BUFFER_DESC d{};
  d.ByteWidth = cap; d.Usage = D3D11_USAGE_DYNAMIC; d.BindFlags = bind; d.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
  return SUCCEEDED(g_dev->CreateBuffer(&d, nullptr, &b));
}

bool upload(ID3D11DeviceContext* ctx, ID3D11Buffer* b, const void* src, size_t n) {
  D3D11_MAPPED_SUBRESOURCE m{};
  if (FAILED(ctx->Map(b, 0, D3D11_MAP_WRITE_DISCARD, 0, &m))) return false;
  std::memcpy(m.pData, src, n);
  ctx->Unmap(b, 0);
  return true;
}

// The game's pipeline state around our pass, put back exactly as it was.
struct Saved {
  UINT nsc = D3D11_VIEWPORT_AND_SCISSORRECT_OBJECT_COUNT_PER_PIPELINE, nvp = D3D11_VIEWPORT_AND_SCISSORRECT_OBJECT_COUNT_PER_PIPELINE;
  D3D11_RECT sc[D3D11_VIEWPORT_AND_SCISSORRECT_OBJECT_COUNT_PER_PIPELINE]; D3D11_VIEWPORT vp[D3D11_VIEWPORT_AND_SCISSORRECT_OBJECT_COUNT_PER_PIPELINE];
  ID3D11RenderTargetView* rtv[D3D11_SIMULTANEOUS_RENDER_TARGET_COUNT] = {}; ID3D11DepthStencilView* dsv = nullptr;
  ID3D11RasterizerState* rs = nullptr; ID3D11BlendState* bs = nullptr; FLOAT bf[4]; UINT sm = 0;
  ID3D11DepthStencilState* ds = nullptr; UINT sref = 0;
  ID3D11ShaderResourceView* srv = nullptr; ID3D11SamplerState* samp = nullptr;
  ID3D11PixelShader* ps = nullptr; ID3D11VertexShader* vs = nullptr; ID3D11GeometryShader* gs = nullptr;
  ID3D11HullShader* hs = nullptr; ID3D11DomainShader* dsh = nullptr;
  ID3D11Buffer *vcb = nullptr, *pcb = nullptr, *ib = nullptr, *vb = nullptr; UINT ibo = 0, vstride = 0, vbo = 0; DXGI_FORMAT ibf{};
  D3D11_PRIMITIVE_TOPOLOGY topo{}; ID3D11InputLayout* il = nullptr;
  void take(ID3D11DeviceContext* c) {
    c->RSGetScissorRects(&nsc, sc); c->RSGetViewports(&nvp, vp); c->RSGetState(&rs);
    c->OMGetRenderTargets(D3D11_SIMULTANEOUS_RENDER_TARGET_COUNT, rtv, &dsv);
    c->OMGetBlendState(&bs, bf, &sm); c->OMGetDepthStencilState(&ds, &sref);
    c->PSGetShaderResources(0, 1, &srv); c->PSGetSamplers(0, 1, &samp);
    c->PSGetShader(&ps, nullptr, nullptr); c->VSGetShader(&vs, nullptr, nullptr); c->GSGetShader(&gs, nullptr, nullptr);
    c->HSGetShader(&hs, nullptr, nullptr); c->DSGetShader(&dsh, nullptr, nullptr);
    c->VSGetConstantBuffers(0, 1, &vcb); c->PSGetConstantBuffers(0, 1, &pcb);
    c->IAGetPrimitiveTopology(&topo); c->IAGetIndexBuffer(&ib, &ibf, &ibo); c->IAGetVertexBuffers(0, 1, &vb, &vstride, &vbo);
    c->IAGetInputLayout(&il);
  }
  void put(ID3D11DeviceContext* c) {
    c->RSSetScissorRects(nsc, sc); c->RSSetViewports(nvp, vp); c->RSSetState(rs);
    c->OMSetRenderTargets(D3D11_SIMULTANEOUS_RENDER_TARGET_COUNT, rtv, dsv);
    c->OMSetBlendState(bs, bf, sm); c->OMSetDepthStencilState(ds, sref);
    c->PSSetShaderResources(0, 1, &srv); c->PSSetSamplers(0, 1, &samp);
    c->PSSetShader(ps, nullptr, 0); c->VSSetShader(vs, nullptr, 0); c->GSSetShader(gs, nullptr, 0);
    c->HSSetShader(hs, nullptr, 0); c->DSSetShader(dsh, nullptr, 0);
    c->VSSetConstantBuffers(0, 1, &vcb); c->PSSetConstantBuffers(0, 1, &pcb);
    c->IASetPrimitiveTopology(topo); c->IASetIndexBuffer(ib, ibf, ibo); c->IASetVertexBuffers(0, 1, &vb, &vstride, &vbo);
    c->IASetInputLayout(il);
    for (auto*& r : rtv) rel(r);
    rel(dsv); rel(rs); rel(bs); rel(ds); rel(srv); rel(samp); rel(ps); rel(vs); rel(gs); rel(hs); rel(dsh);
    rel(vcb); rel(pcb); rel(ib); rel(vb); rel(il);
  }
};

bool g_first_render_logged = false;
std::set<void*> g_described;

void describe(ID3D11ShaderResourceView* sv) {          // 0.8.11 diagnostics: what ImGui's texture really is
  if (!sv || g_described.count(sv)) return;
  g_described.insert(sv);
  ID3D11Resource* res = nullptr;
  sv->GetResource(&res);
  ID3D11Texture2D* t = nullptr;
  if (res && SUCCEEDED(res->QueryInterface(__uuidof(ID3D11Texture2D), reinterpret_cast<void**>(&t))) && t) {
    D3D11_TEXTURE2D_DESC d; t->GetDesc(&d);
    log_line("screen", "ImGui texture " + hexs((long)(intptr_t)sv) + ": " + std::to_string(d.Width) + "x" + std::to_string(d.Height) +
                       ", format " + std::to_string((int)d.Format) + ", mips " + std::to_string(d.MipLevels));
    t->Release();
  } else log_line("screen", "ImGui texture " + hexs((long)(intptr_t)sv) + ": not a 2D texture");
  if (res) res->Release();
}

void readback(ID3D11DeviceContext* ctx, ID3D11Texture2D* tex) {   // 0.8.11 diagnostics: what really landed
  D3D11_TEXTURE2D_DESC d; tex->GetDesc(&d);
  d.Usage = D3D11_USAGE_STAGING; d.BindFlags = 0; d.CPUAccessFlags = D3D11_CPU_ACCESS_READ; d.MiscFlags = 0;
  ID3D11Texture2D* st = nullptr;
  if (FAILED(g_dev->CreateTexture2D(&d, nullptr, &st)) || !st) { log_line("screen", "readback: no staging texture"); return; }
  ctx->CopyResource(st, tex);
  D3D11_MAPPED_SUBRESOURCE m{};
  if (SUCCEEDED(ctx->Map(st, 0, D3D11_MAP_READ, 0, &m))) {
    auto at = [&](UINT x, UINT y) { return *reinterpret_cast<const uint32_t*>(static_cast<const char*>(m.pData) + y * m.RowPitch + x * 4); };
    char b[160];
    std::snprintf(b, sizeof b, "readback (BGRA): mark %08x, top %08x, middle %08x, bottom %08x", at(28, 28), at(282, 60), at(282, 582), at(282, 1100));
    log_line("screen", b);
    ctx->Unmap(st, 0);
  }
  st->Release();
}

// 0.9.2 diagnostics: did the game ever fill its own (compressed) phone texture? Its first and a middle block, read back.
void game_picture(ID3D11DeviceContext* ctx) {
  ID3D11Resource* r = g_game_res.load();
  ID3D11Texture2D* t = nullptr;
  if (!r || FAILED(r->QueryInterface(__uuidof(ID3D11Texture2D), reinterpret_cast<void**>(&t))) || !t) return;
  D3D11_TEXTURE2D_DESC d; t->GetDesc(&d);
  d.Usage = D3D11_USAGE_STAGING; d.BindFlags = 0; d.CPUAccessFlags = D3D11_CPU_ACCESS_READ; d.MiscFlags = 0;
  ID3D11Texture2D* st = nullptr;
  if (SUCCEEDED(g_dev->CreateTexture2D(&d, nullptr, &st)) && st) {
    ctx->CopyResource(st, t);
    D3D11_MAPPED_SUBRESOURCE m{};
    if (SUCCEEDED(ctx->Map(st, 0, D3D11_MAP_READ, 0, &m))) {
      auto words = [&](UINT row, UINT col) {             // one 16-byte block as 4 words (row/col in blocks)
        const auto* p = reinterpret_cast<const uint32_t*>(static_cast<const char*>(m.pData) + (size_t)row * m.RowPitch + (size_t)col * 16);
        char b[48]; std::snprintf(b, sizeof b, "%08x %08x %08x %08x", p[0], p[1], p[2], p[3]); return std::string(b);
      };
      log_line("screen", "the game's own phone picture (format " + std::to_string((int)d.Format) + "): first block " +
                         words(0, 0) + ", middle block " + words(d.Height / 8, d.Width / 8) + " (all zero = never filled)");
      ctx->Unmap(st, 0);
    } else log_line("screen", "the game's own phone picture could not be read back");
    st->Release();
  }
  t->Release();
}

// The phone's draw commands into a target (cleared dark first): the frame's coordinates are the phone texture's
// (TEX_W x TEX_H), stretched over vw x vh (0.9.3: the game's phone screen has its own size).
void draw_frame(ID3D11DeviceContext* ctx, ID3D11RenderTargetView* rtv, const Frame& f, bool draw, float vw, float vh) {
  Gpu& g = g_gpu;
  const float black[4] = {0, 0, 0, 1};
  ctx->OMSetRenderTargets(1, &rtv, nullptr);
  ctx->ClearRenderTargetView(rtv, black);
  if (!draw) return;
  const float sx = vw / (float)TEX_W, sy = vh / (float)TEX_H;
  D3D11_VIEWPORT vp{0, 0, vw, vh, 0, 1};
  ctx->RSSetViewports(1, &vp);
  UINT stride = sizeof(ImDrawVertRaw), off = 0;
  ctx->IASetInputLayout(g.il);
  ctx->IASetVertexBuffers(0, 1, &g.vb, &stride, &off);
  ctx->IASetIndexBuffer(g.ib, DXGI_FORMAT_R32_UINT, 0);
  ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
  ctx->VSSetShader(g.vs, nullptr, 0); ctx->VSSetConstantBuffers(0, 1, &g.cb);
  ctx->PSSetShader(g.ps, nullptr, 0); ctx->PSSetConstantBuffers(0, 1, &g.cb); ctx->PSSetSamplers(0, 1, &g.samp);
  ctx->GSSetShader(nullptr, nullptr, 0); ctx->HSSetShader(nullptr, nullptr, 0); ctx->DSSetShader(nullptr, nullptr, 0);
  const float bf[4] = {0, 0, 0, 0};
  ctx->OMSetBlendState(g.blend, bf, 0xffffffff);
  ctx->OMSetDepthStencilState(g.dss, 0);
  ctx->RSSetState(g.rs);
  for (const Seg& sg : f.segs) {
    LONG l = (LONG)((std::max)(0.0f, sg.clip[0]) * sx), t = (LONG)((std::max)(0.0f, sg.clip[1]) * sy);
    LONG r = (LONG)((std::min)((float)TEX_W, sg.clip[2]) * sx + 0.5f), b = (LONG)((std::min)((float)TEX_H, sg.clip[3]) * sy + 0.5f);
    if (r <= l || b <= t) continue;
    D3D11_RECT rc{l, t, r, b};
    ctx->RSSetScissorRects(1, &rc);
    ID3D11ShaderResourceView* sv = sg.srv ? sg.srv : g.white;   // null = our white pixel
    ctx->PSSetShaderResources(0, 1, &sv);
    ctx->DrawIndexed(sg.count, sg.first, 0);
  }
}

DXGI_FORMAT typed_of(DXGI_FORMAT f) {           // a view's format for a typeless texture (the 8-bit ones as sRGB)
  switch (f) {
    case DXGI_FORMAT_R8G8B8A8_TYPELESS: return DXGI_FORMAT_R8G8B8A8_UNORM_SRGB;
    case DXGI_FORMAT_B8G8R8A8_TYPELESS: return DXGI_FORMAT_B8G8R8A8_UNORM_SRGB;
    case DXGI_FORMAT_B8G8R8X8_TYPELESS: return DXGI_FORMAT_B8G8R8X8_UNORM_SRGB;
    case DXGI_FORMAT_R10G10B10A2_TYPELESS: return DXGI_FORMAT_R10G10B10A2_UNORM;
    case DXGI_FORMAT_R16G16B16A16_TYPELESS: return DXGI_FORMAT_R16G16B16A16_FLOAT;
    default: return f;
  }
}
bool is_srgb(DXGI_FORMAT f) {
  return f == DXGI_FORMAT_R8G8B8A8_UNORM_SRGB || f == DXGI_FORMAT_B8G8R8A8_UNORM_SRGB || f == DXGI_FORMAT_B8G8R8X8_UNORM_SRGB;
}
bool is_8bit(DXGI_FORMAT f) {                    // 4 bytes, R G B in the first three (any order) - the look can read it
  switch (f) {
    case DXGI_FORMAT_R8G8B8A8_TYPELESS: case DXGI_FORMAT_R8G8B8A8_UNORM: case DXGI_FORMAT_R8G8B8A8_UNORM_SRGB:
    case DXGI_FORMAT_B8G8R8A8_TYPELESS: case DXGI_FORMAT_B8G8R8A8_UNORM: case DXGI_FORMAT_B8G8R8A8_UNORM_SRGB:
    case DXGI_FORMAT_B8G8R8X8_TYPELESS: case DXGI_FORMAT_B8G8R8X8_UNORM: case DXGI_FORMAT_B8G8R8X8_UNORM_SRGB:
      return true;
    default: return false;
  }
}

void ui_release() {
  Gpu& g = g_gpu;
  rel(g.ui_rtv); rel(g.ui_srv); rel(g.ui_rt); rel(g.ui_stage);
  g.ui_of = nullptr; g.ui_pending = false; g.ui_decided = false; g.ui_dark = 0;
  g_ui_copy = nullptr; g_ui_direct = false;
}

// 0.9.3, once a frame after our phone is drawn: the game's phone screen. Until decided, a look into it every 30 frames
// (one frame late, never waiting): our picture in it (something bright) = the game draws it, nothing more to do;
// dark 4 looks running while our phone shows = "direct": our phone drawn in its shape and copied in before it is
// sampled (the bind wrapper).
void ui_frame(ID3D11DeviceContext* ctx, const Frame& f, bool draw, int ts) {
  const unsigned pn = ++g_present_n;
  ID3D11Resource* ui = g_ui_res.load();
  Gpu& g = g_gpu;
  if (!ui) { if (g.ui_of) ui_release(); return; }
  if (g.ui_of != ui) {
    ui_release();
    g.ui_of = ui;
    ID3D11Texture2D* t = nullptr;
    if (FAILED(ui->QueryInterface(__uuidof(ID3D11Texture2D), reinterpret_cast<void**>(&t))) || !t) return;
    D3D11_TEXTURE2D_DESC d; t->GetDesc(&d); t->Release();
    g.ui_w = d.Width; g.ui_h = d.Height; g.ui_mips = d.MipLevels; g.ui_fmt = d.Format;
    D3D11_TEXTURE2D_DESC m = d;
    m.Usage = D3D11_USAGE_DEFAULT; m.CPUAccessFlags = 0;
    m.BindFlags = D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE;
    m.MiscFlags = d.MipLevels != 1 ? D3D11_RESOURCE_MISC_GENERATE_MIPS : 0;
    D3D11_RENDER_TARGET_VIEW_DESC rd{};
    rd.Format = typed_of(d.Format); rd.ViewDimension = D3D11_RTV_DIMENSION_TEXTURE2D;
    D3D11_SHADER_RESOURCE_VIEW_DESC sd{};
    sd.Format = typed_of(d.Format); sd.ViewDimension = D3D11_SRV_DIMENSION_TEXTURE2D; sd.Texture2D.MipLevels = (UINT)-1;
    D3D11_TEXTURE2D_DESC st = d;
    st.MipLevels = 1; st.Usage = D3D11_USAGE_STAGING; st.BindFlags = 0; st.CPUAccessFlags = D3D11_CPU_ACCESS_READ; st.MiscFlags = 0;
    if (FAILED(g_dev->CreateTexture2D(&m, nullptr, &g.ui_rt)) || FAILED(g_dev->CreateRenderTargetView(g.ui_rt, &rd, &g.ui_rtv)) ||
        FAILED(g_dev->CreateShaderResourceView(g.ui_rt, &sd, &g.ui_srv))) {
      log_line("screen", "no copy of the game's phone screen could be made (format " + std::to_string((int)d.Format) +
                         "): it shows what the game draws");
      rel(g.ui_rtv); rel(g.ui_srv); rel(g.ui_rt);
      g.ui_decided = true;
      return;
    }
    if (!is_8bit(d.Format) || FAILED(g_dev->CreateTexture2D(&st, nullptr, &g.ui_stage))) {
      g.ui_decided = true; g_ui_direct = true;        // no look possible: our phone goes in straight
      log_line("screen", "the game's phone screen (format " + std::to_string((int)d.Format) +
                         ") cannot be looked into: our phone is copied straight into it");
    }
  }
  if (!g.ui_decided && draw && g.ui_stage && pn % 30 == 0) {
    if (!g.ui_pending) {
      ctx->CopySubresourceRegion(g.ui_stage, 0, 0, 0, 0, ui, 0, nullptr);
      g.ui_pending = true;
    } else {
      g.ui_pending = false;
      D3D11_MAPPED_SUBRESOURCE m{};
      if (SUCCEEDED(ctx->Map(g.ui_stage, 0, D3D11_MAP_READ, D3D11_MAP_FLAG_DO_NOT_WAIT, &m))) {
        int bright = 0;
        for (UINT gy = 1; gy < 16; ++gy)
          for (UINT gx = 1; gx < 8; ++gx) {
            const auto* p = static_cast<const uint8_t*>(m.pData) + (size_t)(g.ui_h * gy / 16) * m.RowPitch + (size_t)(g.ui_w * gx / 8) * 4;
            if ((std::max)({p[0], p[1], p[2]}) > 40) ++bright;
          }
        ctx->Unmap(g.ui_stage, 0);
        if (bright >= 3) {
          g.ui_decided = true;
          log_line("screen", "the game draws our phone into its screen (" + std::to_string(bright) +
                             " bright points of 105): nothing more to do");
        } else if (++g.ui_dark >= 4) {
          g.ui_decided = true; g_ui_direct = true;
          log_line("screen", "the game's phone screen stayed dark 4 looks running: our phone is copied straight into it");
        }
      } else {
        g.ui_pending = true;                       // not ready yet: read it next time
      }
    }
  }
  if (!g_ui_direct.load() || !g.ui_rtv) { g_ui_copy = nullptr; return; }
  float cbuf[20] = {2.0f / TEX_W, 0, 0, 0,  0, -2.0f / TEX_H, 0, 0,  0, 0, 0.5f, 0,  -1.0f, 1.0f, 0.5f, 1.0f,
                    is_srgb(typed_of(g.ui_fmt)) ? 1.0f : 0.0f, g_phone_bright.load(), 0, 0};
  const bool d2 = draw && upload(ctx, g.cb, cbuf, sizeof cbuf);
  Saved s;
  s.take(ctx);
  draw_frame(ctx, g.ui_rtv, f, d2, (float)g.ui_w, (float)g.ui_h);
  if (ts == 1) {                                   // the screen test's pink
    const float pink[4] = {1, 0, 1, 1};
    ctx->ClearRenderTargetView(g.ui_rtv, pink);
  }
  s.put(ctx);
  if (g.ui_mips != 1) ctx->GenerateMips(g.ui_srv);
  g_ui_copy = g.ui_rt;
}

// Render f into the phone texture (f empty = just a dark screen).
void render(const Frame& f, bool on) {
  ID3D11Texture2D* tex = nullptr;
  DXGI_FORMAT fmt;
  bool dyn = false;
  {
    std::lock_guard<std::mutex> lk(g_mu);
    if (!g_tex) return;
    tex = g_tex; tex->AddRef(); fmt = g_fmt; dyn = g_dyn;
  }
  Gpu& g = g_gpu;
  int gen = g_gen.load();
  if (!gpu_init()) { tex->Release(); return; }
  if (g.rtv_gen != gen || !g.rtv) {
    rel(g.rtv); rel(g.rt); rel(g.km); g.shared = false;
    D3D11_TEXTURE2D_DESC td; tex->GetDesc(&td);
    td.Usage = D3D11_USAGE_DEFAULT; td.BindFlags = D3D11_BIND_RENDER_TARGET; td.CPUAccessFlags = 0; td.MiscFlags = 0;
    // 0.9.66: the uncompressed screen (phone mod 0.8) gets a target SHARED with the device that made it - B8G8R8A8 /
    // R8G8B8A8 UNORM (same family as the game's sRGB texture, so a plain copy; our bytes are the sRGB colours as drawn)
    const DXGI_FORMAT base = td.Format;
    const DXGI_FORMAT un = (base == DXGI_FORMAT_B8G8R8A8_UNORM_SRGB || base == DXGI_FORMAT_B8G8R8A8_UNORM ||
                            base == DXGI_FORMAT_B8G8R8A8_TYPELESS) ? DXGI_FORMAT_B8G8R8A8_UNORM
                         : (base == DXGI_FORMAT_R8G8B8A8_UNORM_SRGB || base == DXGI_FORMAT_R8G8B8A8_UNORM ||
                            base == DXGI_FORMAT_R8G8B8A8_TYPELESS) ? DXGI_FORMAT_R8G8B8A8_UNORM : DXGI_FORMAT_UNKNOWN;
    ID3D11Device* owner = g_copy_dev.load();
    if (!dyn && owner && un != DXGI_FORMAT_UNKNOWN) {
      D3D11_TEXTURE2D_DESC sd = td;
      sd.Format = un; sd.MipLevels = 1; sd.ArraySize = 1;
      sd.BindFlags = D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE;
      sd.MiscFlags = D3D11_RESOURCE_MISC_SHARED_KEYEDMUTEX;
      IDXGIResource* dr = nullptr;
      HANDLE h = nullptr;
      ID3D11Texture2D* dst = nullptr;
      IDXGIKeyedMutex* dkm = nullptr;
      bool ok = SUCCEEDED(g_dev->CreateTexture2D(&sd, nullptr, &g.rt)) && g.rt &&
                SUCCEEDED(g.rt->QueryInterface(__uuidof(IDXGIKeyedMutex), reinterpret_cast<void**>(&g.km))) &&
                SUCCEEDED(g.rt->QueryInterface(__uuidof(IDXGIResource), reinterpret_cast<void**>(&dr))) &&
                SUCCEEDED(dr->GetSharedHandle(&h)) && h &&
                SUCCEEDED(owner->OpenSharedResource(h, __uuidof(ID3D11Texture2D), reinterpret_cast<void**>(&dst))) && dst &&
                SUCCEEDED(dst->QueryInterface(__uuidof(IDXGIKeyedMutex), reinterpret_cast<void**>(&dkm))) &&
                SUCCEEDED(g_dev->CreateRenderTargetView(g.rt, nullptr, &g.rtv));
      rel(dr);
      if (ok) {
        g.shared = true;
        if (ID3D11Texture2D* old = g_share_dst.exchange(dst)) old->Release();
        if (IDXGIKeyedMutex* old = g_share_km.exchange(dkm)) old->Release();
        log_line("screen", std::string("phone picture shared with ") + (owner == g_dev ? "SPF's own device" : "the game's renderer device") +
                           " (format " + std::to_string((int)un) + " -> the game's " + std::to_string((int)base) +
                           "): copied in when the game binds its phone texture");
      } else {
        rel(dst); rel(dkm); rel(g.rtv); rel(g.km); rel(g.rt);
        log_line("screen", "the phone picture could not be shared with the game's device (format " + std::to_string((int)base) +
                           "): the old way (a copy on SPF's device)");
      }
    }
    if (!g.rt && (FAILED(g_dev->CreateTexture2D(&td, nullptr, &g.rt)) || FAILED(g_dev->CreateRenderTargetView(g.rt, nullptr, &g.rtv)))) {
      log_line("screen", "no render target of the phone texture's format (" + std::to_string((int)fmt) + ")");
      rel(g.rt); rel(g.rtv); g.rtv_gen = gen; tex->Release(); return;
    }
    g.rtv_gen = gen;
  }
  ID3D11DeviceContext* ctx = nullptr;
  g_dev->GetImmediateContext(&ctx);
  if (!ctx) { tex->Release(); return; }
  bool draw = on && !f.idx.empty();
  if (draw && (!grow(g.vb, g.vb_cap, (UINT)(f.vtx.size() * sizeof(ImDrawVertRaw)), D3D11_BIND_VERTEX_BUFFER) ||
               !grow(g.ib, g.ib_cap, (UINT)(f.idx.size() * 4), D3D11_BIND_INDEX_BUFFER) ||
               !upload(ctx, g.vb, f.vtx.data(), f.vtx.size() * sizeof(ImDrawVertRaw)) ||
               !upload(ctx, g.ib, f.idx.data(), f.idx.size() * 4)))
    draw = false;
  // 0.9.66: the shared target is UNORM - the colours go in as drawn (sRGB bytes), the game's sRGB texture reads them right
  bool srgb = !g.shared && (fmt == DXGI_FORMAT_R8G8B8A8_UNORM_SRGB || fmt == DXGI_FORMAT_B8G8R8A8_UNORM_SRGB ||
                            fmt == DXGI_FORMAT_B8G8R8X8_UNORM_SRGB);
  float W = (float)TEX_W, H = (float)TEX_H;
  float cbuf[20] = {2.0f / W, 0, 0, 0,  0, -2.0f / H, 0, 0,  0, 0, 0.5f, 0,  -1.0f, 1.0f, 0.5f, 1.0f,  srgb ? 1.0f : 0.0f, g_phone_bright.load(), 0, 0};
  if (draw && !upload(ctx, g.cb, cbuf, sizeof cbuf)) draw = false;

  const int ts = g_screen_test_t0.load(std::memory_order_relaxed) >= 0 ? test_stage() : 0;   // 0.9.2
  // 0.9.66: the shared target is ours to draw only while we hold key 0 (the game's copy gave it back); not yet = the
  // last picture stays, nothing waits
  const bool mine = !g.shared || (g.km && g.km->AcquireSync(0, 0) == S_OK);
  if (mine) {
    Saved s;
    s.take(ctx);
    draw_frame(ctx, g.rtv, f, draw, W, H);
    if (g.shared && ts == 1) {                       // the screen test's pink, through the new way too
      const float pink[4] = {1, 0, 1, 1};
      ctx->ClearRenderTargetView(g.rtv, pink);
    }
    s.put(ctx);
    if (g.shared) g.km->ReleaseSync(1);              // handed to the game's device
  }
  if (g_frames == 300 || g_frames == 3000) game_picture(ctx);                                 // 0.9.2 diagnostics
  if (dyn && ts == 1) {                                         // 0.9.2: the screen test's pink, straight in
    D3D11_MAPPED_SUBRESOURCE md{};
    if (SUCCEEDED(ctx->Map(tex, 0, D3D11_MAP_WRITE_DISCARD, 0, &md))) {
      for (UINT y = 0; y < TEX_H; ++y) {
        auto* row = reinterpret_cast<uint32_t*>(static_cast<char*>(md.pData) + (size_t)y * md.RowPitch);
        for (UINT x = 0; x < TEX_W; ++x) row[x] = 0xffff00ffu;   // R 255, G 0, B 255, A 255
      }
      ctx->Unmap(tex, 0);
    }
  } else if (dyn) {
    // 0.8.18: GPU picture -> a staging copy -> our dynamic texture. Two stagings, read one frame late, so the CPU
    // never waits for the GPU; the phone is written ~30 times a second at most.
    if (g.stage_gen != gen || !g.stage[0]) {
      rel(g.stage[0]); rel(g.stage[1]);
      D3D11_TEXTURE2D_DESC sd; g.rt->GetDesc(&sd);
      sd.Usage = D3D11_USAGE_STAGING; sd.BindFlags = 0; sd.CPUAccessFlags = D3D11_CPU_ACCESS_READ; sd.MiscFlags = 0;
      if (FAILED(g_dev->CreateTexture2D(&sd, nullptr, &g.stage[0])) || FAILED(g_dev->CreateTexture2D(&sd, nullptr, &g.stage[1]))) {
        rel(g.stage[0]); rel(g.stage[1]);
        log_line("screen", "no staging copy for the live phone texture");
      }
      g.stage_gen = gen; g.stage_n = 0;
    }
    const auto t = std::chrono::steady_clock::now();
    if (g.stage[0] && t - g.stage_at >= std::chrono::milliseconds(33)) {
      g.stage_at = t;
      const int w = g.stage_n & 1;
      ctx->CopyResource(g.stage[w], g.rt);
      if (g.stage_n > 0) {
        ID3D11Texture2D* rd = g.stage[w ^ 1];
        D3D11_MAPPED_SUBRESOURCE ms{}, md{};
        HRESULT hr_r = ctx->Map(rd, 0, D3D11_MAP_READ, 0, &ms), hr_w = E_FAIL;
        if (SUCCEEDED(hr_r)) {
          hr_w = ctx->Map(tex, 0, D3D11_MAP_WRITE_DISCARD, 0, &md);
          if (SUCCEEDED(hr_w)) {
            for (UINT y = 0; y < TEX_H; ++y)
              std::memcpy(static_cast<char*>(md.pData) + (size_t)y * md.RowPitch,
                          static_cast<const char*>(ms.pData) + (size_t)y * ms.RowPitch, (size_t)TEX_W * 4);
            ctx->Unmap(tex, 0);
          }
          // 0.8.21 diagnostics (the maintainer: the AC-vent phone stays black): what the live texture got, now and then
          const int n = g.stage_n;
          if (n == 1 || n == 30 || n == 300 || n == 3000 || FAILED(hr_w)) {
            auto px = [&](UINT x, UINT y) {
              uint32_t v = 0;
              std::memcpy(&v, static_cast<const char*>(ms.pData) + (size_t)y * ms.RowPitch + (size_t)x * 4, 4);
              return hexs((long)v);
            };
            if (g_dyn_logs.fetch_add(1) < 12)
              log_line("screen", "live texture write #" + std::to_string(n) + (SUCCEEDED(hr_w) ? " ok" : " refused " + hexs(hr_w)) +
                                 ": mark " + px(20, 20) + ", top " + px(282, 100) + ", middle " + px(282, 582) +
                                 (on ? ", phone open" : ", phone closed (dark)") +
                                 ", held by " + std::to_string(refs(tex)) + " (1 = only us: the game let it go)");
          }
          ctx->Unmap(rd, 0);
        } else if (g_dyn_logs.fetch_add(1) < 12) {
          log_line("screen", "live texture: the staging copy could not be read (" + hexs(hr_r) + ")");
        }
      }
      ++g.stage_n;
    }
  } else if (!g.shared) {
    ctx->CopyResource(tex, g.rt);                               // the game's own texture, its description untouched
    if (g_frames == 60 || g_frames == 600 || g_frames == 6000) readback(ctx, tex);   // 0.8.11 diagnostics
  }                                                             // 0.9.66 shared: copied in at bind (ps_set_srv)
  ui_frame(ctx, f, draw, ts);                                  // 0.9.3: the game's phone screen
  ctx->Release();
  tex->Release();
  if (!g_first_render_logged) {
    g_first_render_logged = true;
    log_line("screen", std::string("first frame on the phone screen: ") + std::to_string(f.vtx.size()) + " vertices, " +
                       std::to_string(f.segs.size()) + " draw calls" + (srgb ? ", sRGB" : ""));
  }
  ++g_frames;
}

// After drawing the phone at (0,0) into the draw list since (v0, i0): put it on the cab screen, hide it on the monitor.
void submit(ImDrawListRaw* r, int v0, int i0, bool on) {
  if (!r || v0 < 0 || r->VtxBuffer.Size < v0 || r->VtxBuffer.Capacity < r->VtxBuffer.Size || !r->VtxBuffer.Data) return;
  static Frame f;
  bool ok = capture(r, v0, i0, f);
  auto* vtx = static_cast<ImDrawVertRaw*>(r->VtxBuffer.Data);
  for (int i = v0; i < r->VtxBuffer.Size; ++i) vtx[i].col &= 0x00ffffffu;   // invisible on the monitor (alpha 0)
  if (!ok) return;                    // keep the last good picture (e.g. the frame ImGui rebuilds its font texture)
  for (const Seg& sg : f.segs) describe(sg.srv);
  render(f, on);                      // 0.9.3: the red corner square (0.8.11 diagnostics) is gone
}

void uninstall() {
  if (g_vtbl && g_vtbl[5] == reinterpret_cast<void*>(&create_tex2d)) {
    DWORD old = 0;
    if (VirtualProtect(&g_vtbl[5], sizeof(void*), PAGE_EXECUTE_READWRITE, &old)) {
      g_vtbl[5] = reinterpret_cast<void*>(g_orig);
      VirtualProtect(&g_vtbl[5], sizeof(void*), old, &old);
    }
  }
  if (g_vtbl && g_orig_srv && g_vtbl[7] == reinterpret_cast<void*>(&create_srv)) {
    DWORD old = 0;
    if (VirtualProtect(&g_vtbl[7], sizeof(void*), PAGE_EXECUTE_READWRITE, &old)) {
      g_vtbl[7] = reinterpret_cast<void*>(g_orig_srv);
      VirtualProtect(&g_vtbl[7], sizeof(void*), old, &old);
    }
  }
  {                                             // 0.8.78: every context we wrapped, its own original back
    std::lock_guard<std::mutex> lk(g_srv_hook_mu);
    const int nh = g_n_srv_hooks.load();
    for (int i = 0; i < nh; ++i) {
      void** vt = g_srv_hooks[i].vt;
      if (!vt || !g_srv_hooks[i].orig || vt[8] != reinterpret_cast<void*>(&ps_set_srv)) continue;
      DWORD old = 0;
      if (VirtualProtect(&vt[8], sizeof(void*), PAGE_READWRITE, &old)) {
        vt[8] = reinterpret_cast<void*>(g_srv_hooks[i].orig);
        VirtualProtect(&vt[8], sizeof(void*), old, &old);
      }
    }
  }
  if (ID3D11Resource* r = g_game_res.exchange(nullptr)) r->Release();
  if (ID3D11ShaderResourceView* v = g_our_srv.exchange(nullptr)) v->Release();
  if (ID3D11Texture2D* t = g_share_dst.exchange(nullptr)) t->Release();     // 0.9.66
  if (IDXGIKeyedMutex* k = g_share_km.exchange(nullptr)) k->Release();
  if (ID3D11Resource* r = g_copy_tex.exchange(nullptr)) r->Release();
  if (ID3D11Device* d = g_copy_dev.exchange(nullptr)) d->Release();
  smoke::release();                              // 0.8.85
  ui_release();                                  // 0.9.3
  if (ID3D11Resource* r = g_ui_res.exchange(nullptr)) r->Release();
  Gpu& g = g_gpu;
  rel(g.stage[0]); rel(g.stage[1]); rel(g.rtv); rel(g.km); rel(g.rt); rel(g.white); rel(g.vs); rel(g.ps); rel(g.il); rel(g.cb); rel(g.vb); rel(g.ib); rel(g.samp); rel(g.blend); rel(g.rs); rel(g.dss);
  g.ready = false;
  {
    std::lock_guard<std::mutex> lk(g_mu);
    rel(g_tex);
  }
  rel(g_dev);
  g_vtbl = nullptr;
}

}  // namespace screen
#endif
