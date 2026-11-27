// look_more.hpp: included by look_passes.hpp inside namespace ao. the maintainer 2026-11-09 evening, after the first test:
//  1. "vreau lumina mai difuza ... o stiu de volumetric light. refractie in atmosfera": light scattered in the air, lit by the
//     game's own sun - a warm glow towards the sun on everything far away, light shafts out of the bright sky, haze that thins
//     with height. Drawn into the HDR scene before the game's bloom and tonemap read it, so the game's own exposure, bloom and
//     tonemap treat it like any other light.
//  2. White-out at another driver's flash: "triggerul trebuie sa fie FIX flash ul lor ... NU pe faza lunga continua". A light
//     that was already in view (a pair of headlights) jumps several times brighter inside a few frames, at night, while our
//     own high beams are on. The screen goes almost white, then the eye recovers.
//  3. TAA and motion blur, each with its own switch: the picture of the last frame moved to where this frame's pixels were
//     (the camera's turn from the game's own envmap matrix, its move from SPF's camera position), clipped to this frame's
//     neighbourhood, so nothing smears.
//
// What the game tells us, read from its own constant buffers (copied on the GPU at the draw that uses them, read back a few
// frames later, never waited for): the sun pass (def.apply.light.sun.*: sun direction - the direction light TRAVELS, its
// shader lights with dot(N, -dir) - the ground plane, ambient and sun colour, viewport_coord_to_es_ray @896) and the compose
// pass (def.compose.lighting.crefl: es_ray @48, envmap_matrix rows @64: world = M * eye). Eye space: +z forward, a pixel at
// depth z (attributes_0.w) is z * (uv * ray.zw + ray.xy, 1).

const float PI4 = 12.566371f;

// ---------------------------------------------------------------- what the game and SPF tell us
struct FrameInfo {
  bool sun = false; float to_sun[3] = {0, 0, 1}; float plane[4] = {0, -1, 0, 2}; float amb[3] = {}; float sun_col[3] = {};
  bool ray = false; float es_ray[4] = {0.8f, -0.45f, -1.6f, 0.9f};
  bool env = false; float mat[9] = {1, 0, 0, 0, 1, 0, 0, 0, 1};
  unsigned long sun_frame = 0, env_frame = 0;
};
FrameInfo g_fi;                                    // the render thread's own
unsigned long g_rframe = 0;                        // frames seen by the lights pass

struct Feed {                                      // from OnUpdate (SPF camera + telemetry)
  bool cam = false; double pos[3] = {}; bool interior = false;
  bool tel = false; bool high_beam = false; float speed = 0;
  bool engine_on = false, wipers = false, paused = false; float water_c = 20; uint32_t game_min = 0;
  bool head = false; float head_yaw = 0, head_pitch = 0;   // the interior camera's turn inside the cab (SPF)
  bool truck = false; double truck_pos[3] = {}; double heading = 0;   // the truck in the world (heading: turns, 0 = north)
  bool heated_glass = false;                         // a windshield with heating wires (Volvo, the maintainer 2026-11-10)
};
std::mutex g_feed_mu;
Feed g_feed;
void set_feed(const Feed& f) { std::lock_guard<std::mutex> lk(g_feed_mu); g_feed = f; }
Feed feed() { std::lock_guard<std::mutex> lk(g_feed_mu); return g_feed; }

double now_s() {
  static LARGE_INTEGER fq{};
  if (!fq.QuadPart) QueryPerformanceFrequency(&fq);
  LARGE_INTEGER t{};
  QueryPerformanceCounter(&t);
  return (double)t.QuadPart / (double)fq.QuadPart;
}

#include "look_traffic.hpp"

// draws whose pixel-shader constants we copy: 1 = inside the lights pass, 2 = the first draw into the scene (the compose)
std::atomic<int> g_draw_kind{0};

struct Capture {
  static const int RING = 3, SLOTS = 8, BYTES = 1040;
  ID3D11Buffer* stage[RING] = {};
  int kind[RING][SLOTS] = {}, bytes[RING][SLOTS] = {}, count[RING] = {};
  bool pending[RING] = {};
  unsigned long frame[RING] = {};
  int cur = 0;
  ID3D11DeviceContext1* c1 = nullptr;
} g_cap;

inline float len3(const float* v) { return std::sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]); }
inline bool finite4(const float* v, int n) { for (int i = 0; i < n; ++i) if (!std::isfinite(v[i])) return false; return true; }
inline bool ray_shape(const float* r) { return r[0] > 0.05f && r[1] < -0.05f && r[2] < -0.1f && r[3] > 0.1f && r[0] < 20 && r[3] < 20; }

void parse_sun(const float* r, int bytes, unsigned long frame) {
  if (bytes < 128 || !finite4(r, 32)) return;
  const float ld = len3(r), lp = len3(r + 4);
  if (ld < 0.98f || ld > 1.02f || lp < 0.98f || lp > 1.02f) return;
  for (int i = 0; i < 3; ++i) if (r[24 + i] < 0 || r[28 + i] < 0 || r[28 + i] > 1e5f) return;
  if (bytes >= 912 && !ray_shape(r + 224)) return;  // the sun pass's layout ends with viewport_coord_to_es_ray @896
  FrameInfo& f = g_fi;
  for (int i = 0; i < 3; ++i) { f.to_sun[i] = -r[i]; f.amb[i] = r[24 + i]; f.sun_col[i] = r[28 + i]; }
  float s = r[7] < 0 ? -1.0f : 1.0f;               // the plane with the camera above it: height = n.p + w > 0 at the eye
  for (int i = 0; i < 4; ++i) f.plane[i] = r[4 + i] * s;
  if (bytes >= 912) { std::memcpy(f.es_ray, r + 224, 16); f.ray = true; }
  if (!f.sun) log_line("look", "the game's sun found: towards it (" + std::to_string(f.to_sun[0]) + ", " + std::to_string(f.to_sun[1]) + ", " + std::to_string(f.to_sun[2]) +
                               "), colour " + std::to_string(f.sun_col[0]) + " " + std::to_string(f.sun_col[1]) + " " + std::to_string(f.sun_col[2]) + ", ambient " +
                               std::to_string(f.amb[0]) + " " + std::to_string(f.amb[1]) + " " + std::to_string(f.amb[2]) + ", eye height " + std::to_string(f.plane[3]) + " m");
  f.sun = true;
  f.sun_frame = frame;
}
void parse_compose(const float* r, int bytes, unsigned long frame) {
  if (bytes < 112 || !finite4(r, 28) || !ray_shape(r + 12)) return;
  for (int k = 0; k < 3; ++k) { const float l = len3(r + 16 + 4 * k); if (l < 0.97f || l > 1.03f) return; }
  FrameInfo& f = g_fi;
  for (int k = 0; k < 3; ++k) for (int j = 0; j < 3; ++j) f.mat[k * 3 + j] = r[16 + 4 * k + j];
  std::memcpy(f.es_ray, r + 12, 16);
  f.ray = true;
  if (!f.env) {
    float up[3] = {0, 0, 0};
    for (int k = 0; k < 3; ++k) for (int j = 0; j < 3; ++j) up[k] += f.mat[k * 3 + j] * f.plane[j];
    log_line("look", "the game's camera found: es_ray (" + std::to_string(f.es_ray[0]) + ", " + std::to_string(f.es_ray[1]) + ", " + std::to_string(f.es_ray[2]) + ", " +
                     std::to_string(f.es_ray[3]) + "); the ground's normal in its world (" + std::to_string(up[0]) + ", " + std::to_string(up[1]) + ", " + std::to_string(up[2]) + ")");
  }
  f.env = true;
  f.env_frame = frame;
}

