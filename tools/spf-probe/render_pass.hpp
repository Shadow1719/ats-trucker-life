// 0.8.79 - F1 of the volumetric light plan: OUR pass in the game's frame (docs/research/render_hooks_snowymoon_lesson.md).
// the maintainer: "continue the research with hooks - Snowymoon does things differently and looks very good".
//
// The first in-world capture (2026-10-28) read the frame: ... bloom -> TONEMAP (the HDR scene R16G16B16A16_FLOAT +
// the bloom -> an sRGB8 target at render scale) -> resize into the back buffer -> HUD. Our pass runs right after the
// game's tonemap, on that sRGB8 picture: a colour grade written in our own HLSL (compiled in game with d3dcompiler_47,
// which Windows ships) - highlight desaturation, saturation, contrast, lift / gamma / gain, and a debug tint that proves
// the pass runs. Nothing of the game's own shaders is touched or copied; the climate dials stay the data mod's job.
//
// Only the context entries the D3D11 runtime never rewrites are used (render_inventory.hpp found it rewrites the
// draw / clear / copy entries at every Present): PSSetShader (9), PSSetShaderResources (8, the cab phone's wrapper
// tells us), OMSetRenderTargets (33). The tonemap's pixel shader OBJECT is learnt by shape - a PS set while RT0 is an
// sRGB8 texture that is not the back buffer, t0 an RGBA16F texture of RT0's size and t1 an RGBA16F texture at most a
// quarter as wide; the game makes its shaders before we load, so a name by code is never available. PSSetShader(that
// object) then sets a flag, and at the next OMSetRenderTargets that leaves the sRGB8 target the game's tonemap draw has
// been issued: our pass runs there, every piece of state it touches saved before and put back after.
//   POST on | off | debug 0|1 | set k=v ...   (strength desat sat contrast lift gamma gain tint=r,g,b mix)
// Off by default. Local rendering only: nothing in multiplayer changes for anyone else, but it stays off there too.
#ifdef _WIN32
// (included inside probe_plugin.cpp's anonymous namespace, after <sstream>, <mutex>, <atomic> - no includes here)
#include <d3d11_1.h>
#include <cmath>

