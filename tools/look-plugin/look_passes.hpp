// TruckerLifeLook: our graphics, a plugin of its own, in the game's frame. No ReShade, no game shader replaced, nothing of
// the app or the core. the maintainer 2026-11-09: "fa singur ceea ce ai putea invata de la altii"; "vreau sa faci grafica direct
// in joc, nu prin reshade"; "imi dai un dll separat? nu vreau sa il pui in aplicatie".
//
// The frame (docs/research/capture_world_sandbox_2026-10-28.txt): G-buffer (4 targets) -> lights (2 RGBA16F targets,
// diffuse_lighting + specular_lighting, with the G-buffer's depth view) -> compose (colour = light x albedo) -> ... ->
// tonemap (an sRGB8 target of the same size, which has a shader view; the back buffer has none) -> resize -> HUD.
// The game's def.compose.lighting.crefl shows attributes_0 (t12) = the eye-space normal in xyz and the VIEW DEPTH in w, 0
// where nothing was drawn (the sky).
//
// 1. Ambient occlusion, when the lights pass ends: diffuse_lighting darkened in place, before any albedo is multiplied in.
//    Only the depth is used (the normal is derived from it, so no assumption about the game's axes). The estimator is the
//    classic alchemy / scalable obscurance form: max(0, v.n - bias) / (v.v + e). AO (8 samples, half res, R8) -> blur x ->
//    blur y (depth-aware) -> multiplied into diffuse_lighting's rgb. The HUD and overlays are never touched.
// 2. Grade, when the tonemap's draw is behind us: black point, S-curve, saturation, vibrance, warmth on that sRGB8 picture.
//    Everything drawn later (the resize, the game's HUD, SPF's overlays) goes over it as it did.
// Each pass has its own GPU clock. Every state touched is saved and put back.
#ifdef _WIN32
// (no includes here: look_plugin.cpp and look_test.cpp include what it needs, and define log_line)