// from the Draw / DrawIndexed wrappers, before the game's draw goes in
void on_draw(ID3D11DeviceContext* c) {
  const int kind = g_draw_kind.load(std::memory_order_relaxed);
  if (!kind || t_inside || !g_on.load(std::memory_order_relaxed)) return;
  if (kind == 2) g_draw_kind = 0;
  Capture& k = g_cap;
  const int slot = k.count[k.cur];
  if (slot >= Capture::SLOTS || !k.stage[k.cur]) return;
  ID3D11Buffer* b = nullptr;
  UINT first = 0, num = 0;
  if (k.c1) k.c1->PSGetConstantBuffers1(0, 1, &b, &first, &num); else c->PSGetConstantBuffers(0, 1, &b);
  if (!b) return;
  D3D11_BUFFER_DESC bd{};
  b->GetDesc(&bd);
  const UINT left = first * 16;
  UINT len = num ? num * 16 : bd.ByteWidth;
  if (left >= bd.ByteWidth) { b->Release(); return; }
  len = (std::min)({len, (UINT)Capture::BYTES, bd.ByteWidth - left});
  if ((kind == 1 && len < 912) || len < 112) { b->Release(); return; }   // the sun's layout is 1040 B; the compose's 144 B
  D3D11_BOX box{left, 0, 0, left + len, 1, 1};
  c->CopySubresourceRegion(k.stage[k.cur], 0, slot * Capture::BYTES, 0, 0, b, 0, &box);
  b->Release();
  k.kind[k.cur][slot] = kind;
  k.bytes[k.cur][slot] = (int)len;
  ++k.count[k.cur];
}

// once a frame, when the lights pass starts: close the frame's copies, read back what the GPU has finished
void capture_frame(ID3D11DeviceContext* c) {
  Capture& k = g_cap;
  if (!k.stage[0]) {
    D3D11_BUFFER_DESC d{};
    d.ByteWidth = Capture::SLOTS * Capture::BYTES; d.Usage = D3D11_USAGE_STAGING; d.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    for (int i = 0; i < Capture::RING; ++i)
      if (FAILED(g_gpu.dev->CreateBuffer(&d, nullptr, &k.stage[i]))) { for (auto*& s : k.stage) rel(s); log_line("look", "no read-back buffer: the game's sun stays unknown"); return; }
    c->QueryInterface(__uuidof(ID3D11DeviceContext1), reinterpret_cast<void**>(&k.c1));
    if (k.c1) k.c1->Release();                     // the immediate context outlives us: a plain pointer is enough
  }
  if (k.count[k.cur]) { k.pending[k.cur] = true; k.frame[k.cur] = g_rframe; }
  for (int n = 1; n <= Capture::RING; ++n) {       // oldest first
    const int i = (k.cur + n) % Capture::RING;
    if (!k.pending[i]) continue;
    D3D11_MAPPED_SUBRESOURCE m{};
    if (c->Map(k.stage[i], 0, D3D11_MAP_READ, D3D11_MAP_FLAG_DO_NOT_WAIT, &m) != S_OK || !m.pData) continue;
    for (int s = 0; s < k.count[i]; ++s) {
      const float* r = reinterpret_cast<const float*>(static_cast<const char*>(m.pData) + s * Capture::BYTES);
      if (k.kind[i][s] == 1) parse_sun(r, k.bytes[i][s], k.frame[i]); else parse_compose(r, k.bytes[i][s], k.frame[i]);
    }
    c->Unmap(k.stage[i], 0);
    k.pending[i] = false;
  }
  k.cur = (k.cur + 1) % Capture::RING;
  k.pending[k.cur] = false;                        // not read in time: dropped
  k.count[k.cur] = 0;
}

// ---------------------------------------------------------------- our shaders
const char* HLSL2 = R"(
struct VSOut { float4 pos : SV_Position; };
cbuffer F : register(b0) {
  float4 f_size;   // W, H, 1/W, 1/H
  float4 f_ray;    // the game's viewport_coord_to_es_ray: eye ray = (uv * zw + xy, 1)
  float4 f_sun;    // towards the sun (eye space), visibility
  float4 f_up;     // the ground plane: height = dot(p, xyz) + w
  float4 f_suncol; // the sun's colour x intensity, w = sun u
  float4 f_amb;    // the sky's ambient, w = sun v
  float4 a0;       // haze (1/m), height falloff (1/m), g, sun glow
  float4 a1;       // ambient haze, shafts, shaft length, sky glow
  float4 a2;       // split, shaft threshold, sky distance (m), shaft decay
  float4 r0; float4 r1; float4 r2;   // last frame's eye from this frame's: rows, translation in w
  float4 t0;       // taa blend, mb strength, cab depth (m), flags: 1 interior, 2 history valid, 4 reprojection valid
  float4 t1;       // taa sharpen, mb max (px), 0, 0
  float4 w0;       // white-out: amount, spot u, spot v, spot radius
  float4 g0;       // black, contrast, saturation, vibrance
  float4 g1;       // warmth, 0, 0, 0
  float4 k0;       // peak grid: tile w, tile h, step, 0
  float4 gl0;      // glass: fog windshield, fog side, ice windshield, ice side
  float4 gl1;      // head yaw, head pitch (radians), head known, 0
  float4 gl2;      // 0
};
Texture2D attr : register(t0);   // the game's attributes_0: w = view depth, 0 = the sky
SamplerState lin : register(s0);

float zat(int2 px) { return attr.Load(int3(clamp(px, int2(0, 0), int2(f_size.xy) - 1), 0)).w; }
float luma(float3 c) { return dot(c, float3(0.2126, 0.7152, 0.0722)); }
bool split_left(float x) { return a2.x > 0.5 && x < f_size.x * 0.5; }