namespace post {

typedef HRESULT(WINAPI* D3DCompileFn)(LPCVOID, SIZE_T, LPCSTR, const void*, void*, LPCSTR, LPCSTR, UINT, UINT, ID3DBlob**, ID3DBlob**);

struct Params {
  float strength = 1.0f, desat = 0.45f, sat = 0.95f, contrast = 1.04f;
  float lift = 0.0f, gamma = 1.0f, gain = 1.0f;
  float tint[3] = {1.0f, 0.86f, 0.70f};
  float mix = 0.0f;
  int debug = 0;
  float lut_mix = 1.0f;                            // 0.8.80: how much of the .cube LUT (0 = none)
  // 0.8.81 (F3, "the camera"): mode 1 reads the game's HDR scene instead of its tonemapped picture - our exposure
  // (the game's own adapted exposure x 2^ev, or 2^ev alone), the bloom added as the game adds it, then a camera log
  // curve and the .cube as the tonemap (a LOG -> Rec709 LUT, how the film-look libraries are made); without a LUT,
  // our own filmic curve. The dials below still apply after.
  int mode = 0;                                    // 0 grade (the game's picture in), 1 camera (the HDR scene in)
  int logc = 1;                                    // 0 none (our curve), 1 S-Log3, 2 LogC3 (EI 800), 3 LogC4, 4 V-Log
  float ev = 0.0f;                                 // exposure compensation, stops
  int auto_exp = 1;                                // 1: the game's adapted exposure (its 1x1 texel x its multiplier) under the ev
  float bloom = 1.0f;                              // the game's bloom, how much of it
};
std::mutex g_mu;
Params g_p;                                        // set from the network thread, read on the render thread
// 0.8.80 (the maintainer: ".cube LUT compatibility would be a giant step"): a 3D lookup table applied to the sRGB-encoded
// picture (how .cube files from Resolve / Photoshop / the LUT packs are meant to be used), before our own dials.
// "POST lut <path>" parses the file on the network thread (LUT_3D_SIZE N, DOMAIN_MIN / MAX, N^3 "r g b" lines with red
// changing fastest); the render thread makes a Texture3D of it (N x N x N RGBA32F, the file's order IS the texture's
// memory order) at its next run and samples it trilinearly, half a texel in from the edges.
struct Lut { int n = 0; float dmin[3] = {0, 0, 0}, dmax[3] = {1, 1, 1}; std::vector<float> rgba; std::string name; };
Lut g_lut;                                         // under g_mu; n = 0: none
std::atomic<bool> g_lut_dirty{false};
std::atomic<bool> g_on{false};
std::atomic<bool> g_dirty{true};                   // the params changed: the constant buffer is rewritten
std::atomic<long> g_runs{0};
std::atomic<long> g_learned{0};

// what the game bound last (render thread; the learner's window)
ID3D11RenderTargetView* g_rt0 = nullptr;           // not referenced: a key only (compared, never dereferenced after the call)
D3D11_TEXTURE2D_DESC g_rt0_desc{};
bool g_rt0_ok = false;
D3D11_TEXTURE2D_DESC g_t0_desc{}, g_t1_desc{};
bool g_t0_ok = false, g_t1_ok = false;
void* g_tonemap_ps = nullptr;                      // the learnt object (a key)
void* g_last_ps = nullptr;                         // the pixel shader bound last (a key; the engine may set it before
                                                   // the textures and the target - the shape is judged at every change)
std::atomic<int> g_miss_logs{0};
ID3D11RenderTargetView* g_pending = nullptr;       // our reference to the sRGB8 target the tonemap is drawing into
ID3D11Texture2D* g_pending_tex = nullptr;
D3D11_TEXTURE2D_DESC g_pending_desc{};
// 0.8.81: the tonemap's own inputs, taken when it is armed (references from the Get calls, released after our run):
// its t0 (the HDR scene) and t1 (the bloom), its vertex shader's t0 (the 1x1 adapted-luminance texel its exposure
// comes from: exposure = texel.x * tonemap_params[0].x, read from the game's compiled shaders) and its b0 (the 256 B
// region of the constant ring: [6].x the exposure multiplier = the climate's target_gray; 0.8.82: it was [2].x in
// 0.8.81 - the plain def.tonemap's layout, not the in-game variant's; 0.8.84: [12] is NOT a colour correction in the
// variant ATS binds (def.tonemap.drr: @192 = drr_strength, ring leftovers after) - no longer read, see live_tone.hpp)
ID3D11ShaderResourceView* g_pend_hdr = nullptr;
ID3D11ShaderResourceView* g_pend_bloom = nullptr;
ID3D11ShaderResourceView* g_pend_lum = nullptr;
ID3D11Buffer* g_pend_cb = nullptr;
UINT g_pend_cb_first = 0, g_pend_cb_num = 0;
std::atomic<int> g_lum_miss_logs{0};
std::atomic<bool> g_had_lum{false}, g_had_cb{false};   // what the last run had (status)
float g_prev_cbf = -1, g_prev_lumf = -1;           // the flags in the constant buffer, rewritten when they change
thread_local bool t_inside = false;

// our GPU objects (render thread)
struct Gpu {
  ID3D11Device* dev = nullptr;
  ID3D11VertexShader* vs = nullptr;
  ID3D11PixelShader* ps = nullptr;
  ID3D11Buffer* cb = nullptr;
  ID3D11SamplerState* samp = nullptr;
  ID3D11RasterizerState* rs = nullptr;
  ID3D11DepthStencilState* dss = nullptr;
  ID3D11BlendState* bs = nullptr;
  ID3D11Texture2D* scratch = nullptr;
  ID3D11ShaderResourceView* scratch_srv = nullptr;
  D3D11_TEXTURE2D_DESC scratch_desc{};
  ID3D11Texture3D* lut = nullptr;                  // 0.8.80: the .cube as a 3D texture
  ID3D11ShaderResourceView* lut_srv = nullptr;
  int lut_n = 0;
  bool ready = false, failed = false;
  std::string why;
} g_gpu;

const char* HLSL = R"(
struct VSOut { float4 pos : SV_Position; float2 uv : TEXCOORD0; };
VSOut vs_main(uint id : SV_VertexID) {
  VSOut o;
  o.uv = float2((id << 1) & 2, id & 2);
  o.pos = float4(o.uv * float2(2, -2) + float2(-1, 1), 0, 1);
  return o;
}
Texture2D scene : register(t0);       // the game's tonemapped picture (our copy of it)
Texture3D lut : register(t1);
Texture2D hdr : register(t2);         // camera mode: the tonemap's own inputs - the HDR scene, the bloom,
Texture2D bloomt : register(t3);      // and the 1x1 adapted-luminance texel the game's exposure comes from
Texture2D lumt : register(t4);
SamplerState samp : register(s0);
cbuffer P : register(b0) {
  float4 p0;   // strength, highlight desaturation, contrast, debug
  float4 p1;   // lift, gamma, gain, saturation
  float4 p2;   // tint rgb, mix
  float4 p3;   // lut on, lut mix, lut size N, 0
  float4 p4;   // lut domain min rgb, 0
  float4 p5;   // lut domain max rgb, 0
  float4 p6;   // mode (0 grade, 1 camera), log curve (0 none, 1 S-Log3, 2 LogC3, 3 LogC4, 4 V-Log), 2^ev, auto exposure
  float4 p7;   // bloom amount, the game's constants bound, the luminance texel bound, 0
};
cbuffer G : register(b1) { float4 gc[16]; }   // the game's tonemap constants as it bound them: gc[6].x = tonemap_params[0].x,
                                               // the exposure multiplier (the climate's target_gray); gc[12] is
                                               // drr_strength in ATS's variant (no colour correction there; 0.8.84: unused)
float luma(float3 c) { return dot(c, float3(0.2126, 0.7152, 0.0722)); }
float3 to_srgb(float3 c) { return c <= 0.0031308 ? c * 12.92 : 1.055 * pow(max(c, 0.0), 1.0 / 2.4) - 0.055; }
float3 to_linear(float3 c) { return c <= 0.04045 ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4); }
// the camera log curves (the makers' published formulas; scene-linear in, 18 % grey = 0.18, code 0..1 out)
float3 slog3(float3 x) { return x >= 0.01125 ? (420.0 + log10((x + 0.01) / 0.19) * 261.5) / 1023.0 : (x * (171.2102946929 - 95.0) / 0.01125 + 95.0) / 1023.0; }
float3 logc3(float3 x) { return x > 0.010591 ? 0.247190 * log10(5.555556 * x + 0.052272) + 0.385537 : 5.367655 * x + 0.092809; }
float3 logc4(float3 x) { return x >= -0.018058 ? (log2(max(2231.8263 * x + 64.0, 1e-6)) - 6.0) / 14.0 * 0.9071359 + 0.0928641 : (x + 0.018058) / 0.113597; }
float3 vlog(float3 x) { return x >= 0.01 ? 0.241514 * log10(max(x + 0.00873, 1e-6)) + 0.598206 : 5.6 * x + 0.125; }
float3 filmic(float3 lin) {                     // our own display curve when no LUT does the tonemap (a rational fit)
  float3 x = lin * 0.8;
  return saturate((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14));
}
float3 lut_at(float3 e) {                       // e: 0..1 inside the table's domain
  float n = p3.z;
  float3 uvw = e * ((n - 1.0) / n) + 0.5 / n;  // texel centres: the table's corners sit half a texel in
  return to_linear(saturate(lut.Sample(samp, uvw).rgb));
}
float4 ps_main(VSOut i) : SV_Target {
  float3 c = scene.Sample(samp, i.uv).rgb;      // sRGB-typed: sampled linear, written back encoded
  float3 g = c;
  bool display_lut = p3.x > 0.5;                // the .cube on the encoded picture, as a look LUT is made
  if (p6.x > 0.5) {                              // camera: from the HDR scene, as the game's tonemap starts
    float3 h = max(hdr.Sample(samp, i.uv).rgb, 0.0);
    float3 b = max(bloomt.Sample(samp, i.uv).rgb, 0.0);
    float ex = p6.z;                             // 2^ev
    if (p6.w > 0.5) {                            // the game's exposure: the adapted texel x tonemap_params[0].x (the climate's
      if (p7.y > 0.5) ex *= gc[6].x;             // target_gray; "mul r1.w, v2.z, cb0[6].x" in def.tonemap.col.drr.mbdist)
      if (p7.z > 0.5) ex *= lumt.Load(int3(0, 0, 0)).x;
    }
    float3 lin = h * ex + b * p7.x * p6.z;        // the game's bloom carries its exposure already (0.8.84: no colour
                                                 // correction - ATS binds def.tonemap.drr, whose @192 is drr_strength)
    float3 base = filmic(lin);
    if (p6.y > 0.5) {                            // a log curve: the LUT is the tonemap (LOG -> display)
      if (p3.x > 0.5) {
        float3 code = p6.y < 1.5 ? slog3(lin) : p6.y < 2.5 ? logc3(lin) : p6.y < 3.5 ? logc4(lin) : vlog(lin);
        float3 e = saturate((code - p4.rgb) / max(p5.rgb - p4.rgb, 1e-4));
        g = lerp(base, lut_at(e), p3.y);
      } else g = base;
      display_lut = false;
    } else g = base;
  }
  if (display_lut) {
    float3 e = saturate((to_srgb(g) - p4.rgb) / max(p5.rgb - p4.rgb, 1e-4));
    g = lerp(g, lut_at(e), p3.y);
  }
  float l = luma(g);
  float hi = smoothstep(0.45, 1.0, l);          // the highlights lose colour, like film
  g = lerp(g, l.xxx, hi * p0.y);
  l = luma(g);
  g = lerp(l.xxx, g, p1.w);                     // overall saturation
  g = (g - 0.18) * p0.z + 0.18;                 // contrast around middle gray
  g = pow(max(g * p1.z + p1.x, 0.0), p1.y);     // gain, lift, gamma
  if (p0.w > 0.5) g = lerp(g, g * p2.rgb + float3(0.02, 0.0, 0.0), max(p2.w, 0.5));   // debug: a warm cast, unmistakable
  return float4(lerp(c, saturate(g), p0.x), 1.0);
}
)";