namespace ao {

typedef HRESULT(WINAPI* D3DCompileFn)(LPCVOID, SIZE_T, LPCSTR, const void*, void*, LPCSTR, LPCSTR, UINT, UINT, ID3DBlob**, ID3DBlob**);

struct Params {
  float strength = 0.8f, radius = 0.7f, bias = 0.02f, power = 1.4f, far_m = 90.0f;
  float tany = 0.45f;                              // tan(vertical FOV / 2)
  int split = 0;                                   // 1: left half of the screen without us, to compare
  int ao_on = 1, grade_on = 1;
  // 2026-11-09 evening: the first defaults made it orange and crushed the shadows; luma-only curve now, milder
  float black = 0.0f, contrast = 0.1f, sat = 1.0f, vibrance = 0.1f, warmth = 0.0f;
  int atmo_on = 1;                                 // light scattered in the air (look_more.hpp)
  float haze = 0.2f, haze_height = 400, mie_g = 0.75f, sun_glow = 0.25f, haze_ambient = 0.2f;
  float shafts = 0.6f, shaft_length = 0.8f, shaft_threshold = 1.0f, sky_glow = 0.3f;
  int taa_on = 1; float taa_blend = 0.1f, taa_sharpen = 0.15f;
  int mb_on = 1; float mb_strength = 0.5f, mb_max = 24, cab_depth = 3.0f;
  int flash_on = 1, flash_need_beam = 0;   // the game's AI flashes when it gives way, not at our beams (Ghidra 2026-11-10)
  float flash_strength = 0.9f, flash_recover = 2.0f, flash_ratio = 2.5f;
  int glass_on = 1; float glass_speed = 1, fog_strength = 1, frost_strength = 1;   // fog / ice on the glass (look_glass.hpp)
  float glass_temp = -99, glass_rh = -1;
  int glass_debug = 0; float glass_reach = 4.5f;
  float glass_show_ice = -1, glass_show_fog = -1;   // test: the glass at this much ice / condensation (0..1)
  int glass_mirror_pass = 0;                        // the frost again over what is drawn behind the glass after it (off: nothing on 1.61 needed it)
  int heated_windshield = -1;                      // -1 by the truck (Volvo), 0 no, 1 yes                       // test: the glass at this much ice (0..1), whatever the model says      // 1 red / 2 UV on the glass we draw on; the cab's windows are nearer than reach          // a test without the app: outside temperature (C) and humidity (%)
};
std::mutex g_mu;
Params g_p;                                        // set from the network thread, read on the render thread
std::atomic<bool> g_on{false};
std::atomic<bool> g_dirty{true};
std::atomic<long> g_runs{0};
thread_local bool t_inside = false;
inline bool inside() { return t_inside; }

// the GPU's own clock around our passes: never waits, a result is read when the GPU has it
struct Timer {
  static const int N = 4;
  ID3D11Query* dis[N] = {}; ID3D11Query* a[N] = {}; ID3D11Query* b[N] = {};
  bool busy[N] = {};
  int head = 0, tail = 0;
  double avg_ms = 0, max_ms = 0;
  long samples = 0;
  bool open = false;
  bool make(ID3D11Device* d) {
    D3D11_QUERY_DESC qd{}; qd.Query = D3D11_QUERY_TIMESTAMP_DISJOINT;
    D3D11_QUERY_DESC qt{}; qt.Query = D3D11_QUERY_TIMESTAMP;
    for (int i = 0; i < N; ++i)
      if (FAILED(d->CreateQuery(&qd, &dis[i])) || FAILED(d->CreateQuery(&qt, &a[i])) || FAILED(d->CreateQuery(&qt, &b[i]))) return false;
    return true;
  }
  void begin(ID3D11DeviceContext* c) {
    if (!dis[head] || busy[head]) return;          // every slot still on the GPU: this frame is not timed
    c->Begin(dis[head]);
    c->End(a[head]);
    open = true;
  }
  void end(ID3D11DeviceContext* c) {
    if (!open) return;
    c->End(b[head]);
    c->End(dis[head]);
    busy[head] = true;
    head = (head + 1) % N;
    open = false;
  }
  void collect(ID3D11DeviceContext* c) {
    while (busy[tail]) {
      D3D11_QUERY_DATA_TIMESTAMP_DISJOINT dj{};
      UINT64 t0 = 0, t1 = 0;
      const UINT fl = D3D11_ASYNC_GETDATA_DONOTFLUSH;
      if (c->GetData(dis[tail], &dj, sizeof dj, fl) != S_OK || c->GetData(a[tail], &t0, sizeof t0, fl) != S_OK ||
          c->GetData(b[tail], &t1, sizeof t1, fl) != S_OK) return;
      if (!dj.Disjoint && dj.Frequency && t1 >= t0) {
        const double ms = (double)(t1 - t0) * 1000.0 / (double)dj.Frequency;
        avg_ms = samples ? avg_ms + (ms - avg_ms) * 0.02 : ms;
        if (ms > max_ms) max_ms = ms;
        ++samples;
      }
      busy[tail] = false;
      tail = (tail + 1) % N;
    }
  }
  void release() {
    for (int i = 0; i < N; ++i) {
      if (dis[i]) dis[i]->Release();
      if (a[i]) a[i]->Release();
      if (b[i]) b[i]->Release();
      dis[i] = a[i] = b[i] = nullptr; busy[i] = false;
    }
    head = tail = 0; open = false;
  }
};

struct Gpu {
  ID3D11Device* dev = nullptr;
  ID3D11VertexShader* vs = nullptr;
  ID3D11PixelShader* ps_ao = nullptr;
  ID3D11PixelShader* ps_blur = nullptr;
  ID3D11PixelShader* ps_apply = nullptr;
  ID3D11Texture2D* scratch = nullptr;              // a copy of the tonemapped picture, for the passes after it
  ID3D11ShaderResourceView* scratch_srv = nullptr;
  D3D11_TEXTURE2D_DESC scratch_desc{};
  ID3D11Buffer* cb = nullptr;
  ID3D11Buffer* cb_x = nullptr;
  ID3D11Buffer* cb_y = nullptr;
  ID3D11RasterizerState* rs = nullptr;
  ID3D11DepthStencilState* dss = nullptr;
  ID3D11BlendState* bs_off = nullptr;
  ID3D11BlendState* bs_mul = nullptr;
  ID3D11Texture2D* tex[2] = {};
  ID3D11RenderTargetView* rtv[2] = {};
  ID3D11ShaderResourceView* srv[2] = {};
  UINT w = 0, h = 0;                               // the full size the half-size targets were made for
  Timer timer;
  bool ready = false, failed = false;
  std::string why;
} g_gpu;

ID3D11RenderTargetView* g_diffuse = nullptr;       // our reference, while the lights pass runs
ID3D11Texture2D* g_diffuse_tex = nullptr;
D3D11_TEXTURE2D_DESC g_diffuse_desc{};
std::atomic<int> g_miss_logs{0};
std::atomic<long> g_grade_runs{0};
UINT g_lights_w = 0, g_lights_h = 0;               // the frame's render size, from the lights pass
ID3D11Texture2D* g_attr_tex = nullptr;             // attributes_0 = the G-buffer's first target, with a view of our own:
ID3D11ShaderResourceView* g_attr_srv = nullptr;    // when the lights pass ends the game has already unbound it (seen in game)
ID3D11RenderTargetView* g_ldr = nullptr;           // our reference, while the tonemap draws
ID3D11Texture2D* g_ldr_tex = nullptr;
D3D11_TEXTURE2D_DESC g_ldr_desc{};

const char* HLSL = R"(
struct VSOut { float4 pos : SV_Position; };
VSOut vs_main(uint id : SV_VertexID) {
  VSOut o;
  float2 uv = float2((id << 1) & 2, id & 2);
  o.pos = float4(uv * float2(2, -2) + float2(-1, 1), 0, 1);
  return o;
}
Texture2D attr : register(t0);        // the game's attributes_0: w = view depth, 0 = nothing drawn
Texture2D<float> aotex : register(t1);
cbuffer P : register(b0) {
  float4 p0;   // full width, full height, tan x, tan y
  float4 p1;   // radius (m), strength, bias, far (m)
  float4 p2;   // power, split, 0, 0
};
cbuffer D : register(b1) { float4 dir; };   // blur direction in half pixels

float depth_at(int2 px) {
  float z = attr.Load(int3(clamp(px, int2(0, 0), int2(p0.xy) - 1), 0)).w;
  return z > 0.01 ? z : 1e7;
}
float3 eye_at(int2 px, float z) {
  float2 ndc = (px + 0.5) / p0.xy * float2(2, -2) + float2(-1, 1);
  return float3(ndc * p0.zw, 1) * z;
}
float ps_ao(VSOut i) : SV_Target {
  int2 px = int2(i.pos.xy) * 2;
  float z = depth_at(px);
  if (z > 1e6 || z > p1.w) return 1;
  float3 P = eye_at(px, z);
  float zl = depth_at(px - int2(1, 0)), zr = depth_at(px + int2(1, 0));
  float zu = depth_at(px - int2(0, 1)), zd = depth_at(px + int2(0, 1));
  float3 dx = abs(zr - z) < abs(z - zl) ? eye_at(px + int2(1, 0), zr) - P : P - eye_at(px - int2(1, 0), zl);
  float3 dy = abs(zd - z) < abs(z - zu) ? eye_at(px + int2(0, 1), zd) - P : P - eye_at(px - int2(0, 1), zu);
  float3 n = normalize(cross(dx, dy));
  if (dot(n, P) > 0) n = -n;
  float r = p1.x;
  float rpx = clamp(r * p0.y * 0.5 / (p0.w * z), 2.0, 96.0);
  float a0 = 6.2831853 * frac(52.9829189 * frac(dot(i.pos.xy, float2(0.06711056, 0.00583715))));   // interleaved gradient noise
  float sum = 0;
  for (int k = 0; k < 8; ++k) {
    float t = (k + 0.5) / 8.0;
    float a = a0 + k * 2.3999632;
    int2 q = px + int2(float2(cos(a), sin(a)) * rpx * sqrt(t));
    float zq = depth_at(q);
    if (zq > 1e6) continue;
    float3 v = eye_at(q, zq) - P;
    float vv = dot(v, v);
    float fall = saturate(1.0 - vv / (r * r));
    sum += fall * max(0.0, dot(v, n) - p1.z * z * 0.02) / (vv + 0.01);
  }
  float ao = saturate(1.0 - sum * 2.0 / 8.0);
  ao = pow(ao, p2.x);
  return lerp(ao, 1.0, saturate((z - p1.w * 0.6) / (p1.w * 0.4)));
}
float ps_blur(VSOut i) : SV_Target {
  int2 h = int2(i.pos.xy);
  float z = depth_at(h * 2);
  float sum = 0, wsum = 0;
  for (int k = -2; k <= 2; ++k) {
    int2 q = clamp(h + int2(dir.xy) * k, int2(0, 0), int2(p0.xy) / 2 - 1);   // Load outside a texture reads 0: the edges would darken
    float dz = abs(depth_at(q * 2) - z) / max(z, 0.1);
    float w = (3 - abs(k)) * exp(-dz * 40.0);
    sum += aotex.Load(int3(q, 0)) * w;
    wsum += w;
  }
  return sum / max(wsum, 1e-4);
}
float4 ps_apply(VSOut i) : SV_Target {
  if (p2.y > 0.5 && i.pos.x < p0.x * 0.5) return float4(1, 1, 1, 1);
  int2 px = int2(i.pos.xy);
  float z = depth_at(px);
  float2 fh = (i.pos.xy - 1.0) * 0.5;          // the half-size texels around this pixel
  int2 h0 = int2(floor(fh));
  float2 f = fh - h0;
  float sum = 0, wsum = 0;
  for (int y = 0; y < 2; ++y)
    for (int x = 0; x < 2; ++x) {
      int2 q = clamp(h0 + int2(x, y), int2(0, 0), int2(p0.xy) / 2 - 1);
      float dz = abs(depth_at(q * 2) - z) / max(z, 0.1);
      float w = (x ? f.x : 1 - f.x) * (y ? f.y : 1 - f.y) * exp(-dz * 40.0) + 1e-4;
      sum += aotex.Load(int3(q, 0)) * w;
      wsum += w;
    }
  float a = lerp(1.0, sum / wsum, p1.y);
  return float4(a, a, a, 1);
}
)";