// ---- atmosphere (the HDR scene, before the game's downsample / bloom / tonemap)
Texture2D scene : register(t1);
Texture2D shafts : register(t2);
float4 ps_shafts(VSOut i) : SV_Target {
  float2 uv = (i.pos.xy * 2.0) * f_size.zw;
  float2 sun = float2(f_suncol.w, f_amb.w);
  float2 d = (uv - sun) * (a1.z / 32.0);
  float3 acc = 0; float w = 1, ws = 0;
  float2 p = uv;
  [loop] for (int k = 0; k < 32; ++k) {
    int2 q = clamp(int2(p * f_size.xy), int2(0, 0), int2(f_size.xy) - 1);
    if (zat(q) <= 0.01) {                          // only the open sky sends light down the shaft
      float3 s = scene.Load(int3(q, 0)).rgb;
      float l = luma(s);
      acc += s * (min(max(l - a2.y, 0), a2.y * 20.0) / max(l, 1e-4)) * w;
    }
    ws += w; w *= a2.w; p -= d;
  }
  float r = length((uv - sun) * float2(f_size.x * f_size.w, 1));
  return float4(acc / ws * saturate(1.3 - r), 1);
}
struct Dual { float4 add : SV_Target0; float4 mul : SV_Target1; };
Dual ps_atmo(VSOut i) {
  Dual o; o.add = 0; o.mul = 1;
  if (split_left(i.pos.x)) return o;
  float2 uv = i.pos.xy * f_size.zw;
  float z = zat(int2(i.pos.xy));
  float3 ray = float3(uv * f_ray.zw + f_ray.xy, 1);
  float rl = length(ray);
  float3 v = ray / rl;
  bool sky = z <= 0.01;
  float dist = sky ? a2.z : z * rl;
  float h0 = f_up.w, h1 = dot(v * dist, f_up.xyz) + f_up.w, k = a0.y, dh = h1 - h0;
  float avg = abs(k * dh) > 1e-4 ? (exp(-k * h0) - exp(-k * h1)) / (k * dh) : exp(-k * h0);
  float od = a0.x * dist * avg;
  float3 T = exp(-od * float3(0.85, 1.0, 1.2));
  float c = dot(v, f_sun.xyz), g = a0.z;
  float hg = (1 - g * g) / (12.566371 * pow(max(1 + g * g - 2 * g * c, 1e-4), 1.5));
  float3 sunl = f_suncol.rgb * f_sun.w * a0.w * hg;
  float3 ins = (1 - T) * (sunl + f_amb.rgb * a1.x);
  if (sky) { ins = (1 - T) * sunl * a1.w; T = 1; }
  o.add = float4(ins + shafts.SampleLevel(lin, uv, 0).rgb * a1.y, 0);
  o.mul = float4(T, 1);
  return o;
}
float ps_peak(VSOut i) : SV_Target {               // the brightest point of each tile of the HDR scene
  int2 o = int2(i.pos.xy) * int2(k0.xy);
  int s = max(1, (int)k0.z);
  float m = 0;
  [loop] for (int y = 0; y < (int)k0.y; y += s)
    [loop] for (int x = 0; x < (int)k0.x; x += s)
      m = max(m, luma(scene.Load(int3(min(o + int2(x, y), int2(f_size.xy) - 1), 0)).rgb));
  return m;
}

// ---- after the game's tonemap (the sRGB8 picture, before the resize, the HUD and every overlay)
Texture2D src : register(t1);    // this pass's input (a copy)
Texture2D orig : register(t2);   // the picture as the game drew it (split, and TAA's current frame)
Texture2D hist : register(t3);   // TAA's last output
float2 prev_uv(float2 uv, float z, out float ok) {
  ok = 0;
  if (fmod(t0.w, 8.0) < 4.0) return uv;
  float3 ray = float3(uv * f_ray.zw + f_ray.xy, 1);
  bool sky = z <= 0.01;
  bool cab = !sky && fmod(t0.w, 2.0) >= 1.0 && z < t0.z;   // the cab moves with the camera
  float3 p = sky ? ray : ray * z;
  float3 q = cab ? p : float3(dot(r0.xyz, p), dot(r1.xyz, p), dot(r2.xyz, p)) + (sky ? 0 : float3(r0.w, r1.w, r2.w));
  if (q.z <= 1e-3) return uv;
  float2 pu = (q.xy / q.z - f_ray.xy) / f_ray.zw;
  ok = (all(pu >= 0) && all(pu <= 1)) ? 1 : 0;
  return pu;
}
float3 to_p(float3 c) { return pow(max(c, 0), 1.0 / 2.2); }
float3 to_l(float3 c) { return pow(max(c, 0), 2.2); }
float3 ycc(float3 c) { return float3(0.25 * c.r + 0.5 * c.g + 0.25 * c.b, 0.5 * c.r - 0.5 * c.b, -0.25 * c.r + 0.5 * c.g - 0.25 * c.b); }
float3 rgb(float3 y) { return float3(y.x + y.y - y.z, y.x + y.z, y.x - y.y - y.z); }
float3 clip_box(float3 q, float3 lo, float3 hi) {
  float3 c = 0.5 * (lo + hi), e = 0.5 * (hi - lo) + 1e-4, v = q - c, a = abs(v / e);
  float m = max(a.x, max(a.y, a.z));
  return m > 1 ? c + v / m : q;
}
struct Two { float4 c : SV_Target0; float4 h : SV_Target1; };
Two ps_taa(VSOut i) {
  Two o;
  int2 px = int2(i.pos.xy);
  float3 c = orig.Load(int3(px, 0)).rgb;
  o.c = o.h = float4(c, 1);
  if (split_left(i.pos.x)) return o;
  float3 m1 = 0, m2 = 0, mn = 1e9, mx = -1e9;
  [unroll] for (int y = -1; y <= 1; ++y)
    [unroll] for (int x = -1; x <= 1; ++x) {
      float3 s = ycc(to_p(orig.Load(int3(clamp(px + int2(x, y), int2(0, 0), int2(f_size.xy) - 1), 0)).rgb));
      m1 += s; m2 += s * s; mn = min(mn, s); mx = max(mx, s);
    }
  float3 mean = m1 / 9, sd = sqrt(abs(m2 / 9 - mean * mean));
  float3 cy = ycc(to_p(c));
  float ok;
  float2 uv = i.pos.xy * f_size.zw;
  float2 pu = prev_uv(uv, zat(px), ok);
  float3 oy = cy;
  if (ok > 0.5 && fmod(t0.w, 4.0) >= 2.0) {
    float3 hy = ycc(to_p(hist.SampleLevel(lin, pu, 0).rgb));
    hy = clip_box(hy, max(mn, mean - 1.25 * sd), min(mx, mean + 1.25 * sd));
    float vel = length((pu - uv) * f_size.xy);
    oy = lerp(hy, cy, lerp(t0.x, 0.5, saturate(vel / 24.0)));
  }
  o.h = float4(to_l(rgb(oy)), 1);
  oy.x += t1.x * (cy.x - mean.x);                 // a little of this frame's detail back (the history stays unsharpened)
  o.c = float4(saturate(to_l(rgb(oy))), 1);
  return o;
}
float4 ps_mb(VSOut i) : SV_Target {
  int2 px = int2(i.pos.xy);
  float3 c = src.Load(int3(px, 0)).rgb;
  if (split_left(i.pos.x)) return float4(orig.Load(int3(px, 0)).rgb, 1);
  float z = zat(px), ok;
  float2 uv = i.pos.xy * f_size.zw;
  float2 pu = prev_uv(uv, z, ok);
  if (ok < 0.5) return float4(c, 1);
  float2 v = (uv - pu) * f_size.xy * t0.y;
  if (fmod(t0.w, 2.0) < 1.0) v *= (z <= 0.01) ? 1 : saturate((z - 12.0) / 8.0);   // outside the cab: the truck follows the camera
  float l = length(v);
  if (l < 0.5) return float4(c, 1);
  v *= min(1, t1.y / l);
  float ze = z <= 0.01 ? 1e7 : z;
  float3 acc = c; float w = 1;
  [unroll] for (int k = 0; k < 8; ++k) {
    int2 q = clamp(px + int2(v * ((k + 0.5) / 8.0 - 0.5)), int2(0, 0), int2(f_size.xy) - 1);
    float zq = zat(q);
    if ((zq <= 0.01 ? 1e7 : zq) >= ze * 0.7) { acc += src.Load(int3(q, 0)).rgb; w += 1; }   // nothing nearer smears over
  }
  return float4(acc / w, 1);
}
float4 ps_finish(VSOut i) : SV_Target {
  int2 px = int2(i.pos.xy);
  if (split_left(i.pos.x)) return float4(orig.Load(int3(px, 0)).rgb, 1);
  float3 c = src.Load(int3(px, 0)).rgb;
  // grade on luma only: the hue and the colour's strength stay the game's (the per-channel curve made it orange)
  float L = luma(c);
  float e = pow(max(L, 0), 1.0 / 2.2);
  e = saturate((e - g0.x) / (1.0 - g0.x));
  e = saturate(e + g0.y * (e - 0.45) * e * (1.0 - e) * 4.0);   // an S around the middle; black and white stay where they are
  c *= pow(e, 2.2) / max(L, 1e-6);
  float l = luma(c);
  float spread = max(c.r, max(c.g, c.b)) - min(c.r, min(c.g, c.b));
  c = lerp(l.xxx, c, g0.z * (1.0 + g0.w * (1.0 - saturate(spread * 2.0))));
  c *= float3(1.0 + g1.x, 1.0, 1.0 - g1.x);
  if (w0.x > 0.001) {                              // the white-out of another driver's flash
    float2 d = (i.pos.xy * f_size.zw - w0.yz) * float2(f_size.x * f_size.w, 1);
    float a = saturate(w0.x * (0.9 + 0.1 * exp(-dot(d, d) / (w0.w * w0.w))));
    c = lerp(c, 1.0.xxx, a);
  }
  return float4(saturate(c), 1);
}
)";