template <class T> void rel(T*& p) { if (p) { p->Release(); p = nullptr; } }

void set_device(ID3D11Device* dev) {               // the render inventory's device (its hooks feed us)
  if (!dev || g_gpu.dev == dev) return;
  if (g_gpu.dev) g_gpu.dev->Release();
  g_gpu.dev = dev;
  dev->AddRef();
}

bool compile(ID3D11Device* dev) {
  if (g_gpu.ready) return true;
  if (g_gpu.failed) return false;
  g_gpu.failed = true;
  HMODULE m = LoadLibraryA("d3dcompiler_47.dll");
  auto fn = m ? reinterpret_cast<D3DCompileFn>(GetProcAddress(m, "D3DCompile")) : nullptr;
  if (!fn) { g_gpu.why = "d3dcompiler_47.dll not found"; log_line("post", g_gpu.why); return false; }
  ID3DBlob *vsb = nullptr, *psb = nullptr, *err = nullptr;
  if (FAILED(fn(HLSL, std::strlen(HLSL), "trucker_life_post", nullptr, nullptr, "vs_main", "vs_5_0", 0, 0, &vsb, &err)) || !vsb) {
    g_gpu.why = std::string("VS: ") + (err ? static_cast<const char*>(err->GetBufferPointer()) : "?");
    rel(err); log_line("post", g_gpu.why); return false;
  }
  rel(err);
  if (FAILED(fn(HLSL, std::strlen(HLSL), "trucker_life_post", nullptr, nullptr, "ps_main", "ps_5_0", 0, 0, &psb, &err)) || !psb) {
    g_gpu.why = std::string("PS: ") + (err ? static_cast<const char*>(err->GetBufferPointer()) : "?");
    rel(err); rel(vsb); log_line("post", g_gpu.why); return false;
  }
  rel(err);
  bool ok = SUCCEEDED(dev->CreateVertexShader(vsb->GetBufferPointer(), vsb->GetBufferSize(), nullptr, &g_gpu.vs)) &&
            SUCCEEDED(dev->CreatePixelShader(psb->GetBufferPointer(), psb->GetBufferSize(), nullptr, &g_gpu.ps));
  rel(vsb); rel(psb);
  D3D11_BUFFER_DESC bd{};
  bd.ByteWidth = 128; bd.Usage = D3D11_USAGE_DYNAMIC; bd.BindFlags = D3D11_BIND_CONSTANT_BUFFER; bd.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
  ok = ok && SUCCEEDED(dev->CreateBuffer(&bd, nullptr, &g_gpu.cb));
  D3D11_SAMPLER_DESC sd{};
  sd.Filter = D3D11_FILTER_MIN_MAG_MIP_LINEAR; sd.AddressU = sd.AddressV = sd.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP;
  sd.MaxLOD = D3D11_FLOAT32_MAX;
  ok = ok && SUCCEEDED(dev->CreateSamplerState(&sd, &g_gpu.samp));
  D3D11_RASTERIZER_DESC rd{};
  rd.FillMode = D3D11_FILL_SOLID; rd.CullMode = D3D11_CULL_NONE; rd.DepthClipEnable = TRUE;
  ok = ok && SUCCEEDED(dev->CreateRasterizerState(&rd, &g_gpu.rs));
  D3D11_DEPTH_STENCIL_DESC dd{};                   // no depth, no stencil
  ok = ok && SUCCEEDED(dev->CreateDepthStencilState(&dd, &g_gpu.dss));
  D3D11_BLEND_DESC bld{};
  bld.RenderTarget[0].RenderTargetWriteMask = D3D11_COLOR_WRITE_ENABLE_ALL;
  ok = ok && SUCCEEDED(dev->CreateBlendState(&bld, &g_gpu.bs));
  if (!ok) { g_gpu.why = "D3D objects could not be made"; log_line("post", g_gpu.why); return false; }
  g_gpu.ready = true;
  g_gpu.failed = false;
  log_line("post", "our pass compiled (vs_5_0 / ps_5_0 from our HLSL, d3dcompiler_47)");
  return true;
}