template <class T> void rel(T*& p) { if (p) { p->Release(); p = nullptr; } }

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

void set_device(ID3D11Device* dev) {
  if (!dev || g_gpu.dev == dev) return;
  if (g_gpu.dev) g_gpu.dev->Release();
  g_gpu.dev = dev;
  dev->AddRef();
}

bool compile(ID3D11Device* dev) {
  if (g_gpu.ready) return true;
  if (g_gpu.failed || !dev) return false;
  g_gpu.failed = true;
  HMODULE m = LoadLibraryA("d3dcompiler_47.dll");
  auto fn = m ? reinterpret_cast<D3DCompileFn>(GetProcAddress(m, "D3DCompile")) : nullptr;
  if (!fn) { g_gpu.why = "d3dcompiler_47.dll not found"; log_line("look", g_gpu.why); return false; }
  auto one = [&](const char* entry, const char* target) -> ID3DBlob* {
    ID3DBlob* b = nullptr; ID3DBlob* err = nullptr;
    if (FAILED(fn(HLSL, std::strlen(HLSL), "trucker_life_ao", nullptr, nullptr, entry, target, 0, 0, &b, &err)) || !b) {
      g_gpu.why = std::string(entry) + ": " + (err ? static_cast<const char*>(err->GetBufferPointer()) : "?");
      log_line("look", g_gpu.why);
    }
    rel(err);
    return b;
  };
  ID3DBlob* b_vs = one("vs_main", "vs_5_0");
  ID3DBlob* b_ao = one("ps_ao", "ps_5_0");
  ID3DBlob* b_bl = one("ps_blur", "ps_5_0");
  ID3DBlob* b_ap = one("ps_apply", "ps_5_0");
  bool ok = b_vs && b_ao && b_bl && b_ap;
  ok = ok && SUCCEEDED(dev->CreateVertexShader(b_vs->GetBufferPointer(), b_vs->GetBufferSize(), nullptr, &g_gpu.vs));
  ok = ok && SUCCEEDED(dev->CreatePixelShader(b_ao->GetBufferPointer(), b_ao->GetBufferSize(), nullptr, &g_gpu.ps_ao));
  ok = ok && SUCCEEDED(dev->CreatePixelShader(b_bl->GetBufferPointer(), b_bl->GetBufferSize(), nullptr, &g_gpu.ps_blur));
  ok = ok && SUCCEEDED(dev->CreatePixelShader(b_ap->GetBufferPointer(), b_ap->GetBufferSize(), nullptr, &g_gpu.ps_apply));
  rel(b_vs); rel(b_ao); rel(b_bl); rel(b_ap);
  D3D11_BUFFER_DESC bd{};
  bd.ByteWidth = 48; bd.Usage = D3D11_USAGE_DYNAMIC; bd.BindFlags = D3D11_BIND_CONSTANT_BUFFER; bd.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
  ok = ok && SUCCEEDED(dev->CreateBuffer(&bd, nullptr, &g_gpu.cb));
  const float fx[4] = {1, 0, 0, 0}, fy[4] = {0, 1, 0, 0};
  D3D11_BUFFER_DESC bi{};
  bi.ByteWidth = 16; bi.Usage = D3D11_USAGE_IMMUTABLE; bi.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
  D3D11_SUBRESOURCE_DATA sx{fx, 0, 0}, sy{fy, 0, 0};
  ok = ok && SUCCEEDED(dev->CreateBuffer(&bi, &sx, &g_gpu.cb_x)) && SUCCEEDED(dev->CreateBuffer(&bi, &sy, &g_gpu.cb_y));
  D3D11_RASTERIZER_DESC rd{};
  rd.FillMode = D3D11_FILL_SOLID; rd.CullMode = D3D11_CULL_NONE; rd.DepthClipEnable = TRUE;
  ok = ok && SUCCEEDED(dev->CreateRasterizerState(&rd, &g_gpu.rs));
  D3D11_DEPTH_STENCIL_DESC dd{};
  ok = ok && SUCCEEDED(dev->CreateDepthStencilState(&dd, &g_gpu.dss));
  D3D11_BLEND_DESC off{};
  off.RenderTarget[0].RenderTargetWriteMask = D3D11_COLOR_WRITE_ENABLE_ALL;
  ok = ok && SUCCEEDED(dev->CreateBlendState(&off, &g_gpu.bs_off));
  D3D11_BLEND_DESC mul{};                           // dest x ours, alpha left alone (the game reads diffuse_lighting.w)
  mul.RenderTarget[0].BlendEnable = TRUE;
  mul.RenderTarget[0].SrcBlend = D3D11_BLEND_ZERO; mul.RenderTarget[0].DestBlend = D3D11_BLEND_SRC_COLOR; mul.RenderTarget[0].BlendOp = D3D11_BLEND_OP_ADD;
  mul.RenderTarget[0].SrcBlendAlpha = D3D11_BLEND_ZERO; mul.RenderTarget[0].DestBlendAlpha = D3D11_BLEND_ONE; mul.RenderTarget[0].BlendOpAlpha = D3D11_BLEND_OP_ADD;
  mul.RenderTarget[0].RenderTargetWriteMask = D3D11_COLOR_WRITE_ENABLE_RED | D3D11_COLOR_WRITE_ENABLE_GREEN | D3D11_COLOR_WRITE_ENABLE_BLUE;
  ok = ok && SUCCEEDED(dev->CreateBlendState(&mul, &g_gpu.bs_mul));
  if (ok && !g_gpu.timer.make(dev)) log_line("look", "no GPU timer on this device: the passes run untimed");
  if (!ok) { if (g_gpu.why.empty()) g_gpu.why = "D3D objects could not be made"; log_line("look", g_gpu.why); return false; }
  g_gpu.ready = true;
  g_gpu.failed = false;
  log_line("look", "compiled (our HLSL, d3dcompiler_47)");
  return true;
}