// ---------------------------------------------------------------- GPU objects
struct More {
  bool ready = false, failed = false;
  ID3D11PixelShader *ps_shafts = nullptr, *ps_atmo = nullptr, *ps_peak = nullptr, *ps_taa = nullptr, *ps_mb = nullptr, *ps_finish = nullptr, *ps_glass = nullptr;
  ID3D11Buffer* cbf = nullptr;
  ID3D11SamplerState* lin = nullptr;
  ID3D11BlendState* bs_dual = nullptr;
  ID3D11Texture2D* shaft_tex = nullptr; ID3D11RenderTargetView* shaft_rtv = nullptr; ID3D11ShaderResourceView* shaft_srv = nullptr;
  UINT sw = 0, sh = 0;
  ID3D11Texture2D* scene_tex = nullptr; ID3D11ShaderResourceView* scene_srv = nullptr;   // the game's HDR scene, a view of our own
  static const int GX = 64, GY = 36, PR = 3;
  ID3D11Texture2D* peak_tex = nullptr; ID3D11RenderTargetView* peak_rtv = nullptr; ID3D11Texture2D* peak_stage[PR] = {};
  bool peak_busy[PR] = {}; double peak_time[PR] = {}; int peak_head = 0;
  ID3D11Texture2D* orig = nullptr; ID3D11ShaderResourceView* orig_srv = nullptr;
  ID3D11Texture2D* hist[2] = {}; ID3D11RenderTargetView* hist_rtv[2] = {}; ID3D11ShaderResourceView* hist_srv[2] = {};
  ID3D11Texture2D* mips = nullptr; ID3D11ShaderResourceView* mips_srv = nullptr;   // the glass's spread light
  int hist_i = 0; bool hist_ok = false;
  D3D11_TEXTURE2D_DESC post_desc{};
  Timer t_atmo, t_peak, t_taa, t_mb, t_finish, t_glass;
} g_more;

ID3D11RenderTargetView* g_scene = nullptr;         // the HDR scene's target, from the compose until the game leaves it
std::atomic<bool> g_rt_scene_like{false};           // the target bound now is like the scene's (RGBA16F, the view's size)
bool g_compose_pending = false;                    // the lights pass ended, the compose not seen yet
bool g_downsampled = false;                        // this frame's scene went through the game's 4x4 downsample (the forward phase is over)
unsigned long g_downsample_seen = 0;               // the last frame that had one (without it for long: the old rules)
std::atomic<bool> g_forward{false};                // from the compose until the tonemap: the forward draws (the glass) run here,
                                                   // even while the game draws a dashboard screen in between (the flicker)
ID3D11Texture2D* g_scene_tex = nullptr;
bool g_scene_done = false;

void glass_draw_release();

bool compile_more() {
  if (g_more.ready) return true;
  if (g_more.failed || !g_gpu.dev) return false;
  g_more.failed = true;
  HMODULE m = LoadLibraryA("d3dcompiler_47.dll");
  auto fn = m ? reinterpret_cast<D3DCompileFn>(GetProcAddress(m, "D3DCompile")) : nullptr;
  if (!fn) { log_line("look", "d3dcompiler_47.dll not found"); return false; }
  ID3D11Device* dev = g_gpu.dev;
  auto ps = [&](const char* entry, ID3D11PixelShader** out) {
    ID3DBlob* b = nullptr; ID3DBlob* err = nullptr;
    bool ok = SUCCEEDED(fn(HLSL2, std::strlen(HLSL2), "trucker_life_look2", nullptr, nullptr, entry, "ps_5_0", 0, 0, &b, &err)) && b &&
              SUCCEEDED(dev->CreatePixelShader(b->GetBufferPointer(), b->GetBufferSize(), nullptr, out));
    if (!ok) log_line("look", std::string(entry) + ": " + (err ? static_cast<const char*>(err->GetBufferPointer()) : "?"));
    rel(b); rel(err);
    return ok;
  };
  bool ok = ps("ps_shafts", &g_more.ps_shafts) && ps("ps_atmo", &g_more.ps_atmo) && ps("ps_peak", &g_more.ps_peak) && ps("ps_taa", &g_more.ps_taa) &&
            ps("ps_mb", &g_more.ps_mb) && ps("ps_finish", &g_more.ps_finish);
  D3D11_BUFFER_DESC bd{};
  bd.ByteWidth = 21 * 16; bd.Usage = D3D11_USAGE_DYNAMIC; bd.BindFlags = D3D11_BIND_CONSTANT_BUFFER; bd.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
  ok = ok && SUCCEEDED(dev->CreateBuffer(&bd, nullptr, &g_more.cbf));
  D3D11_SAMPLER_DESC sd{};
  sd.Filter = D3D11_FILTER_MIN_MAG_MIP_LINEAR; sd.AddressU = sd.AddressV = sd.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP; sd.MaxLOD = D3D11_FLOAT32_MAX;
  ok = ok && SUCCEEDED(dev->CreateSamplerState(&sd, &g_more.lin));
  D3D11_BLEND_DESC dual{};                          // scene x transmittance + scattered light; the scene's alpha stays
  dual.RenderTarget[0].BlendEnable = TRUE;
  dual.RenderTarget[0].SrcBlend = D3D11_BLEND_ONE; dual.RenderTarget[0].DestBlend = D3D11_BLEND_SRC1_COLOR; dual.RenderTarget[0].BlendOp = D3D11_BLEND_OP_ADD;
  dual.RenderTarget[0].SrcBlendAlpha = D3D11_BLEND_ZERO; dual.RenderTarget[0].DestBlendAlpha = D3D11_BLEND_ONE; dual.RenderTarget[0].BlendOpAlpha = D3D11_BLEND_OP_ADD;
  dual.RenderTarget[0].RenderTargetWriteMask = D3D11_COLOR_WRITE_ENABLE_RED | D3D11_COLOR_WRITE_ENABLE_GREEN | D3D11_COLOR_WRITE_ENABLE_BLUE;
  ok = ok && SUCCEEDED(dev->CreateBlendState(&dual, &g_more.bs_dual));
  if (ok && (!g_more.t_atmo.make(dev) || !g_more.t_peak.make(dev) || !g_more.t_taa.make(dev) || !g_more.t_mb.make(dev) || !g_more.t_finish.make(dev) || !g_more.t_glass.make(dev)))
    log_line("look", "no GPU timer for the new passes");
  if (!ok) { log_line("look", "the new passes could not be made: atmosphere / TAA / motion blur / white-out off"); return false; }
  g_more.ready = true;
  g_more.failed = false;
  log_line("look", "compiled the atmosphere, TAA, motion blur and white-out");
  return true;
}