void release_gpu() {
  rel(g_gpu.lut_srv); rel(g_gpu.lut); g_gpu.lut_n = 0;
  rel(g_gpu.scratch_srv); rel(g_gpu.scratch); rel(g_gpu.vs); rel(g_gpu.ps); rel(g_gpu.cb); rel(g_gpu.samp);
  rel(g_gpu.rs); rel(g_gpu.dss); rel(g_gpu.bs); rel(g_gpu.dev);
  g_gpu.ready = false;
  rel(g_pending); rel(g_pending_tex);
  rel(g_pend_hdr); rel(g_pend_bloom); rel(g_pend_lum); rel(g_pend_cb);
}

bool scratch_for(const D3D11_TEXTURE2D_DESC& d) {
  if (g_gpu.scratch && g_gpu.scratch_desc.Width == d.Width && g_gpu.scratch_desc.Height == d.Height && g_gpu.scratch_desc.Format == d.Format)
    return true;
  rel(g_gpu.scratch_srv); rel(g_gpu.scratch);
  D3D11_TEXTURE2D_DESC s = d;
  s.BindFlags = D3D11_BIND_SHADER_RESOURCE; s.MiscFlags = 0; s.Usage = D3D11_USAGE_DEFAULT; s.CPUAccessFlags = 0;
  s.MipLevels = 1; s.ArraySize = 1;
  if (FAILED(g_gpu.dev->CreateTexture2D(&s, nullptr, &g_gpu.scratch)) || !g_gpu.scratch) return false;
  if (FAILED(g_gpu.dev->CreateShaderResourceView(g_gpu.scratch, nullptr, &g_gpu.scratch_srv))) { rel(g_gpu.scratch); return false; }
  g_gpu.scratch_desc = s;
  log_line("post", "scratch " + std::to_string(s.Width) + "x" + std::to_string(s.Height) + " format " + std::to_string((int)s.Format));
  return true;
}

bool tex_desc(ID3D11View* v, D3D11_TEXTURE2D_DESC& out) {
  if (!v) return false;
  ID3D11Resource* r = nullptr;
  v->GetResource(&r);
  if (!r) return false;
  D3D11_RESOURCE_DIMENSION dim{};
  r->GetType(&dim);
  bool ok = false;
  if (dim == D3D11_RESOURCE_DIMENSION_TEXTURE2D) {
    ID3D11Texture2D* t = nullptr;
    if (SUCCEEDED(r->QueryInterface(__uuidof(ID3D11Texture2D), reinterpret_cast<void**>(&t))) && t) {
      t->GetDesc(&out);
      t->Release();
      ok = true;
    }
  }
  r->Release();
  return ok;
}

inline bool srgb8(DXGI_FORMAT f) { return f == DXGI_FORMAT_R8G8B8A8_UNORM_SRGB || f == DXGI_FORMAT_B8G8R8A8_UNORM_SRGB; }
inline bool rgba16f(DXGI_FORMAT f) { return f == DXGI_FORMAT_R16G16B16A16_FLOAT; }

// the learner: the tonemap's shape, judged whenever one of the three bindings changes (any order)
void judge(void* ps) {
  if (!ps || !g_rt0_ok) return;
  if (!srgb8(g_rt0_desc.Format) || !(g_rt0_desc.BindFlags & D3D11_BIND_SHADER_RESOURCE)) return;   // the back buffer has no SRV bind
  const bool t0_fits = g_t0_ok && rgba16f(g_t0_desc.Format) && g_t0_desc.Width == g_rt0_desc.Width && g_t0_desc.Height == g_rt0_desc.Height;
  const bool t1_fits = g_t1_ok && rgba16f(g_t1_desc.Format) && g_t1_desc.Width * 4 <= g_rt0_desc.Width;
  if (!t0_fits || !t1_fits) {
    if (g_tonemap_ps == nullptr && g_miss_logs.fetch_add(1) < 12) {   // while nothing is learnt: what the sRGB8 target saw
      char b[240];
      std::snprintf(b, sizeof b, "sRGB8 target %ux%u bound with PS %p: t0 %s %ux%u fmt %d, t1 %s %ux%u fmt %d - not the tonemap's shape",
                    g_rt0_desc.Width, g_rt0_desc.Height, ps, g_t0_ok ? "" : "(none)", g_t0_desc.Width, g_t0_desc.Height, (int)g_t0_desc.Format,
                    g_t1_ok ? "" : "(none)", g_t1_desc.Width, g_t1_desc.Height, (int)g_t1_desc.Format);
      log_line("post", b);
    }
    return;
  }
  if (g_tonemap_ps != ps) {
    g_tonemap_ps = ps;
    ++g_learned;
    char b[200];
    std::snprintf(b, sizeof b, "the tonemap's pixel shader learnt by shape: %p (sRGB8 %ux%u <- HDR scene + bloom %ux%u)", ps,
                  g_rt0_desc.Width, g_rt0_desc.Height, g_t1_desc.Width, g_t1_desc.Height);
    log_line("post", b);
  }
}