bool targets_for(UINT w, UINT h) {
  if (g_gpu.tex[0] && g_gpu.w == w && g_gpu.h == h) return true;
  for (int i = 0; i < 2; ++i) { rel(g_gpu.srv[i]); rel(g_gpu.rtv[i]); rel(g_gpu.tex[i]); }
  D3D11_TEXTURE2D_DESC d{};
  d.Width = (std::max)(w / 2, 1u); d.Height = (std::max)(h / 2, 1u); d.MipLevels = 1; d.ArraySize = 1; d.Format = DXGI_FORMAT_R8_UNORM;
  d.SampleDesc.Count = 1; d.Usage = D3D11_USAGE_DEFAULT; d.BindFlags = D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE;
  for (int i = 0; i < 2; ++i) {
    if (FAILED(g_gpu.dev->CreateTexture2D(&d, nullptr, &g_gpu.tex[i])) || FAILED(g_gpu.dev->CreateRenderTargetView(g_gpu.tex[i], nullptr, &g_gpu.rtv[i])) ||
        FAILED(g_gpu.dev->CreateShaderResourceView(g_gpu.tex[i], nullptr, &g_gpu.srv[i]))) return false;
  }
  g_gpu.w = w; g_gpu.h = h;
  g_dirty = true;
  log_line("look", "targets " + std::to_string(d.Width) + "x" + std::to_string(d.Height) + " for " + std::to_string(w) + "x" + std::to_string(h));
  return true;
}

void release_more();
void release_gpu() {
  release_more();
  g_gpu.timer.release();
  rel(g_attr_srv); rel(g_attr_tex);
  rel(g_gpu.scratch_srv); rel(g_gpu.scratch);
  rel(g_ldr); rel(g_ldr_tex);
  for (int i = 0; i < 2; ++i) { rel(g_gpu.srv[i]); rel(g_gpu.rtv[i]); rel(g_gpu.tex[i]); }
  rel(g_gpu.vs); rel(g_gpu.ps_ao); rel(g_gpu.ps_blur); rel(g_gpu.ps_apply); rel(g_gpu.cb); rel(g_gpu.cb_x); rel(g_gpu.cb_y);
  rel(g_gpu.rs); rel(g_gpu.dss); rel(g_gpu.bs_off); rel(g_gpu.bs_mul); rel(g_gpu.dev);
  rel(g_diffuse); rel(g_diffuse_tex);
  g_gpu.ready = false; g_gpu.w = g_gpu.h = 0;
}

inline bool same_rgba16f(ID3D11View* v, D3D11_TEXTURE2D_DESC& out) {
  return tex_desc(v, out) && out.Format == DXGI_FORMAT_R16G16B16A16_FLOAT;
}