void release_more() {
  for (auto*& s : g_cap.stage) rel(s);
  g_cap.c1 = nullptr;
  More& m = g_more;
  m.t_atmo.release(); m.t_peak.release(); m.t_taa.release(); m.t_mb.release(); m.t_finish.release(); m.t_glass.release();
  rel(m.ps_shafts); rel(m.ps_atmo); rel(m.ps_peak); rel(m.ps_taa); rel(m.ps_mb); rel(m.ps_finish); rel(m.ps_glass); rel(m.cbf);
  glass_draw_release(); rel(m.lin); rel(m.bs_dual);
  rel(m.shaft_srv); rel(m.shaft_rtv); rel(m.shaft_tex); rel(m.scene_srv); rel(m.scene_tex);
  rel(m.peak_rtv); rel(m.peak_tex); for (auto*& s : m.peak_stage) rel(s);
  rel(m.mips_srv); rel(m.mips); rel(m.orig_srv); rel(m.orig); for (int i = 0; i < 2; ++i) { rel(m.hist_srv[i]); rel(m.hist_rtv[i]); rel(m.hist[i]); }
  rel(g_scene); rel(g_scene_tex);
  m.ready = false; m.hist_ok = false; m.sw = m.sh = 0; m.post_desc = {};
}

// ---------------------------------------------------------------- the constants, from the dials and what the game told us
struct Consts { float v[21][4]; };
Consts base_consts(const Params& p, UINT W, UINT H) {
  Consts k{};
  auto set = [&](int r, float a, float b, float c, float d) { k.v[r][0] = a; k.v[r][1] = b; k.v[r][2] = c; k.v[r][3] = d; };
  const FrameInfo& f = g_fi;
  set(0, (float)W, (float)H, 1.0f / W, 1.0f / H);
  set(1, f.es_ray[0], f.es_ray[1], f.es_ray[2], f.es_ray[3]);
  const float elev = f.to_sun[0] * f.plane[0] + f.to_sun[1] * f.plane[1] + f.to_sun[2] * f.plane[2];
  const float vis = f.sun ? (std::max)(0.0f, (std::min)(1.0f, (elev + 0.04f) * 10.0f)) : 0.0f;   // fades out as the sun sets
  set(2, f.to_sun[0], f.to_sun[1], f.to_sun[2], vis);
  set(3, f.plane[0], f.plane[1], f.plane[2], f.plane[3]);
  float su = -9, sv = -9, onscreen = 0;            // the sun on the screen, for the shafts
  if (f.to_sun[2] > 0.05f && f.es_ray[2] != 0 && f.es_ray[3] != 0) {
    su = (f.to_sun[0] / f.to_sun[2] - f.es_ray[0]) / f.es_ray[2];
    sv = (f.to_sun[1] / f.to_sun[2] - f.es_ray[1]) / f.es_ray[3];
    const float out = (std::max)({0.0f, -su, su - 1.0f, -sv, sv - 1.0f});
    onscreen = (std::max)(0.0f, 1.0f - out / 0.4f) * (std::min)(1.0f, f.to_sun[2] * 4.0f);
  }
  set(4, f.sun_col[0], f.sun_col[1], f.sun_col[2], su);
  set(5, f.amb[0], f.amb[1], f.amb[2], sv);
  set(6, p.haze / 1000.0f, 1.0f / (std::max)(10.0f, p.haze_height), p.mie_g, p.sun_glow);
  set(7, p.haze_ambient, p.shafts * onscreen, p.shaft_length, p.sky_glow);
  const float amb_l = 0.2126f * f.amb[0] + 0.7152f * f.amb[1] + 0.0722f * f.amb[2];
  set(8, (float)p.split, (std::max)(0.01f, amb_l * p.shaft_threshold), 4000.0f, 0.96f);
  set(13, p.taa_sharpen, p.mb_max, 0, 0);
  set(15, p.black, p.contrast, p.sat, p.vibrance);
  set(16, p.warmth, 0, 0, 0);
  return k;
}
bool upload(ID3D11DeviceContext* c, const Consts& k) {
  D3D11_MAPPED_SUBRESOURCE m{};
  if (FAILED(c->Map(g_more.cbf, 0, D3D11_MAP_WRITE_DISCARD, 0, &m)) || !m.pData) return false;
  std::memcpy(m.pData, &k, sizeof k);
  c->Unmap(g_more.cbf, 0);
  return true;
}
void bind_fullscreen(ID3D11DeviceContext* c) {
  c->IASetInputLayout(nullptr);
  c->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
  ID3D11Buffer* nob[1] = {};
  UINT z[1] = {};
  c->IASetVertexBuffers(0, 1, nob, z, z);
  c->IASetIndexBuffer(nullptr, DXGI_FORMAT_UNKNOWN, 0);
  c->VSSetShader(g_gpu.vs, nullptr, 0);
  c->GSSetShader(nullptr, nullptr, 0); c->HSSetShader(nullptr, nullptr, 0); c->DSSetShader(nullptr, nullptr, 0);
  ID3D11Buffer* nocb[2] = {};
  c->PSSetConstantBuffers(0, 2, nocb);
  c->PSSetConstantBuffers(0, 1, &g_more.cbf);
  c->PSSetSamplers(0, 1, &g_more.lin);
  c->OMSetDepthStencilState(g_gpu.dss, 0);
  c->RSSetState(g_gpu.rs);
}
void viewport(ID3D11DeviceContext* c, UINT w, UINT h) { D3D11_VIEWPORT v{0, 0, (float)w, (float)h, 0, 1}; c->RSSetViewports(1, &v); }
void unbind_srv(ID3D11DeviceContext* c) { ID3D11ShaderResourceView* no[4] = {}; c->PSSetShaderResources(0, 4, no); }

// ---------------------------------------------------------------- flash -> white-out
struct Flash {
  std::vector<float> base, hist[6];               // per tile: the slow level, the last frames' peaks
  int hn = 0, frames = 0;
  double last_t = 0, start = -100, refractory = 0, beam_change = -100, watch_t = 0;
  float u = 0.5f, v = 0.5f, best_rise = 0;
  bool beam = false;
} g_flash;
std::atomic<long> g_flash_count{0};