// --- from the wrappers (render thread) ----------------------------------------------------------------------------
// the tonemap's shader is bound while its sRGB8 target is: the draw is coming - remember the target for our pass
// rt0_new: from OMSetRenderTargets, the target being set (the context still holds the old one at that moment)
void arm(ID3D11DeviceContext* c, ID3D11RenderTargetView* rt0_new = nullptr) {
  if (g_pending || !g_tonemap_ps || g_last_ps != g_tonemap_ps || !g_on.load(std::memory_order_relaxed)) return;
  if (!g_rt0_ok || !srgb8(g_rt0_desc.Format)) return;
  ID3D11RenderTargetView* rt[1] = {};
  if (rt0_new) { rt[0] = rt0_new; rt[0]->AddRef(); }
  else c->OMGetRenderTargets(1, rt, nullptr);     // our own reference to the target the tonemap draws into
  if (!rt[0]) return;
  ID3D11Resource* r = nullptr;
  rt[0]->GetResource(&r);
  if (r) { r->QueryInterface(__uuidof(ID3D11Texture2D), reinterpret_cast<void**>(&g_pending_tex)); r->Release(); }
  if (!g_pending_tex) { rt[0]->Release(); return; }
  g_pending = rt[0]; g_pending_desc = g_rt0_desc;
  // 0.8.81: the tonemap's inputs for the camera mode (bound by now: the engine sets the shader, the textures, then the target)
  ID3D11ShaderResourceView* ps2[2] = {};
  c->PSGetShaderResources(0, 2, ps2);
  g_pend_hdr = ps2[0]; g_pend_bloom = ps2[1];
  ID3D11ShaderResourceView* vs0[1] = {};
  c->VSGetShaderResources(0, 1, vs0);
  D3D11_TEXTURE2D_DESC ld{};
  if (vs0[0] && tex_desc(vs0[0], ld) && ld.Width == 1 && ld.Height == 1 && ld.Format == DXGI_FORMAT_R32G32B32A32_FLOAT) g_pend_lum = vs0[0];
  else {
    rel(vs0[0]);
    if (g_lum_miss_logs.fetch_add(1) < 3) log_line("post", "the tonemap's vertex shader has no 1x1 luminance texel at t0: the camera mode runs on manual exposure");
  }
  ID3D11DeviceContext1* c1 = nullptr;
  c->QueryInterface(__uuidof(ID3D11DeviceContext1), reinterpret_cast<void**>(&c1));
  if (c1) { c1->PSGetConstantBuffers1(0, 1, &g_pend_cb, &g_pend_cb_first, &g_pend_cb_num); c1->Release(); }
  else { c->PSGetConstantBuffers(0, 1, &g_pend_cb); g_pend_cb_first = g_pend_cb_num = 0; }
}
void on_rt(ID3D11DeviceContext* c, UINT n, ID3D11RenderTargetView* const* v);   // below
void on_srv(ID3D11DeviceContext* c, UINT start, UINT n, ID3D11ShaderResourceView* const* v) {
  if (t_inside || !v) return;
  bool touched = false;
  for (UINT i = 0; i < n; ++i) {
    const UINT slot = start + i;
    if (slot == 0) { g_t0_ok = tex_desc(v[i], g_t0_desc); touched = true; }
    else if (slot == 1) { g_t1_ok = tex_desc(v[i], g_t1_desc); touched = true; }
  }
  if (touched) { judge(g_last_ps); arm(c); }
}
void on_ps(ID3D11DeviceContext* c, ID3D11PixelShader* ps) {
  if (t_inside) return;
  g_last_ps = ps;
  judge(ps);
  arm(c);
}