struct Saved {
  ID3D11RenderTargetView* rt[8] = {}; ID3D11DepthStencilView* ds = nullptr;
  ID3D11VertexShader* vs = nullptr; ID3D11PixelShader* ps = nullptr; ID3D11GeometryShader* gs = nullptr;
  ID3D11HullShader* hs = nullptr; ID3D11DomainShader* dsh = nullptr;
  ID3D11ShaderResourceView* srv[16] = {}; ID3D11SamplerState* smp = nullptr; ID3D11Buffer* cb[2] = {}; UINT cb_first[2] = {}, cb_num[2] = {};
  ID3D11BlendState* bs = nullptr; FLOAT bf[4] = {}; UINT mask = 0;
  ID3D11DepthStencilState* dss = nullptr; UINT sref = 0;
  ID3D11RasterizerState* rs = nullptr;
  D3D11_VIEWPORT vp[8] = {}; UINT nvp = 8;
  ID3D11InputLayout* il = nullptr; D3D11_PRIMITIVE_TOPOLOGY topo{};
  ID3D11Buffer* vb[1] = {}; UINT stride[1] = {}, off[1] = {};
  ID3D11Buffer* ib = nullptr; DXGI_FORMAT ifmt{}; UINT ioff = 0;
};
void save_state(ID3D11DeviceContext* c, Saved& s) {
  c->OMGetRenderTargets(8, s.rt, &s.ds);
  c->VSGetShader(&s.vs, nullptr, nullptr); c->PSGetShader(&s.ps, nullptr, nullptr); c->GSGetShader(&s.gs, nullptr, nullptr);
  c->HSGetShader(&s.hs, nullptr, nullptr); c->DSGetShader(&s.dsh, nullptr, nullptr);
  c->PSGetShaderResources(0, 16, s.srv);
  c->PSGetSamplers(0, 1, &s.smp);                  // 0.2 binds its own sampler in slot 0
  ID3D11DeviceContext1* c1 = nullptr;
  c->QueryInterface(__uuidof(ID3D11DeviceContext1), reinterpret_cast<void**>(&c1));
  if (c1) c1->PSGetConstantBuffers1(0, 2, s.cb, s.cb_first, s.cb_num); else c->PSGetConstantBuffers(0, 2, s.cb);
  c->OMGetBlendState(&s.bs, s.bf, &s.mask); c->OMGetDepthStencilState(&s.dss, &s.sref); c->RSGetState(&s.rs);
  c->RSGetViewports(&s.nvp, s.vp);
  c->IAGetInputLayout(&s.il); c->IAGetPrimitiveTopology(&s.topo); c->IAGetVertexBuffers(0, 1, s.vb, s.stride, s.off);
  c->IAGetIndexBuffer(&s.ib, &s.ifmt, &s.ioff);
  rel(c1);
}
void restore_state(ID3D11DeviceContext* c, Saved& s) {
  ID3D11ShaderResourceView* no16[16] = {};
  ID3D11Buffer* nocb[2] = {};
  ID3D11DeviceContext1* c1 = nullptr;
  c->QueryInterface(__uuidof(ID3D11DeviceContext1), reinterpret_cast<void**>(&c1));
  c->PSSetShaderResources(0, 16, no16);
  c->OMSetRenderTargets(8, s.rt, s.ds);
  c->VSSetShader(s.vs, nullptr, 0); c->PSSetShader(s.ps, nullptr, 0); c->GSSetShader(s.gs, nullptr, 0);
  c->HSSetShader(s.hs, nullptr, 0); c->DSSetShader(s.dsh, nullptr, 0);
  c->PSSetShaderResources(0, 16, s.srv);
  c->PSSetSamplers(0, 1, &s.smp);
  c->PSSetConstantBuffers(0, 2, nocb);
  for (UINT k = 0; k < 2; ++k) {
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
  rel(s.smp);
  rel(s.cb[0]); rel(s.cb[1]); rel(s.bs); rel(s.dss); rel(s.rs); rel(s.il); rel(s.vb[0]); rel(s.ib);
}

#include "look_more.hpp"

void run(ID3D11DeviceContext* c) {
  if (!g_gpu.ready && !compile(g_gpu.dev)) return;
  ID3D11ShaderResourceView* attr = g_attr_srv;
  D3D11_TEXTURE2D_DESC ad{};
  if (!attr || !same_rgba16f(attr, ad) || ad.Width != g_diffuse_desc.Width || ad.Height != g_diffuse_desc.Height) {
    if (g_miss_logs.fetch_add(1) < 3) log_line("look", "no G-buffer of the lights' size yet: this frame without us");
    return;
  }
  if (!targets_for(g_diffuse_desc.Width, g_diffuse_desc.Height)) return;
  Saved s;
  save_state(c, s);
  g_gpu.timer.collect(c);
  {                                                // every frame: the field of view comes from the game when we have it
    g_dirty = false;
    Params p;
    { std::lock_guard<std::mutex> lk(g_mu); p = g_p; }
    const float W = (float)g_diffuse_desc.Width, H = (float)g_diffuse_desc.Height;
    const float tx = g_fi.ray ? std::fabs(g_fi.es_ray[2]) * 0.5f : p.tany * W / H, ty = g_fi.ray ? std::fabs(g_fi.es_ray[3]) * 0.5f : p.tany;
    float f[12] = {W, H, tx, ty, p.radius, p.strength, p.bias, p.far_m, p.power, (float)p.split, 0, 0};
    D3D11_MAPPED_SUBRESOURCE m{};
    if (SUCCEEDED(c->Map(g_gpu.cb, 0, D3D11_MAP_WRITE_DISCARD, 0, &m)) && m.pData) { std::memcpy(m.pData, f, sizeof f); c->Unmap(g_gpu.cb, 0); }
  }
  g_gpu.timer.begin(c);
  ID3D11ShaderResourceView* no16[16] = {};
  c->PSSetShaderResources(0, 16, no16);
  c->IASetInputLayout(nullptr);
  c->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
  ID3D11Buffer* nob[1] = {};
  UINT z[1] = {};
  c->IASetVertexBuffers(0, 1, nob, z, z);
  c->IASetIndexBuffer(nullptr, DXGI_FORMAT_UNKNOWN, 0);
  c->VSSetShader(g_gpu.vs, nullptr, 0);
  c->GSSetShader(nullptr, nullptr, 0); c->HSSetShader(nullptr, nullptr, 0); c->DSSetShader(nullptr, nullptr, 0);
  ID3D11Buffer* nocb[2] = {};
  c->PSSetConstantBuffers(0, 2, nocb);              // unbound first: a buffer re-set with other offsets is otherwise skipped
  c->PSSetConstantBuffers(0, 1, &g_gpu.cb);
  FLOAT bf[4] = {0, 0, 0, 0};
  c->OMSetBlendState(g_gpu.bs_off, bf, 0xffffffff);
  c->OMSetDepthStencilState(g_gpu.dss, 0);
  c->RSSetState(g_gpu.rs);
  const UINT hw = (std::max)(g_gpu.w / 2, 1u), hh = (std::max)(g_gpu.h / 2, 1u);
  D3D11_VIEWPORT half{0, 0, (float)hw, (float)hh, 0, 1};
  c->RSSetViewports(1, &half);
  auto pass = [&](ID3D11RenderTargetView* to, ID3D11PixelShader* ps, ID3D11ShaderResourceView* from, ID3D11Buffer* dir) {
    ID3D11ShaderResourceView* off2[2] = {};
    c->PSSetShaderResources(0, 2, off2);
    c->OMSetRenderTargets(1, &to, nullptr);
    ID3D11ShaderResourceView* in[2] = {attr, from};
    c->PSSetShaderResources(0, 2, in);
    if (dir) c->PSSetConstantBuffers(1, 1, &dir);
    c->PSSetShader(ps, nullptr, 0);
    c->Draw(3, 0);
  };
  pass(g_gpu.rtv[0], g_gpu.ps_ao, nullptr, nullptr);
  pass(g_gpu.rtv[1], g_gpu.ps_blur, g_gpu.srv[0], g_gpu.cb_x);
  pass(g_gpu.rtv[0], g_gpu.ps_blur, g_gpu.srv[1], g_gpu.cb_y);
  D3D11_VIEWPORT full{0, 0, (float)g_gpu.w, (float)g_gpu.h, 0, 1};
  c->RSSetViewports(1, &full);
  c->OMSetBlendState(g_gpu.bs_mul, bf, 0xffffffff);
  pass(g_diffuse, g_gpu.ps_apply, g_gpu.srv[0], nullptr);
  g_gpu.timer.end(c);
  if (++g_runs <= 3) log_line("look", "ran (#" + std::to_string(g_runs.load()) + ") on " + std::to_string(g_gpu.w) + "x" + std::to_string(g_gpu.h));
  restore_state(c, s);
}

std::string times() {
  return "GPU ms: AO " + std::to_string(g_gpu.timer.avg_ms) + " (worst " + std::to_string(g_gpu.timer.max_ms) + ")" + more_times();
}

ID3D11Texture2D* tex_of(ID3D11View* v) {
  ID3D11Resource* r = nullptr;
  if (v) v->GetResource(&r);
  ID3D11Texture2D* t = nullptr;
  if (r) { r->QueryInterface(__uuidof(ID3D11Texture2D), reinterpret_cast<void**>(&t)); r->Release(); }
  if (t) t->Release();                             // only compared, never kept
  return t;
}

// The game draws small views of its own with the same passes (the dashboard's screens, at least when they are big
// enough on screen: the maintainer 2026-11-09, noise on the VNL screens "la zoom", gone with us off). Only the main view is
// ours: a G-buffer or lights pass less than half the biggest seen lately is left alone. And a target with mip levels
// is never the tonemap's: 0.1 copied such a texture into a one-level scratch, the copy failed silently and the
// uninitialised scratch went back onto the screen.
UINT g_main_w = 0, g_main_h = 0;
int g_main_miss = 0;
bool main_view(UINT w, UINT h, bool lights) {
  const unsigned long long area = (unsigned long long)w * h, best = (unsigned long long)g_main_w * g_main_h;
  if (area >= best) { g_main_w = w; g_main_h = h; if (lights) g_main_miss = 0; return true; }
  if (area * 2 >= best) { if (lights) g_main_miss = 0; return true; }
  if (lights && ++g_main_miss > 240) { g_main_w = w; g_main_h = h; g_main_miss = 0; return true; }   // the view itself got smaller
  return false;
}

// from the OMSetRenderTargets hook, BEFORE the game's new targets go in
void on_rt(ID3D11DeviceContext* c, UINT n, ID3D11RenderTargetView* const* v, ID3D11DepthStencilView* d) {
  if (t_inside) return;
  const bool on = g_on.load(std::memory_order_relaxed);
  ID3D11RenderTargetView* rt0 = (n >= 1 && v) ? v[0] : nullptr;
  bool ao_on;
  { std::lock_guard<std::mutex> lk(g_mu); ao_on = g_p.ao_on != 0; }
  bool lights_ended = false;
  if (g_diffuse && rt0 != g_diffuse) {               // the lights pass ended
    g_draw_kind = 0;
    t_inside = true;
    try { if (on && ao_on) run(c); } catch (...) {}
    t_inside = false;
    rel(g_diffuse); rel(g_diffuse_tex);
    lights_ended = true;
    g_compose_pending = true;                        // the compose may come a few targets later (a screen drawn in between)
  }
  if (g_scene && rt0 != g_scene) {                   // the game turns away from its HDR scene
    ID3D11Texture2D* t = tex_of(rt0);
    D3D11_TEXTURE2D_DESC a{};
    const bool back = t && t == g_scene_tex;
    // the game's 4x4 downsample of THIS scene (a quarter of it, RGBA16F) is the end of the forward phase: a dashboard
    // screen or a mirror drawn in between binds other targets (on the sandbox's 512x288 even one of the scene's size:
    // taken for the end, it dropped our glass in one frame of ten - the flicker)
    const bool quarter = !back && rt0 && tex_desc(rt0, a) && a.Format == DXGI_FORMAT_R16G16B16A16_FLOAT &&
                         (a.Width + 1 >= g_lights_w / 4 && a.Width <= g_lights_w / 4 + 1) && (a.Height + 1 >= g_lights_h / 4 && a.Height <= g_lights_h / 4 + 1);
    if (quarter) { g_downsampled = true; g_downsample_seen = g_rframe; g_forward = false; }
    const bool smaller = quarter || (!back && rt0 && (g_downsample_seen == 0 || g_rframe - g_downsample_seen > 300) && tex_desc(rt0, a) && (a.Width < g_lights_w || srgb8(a.Format)));
    if (smaller || !rt0) {                           // the downsample / bloom / tonemap read it next: our light goes in now
      t_inside = true;
      // the mirrors' frost only at the real end of the forward phase (the downsample); a smaller target taken for it
      // (1.61 at 4K: no quarter seen) can come before the mirrors - then it waits for the tonemap below
      try { if (on) { if (quarter) glass_refrost(c, "at the downsample"); run_atmo(c); } } catch (...) {}
      t_inside = false;
      rel(g_scene); rel(g_scene_tex);
    }
  }
  if (g_ldr && rt0 != g_ldr) {                       // the tonemap's draw is behind us
    t_inside = true;
    try { if (on) run_post(c); } catch (...) {}
    t_inside = false;
    rel(g_ldr); rel(g_ldr_tex);
  }
  {                                                  // the glass goes on any glass draw into a target like the scene's (RGBA16F, the
    D3D11_TEXTURE2D_DESC sd{};                       // view's size): no guessing of the frame's phases (they failed one frame in ten)
    g_rt_scene_like = n == 1 && rt0 && same_rgba16f(rt0, sd) && sd.Width == g_lights_w && sd.Height == g_lights_h;
  }
  if (!on || !rt0) return;
  if (n == 4) {                                      // the G-buffer starts: its first target is attributes_0
    D3D11_TEXTURE2D_DESC g{};
    if (same_rgba16f(rt0, g) && (g.BindFlags & D3D11_BIND_SHADER_RESOURCE) && main_view(g.Width, g.Height, false)) {
      ID3D11Resource* r = nullptr;
      rt0->GetResource(&r);
      ID3D11Texture2D* t = nullptr;
      if (r) { r->QueryInterface(__uuidof(ID3D11Texture2D), reinterpret_cast<void**>(&t)); r->Release(); }
      if (t && t != g_attr_tex) {
        rel(g_attr_srv); rel(g_attr_tex);
        if (g_gpu.dev && SUCCEEDED(g_gpu.dev->CreateShaderResourceView(t, nullptr, &g_attr_srv))) { g_attr_tex = t; t = nullptr; }
      }
      rel(t);
    }
    return;
  }
  D3D11_TEXTURE2D_DESC a{};
  if (n == 2 && v[1] && d && !g_diffuse) {           // two RGBA16F targets + depth: the lights pass starts
    D3D11_TEXTURE2D_DESC b{};
    if (same_rgba16f(v[0], a) && same_rgba16f(v[1], b) && a.Width == b.Width && a.Height == b.Height && main_view(a.Width, a.Height, true)) {
      g_diffuse = v[0];
      g_diffuse->AddRef();
      g_diffuse_desc = a;
      g_lights_w = a.Width; g_lights_h = a.Height;
      ++g_rframe;
      g_forward = false;
      g_downsampled = false;
      rel(g_scene); rel(g_scene_tex);                // a scene never left by a smaller target: dropped
      t_inside = true;
      try { if (g_gpu.dev) capture_frame(c); } catch (...) {}
      t_inside = false;
      g_draw_kind = 1;                               // the sun's constants are copied at its draw
    }
  } else if (n == 1 && g_compose_pending && same_rgba16f(rt0, a) && a.Width == g_lights_w && a.Height == g_lights_h) {   // the composed HDR scene
    g_compose_pending = false;
    g_scene = rt0; g_scene->AddRef();
    g_scene_tex = tex_of(rt0); if (g_scene_tex) g_scene_tex->AddRef();
    g_draw_kind = 2;                                 // the compose's constants (the camera) at its first draw
    g_forward = true;
  } else if (n == 1 && !g_ldr && g_lights_w && tex_desc(v[0], a) && srgb8(a.Format) && (a.BindFlags & D3D11_BIND_SHADER_RESOURCE) &&
             a.SampleDesc.Count == 1 && a.MipLevels == 1 && a.ArraySize == 1 && a.Width == g_lights_w && a.Height == g_lights_h &&
             (g_downsampled || g_downsample_seen == 0 || g_rframe - g_downsample_seen > 300)) {   // the tonemap's target: after this scene's downsample
    ID3D11Resource* r = nullptr;
    v[0]->GetResource(&r);
    if (r) {
      r->QueryInterface(__uuidof(ID3D11Texture2D), reinterpret_cast<void**>(&g_ldr_tex));
      r->Release();
    }
    if (g_ldr_tex) { g_ldr = v[0]; g_ldr->AddRef(); g_ldr_desc = a; g_forward = false; }
    t_inside = true;                                 // the tonemap reads the HDR scene next: the mirrors' frost, if the downsample did not
    try { if (g_on.load(std::memory_order_relaxed)) glass_refrost(c, "before the tonemap"); } catch (...) {}
    t_inside = false;
  }
}

std::string params_line() {
  const Params& p = g_p;
  auto f = [](float x) { char b[32]; std::snprintf(b, sizeof b, "%g", x); return std::string(b); };
  return "params: ao " + std::to_string(p.ao_on) + " strength " + f(p.strength) + " radius " + f(p.radius) +
         " | grade " + std::to_string(p.grade_on) + " black " + f(p.black) + " contrast " + f(p.contrast) + " saturation " + f(p.sat) + " vibrance " + f(p.vibrance) +
         " warmth " + f(p.warmth) + " | atmosphere " + std::to_string(p.atmo_on) + " haze " + f(p.haze) + " height " + f(p.haze_height) + " g " + f(p.mie_g) +
         " sun_glow " + f(p.sun_glow) + " haze_ambient " + f(p.haze_ambient) + " shafts " + f(p.shafts) + " shaft_length " + f(p.shaft_length) +
         " shaft_threshold " + f(p.shaft_threshold) + " sky_glow " + f(p.sky_glow) + " | taa " + std::to_string(p.taa_on) + " blend " + f(p.taa_blend) +
         " sharpen " + f(p.taa_sharpen) + " | motion_blur " + std::to_string(p.mb_on) + " strength " + f(p.mb_strength) + " max " + f(p.mb_max) + " cab " + f(p.cab_depth) +
         " | flash " + std::to_string(p.flash_on) + " strength " + f(p.flash_strength) + " recover " + f(p.flash_recover) + " ratio " + f(p.flash_ratio) +
         " need_high_beam " + std::to_string(p.flash_need_beam) + " | glass " + std::to_string(p.glass_on) + " speed " + f(p.glass_speed) + " fog " + f(p.fog_strength) +
         " frost " + f(p.frost_strength) + (p.glass_temp > -90 ? " test temp " + f(p.glass_temp) + " rh " + f(p.glass_rh) : std::string()) + " | split " + std::to_string(p.split);
}

void handle(const std::string& line) {
  std::istringstream in(line);
  std::string verb;
  in >> verb;
  if (verb == "on" || verb == "off") {
    g_on = verb == "on";
    log_line("look", std::string("our graphics ") + (g_on ? "ON" : "off"));
    return;
  }
  if (verb == "flash") {                             // test: the white-out as if a driver flashed in the middle of the screen
    g_flash.start = now_s(); g_flash.u = 0.5f; g_flash.v = 0.45f;
    log_line("look", "flash: white-out test");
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
      auto b = [&](int& dst) { dst = std::atoi(val.c_str()) ? 1 : 0; };
      if (k == "strength") f(g_p.strength, 0, 1); else if (k == "radius") f(g_p.radius, 0.1f, 5);
      else if (k == "bias") f(g_p.bias, 0, 1); else if (k == "power") f(g_p.power, 0.5f, 4);
      else if (k == "far") f(g_p.far_m, 5, 1000); else if (k == "tany") f(g_p.tany, 0.1f, 2);
      else if (k == "split") b(g_p.split);
      else if (k == "ao") b(g_p.ao_on);
      else if (k == "grade") b(g_p.grade_on);
      else if (k == "black") f(g_p.black, 0, 0.2f); else if (k == "contrast") f(g_p.contrast, 0, 1);
      else if (k == "saturation") f(g_p.sat, 0, 2); else if (k == "vibrance") f(g_p.vibrance, 0, 1);
      else if (k == "warmth") f(g_p.warmth, -0.2f, 0.2f);
      else if (k == "atmosphere") b(g_p.atmo_on);
      else if (k == "haze") f(g_p.haze, 0, 5); else if (k == "haze_height") f(g_p.haze_height, 10, 5000);
      else if (k == "sun_g") f(g_p.mie_g, 0, 0.95f); else if (k == "sun_glow") f(g_p.sun_glow, 0, 5);
      else if (k == "haze_ambient") f(g_p.haze_ambient, 0, 2);
      else if (k == "shafts") f(g_p.shafts, 0, 5); else if (k == "shaft_length") f(g_p.shaft_length, 0.1f, 1);
      else if (k == "shaft_threshold") f(g_p.shaft_threshold, 0, 20); else if (k == "sky_glow") f(g_p.sky_glow, 0, 5);
      else if (k == "taa") b(g_p.taa_on);
      else if (k == "taa_blend") f(g_p.taa_blend, 0.02f, 1); else if (k == "taa_sharpen") f(g_p.taa_sharpen, 0, 1);
      else if (k == "motion_blur") b(g_p.mb_on);
      else if (k == "mb_strength") f(g_p.mb_strength, 0, 2); else if (k == "mb_max") f(g_p.mb_max, 1, 64);
      else if (k == "cab_depth") f(g_p.cab_depth, 0, 10);
      else if (k == "flash") b(g_p.flash_on);
      else if (k == "flash_strength") f(g_p.flash_strength, 0, 1); else if (k == "flash_recover") f(g_p.flash_recover, 0.2f, 10);
      else if (k == "flash_ratio") f(g_p.flash_ratio, 1.2f, 20); else if (k == "flash_need_high_beam") b(g_p.flash_need_beam);
      else if (k == "glass") b(g_p.glass_on); else if (k == "glass_speed") f(g_p.glass_speed, 0.1f, 20);
      else if (k == "fog_strength") f(g_p.fog_strength, 0, 1); else if (k == "frost_strength") f(g_p.frost_strength, 0, 1);
      else if (k == "glass_debug") g_p.glass_debug = (std::max)(0, (std::min)(9, std::atoi(val.c_str()))); else if (k == "glass_reach") f(g_p.glass_reach, 1, 20);
      else if (k == "glass_show_ice") f(g_p.glass_show_ice, -1, 1);
      else if (k == "glass_show_fog") f(g_p.glass_show_fog, -1, 1);
      else if (k == "glass_mirror_pass") b(g_p.glass_mirror_pass);
      else if (k == "glass_set_fog") {                // test, once per new value: the inside misted this much, the cab air damp
        static std::string lastf = "";          // the first read (a start, a live reload) only remembers the value
        if (lastf == "") lastf = val;
        else if (val != lastf) {
          lastf = val;
          const float v = (std::max)(0.0f, (std::min)(1.0f, (float)std::atof(val.c_str())));
          g_gl.fog_ws = g_gl.fog_side = v; g_gl.cab_e = sat_vp(g_gl.cab_t); g_gl.frozen = false;
          log_line("look", "glass: test - condensation set to " + std::to_string(v) + ", the cab air saturated");
        }
      }
      else if (k == "heated_windshield") g_p.heated_windshield = val == "auto" ? -1 : (std::atoi(val.c_str()) ? 1 : 0);
      else if (k == "glass_set_ice") {                // test, once per new value: the glass frozen this much, engine and cab cold
        static std::string last = "";          // the first read (a start, a live reload) only remembers the value
        if (last == "") last = val;
        else if (val != last) {
          last = val;
          const float v = (std::max)(0.0f, (std::min)(1.0f, (float)std::atof(val.c_str())));
          g_gl.ice_ws = g_gl.ice_side = v; g_gl.cab_t = g_gl.out_t; g_gl.cool = g_gl.out_t; g_gl.frozen = false;   // a new pattern too
          log_line("look", "glass: test - ice set to " + std::to_string(v) + ", engine and cab cold");
        }
      }
      else if (k == "glass_temp") f(g_p.glass_temp, -99, 50); else if (k == "glass_rh") f(g_p.glass_rh, -1, 100);
    }
    g_dirty = true;
    log_line("look", params_line());
    return;
  }
  if (verb == "status") {
    log_line("look", std::string("on=") + (g_on ? "1" : "0") + " ao runs=" + std::to_string(g_runs.load()) + " post runs=" + std::to_string(g_post_runs.load()) +
                     " compiled=" + (g_gpu.ready ? "yes" : g_gpu.failed ? "FAILED: " + g_gpu.why : "not yet") + " size=" + std::to_string(g_lights_w) + "x" + std::to_string(g_lights_h) +
                     " glass ice " + std::to_string(glass_out().ice_ws) + " fog " + std::to_string(glass_out().fog_ws) + " engine " + (feed().engine_on ? "on" : "off") + " coolant " + std::to_string((int)g_gl.cool) +
                     " sun " + (g_fi.sun ? "known" : "unknown") + ", camera " + (g_fi.env ? "known" : "unknown") + ", flashes " + std::to_string(g_flash_count.load()) + " | " + times());
  }
}

}  // namespace ao
#endif