void flash_frame(const float* peak, const Params& p, double t) {
  Flash& F = g_flash;
  const int N = More::GX * More::GY;
  if ((int)F.base.size() != N) { F.base.assign(N, 0); for (auto& h : F.hist) h.assign(N, 0); F.frames = 0; }
  const Feed fd = feed();
  if (fd.tel && fd.high_beam != F.beam) { F.beam = fd.high_beam; F.beam_change = t; }
  const FrameInfo& f = g_fi;
  const float elev = f.sun ? f.to_sun[0] * f.plane[0] + f.to_sun[1] * f.plane[1] + f.to_sun[2] * f.plane[2] : -1;
  float fmax = 0;
  for (int i = 0; i < N; ++i) fmax = (std::max)(fmax, peak[i]);
  // with the game's own flash (look_traffic.hpp) the picture only has to show WHERE: a smaller jump is enough, and nothing
  // fires without the game saying an AI vehicle near us flashed
  const bool mem = g_traffic.ok, mem_now = mem && t - g_mem_flash_t.load() < 0.6;
  const float ratio = mem ? (std::min)(p.flash_ratio, 1.6f) : p.flash_ratio;
  const bool armed = p.flash_on && elev < 0.15f && (mem ? mem_now : (!p.flash_need_beam || !fd.tel || fd.high_beam)) && t - F.beam_change > 0.6 && t > F.refractory && F.frames > 6;
  int cnt = 0, x0 = 99, x1 = -1, y0 = 99, y1 = -1;
  float sx = 0, sy = 0, best = 0;
  for (int i = 0; i < N; ++i) {
    float before = 1e9f;                           // the tile's level 3-6 frames ago (it was there: a pair of lights in view)
    for (int k = 3; k < 6; ++k) before = (std::min)(before, F.hist[(F.hn + 6 - k) % 6][i]);
    const float rise = peak[i] / (std::max)(before, 1e-4f);
    if (before > 0.04f * fmax && peak[i] > 0.25f * fmax) best = (std::max)(best, rise);
    if (armed && rise > ratio && before > 0.04f * fmax && peak[i] > 0.25f * fmax && peak[i] > F.base[i] * ratio) {
      const int x = i % More::GX, y = i / More::GX;
      ++cnt; sx += x; sy += y; x0 = (std::min)(x0, x); x1 = (std::max)(x1, x); y0 = (std::min)(y0, y); y1 = (std::max)(y1, y);
    }
  }
  F.best_rise = (std::max)(F.best_rise, best);
  if (cnt >= 1 && cnt <= 10 && x1 - x0 <= 6 && y1 - y0 <= 4) {   // a small source; a whole-screen change is our own lights or lightning
    F.start = t;
    F.refractory = t + 2.0;
    F.u = (sx / cnt + 0.5f) / More::GX; F.v = (sy / cnt + 0.5f) / More::GY;
    ++g_flash_count;
    log_line("look", "flash #" + std::to_string(g_flash_count.load()) + " at (" + std::to_string(F.u) + ", " + std::to_string(F.v) + "), " + std::to_string(cnt) +
                     " tiles, best rise x" + std::to_string(best) + ", sun height " + std::to_string(elev) + ", our high beams " + (fd.tel ? (fd.high_beam ? "on" : "off") : "unknown"));
  }
  if (t - F.watch_t > 10.0) {                      // for the tuning: what the detector saw while it could fire
    if (F.watch_t > 0 && armed) log_line("look", "flash watch: the strongest jump of a light in view in 10 s was x" + std::to_string(F.best_rise) + " (fires at x" + std::to_string(p.flash_ratio) + ")");
    F.watch_t = t; F.best_rise = 0;
  }
  const float k = (float)(1.0 - std::exp(-(t - F.last_t) / 0.5));
  for (int i = 0; i < N; ++i) F.base[i] += (peak[i] - F.base[i]) * (F.frames ? (std::min)(1.0f, (std::max)(0.0f, k)) : 1.0f);
  F.hist[F.hn] = std::vector<float>(peak, peak + N);
  F.hn = (F.hn + 1) % 6;
  ++F.frames;
  F.last_t = t;
}
float whiteout(const Params& p, double t) {
  const double a = t - g_flash.start;
  if (a < 0 || a > p.flash_recover * 2.5) return 0;
  if (a < 0.05) return (float)(p.flash_strength * a / 0.05);
  return (float)(p.flash_strength * std::exp(-(a - 0.05) / (std::max)(0.1f, p.flash_recover / 3.0f)));
}