void run(ID3D11DeviceContext* c) {
  if (!g_gpu.ready && !compile(g_gpu.dev)) return;
  if (!scratch_for(g_pending_desc)) return;
  struct Saved {                                    // everything we touch, with the references the Get calls add
    ID3D11RenderTargetView* rt[8] = {}; ID3D11DepthStencilView* ds = nullptr;
    ID3D11VertexShader* vs = nullptr; ID3D11PixelShader* ps = nullptr; ID3D11GeometryShader* gs = nullptr;
    ID3D11HullShader* hs = nullptr; ID3D11DomainShader* dsh = nullptr;
    ID3D11ShaderResourceView* srv[5] = {}; ID3D11SamplerState* samp[1] = {}; ID3D11Buffer* cb[2] = {}; UINT cb_first[2] = {}, cb_num[2] = {};
    ID3D11BlendState* bs = nullptr; FLOAT bf[4] = {}; UINT mask = 0;
    ID3D11DepthStencilState* dss = nullptr; UINT sref = 0;
    ID3D11RasterizerState* rs = nullptr;
    D3D11_VIEWPORT vp[8] = {}; UINT nvp = 8;
    ID3D11InputLayout* il = nullptr; D3D11_PRIMITIVE_TOPOLOGY topo{};
    ID3D11Buffer* vb[1] = {}; UINT stride[1] = {}, off[1] = {};
    ID3D11Buffer* ib = nullptr; DXGI_FORMAT ifmt{}; UINT ioff = 0;
  } s;
  c->OMGetRenderTargets(8, s.rt, &s.ds);
  c->VSGetShader(&s.vs, nullptr, nullptr); c->PSGetShader(&s.ps, nullptr, nullptr); c->GSGetShader(&s.gs, nullptr, nullptr);
  c->HSGetShader(&s.hs, nullptr, nullptr); c->DSGetShader(&s.dsh, nullptr, nullptr);
  c->PSGetShaderResources(0, 5, s.srv); c->PSGetSamplers(0, 1, s.samp);
  ID3D11DeviceContext1* c1 = nullptr;              // the constant buffers with their offsets into the game's ring (11.1)
  c->QueryInterface(__uuidof(ID3D11DeviceContext1), reinterpret_cast<void**>(&c1));
  if (c1) c1->PSGetConstantBuffers1(0, 2, s.cb, s.cb_first, s.cb_num); else c->PSGetConstantBuffers(0, 2, s.cb);
  c->OMGetBlendState(&s.bs, s.bf, &s.mask); c->OMGetDepthStencilState(&s.dss, &s.sref); c->RSGetState(&s.rs);
  c->RSGetViewports(&s.nvp, s.vp);
  c->IAGetInputLayout(&s.il); c->IAGetPrimitiveTopology(&s.topo); c->IAGetVertexBuffers(0, 1, s.vb, s.stride, s.off);
  c->IAGetIndexBuffer(&s.ib, &s.ifmt, &s.ioff);

  if (g_lut_dirty.exchange(false)) {                // 0.8.80: the .cube -> a 3D texture (or none)
    Lut l;
    { std::lock_guard<std::mutex> lk(g_mu); l = g_lut; }
    rel(g_gpu.lut_srv); rel(g_gpu.lut); g_gpu.lut_n = 0;
    if (l.n >= 2 && l.rgba.size() == (size_t)l.n * l.n * l.n * 4) {
      D3D11_TEXTURE3D_DESC td{};
      td.Width = td.Height = td.Depth = (UINT)l.n; td.MipLevels = 1; td.Format = DXGI_FORMAT_R32G32B32A32_FLOAT;
      td.Usage = D3D11_USAGE_IMMUTABLE; td.BindFlags = D3D11_BIND_SHADER_RESOURCE;
      D3D11_SUBRESOURCE_DATA sd{l.rgba.data(), (UINT)(l.n * 16), (UINT)(l.n * l.n * 16)};
      if (SUCCEEDED(g_gpu.dev->CreateTexture3D(&td, &sd, &g_gpu.lut)) && g_gpu.lut &&
          SUCCEEDED(g_gpu.dev->CreateShaderResourceView(g_gpu.lut, nullptr, &g_gpu.lut_srv))) {
        g_gpu.lut_n = l.n;
        log_line("post", "LUT on the GPU: " + l.name + " (" + std::to_string(l.n) + "^3)");
      } else {
        rel(g_gpu.lut_srv); rel(g_gpu.lut);
        log_line("post", "LUT texture could not be made: " + l.name);
      }
    }
    g_dirty = true;
  }
  const bool game_cb = g_pend_cb && (g_pend_cb_num == 0 || (g_pend_cb_num >= 16 && g_pend_cb_num % 16 == 0 && g_pend_cb_first % 16 == 0));
  const float cbf = game_cb ? 1.0f : 0.0f, lumf = g_pend_lum ? 1.0f : 0.0f;
  if (cbf != g_prev_cbf || lumf != g_prev_lumf) { g_prev_cbf = cbf; g_prev_lumf = lumf; g_dirty = true; }
  g_had_cb = game_cb; g_had_lum = g_pend_lum != nullptr;
  if (g_dirty.exchange(false)) {
    Params p;
    Lut l;
    { std::lock_guard<std::mutex> lk(g_mu); p = g_p; l.n = g_lut.n; std::memcpy(l.dmin, g_lut.dmin, sizeof l.dmin); std::memcpy(l.dmax, g_lut.dmax, sizeof l.dmax); }
    D3D11_MAPPED_SUBRESOURCE m{};
    if (SUCCEEDED(c->Map(g_gpu.cb, 0, D3D11_MAP_WRITE_DISCARD, 0, &m)) && m.pData) {
      const float on = g_gpu.lut_n >= 2 ? 1.0f : 0.0f;
      float f[32] = {p.strength, p.desat, p.contrast, (float)p.debug, p.lift, p.gamma, p.gain, p.sat, p.tint[0], p.tint[1], p.tint[2], p.mix,
                     on, p.lut_mix, (float)g_gpu.lut_n, 0, l.dmin[0], l.dmin[1], l.dmin[2], 0, l.dmax[0], l.dmax[1], l.dmax[2], 0,
                     (float)p.mode, (float)p.logc, std::exp2(p.ev), (float)p.auto_exp, p.bloom, cbf, lumf, 0};
      std::memcpy(m.pData, f, sizeof f);
      c->Unmap(g_gpu.cb, 0);
    }
  }
  c->CopyResource(g_gpu.scratch, g_pending_tex);    // the game's tonemapped picture -> our input
  ID3D11RenderTargetView* rt[1] = {g_pending};
  c->OMSetRenderTargets(1, rt, nullptr);
  D3D11_VIEWPORT vp{0, 0, (float)g_pending_desc.Width, (float)g_pending_desc.Height, 0, 1};
  c->RSSetViewports(1, &vp);
  c->IASetInputLayout(nullptr);
  c->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
  ID3D11Buffer* nob[1] = {};
  UINT z[1] = {};
  c->IASetVertexBuffers(0, 1, nob, z, z);
  c->IASetIndexBuffer(nullptr, DXGI_FORMAT_UNKNOWN, 0);
  c->VSSetShader(g_gpu.vs, nullptr, 0); c->PSSetShader(g_gpu.ps, nullptr, 0);
  c->GSSetShader(nullptr, nullptr, 0); c->HSSetShader(nullptr, nullptr, 0); c->DSSetShader(nullptr, nullptr, 0);
  ID3D11ShaderResourceView* in[5] = {g_gpu.scratch_srv, g_gpu.lut_srv, g_pend_hdr, g_pend_bloom, g_pend_lum};
  c->PSSetShaderResources(0, 5, in);
  c->PSSetSamplers(0, 1, &g_gpu.samp);
  ID3D11Buffer* nocb[2] = {};
  c->PSSetConstantBuffers(0, 2, nocb);              // unbound first: a buffer re-set with other offsets is otherwise skipped
  c->PSSetConstantBuffers(0, 1, &g_gpu.cb);
  if (game_cb) {                                    // the game's tonemap constants at b1, as it bound them
    if (c1 && g_pend_cb_num) c1->PSSetConstantBuffers1(1, 1, &g_pend_cb, &g_pend_cb_first, &g_pend_cb_num);
    else c->PSSetConstantBuffers(1, 1, &g_pend_cb);
  }
  FLOAT bf[4] = {0, 0, 0, 0};
  c->OMSetBlendState(g_gpu.bs, bf, 0xffffffff);
  c->OMSetDepthStencilState(g_gpu.dss, 0);
  c->RSSetState(g_gpu.rs);
  c->Draw(3, 0);
  if (++g_runs <= 3) log_line("post", "our pass ran (#" + std::to_string(g_runs.load()) + ") on " + std::to_string(g_pending_desc.Width) +
                                      "x" + std::to_string(g_pending_desc.Height));
  // everything back
  ID3D11ShaderResourceView* none[5] = {};
  c->PSSetShaderResources(0, 5, none);            // our scratch / LUT / the tonemap's inputs unbound before the game's own go back
  c->OMSetRenderTargets(8, s.rt, s.ds);
  c->VSSetShader(s.vs, nullptr, 0); c->PSSetShader(s.ps, nullptr, 0); c->GSSetShader(s.gs, nullptr, 0);
  c->HSSetShader(s.hs, nullptr, 0); c->DSSetShader(s.dsh, nullptr, 0);
  c->PSSetShaderResources(0, 5, s.srv); c->PSSetSamplers(0, 1, s.samp);
  c->PSSetConstantBuffers(0, 2, nocb);
  for (UINT k = 0; k < 2; ++k) {                  // each slot back with its offsets (11.1) or plainly, as it was
    if (c1 && s.cb_num[k]) c1->PSSetConstantBuffers1(k, 1, &s.cb[k], &s.cb_first[k], &s.cb_num[k]);
    else c->PSSetConstantBuffers(k, 1, &s.cb[k]);
  }
  rel(c1);
  c->OMSetBlendState(s.bs, s.bf, s.mask); c->OMSetDepthStencilState(s.dss, s.sref); c->RSSetState(s.rs);
  if (s.nvp) c->RSSetViewports(s.nvp, s.vp);
  c->IASetInputLayout(s.il); c->IASetPrimitiveTopology(s.topo); c->IASetVertexBuffers(0, 1, s.vb, s.stride, s.off);
  c->IASetIndexBuffer(s.ib, s.ifmt, s.ioff);
  for (auto* v : s.rt) rel(v);
  rel(s.ds); rel(s.vs); rel(s.ps); rel(s.gs); rel(s.hs); rel(s.dsh);
  for (auto* v : s.srv) rel(v);
  rel(s.samp[0]); rel(s.cb[0]); rel(s.cb[1]); rel(s.bs); rel(s.dss); rel(s.rs); rel(s.il); rel(s.vb[0]); rel(s.ib);
}