// ---------------------------------------------------------------- atmosphere + the flash detector, before the game leaves its HDR scene
void run_atmo(ID3D11DeviceContext* c) {
  if (!g_gpu.ready && !compile(g_gpu.dev)) return;
  if (!compile_more()) return;
  Params p;
  { std::lock_guard<std::mutex> lk(g_mu); p = g_p; }
  D3D11_TEXTURE2D_DESC sd{};
  if (!tex_desc(g_scene, sd) || !(sd.BindFlags & D3D11_BIND_SHADER_RESOURCE) || !g_attr_srv) return;
  More& m = g_more;
  if (g_scene_tex != m.scene_tex) {
    rel(m.scene_srv); rel(m.scene_tex);
    if (FAILED(g_gpu.dev->CreateShaderResourceView(g_scene_tex, nullptr, &m.scene_srv))) return;
    m.scene_tex = g_scene_tex; m.scene_tex->AddRef();
  }
  const UINT W = sd.Width, H = sd.Height;
  const bool atmo = p.atmo_on && g_fi.sun && g_fi.ray;
  const bool peak = p.flash_on != 0;
  if (!atmo && !peak) return;
  if (atmo && (m.sw != W / 2 || m.sh != H / 2)) {
    rel(m.shaft_srv); rel(m.shaft_rtv); rel(m.shaft_tex);
    D3D11_TEXTURE2D_DESC d{};
    d.Width = (std::max)(W / 2, 1u); d.Height = (std::max)(H / 2, 1u); d.MipLevels = 1; d.ArraySize = 1; d.Format = DXGI_FORMAT_R16G16B16A16_FLOAT;
    d.SampleDesc.Count = 1; d.Usage = D3D11_USAGE_DEFAULT; d.BindFlags = D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE;
    if (FAILED(g_gpu.dev->CreateTexture2D(&d, nullptr, &m.shaft_tex)) || FAILED(g_gpu.dev->CreateRenderTargetView(m.shaft_tex, nullptr, &m.shaft_rtv)) ||
        FAILED(g_gpu.dev->CreateShaderResourceView(m.shaft_tex, nullptr, &m.shaft_srv))) { rel(m.shaft_tex); return; }
    m.sw = d.Width; m.sh = d.Height;
  }
  if (peak && !m.peak_tex) {
    D3D11_TEXTURE2D_DESC d{};
    d.Width = More::GX; d.Height = More::GY; d.MipLevels = 1; d.ArraySize = 1; d.Format = DXGI_FORMAT_R32_FLOAT; d.SampleDesc.Count = 1;
    d.Usage = D3D11_USAGE_DEFAULT; d.BindFlags = D3D11_BIND_RENDER_TARGET;
    if (FAILED(g_gpu.dev->CreateTexture2D(&d, nullptr, &m.peak_tex)) || FAILED(g_gpu.dev->CreateRenderTargetView(m.peak_tex, nullptr, &m.peak_rtv))) { rel(m.peak_tex); return; }
    d.Usage = D3D11_USAGE_STAGING; d.BindFlags = 0; d.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    for (auto*& s : m.peak_stage) if (FAILED(g_gpu.dev->CreateTexture2D(&d, nullptr, &s))) return;
  }
  Consts k = base_consts(p, W, H);
  const UINT tw = (std::max)(1u, W / More::GX), th = (std::max)(1u, H / More::GY);
  k.v[17][0] = (float)tw; k.v[17][1] = (float)th; k.v[17][2] = (float)(std::max)(1u, (std::max)(tw, th) / 10); k.v[17][3] = 0;
  Saved s;
  save_state(c, s);
  if (!upload(c, k)) { restore_state(c, s); return; }
  ID3D11ShaderResourceView* no16[16] = {};
  c->PSSetShaderResources(0, 16, no16);
  bind_fullscreen(c);
  FLOAT bf[4] = {0, 0, 0, 0};
  if (peak) {                                      // the scene as the game made it, before our light is added
    m.t_peak.collect(c); m.t_peak.begin(c);
    c->OMSetBlendState(g_gpu.bs_off, bf, 0xffffffff);
    c->OMSetRenderTargets(1, &m.peak_rtv, nullptr);
    viewport(c, More::GX, More::GY);
    ID3D11ShaderResourceView* in[2] = {g_attr_srv, m.scene_srv};
    c->PSSetShaderResources(0, 2, in);
    c->PSSetShader(m.ps_peak, nullptr, 0);
    c->Draw(3, 0);
    unbind_srv(c);
    m.t_peak.end(c);
    if (!m.peak_busy[m.peak_head]) {
      c->CopyResource(m.peak_stage[m.peak_head], m.peak_tex);
      m.peak_busy[m.peak_head] = true; m.peak_time[m.peak_head] = now_s();
      m.peak_head = (m.peak_head + 1) % More::PR;
    }
    for (int n = 0; n < More::PR; ++n) {           // oldest first, never waited for
      const int i = (m.peak_head + n) % More::PR;
      if (!m.peak_busy[i]) continue;
      D3D11_MAPPED_SUBRESOURCE mp{};
      if (c->Map(m.peak_stage[i], 0, D3D11_MAP_READ, D3D11_MAP_FLAG_DO_NOT_WAIT, &mp) != S_OK || !mp.pData) break;
      std::vector<float> v(More::GX * More::GY);
      for (int y = 0; y < More::GY; ++y) std::memcpy(&v[y * More::GX], static_cast<const char*>(mp.pData) + mp.RowPitch * y, More::GX * sizeof(float));
      c->Unmap(m.peak_stage[i], 0);
      m.peak_busy[i] = false;
      flash_frame(v.data(), p, m.peak_time[i]);
    }
  }
  if (atmo) {
    m.t_atmo.collect(c); m.t_atmo.begin(c);
    c->OMSetBlendState(g_gpu.bs_off, bf, 0xffffffff);
    c->OMSetRenderTargets(1, &m.shaft_rtv, nullptr);
    viewport(c, m.sw, m.sh);
    ID3D11ShaderResourceView* in[2] = {g_attr_srv, m.scene_srv};
    c->PSSetShaderResources(0, 2, in);
    c->PSSetShader(m.ps_shafts, nullptr, 0);
    if (k.v[7][1] > 0) c->Draw(3, 0); else { const float z4[4] = {}; c->ClearRenderTargetView(m.shaft_rtv, z4); }
    unbind_srv(c);
    c->OMSetBlendState(m.bs_dual, bf, 0xffffffff);
    c->OMSetRenderTargets(1, &g_scene, nullptr);
    viewport(c, W, H);
    ID3D11ShaderResourceView* in2[3] = {g_attr_srv, nullptr, m.shaft_srv};
    c->PSSetShaderResources(0, 3, in2);
    c->PSSetShader(m.ps_atmo, nullptr, 0);
    c->Draw(3, 0);
    unbind_srv(c);
    m.t_atmo.end(c);
    static long runs = 0;
    if (++runs <= 2) log_line("look", "atmosphere ran (#" + std::to_string(runs) + ") on " + std::to_string(W) + "x" + std::to_string(H) + ", sun on screen at (" +
                                      std::to_string(k.v[4][3]) + ", " + std::to_string(k.v[5][3]) + "), sun visibility " + std::to_string(k.v[2][3]));
  }
  restore_state(c, s);
}

// ---------------------------------------------------------------- the camera's move from last frame (for TAA and motion blur)
struct Reproj {
  bool have = false; float E[9] = {}; double c[3] = {}; bool cam = false; unsigned long frame = 0;
  int calib = 0;                                   // world axes vs the envmap's: 0 as is, 1 z flipped, 2 x flipped, 3 both
  double score[4] = {}; long samples = 0; bool told = false;
} g_rp;

// rows r0..r2 (3x4): last frame's eye position of a point from this frame's; false when there is no usable last frame
bool reprojection(float out[12], bool& reset) {
  reset = false;
  const FrameInfo& f = g_fi;
  const Feed fd = feed();
  Reproj& R = g_rp;
  if (!f.env || g_rframe - f.env_frame > 4) { R.have = false; return false; }
  const float* E = f.mat;
  bool ok = R.have;
  float A[9] = {};
  if (ok) {
    for (int i = 0; i < 3; ++i) for (int j = 0; j < 3; ++j) { float s = 0; for (int k = 0; k < 3; ++k) s += R.E[k * 3 + i] * E[k * 3 + j]; A[i * 3 + j] = s; }
    const float trace = A[0] + A[4] + A[8];
    if (trace < 1.0f + 2.0f * 0.906f) { ok = false; reset = true; }   // more than 25 degrees in one frame: a cut
  }
  float t[3] = {0, 0, 0};
  if (ok && fd.cam && R.cam) {
    double d[3] = {fd.pos[0] - R.c[0], fd.pos[1] - R.c[1], fd.pos[2] - R.c[2]};
    const double dl = std::sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]);
    if (dl > 6.0) { ok = false; reset = true; }
    else {
      float cand[4][3];                            // the move in last frame's eye space, for each way the axes could map
      for (int k = 0; k < 4; ++k) {
        const double w[3] = {(k & 2) ? -d[0] : d[0], d[1], (k & 1) ? -d[2] : d[2]};
        for (int i = 0; i < 3; ++i) cand[k][i] = (float)(R.E[0 * 3 + i] * w[0] + R.E[1 * 3 + i] * w[1] + R.E[2 * 3 + i] * w[2]);
      }
      if (fd.tel && fd.interior && fd.speed > 4.0f && dl > 0.02) {   // driving, seen from the seat: the move is mostly forward (+z)
        for (int k = 0; k < 4; ++k) R.score[k] += cand[k][2] / (std::max)(1e-4f, len3(cand[k]));
        if (++R.samples == 240 || (R.samples > 240 && R.samples % 3600 == 0)) {
          int best = 0;
          for (int k = 1; k < 4; ++k) if (R.score[k] > R.score[best]) best = k;
          if (best != R.calib || !R.told) {
            R.calib = best; R.told = true;
            log_line("look", "the camera's move maps to the eye with axes " + std::to_string(best) + " (forward agreement " + std::to_string(R.score[best] / R.samples) + ")");
          }
        }
      }
      for (int i = 0; i < 3; ++i) t[i] = cand[R.calib][i];
    }
  }
  if (ok) for (int i = 0; i < 3; ++i) { out[i * 4 + 0] = A[i * 3 + 0]; out[i * 4 + 1] = A[i * 3 + 1]; out[i * 4 + 2] = A[i * 3 + 2]; out[i * 4 + 3] = t[i]; }
  std::memcpy(R.E, E, sizeof R.E);
  R.cam = fd.cam;
  if (fd.cam) std::memcpy(R.c, fd.pos, sizeof R.c);
  R.have = true;
  return ok;
}

#include "look_glass.hpp"
#include "look_glassdraw.hpp"