void on_rt(ID3D11DeviceContext* c, UINT n, ID3D11RenderTargetView* const* v) {
  if (t_inside) return;
  ID3D11RenderTargetView* rt0 = (n && v) ? v[0] : nullptr;
  if (g_pending && rt0 != g_pending) {              // the tonemap draw is behind us: our pass on its picture
    t_inside = true;
    try {
      if (g_on.load(std::memory_order_relaxed)) run(c);
    } catch (...) {
    }
    t_inside = false;
    rel(g_pending); rel(g_pending_tex);
    rel(g_pend_hdr); rel(g_pend_bloom); rel(g_pend_lum); rel(g_pend_cb);
  }
  g_rt0 = rt0;
  g_rt0_ok = tex_desc(rt0, g_rt0_desc);
  judge(g_last_ps);
  arm(c, rt0);
}

// --- the .cube file (network thread) -------------------------------------------------------------------------------------
// LUT_3D_SIZE N; DOMAIN_MIN / DOMAIN_MAX r g b (optional, 0..1); TITLE "..."; comments '#'; then N^3 lines "r g b",
// red changing fastest, then green, then blue - the same order a Texture3D takes its texels (x, then y, then z).
bool load_cube(const std::string& path, Lut& out, std::string& why) {
  FILE* fp = nullptr;
  if (fopen_s(&fp, path.c_str(), "rb") != 0 || !fp) { why = "cannot open"; return false; }
  std::string text;
  char buf[65536];
  size_t got;
  while ((got = std::fread(buf, 1, sizeof buf, fp)) > 0) { text.append(buf, got); if (text.size() > 64u << 20) break; }
  std::fclose(fp);
  Lut l;
  size_t filled = 0;
  std::istringstream lines(text);
  std::string line;
  while (std::getline(lines, line)) {
    while (!line.empty() && (line.back() == '\r' || line.back() == ' ' || line.back() == '\t')) line.pop_back();
    size_t s0 = line.find_first_not_of(" \t");
    if (s0 == std::string::npos || line[s0] == '#') continue;
    std::istringstream ls(line.substr(s0));
    std::string key;
    ls >> key;
    if (key == "TITLE") continue;
    if (key == "LUT_1D_SIZE") { why = "a 1D LUT (LUT_1D_SIZE): only 3D .cube files are read"; return false; }
    if (key == "LUT_3D_SIZE") {
      int n = 0;
      ls >> n;
      if (n < 2 || n > 129) { why = "LUT_3D_SIZE out of 2..129"; return false; }
      l.n = n;
      l.rgba.assign((size_t)n * n * n * 4, 1.0f);
      continue;
    }
    if (key == "DOMAIN_MIN") { ls >> l.dmin[0] >> l.dmin[1] >> l.dmin[2]; continue; }
    if (key == "DOMAIN_MAX") { ls >> l.dmax[0] >> l.dmax[1] >> l.dmax[2]; continue; }
    if (key == "LUT_3D_INPUT_RANGE") { ls >> l.dmin[0] >> l.dmax[0]; l.dmin[1] = l.dmin[2] = l.dmin[0]; l.dmax[1] = l.dmax[2] = l.dmax[0]; continue; }
    char* end = nullptr;
    const float r = std::strtof(key.c_str(), &end);
    if (end == key.c_str()) continue;              // some other keyword
    float g = 0, b = 0;
    ls >> g >> b;
    if (l.n == 0) { why = "data before LUT_3D_SIZE"; return false; }
    if (filled >= (size_t)l.n * l.n * l.n) { why = "more lines than N^3"; return false; }
    l.rgba[filled * 4 + 0] = r; l.rgba[filled * 4 + 1] = g; l.rgba[filled * 4 + 2] = b; l.rgba[filled * 4 + 3] = 1.0f;
    ++filled;
  }
  if (l.n == 0) { why = "no LUT_3D_SIZE"; return false; }
  if (filled != (size_t)l.n * l.n * l.n) { why = "lines read " + std::to_string(filled) + " of " + std::to_string((size_t)l.n * l.n * l.n); return false; }
  const size_t slash = path.find_last_of("\\/");
  l.name = slash == std::string::npos ? path : path.substr(slash + 1);
  out = std::move(l);
  return true;
}