// ---------------------------------------------------------------- after the tonemap: TAA -> motion blur -> glass -> grade + white-out
std::atomic<long> g_post_runs{0};
void run_post(ID3D11DeviceContext* c) {
  if (!g_gpu.ready && !compile(g_gpu.dev)) return;
  if (!compile_more()) return;
  Params p;
  { std::lock_guard<std::mutex> lk(g_mu); p = g_p; }
  const double t = now_s();
  const float white = p.flash_on ? whiteout(p, t) : 0.0f;
  const bool have_depth = g_attr_srv && g_lights_w == g_ldr_desc.Width && g_lights_h == g_ldr_desc.Height;
  const bool taa = p.taa_on && have_depth, mb = p.mb_on && have_depth, fin = p.grade_on || white > 0.001f;
  if (!taa && !mb && !fin) { g_more.hist_ok = false; return; }
  More& m = g_more;
  const D3D11_TEXTURE2D_DESC& L = g_ldr_desc;
  if (m.post_desc.Width != L.Width || m.post_desc.Height != L.Height || m.post_desc.Format != L.Format || !m.orig || !g_gpu.scratch) {
    rel(m.orig_srv); rel(m.orig); rel(g_gpu.scratch_srv); rel(g_gpu.scratch);
    for (int i = 0; i < 2; ++i) { rel(m.hist_srv[i]); rel(m.hist_rtv[i]); rel(m.hist[i]); }
    rel(m.mips_srv); rel(m.mips);
    D3D11_TEXTURE2D_DESC d = L;
    d.BindFlags = D3D11_BIND_SHADER_RESOURCE; d.MiscFlags = 0; d.Usage = D3D11_USAGE_DEFAULT; d.CPUAccessFlags = 0; d.MipLevels = 1; d.ArraySize = 1;
    if (FAILED(g_gpu.dev->CreateTexture2D(&d, nullptr, &m.orig)) || FAILED(g_gpu.dev->CreateShaderResourceView(m.orig, nullptr, &m.orig_srv)) ||
        FAILED(g_gpu.dev->CreateTexture2D(&d, nullptr, &g_gpu.scratch)) || FAILED(g_gpu.dev->CreateShaderResourceView(g_gpu.scratch, nullptr, &g_gpu.scratch_srv))) { rel(m.orig); return; }
    g_gpu.scratch_desc = d;
    d.Format = DXGI_FORMAT_R16G16B16A16_FLOAT; d.BindFlags = D3D11_BIND_SHADER_RESOURCE | D3D11_BIND_RENDER_TARGET;
    for (int i = 0; i < 2; ++i)
      if (FAILED(g_gpu.dev->CreateTexture2D(&d, nullptr, &m.hist[i])) || FAILED(g_gpu.dev->CreateRenderTargetView(m.hist[i], nullptr, &m.hist_rtv[i])) ||
          FAILED(g_gpu.dev->CreateShaderResourceView(m.hist[i], nullptr, &m.hist_srv[i]))) { rel(m.orig); return; }
    m.post_desc = L;
    m.hist_ok = false;
  }
  float rp[12] = {1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0};
  bool reset = false;
  const bool moved = (taa || mb) && reprojection(rp, reset);
  if (reset) m.hist_ok = false;
  Consts k = base_consts(p, L.Width, L.Height);
  for (int i = 0; i < 3; ++i) std::memcpy(k.v[9 + i], rp + 4 * i, 16);
  const Feed fd = feed();
  int flags = (fd.cam && fd.interior) ? 1 : 0;
  if (m.hist_ok) flags |= 2;
  if (moved) flags |= 4;
  k.v[12][0] = p.taa_blend; k.v[12][1] = p.mb_strength; k.v[12][2] = p.cab_depth; k.v[12][3] = (float)flags;
  { const Feed hf = feed(); k.v[19][0] = hf.head_yaw; k.v[19][1] = hf.head_pitch; k.v[19][2] = hf.head ? 1.0f : 0.0f; }
  k.v[14][0] = white; k.v[14][1] = g_flash.u; k.v[14][2] = g_flash.v; k.v[14][3] = 0.25f;
  if (!p.grade_on) { k.v[15][0] = 0; k.v[15][1] = 0; k.v[15][2] = 1; k.v[15][3] = 0; k.v[16][0] = 0; }
  Saved s;
  save_state(c, s);
  if (!upload(c, k)) { restore_state(c, s); return; }
  ID3D11ShaderResourceView* no16[16] = {};
  c->PSSetShaderResources(0, 16, no16);
  bind_fullscreen(c);
  viewport(c, L.Width, L.Height);
  FLOAT bf[4] = {0, 0, 0, 0};
  c->OMSetBlendState(g_gpu.bs_off, bf, 0xffffffff);
  c->CopyResource(m.orig, g_ldr_tex);
  auto inputs = [&](ID3D11ShaderResourceView* in1) {
    ID3D11ShaderResourceView* in[4] = {have_depth ? g_attr_srv : nullptr, in1, m.orig_srv, m.hist_srv[m.hist_i]};
    c->PSSetShaderResources(0, 4, in);
  };
  if (taa) {
    m.t_taa.collect(c); m.t_taa.begin(c);
    const int nx = 1 - m.hist_i;
    ID3D11RenderTargetView* two[2] = {g_ldr, m.hist_rtv[nx]};
    c->OMSetRenderTargets(2, two, nullptr);
    inputs(nullptr);
    c->PSSetShader(m.ps_taa, nullptr, 0);
    c->Draw(3, 0);
    unbind_srv(c);
    c->OMSetRenderTargets(0, nullptr, nullptr);
    m.hist_i = nx; m.hist_ok = true;
    m.t_taa.end(c);
  } else m.hist_ok = false;
  if (mb && moved) {
    m.t_mb.collect(c); m.t_mb.begin(c);
    c->CopyResource(g_gpu.scratch, g_ldr_tex);
    c->OMSetRenderTargets(1, &g_ldr, nullptr);
    inputs(g_gpu.scratch_srv);
    c->PSSetShader(m.ps_mb, nullptr, 0);
    c->Draw(3, 0);
    unbind_srv(c);
    m.t_mb.end(c);
  }
  if (fin) {
    m.t_finish.collect(c); m.t_finish.begin(c);
    c->CopyResource(g_gpu.scratch, g_ldr_tex);
    c->OMSetRenderTargets(1, &g_ldr, nullptr);
    inputs(g_gpu.scratch_srv);
    c->PSSetShader(m.ps_finish, nullptr, 0);
    c->Draw(3, 0);
    unbind_srv(c);
    m.t_finish.end(c);
    ++g_grade_runs;
  }
  if (++g_post_runs <= 3) log_line("look", "after the tonemap ran (#" + std::to_string(g_post_runs.load()) + ") on " + std::to_string(L.Width) + "x" + std::to_string(L.Height) +
                                           ": TAA " + (taa ? "on" : "off") + ", motion blur " + (mb ? (moved ? "on" : "on, no camera yet") : "off") + ", grade " + (p.grade_on ? "on" : "off"));
  restore_state(c, s);
}

std::string more_times() {
  auto one = [](const char* n, const Timer& t) { return std::string(", ") + n + " " + std::to_string(t.avg_ms) + " (worst " + std::to_string(t.max_ms) + ")"; };
  return one("atmosphere", g_more.t_atmo) + one("flash watch", g_more.t_peak) + one("TAA", g_more.t_taa) + one("motion blur", g_more.t_mb) + one("glass", g_more.t_glass) + one("grade+white", g_more.t_finish);
}