// --- the command (network thread) ------------------------------------------------------------------------------------
void handle(const std::string& a) {
  std::istringstream in(a);
  std::string verb;
  in >> verb;
  if (verb == "lut") {                             // 0.8.80: lut <path> | lut off
    std::string rest;
    std::getline(in, rest);
    size_t s0 = rest.find_first_not_of(" \t");
    rest = s0 == std::string::npos ? "" : rest.substr(s0);
    if (!rest.empty() && rest.front() == '"' && rest.back() == '"' && rest.size() >= 2) rest = rest.substr(1, rest.size() - 2);
    if (rest.empty() || rest == "off") {
      { std::lock_guard<std::mutex> lk(g_mu); g_lut = Lut(); }
      g_lut_dirty = true;
      log_line("post", "LUT off");
      return;
    }
    Lut l;
    std::string why;
    if (!load_cube(rest, l, why)) { log_line("post", "LUT not loaded (" + why + "): " + rest); return; }
    { std::lock_guard<std::mutex> lk(g_mu); g_lut = std::move(l); }
    g_lut_dirty = true;
    std::lock_guard<std::mutex> lk(g_mu);
    log_line("post", "LUT read: " + g_lut.name + " (" + std::to_string(g_lut.n) + "^3, domain " + std::to_string(g_lut.dmin[0]) + ".." +
                     std::to_string(g_lut.dmax[0]) + ")");
    return;
  }
  if (verb == "on" || verb == "off") {
    if (verb == "on" && !writes_allowed()) { log_line("post", "stays off in multiplayer"); return; }
    g_on = verb == "on";
    log_line("post", std::string("our pass ") + (g_on ? "ON" : "off"));
    return;
  }
  std::lock_guard<std::mutex> lk(g_mu);
  static const char* LOGS[] = {"none", "slog3", "logc3", "logc4", "vlog"};
  if (verb == "debug") { int d = 0; in >> d; g_p.debug = d ? 1 : 0; g_dirty = true; log_line("post", "debug " + std::to_string(g_p.debug)); return; }
  if (verb == "mode") {                            // 0.8.81: mode grade | camera
    std::string m;
    in >> m;
    g_p.mode = m == "camera" ? 1 : 0;
    g_dirty = true;
    log_line("post", std::string("mode ") + (g_p.mode ? "camera (the HDR scene in, our exposure and curve)" : "grade (the game's picture in)"));
    return;
  }
  if (verb == "set") {
    std::string kv;
    while (in >> kv) {
      const size_t eq = kv.find('=');
      if (eq == std::string::npos) continue;
      const std::string k = kv.substr(0, eq), val = kv.substr(eq + 1);
      auto f = [&](float& dst, float lo, float hi) { dst = (std::max)(lo, (std::min)(hi, (float)std::atof(val.c_str()))); };
      if (k == "strength") f(g_p.strength, 0, 1); else if (k == "desat") f(g_p.desat, 0, 1); else if (k == "sat") f(g_p.sat, 0, 2);
      else if (k == "contrast") f(g_p.contrast, 0.5f, 2); else if (k == "lift") f(g_p.lift, -0.2f, 0.2f); else if (k == "gamma") f(g_p.gamma, 0.5f, 2);
      else if (k == "gain") f(g_p.gain, 0.5f, 2); else if (k == "mix") f(g_p.mix, 0, 1); else if (k == "lut_mix") f(g_p.lut_mix, 0, 1);
      else if (k == "tint") { float r = 1, g = 1, b = 1; std::sscanf(val.c_str(), "%f,%f,%f", &r, &g, &b); g_p.tint[0] = r; g_p.tint[1] = g; g_p.tint[2] = b; }
      else if (k == "ev") f(g_p.ev, -6, 6); else if (k == "bloom") f(g_p.bloom, 0, 4);
      else if (k == "auto") g_p.auto_exp = std::atoi(val.c_str()) ? 1 : 0;
      else if (k == "log") { for (int j = 0; j < 5; ++j) if (val == LOGS[j]) g_p.logc = j; }
    }
    g_dirty = true;
    log_line("post", "params: strength " + std::to_string(g_p.strength) + " desat " + std::to_string(g_p.desat) + " sat " + std::to_string(g_p.sat) +
                     " contrast " + std::to_string(g_p.contrast) + " lift " + std::to_string(g_p.lift) + " gamma " + std::to_string(g_p.gamma) +
                     " gain " + std::to_string(g_p.gain) + " mix " + std::to_string(g_p.mix) + " lut_mix " + std::to_string(g_p.lut_mix) +
                     " | " + (g_p.mode ? "camera" : "grade") + " log " + LOGS[g_p.logc] + " ev " + std::to_string(g_p.ev) + " auto " + std::to_string(g_p.auto_exp) +
                     " bloom " + std::to_string(g_p.bloom));
    return;
  }
  if (verb == "status") {
    log_line("post", std::string("on=") + (g_on ? "1" : "0") + " learnt=" + (g_tonemap_ps ? "yes" : "no") + " runs=" + std::to_string(g_runs.load()) +
                     " compiled=" + (g_gpu.ready ? "yes" : g_gpu.failed ? "FAILED: " + g_gpu.why : "not yet") +
                     " lut=" + (g_lut.n ? g_lut.name + " " + std::to_string(g_lut.n) + "^3" : std::string("none")) +
                     " mode=" + (g_p.mode ? "camera" : "grade") + " log=" + LOGS[g_p.logc] + " ev=" + std::to_string(g_p.ev) +
                     " auto=" + std::to_string(g_p.auto_exp) + " bloom=" + std::to_string(g_p.bloom) +
                     " inputs(last run): game-constants " + (g_had_cb ? "yes" : "no") + ", luminance texel " + (g_had_lum ? "yes" : "no"));
  }
}

}  // namespace post
#endif
