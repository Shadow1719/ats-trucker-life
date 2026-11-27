// look_glassdraw.hpp: fog and ice drawn ON the glass material. Included by look_more.hpp (namespace ao).
// the maintainer 2026-11-10, after the screen-space try put fog over the cab: "vreau sa desenezi efectiv pe materialul geamului.
// fix cum e ploaia sau dirt. nu sa faci tu un overlay care se misca o data cu capul".
//
// The game draws every window with its glass material (eut2.glass, forward, dual-source blend: scene x o1 + o0). Its
// pixel shader is learnt when the game creates it (the DXBC checksum, per game build, and its input signature checked);
// right after each draw the game makes with it, the SAME draw is issued again - the game's vertex shader, buffers,
// constants, depth and blend state, only our pixel shader in place of its own. Our shader gets what the glass gets:
// the mesh's own UV (TEXCOORD2), its normal (TEXCOORD0) and its eye-space position (TEXCOORD1), and the game's
// glass constants (b0: ambient, sun direction and colour), so the frost sits on the glass's surface, lit like it.
// What is behind the glass (for the milky fog) comes from a copy of the scene taken at the first glass draw.
// Only the player's cab: in the cab cameras, glass nearer than glass_reach metres (the cab's own windows).
// debug: glass_debug = 1 paints every glass we draw on red, = 2 shows its UV (to check on screen before anything else).

struct GlassShaders {
  std::mutex mu;
  std::vector<ID3D11PixelShader*> ps;             // the game's glass pixel shaders seen being created
  long seen = 0;
} g_gshaders;
std::atomic<ID3D11PixelShader*> g_cur_ps{nullptr};
std::atomic<long> g_ps_created{0};   // diagnostics: shaders the game made after our hook // the pixel shader the game has bound now (PSSetShader wrapper)

// the glass's main (transparent) pass, first 8 bytes of the DXBC checksum, per build: 1.62.1.1 found in effect.scs
// (docs: research shader_table_162.json), 1.61.3.18 from the 2026-10-28 table; the signature check guards both
const uint64_t kGlassPsIds[] = {0x1d35acf80e204044ull, 0xc7b2501eb76f9fe9ull, 0x207f8ead56cd253bull};

uint64_t dxbc_id(const void* code, SIZE_T len) {
  if (len < 20) return 0;
  const uint8_t* b = static_cast<const uint8_t*>(code);
  if (std::memcmp(b, "DXBC", 4) != 0) return 0;
  uint64_t v = 0;
  for (int i = 0; i < 8; ++i) v = (v << 8) | b[4 + i];
  return v;
}
// the input signature the glass's vertex shader feeds: COLOR0, SV_Position, TEXCOORD0..2 in registers 0..4
bool glass_signature(const void* code, SIZE_T len) {
  const uint8_t* b = static_cast<const uint8_t*>(code);
  if (len < 32) return false;
  uint32_t nch = 0; std::memcpy(&nch, b + 28, 4);
  for (uint32_t k = 0; k < nch && 32 + 4 * k + 4 <= len; ++k) {
    uint32_t off = 0; std::memcpy(&off, b + 32 + 4 * k, 4);
    if (off + 16 > len || std::memcmp(b + off, "ISGN", 4) != 0) continue;
    const uint8_t* ch = b + off + 8;
    uint32_t n = 0; std::memcpy(&n, ch, 4);
    if (n != 5) return false;
    static const char* names[] = {"COLOR", "SV_Position", "TEXCOORD", "TEXCOORD", "TEXCOORD"};
    static const uint32_t idx[] = {0, 0, 0, 1, 2};
    for (uint32_t e = 0; e < 5; ++e) {
      const uint8_t* el = ch + 8 + e * 24;
      uint32_t name_off = 0, sem = 0, reg = 0;
      std::memcpy(&name_off, el, 4); std::memcpy(&sem, el + 4, 4); std::memcpy(&reg, el + 16, 4);
      if (off + 8 + name_off >= len) return false;
      if (std::strcmp(reinterpret_cast<const char*>(ch + name_off), names[e]) != 0 || sem != idx[e] || reg != e) return false;
    }
    return true;
  }
  return false;
}
void on_create_ps(const void* code, SIZE_T len, ID3D11PixelShader* ps) {
  if (!ps) return;
  ++g_ps_created;
  const uint64_t id = dxbc_id(code, len);
  bool known = false;
  for (uint64_t k : kGlassPsIds) if (k == id) known = true;
  if (!known) return;
  if (!glass_signature(code, len)) { log_line("look", "glass: a known glass shader with another input signature: left alone"); return; }
  std::lock_guard<std::mutex> lk(g_gshaders.mu);
  g_gshaders.ps.push_back(ps);
  if (++g_gshaders.seen <= 4) {
    char h[24]; std::snprintf(h, sizeof h, "%016llx", (unsigned long long)id);
    log_line("look", std::string("glass: the game's glass shader learnt (") + h + ")");
  }
}
bool is_glass_ps(ID3D11PixelShader* ps);
// the pixel shader bound now, asked from the context: only while the scene's forward draws run (the glass is drawn
// there); the PSSetShader wrapper alone missed frames - the runtime writes its own back (the flicker in his video)
struct GlassStats { std::atomic<long> off_forward{0}, not_main{0}, drawn{0}, frames_missed{0}, stale_flag{0}; unsigned long last_frame = 0, last_report = 0; } g_gstats;
std::atomic<long> g_missed_slot{0};               // diagnostics, set by the plugin: how often the runtime wrote its own draw entries back
ID3D11PixelShader* scene_ps(ID3D11DeviceContext* c) {
  ID3D11PixelShader* ps = nullptr;
  c->PSGetShader(&ps, nullptr, nullptr);
  if (ps) ps->Release();                             // only compared
  if (!g_rt_scene_like.load(std::memory_order_relaxed)) {   // a glass draw into another target (mirrors, screens)
    if (ps && is_glass_ps(ps)) {
      // the flag comes from our OMSetRenderTargets wrapper; a target bound past it (the runtime wrote its own entry back
      // for a call) left it stale - for a glass draw, ask the context what is bound (1.61: one window missing a frame)
      ID3D11RenderTargetView* rt[2] = {}; c->OMGetRenderTargets(2, rt, nullptr);
      D3D11_TEXTURE2D_DESC sd{};
      const bool like = rt[0] && !rt[1] && same_rgba16f(rt[0], sd) && sd.Width == g_lights_w && sd.Height == g_lights_h;
      rel(rt[0]); rel(rt[1]);
      if (like) { ++g_gstats.stale_flag; return ps; }
      ++g_gstats.off_forward;
    }
    return nullptr;
  }
  return ps;
}
struct GlassCensus { std::mutex mu; std::vector<std::pair<ID3D11PixelShader*, long>> seen; long frames = 0; bool told = false; } g_gcensus;
// The game made its glass shader before our hook: it is learnt by how it draws (a cube at t7, a 2D at t6) and
// 1.62.1.1: in one pass, with dual-source blend (scene x o1 + o0);
// 1.61.3.18: in two passes (his main PC, 2026-11-10 "eu sunt pe 1.61", glass learnt 0): pass 0 tints the scene (a multiply
//   blend, a shader without textures), pass 1 - the cube and the 2D - adds the light. 138 shaders of 1.61 bind a 2D at t6
//   and a cube at t7 (chrome, paint, decals, some of them added), the glass is the only one drawn right after a multiply
//   pass of the same mesh (effect.scs 1.61: eut2.glass* pass 0 207f8ead.., pass 1 c7b2501e..)
struct PrevDraw { UINT count = 0, start = 0; INT base = 0; bool multiply = false; unsigned long frame = 0; } g_prev_draw;
// diagnostics (log only): which pixel shaders draw with the glass's state
void glass_census(ID3D11DeviceContext* c, ID3D11PixelShader* ps, UINT count = 0, UINT start = 0, INT base = 0) {
  if (!ps) return;
  ID3D11BlendState* bs = nullptr; FLOAT bf[4]; UINT mask = 0;
  c->OMGetBlendState(&bs, bf, &mask);
  D3D11_BLEND_DESC bd{};
  if (bs) { bs->GetDesc(&bd); bs->Release(); }
  const auto& b0 = bd.RenderTarget[0];
  const PrevDraw prev = g_prev_draw;               // the draw just before this one (1.61's tint pass of the same mesh)
  const bool multiply = b0.BlendEnable && ((b0.SrcBlend == D3D11_BLEND_ZERO && b0.DestBlend == D3D11_BLEND_SRC_COLOR) ||
                                           (b0.SrcBlend == D3D11_BLEND_DEST_COLOR && b0.DestBlend == D3D11_BLEND_ZERO));
  g_prev_draw = {count, start, base, multiply, g_rframe};
  if (is_glass_ps(ps)) return;
  const bool dual = b0.DestBlend == D3D11_BLEND_SRC1_COLOR;
  const bool same_mesh = prev.frame == g_rframe && prev.count == count && prev.start == start && prev.base == base && count;
  const bool after_tint = b0.BlendEnable && b0.DestBlend == D3D11_BLEND_ONE && prev.multiply && same_mesh;
  static int diag = 0;                             // nothing learnt yet: the first blended draws with the glass's textures, and why not
  const bool look = dual || after_tint || (diag < 8 && b0.BlendEnable && g_gshaders.ps.empty());
  if (!look) return;
  ID3D11ShaderResourceView* v[2] = {};
  c->PSGetShaderResources(6, 2, v);
  D3D11_SHADER_RESOURCE_VIEW_DESC d6{}, d7{};
  if (v[0]) v[0]->GetDesc(&d6);
  if (v[1]) v[1]->GetDesc(&d7);
  rel(v[0]); rel(v[1]);
  const bool shape = d7.ViewDimension == D3D11_SRV_DIMENSION_TEXTURECUBE && d6.ViewDimension == D3D11_SRV_DIMENSION_TEXTURE2D;
  if (!dual && !after_tint) {
    if (shape && diag < 8) {
      ++diag;
      char b[200]; std::snprintf(b, sizeof b, "glass census: not taken - %p, %u indices, blend %d -> %d, the draw before %s, %s", (void*)ps, count,
                                 (int)b0.SrcBlend, (int)b0.DestBlend, prev.multiply ? "a multiply" : "not a multiply", same_mesh ? "same mesh" : "another mesh");
      log_line("look", b);
    }
    return;
  }
  if (shape) {                                     // the game made its glass shader before our hook: learnt by how it draws
    std::lock_guard<std::mutex> lk(g_gshaders.mu);
    bool have = false;
    for (auto* q : g_gshaders.ps) if (q == ps) have = true;
    if (!have && g_gshaders.ps.size() < 8) {
      g_gshaders.ps.push_back(ps);
      char b[96]; std::snprintf(b, sizeof b, "glass: the game's glass shader learnt by its draw state (%p, %s)", (void*)ps, dual ? "one pass" : "two passes, 1.61");
      log_line("look", b);
    }
  }
  std::lock_guard<std::mutex> lk(g_gcensus.mu);
  for (auto& e : g_gcensus.seen) if (e.first == ps) { e.second += shape ? 1 : 0; return; }
  if (g_gcensus.seen.size() < 64) g_gcensus.seen.emplace_back(ps, shape ? 1 : 0);
}
void glass_census_report() {
  std::lock_guard<std::mutex> lk(g_gcensus.mu);
  if (g_gcensus.told) return;
  g_gcensus.told = true;
  std::string s = "glass census: shaders made after our hook " + std::to_string(g_ps_created.load()) + ", glass learnt " + std::to_string(g_gshaders.ps.size()) +
                  "; glass-like pixel shaders " + std::to_string(g_gcensus.seen.size()) + " (dual-source or after a tint pass; draws with cube t7 + 2D t6):";
  for (auto& e : g_gcensus.seen) { char b[48]; std::snprintf(b, sizeof b, " %p=%ld", (void*)e.first, e.second); s += b; }
  log_line("look", s);
}
bool is_glass_ps(ID3D11PixelShader* ps) {
  if (!ps) return false;
  std::lock_guard<std::mutex> lk(g_gshaders.mu);
  for (auto* p : g_gshaders.ps) if (p == ps) return true;
  return false;
}

const char* HLSL_GLASS = R"(
struct GIn {                                       // = the game's glass vertex shader's output, register for register
  float4 col : COLOR0;
  float4 pos : SV_Position;
  float3 nrm : TEXCOORD0;
  float3 eye : TEXCOORD1;
  float2 uv  : TEXCOORD2;
};
struct Dual { float4 add : SV_Target0; float4 mul : SV_Target1; };
cbuffer Game : register(b0) { float4 g[24]; };     // the game's glass constants: [0] ambient, [1] sun direction, [2] sun colour
cbuffer Ours : register(b1) {
  float4 q0;   // fog, ice, debug (0 / 1 red / 2 uv), reach (m)
  float4 q1;   // screen size, 1 / size
  float4 q2;   // interior (1/0), time, this frost's pattern seed, 0
  float4 q3;   // the game's es_ray
  float4 q4;   // the truck's right (world x, z), the camera's offset to the right of the cab's middle (m), side ice
  float4 q5;   // windshield temperature (C), side windows' (C), heating 0..1, 0
};
cbuffer GameVs : register(b2) { float4 vr[3]; };  // the game's glass vertex constants rows 0-2: the mesh's model -> i.eye's space (1.61 + 1.62)
Texture2D behind : register(t8);                   // the scene before the glass, with its mip chain
Texture2D<float> depthb : register(t9);            // the game's depth buffer as it was at the first glass draw (reversed Z)
SamplerState lin : register(s2);
float h21(float2 p) { p = frac(p * float2(123.34, 456.21)); p += dot(p, p + 45.32); return frac(p.x * p.y); }
float vn(float2 p) { float2 i = floor(p), f = frac(p); f = f * f * (3 - 2 * f);
  return lerp(lerp(h21(i), h21(i + float2(1, 0)), f.x), lerp(h21(i + float2(0, 1)), h21(i + 1), f.x), f.y); }
float fb(float2 p) { float s = 0, a = 0.5; [unroll] for (int k = 0; k < 5; ++k) { s += a * vn(p); p = p * 2.03 + 17.1; a *= 0.5; } return s; }
float2 cell(float2 p) {
  float2 i = floor(p), f = frac(p); float d1 = 8, d2 = 8;
  [unroll] for (int y = -1; y <= 1; ++y) [unroll] for (int x = -1; x <= 1; ++x) {
    float2 o = float2(x, y), r = o + float2(h21(i + o), h21(i + o + 19.7)) - f; float d = dot(r, r);
    if (d < d1) { d2 = d1; d1 = d; } else if (d < d2) d2 = d; }
  return sqrt(float2(d1, d2));
}
Dual ps_onglass(GIn i) {
  Dual o; o.add = 0; o.mul = 1;
  float dist = length(i.eye);
  // the debug colours follow the scene's exposure (at night the game opens it up: fixed colours burnt to white - his debug 5)
  float dk = clamp(dot(behind.SampleLevel(lin, float2(0.5, 0.5), 11).rgb, float3(0.2126, 0.7152, 0.0722)) * 2.0, 0.002, 1.0);
  if (q2.x < 0.5 || dist > q0.w) return o;         // only the player's cab windows, seen from the cab
  // what is right behind this glass, from the depth buffer (it holds the gauges and screens drawn before the glass too):
  // a window has the outside behind it, much farther than the glass (or the sky, depth 0); a gauge's or a screen's cover
  // has its face 1-2 cm behind. Reversed Z: depth ~ 1 / distance, so 'farther by a twentieth' is 'depth under 0.95x' -
  // a ratio, the same for every truck, and no height rule (the low windows in the doors stay windows). It was a quarter
  // (0.8x): the outside mirror's housing, 15-30 cm past a door window, was taken for a gauge and stayed clear (his 1.61
  // shots 2026-11-10 "oglinzile tot sunt pe interior")
  // In metres, not as a ratio (his 1.61 debug 8, 2026-11-10: the VNL's mirror sits a few cm past the door window, any
  // ratio that kept the gauges took it too): reversed Z ~ 1 / distance, so what is behind is at dist * glass z / its z.
  float db = depthb.Load(int3(i.pos.xy, 0));
  float gap = db > 0 ? dist * (i.pos.z / max(db, 1e-9) - 1) : 1e6;
  bool cover = gap < 0.03;                           // a gauge's or a screen's cover: its face under 3 cm behind
  if (q0.z > 7.5 && q0.z < 8.5) {                 // debug 8: the rule's decision - green = left alone (a cover), blue = frosted, red = the sky
    o.add = db <= 0 ? float4(3, 0, 0, 0) : cover ? float4(0, 3, 0, 0) : float4(0, 0, 3, 0); o.add *= dk; o.mul = 0; return o;
  }
  if (cover) return o;
  // the cab's own axes (the game's glass vertex rows 0-2): x right, y up, z along the truck - the normal and the place in
  // them do not move with the head (1.61: i.nrm / i.eye turn with the view, his debug 7 changed as he looked around)
  float3 c0 = float3(vr[0].x, vr[1].x, vr[2].x), c1 = float3(vr[0].y, vr[1].y, vr[2].y), c2 = float3(vr[0].z, vr[1].z, vr[2].z);
  float3 nmod = float3(dot(c0, i.nrm), dot(c1, i.nrm), dot(c2, i.nrm));
  bool have_model = dot(c0, c0) > 1e-6;
  nmod = have_model ? normalize(nmod) : float3(0, 0, 1);
  if (q0.z > 1.5 && q0.z < 2.5) { o.add = float4(frac(i.uv * 4), 0, 0); o.add *= dk; o.mul = 0; return o; }   // debug: the glass's UV
  if (q0.z > 0.5 && q0.z < 1.5) { o.add = float4(4, 0, 0, 0) * dk; o.mul = float4(0.2, 0.2, 0.2, 1); return o; }   // debug: red glass
  if (q0.z > 6.5 && q0.z < 7.5) {                             // debug: which way the glass faces against the truck's forward
    float3 fw7 = float3(q4.y, 0, -q4.x);
    float nf = have_model ? -nmod.z : dot(normalize(i.nrm), fw7), ef = dot(i.eye, fw7);   // the model's forward is -z
    float3 col = nf > 0.3 ? float3(0, 1, 0) : nf < -0.3 ? float3(1, 0, 1) : float3(0.5, 0.5, 0.5);
    if (ef < 0) col *= 0.35;                        // behind the camera: darker
    o.add = float4(col * 3, 0); o.add *= dk; o.mul = 0; return o;
  }
  if (q0.z > 5.5 && q0.z < 6.5) {                             // debug: each glass by its draw's size (index count)
    float nidx = q5.w;
    float3 col = nidx <= 12 ? float3(0, 0, 1) : nidx < 100 ? float3(0, 1, 0) : nidx < 200 ? float3(1, 1, 0) : nidx < 1000 ? float3(1, 0.4, 0) : float3(1, 0, 0);
    o.add = float4(col * 3, 0); o.add *= dk; o.mul = 0; return o;
  }
  float3 n = normalize(i.nrm);
  float3 light = g[0].rgb + g[2].rgb * saturate(dot(n, -g[1].xyz)) * 0.5 + g[2].rgb * 0.15;   // ambient + some sun, frost scatters it
  float2 gc = i.uv * 24.0 + float2(frac(q2.z * 1.618) * 97.0, frac(q2.z * 2.414) * 71.0);   // on the glass's own surface, this frost's pattern
  float nz = fb(gc);
  float2 cw = cell(gc * 2.2 + nz * 1.5);
  float edges = saturate(1 - (cw.y - cw.x) * 6.0);
  float2 cf = cell(gc * 7.0 + 7.7);
  float flake = saturate(1 - (cf.y - cf.x) * 4.0) * 0.6 + edges * 0.4;
  float clumps = saturate((fb(gc * 0.6 + 11.0) - 0.38) * 2.5);
  float grain = h21(i.pos.xy + frac(gc * 13.0));
  // where on the pane: the height of this point of the glass against the eye, from the glass's own height plane (its
  // constants [23], the plane its fog uses); the vents blow from the foot of the windshield, so the glass clears from
  // the bottom up, in soft uneven patches with holes (his photos), not all at once
  float relh = dot(i.eye, g[23].xyz);
  float h01 = saturate((relh + 0.6) / 0.85);
  float patches = fb(gc * 0.35 + 3.0);
  float3 right = float3(q4.x, 0, q4.y), fwd = float3(q4.y, 0, -q4.x);
  // across the windshield, in the cab's own model space (the head moves the camera, not the cab: the maintainer 2026-11-10 "se
  // misca o data cu capul" - the camera's place from SPF did not hold on 1.61). The model's x is 0 on the truck's middle
  // line (SCS cabs are symmetric); its rows can carry a scale, divided out
  float3 dm = i.eye - float3(vr[0].w, vr[1].w, vr[2].w);
  float mx = dot(c0, dm) / max(dot(c0, c0), 1e-6);
  float u = mx / 1.15;                               // -1 left edge .. 1 right edge
  float wsw = saturate(((have_model ? abs(nmod.z) : abs(dot(normalize(i.nrm), fwd))) - 0.45) * 4.0);   // 1 = the windshield (faces along the truck)
  // windshield: a U - the bottom and both sides clear first, the middle of the top last (the maintainer 2026-11-10, Volvo)
  float uline = min(h01, saturate(1 - abs(u)) * 1.4);
  float edge = lerp(patches, uline + (patches - 0.5) * 0.35, wsw) + (nz - 0.5) * 0.12;
  if (q0.z > 3.5 && q0.z < 4.5) { o.add = float4(saturate(u * 0.5 + 0.5) * 3, h01 * 3, wsw * 3, 0); o.add *= dk; o.mul = 0; return o; }   // debug: across / up / windshield
  if (q0.z > 4.5 && q0.z < 5.5) {                            // debug: the glass's temperature, blue cold .. white 0 C .. red warm
    float warm = 1 - saturate(lerp(patches, uline + (patches - 0.5) * 0.35, wsw));   // near the vents / wires / edges
    float t = lerp(q5.y, q5.x, wsw) + (warm - 0.5) * 8.0 * q5.z;
    float k = saturate((t + 15.0) / 35.0);
    float3 cold = float3(0.1, 0.25, 1.0), zero = float3(1, 1, 1), hot = float3(1.0, 0.15, 0.05);
    float3 col = k < 0.43 ? lerp(cold, zero, k / 0.43) : lerp(zero, hot, (k - 0.43) / 0.57);
    if (abs(t) < 0.4) col = float3(0, 0, 0);       // the 0 C line: where the ice lets go
    o.add = float4(col * 2.5, 0); o.add *= dk; o.mul = 0; return o;
  }
  float icev = lerp(q4.w, q0.y, wsw);               // the side windows have their own amount
  float ti0 = (1 - icev) * 1.35 - 0.25, tf0 = (1 - q0.x) * 1.35 - 0.25;   // 1 = all covered, 0 = all clear
  float ice = smoothstep(ti0 - 0.06, ti0 + 0.1, edge) * saturate(0.8 + 0.2 * clumps);
  // ---- condensation on the inside (the maintainer 2026-11-10 "poti face si aburul?"): the same clearing rules as the frost (the
  // defroster from the vents, a U on the windshield, patches on the side windows), with what condensation does:
  float fogv = lerp(q2.w, q0.x, wsw);               // the side windows have their own amount
  float tfo = (1 - fogv) * 1.35 - 0.25;
  // the condensation clears the other way round from the frost (the maintainer 2026-11-10, his photo: "poate ramane mai mult timp
  // pe marginea parbrizului ... inversul la cum se dezgheata"): the warm air hits the middle first, the glass by the frame
  // stays coldest - so on the windshield the clear area grows from the middle out and the misting lingers along the edges
  float centre = saturate(min(1 - abs(u), min(h01, 1 - h01) * 2.2));
  float fedge = lerp(patches, (1 - centre) + (patches - 0.5) * 0.35, wsw) + (nz - 0.5) * 0.12;
  float fog = smoothstep(tfo - 0.1, tfo + 0.15, fedge) * saturate(0.85 + (nz - 0.5) * 0.5);
  // runs: where drops grew heavy and slid down, the glass is clear in thin lines - along the real 'down' (the eye space
  // is upright), on any glass whatever its own UV
  float hc = dot(i.eye, right) + dot(i.eye, fwd);
  float runs = saturate((fb(float2(hc * 55.0 + q2.z * 31.0, i.eye.y * 1.6)) - 0.64) * 7.0) * saturate(fogv * 2.0 - 0.4);
  fog *= 1 - 0.9 * runs;
  // beads: the condensation is millions of tiny drops; the bigger ones bend the view a little
  float2 cb2 = cell(gc * 9.0 + 17.0);
  float bead = saturate(1 - cb2.x * 3.2) * fog;
  float2 bend = (float2(h21(floor(gc * 9.0)), h21(floor(gc * 9.0) + 7.1)) - 0.5) * bead * 0.012;
  float2 suv = i.pos.xy * q1.zw;
  float3 back = behind.SampleLevel(lin, suv + bend, 2.5 + fog * 3.0).rgb;     // what is behind, spread by the wet glass
  float3 wide = behind.SampleLevel(lin, suv, 6.0).rgb;                         // the light of a wide part of the view
  float lb = dot(back, float3(0.2126, 0.7152, 0.0722));
  float3 halo = max(behind.SampleLevel(lin, suv, 4.5).rgb - 1.5 * lb.xxx, 0) * 0.6;   // lamps and the sun swell into halos
  float3 fogc = lerp(back, (lb * 0.7 + dot(wide, float3(0.2126, 0.7152, 0.0722)) * 0.35).xxx * float3(0.97, 0.99, 1.02), 0.45) + halo + light * 0.01;
  fogc *= 1 + bead * 0.15;                          // a bead catches a little light
  float3 icec = light * (0.55 + 0.2 * flake + 0.06 * grain) * float3(0.95, 0.98, 1.04) + back * 0.25;   // white frost (albedo ~0.6-0.8) + light through it
  // dual source: scene x mul + add; fog first (the inside), the ice over it (the outside)
  float tf = saturate(fog * 0.9), ti = saturate(ice * (0.85 + 0.15 * flake));
  o.add.rgb = fogc * tf * (1 - ti) + icec * ti;
  o.mul.rgb = (1 - tf) * (1 - ti);
  return o;
}
// the same, into our mask (what this glass does to each pixel + how far the glass is): for the pass that puts it back over
// what the game draws after the glass and behind it (the outside mirrors - the maintainer 2026-11-10 "vad perfect in oglinzi")
struct MaskOut { float4 m : SV_Target0; float d : SV_Target1; };
MaskOut ps_mask(GIn i) {
  Dual o = ps_onglass(i);
  MaskOut r; r.m = float4(o.add.rgb, o.mul.r);
  r.d = (o.mul.r < 0.999 || dot(o.add.rgb, 1) > 1e-4) ? i.pos.z : 0;
  return r;
}
)";
// at the end of the forward phase: where something was drawn after the glass (its depth changed) and behind it (farther
// than the glass), the frost of that pixel goes on again. Reversed Z: nearer = bigger.
const char* HLSL_REFROST = R"(
cbuffer Ours : register(b1) { float4 q0; };
Texture2D mask : register(t0);
Texture2D<float> gdep : register(t1);
Texture2D<float> dthen : register(t2);
Texture2D<float> dnow : register(t3);
struct Dual { float4 add : SV_Target0; float4 mul : SV_Target1; };
Dual ps_refrost(float4 pos : SV_Position) {
  int3 p = int3(pos.xy, 0);
  Dual o; o.add = 0; o.mul = 1;
  float g = gdep.Load(p);
  if (g <= 0) return o;
  float a = dthen.Load(p), b = dnow.Load(p);
  if (b > a + max(a * 1e-4, 1e-7) && b < g) {
    if (q0.z > 8.5) { o.add = float4(3, 0, 3, 0); o.mul = 0; return o; }   // debug 9: what got the frost again (magenta)
    float4 m = mask.Load(p);
    o.add = float4(m.rgb, 0); o.mul = float4(m.aaa, 1);
  }
  return o;
}
)";

struct GlassDraw {
  bool ready = false, failed = false;
  ID3D11PixelShader* ps = nullptr;
  ID3D11Buffer* cb = nullptr;
  ID3D11SamplerState* lin = nullptr;
  ID3D11BlendState* dual = nullptr;               // scene x o1 + o0: the 1.62 glass's own blend; 1.61 draws its light pass added
  ID3D11PixelShader* ps_mask = nullptr; ID3D11PixelShader* ps_refrost = nullptr;
  ID3D11Texture2D* mtex = nullptr; ID3D11RenderTargetView* mrtv = nullptr; ID3D11ShaderResourceView* msrv = nullptr;   // add.rgb, mul
  ID3D11Texture2D* gtex = nullptr; ID3D11RenderTargetView* grtv = nullptr; ID3D11ShaderResourceView* gsrv = nullptr;   // the glass's depth
  ID3D11Texture2D* dnow = nullptr; ID3D11ShaderResourceView* dnow_srv = nullptr;   // the depth at the end of the forward phase
  ID3D11Texture2D* game_depth = nullptr;          // the game's depth buffer of this frame (copied again at the end)
  ID3D11RenderTargetView* scene_rtv = nullptr;    // the target the glass was drawn into (the HDR scene) this frame
  unsigned long mask_frame = ~0ul; long refrosts = 0;
  ID3D11Texture2D* behind = nullptr; ID3D11ShaderResourceView* behind_srv = nullptr; D3D11_TEXTURE2D_DESC bd{};
  ID3D11Texture2D* depth = nullptr; ID3D11ShaderResourceView* depth_srv = nullptr; D3D11_TEXTURE2D_DESC dd{};
  unsigned long copied_frame = ~0ul;
  long draws = 0;
  Timer timer;
} g_gd;

bool glass_draw_make() {
  if (g_gd.ready) return true;
  if (g_gd.failed || !g_gpu.dev) return false;
  g_gd.failed = true;
  HMODULE m = LoadLibraryA("d3dcompiler_47.dll");
  auto fn = m ? reinterpret_cast<D3DCompileFn>(GetProcAddress(m, "D3DCompile")) : nullptr;
  ID3DBlob* b = nullptr; ID3DBlob* err = nullptr;
  if (!fn || FAILED(fn(HLSL_GLASS, std::strlen(HLSL_GLASS), "trucker_life_glass", nullptr, nullptr, "ps_onglass", "ps_5_0", 0, 0, &b, &err)) || !b ||
      FAILED(g_gpu.dev->CreatePixelShader(b->GetBufferPointer(), b->GetBufferSize(), nullptr, &g_gd.ps))) {
    log_line("look", std::string("glass on the material: ") + (err ? static_cast<const char*>(err->GetBufferPointer()) : "no compiler"));
    rel(b); rel(err); return false;
  }
  rel(b); rel(err);
  D3D11_BUFFER_DESC d{}; d.ByteWidth = 96; d.Usage = D3D11_USAGE_DYNAMIC; d.BindFlags = D3D11_BIND_CONSTANT_BUFFER; d.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
  D3D11_SAMPLER_DESC sd{}; sd.Filter = D3D11_FILTER_MIN_MAG_MIP_LINEAR; sd.AddressU = sd.AddressV = sd.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP; sd.MaxLOD = D3D11_FLOAT32_MAX;
  D3D11_BLEND_DESC bl{};
  bl.RenderTarget[0].BlendEnable = TRUE;
  bl.RenderTarget[0].SrcBlend = D3D11_BLEND_ONE; bl.RenderTarget[0].DestBlend = D3D11_BLEND_SRC1_COLOR; bl.RenderTarget[0].BlendOp = D3D11_BLEND_OP_ADD;
  bl.RenderTarget[0].SrcBlendAlpha = D3D11_BLEND_ZERO; bl.RenderTarget[0].DestBlendAlpha = D3D11_BLEND_ONE; bl.RenderTarget[0].BlendOpAlpha = D3D11_BLEND_OP_ADD;
  bl.RenderTarget[0].RenderTargetWriteMask = D3D11_COLOR_WRITE_ENABLE_ALL;
  if (FAILED(g_gpu.dev->CreateBuffer(&d, nullptr, &g_gd.cb)) || FAILED(g_gpu.dev->CreateSamplerState(&sd, &g_gd.lin)) ||
      FAILED(g_gpu.dev->CreateBlendState(&bl, &g_gd.dual))) return false;
  g_gd.timer.make(g_gpu.dev);
  {                                                // the mirrors pass: optional, the glass works without it
    ID3DBlob* bm = nullptr; ID3DBlob* em = nullptr;
    if (SUCCEEDED(fn(HLSL_GLASS, std::strlen(HLSL_GLASS), "trucker_life_glass", nullptr, nullptr, "ps_mask", "ps_5_0", 0, 0, &bm, &em)) && bm)
      g_gpu.dev->CreatePixelShader(bm->GetBufferPointer(), bm->GetBufferSize(), nullptr, &g_gd.ps_mask);
    else log_line("look", std::string("glass mask: ") + (em ? static_cast<const char*>(em->GetBufferPointer()) : "?"));
    rel(bm); rel(em);
    if (SUCCEEDED(fn(HLSL_REFROST, std::strlen(HLSL_REFROST), "trucker_life_refrost", nullptr, nullptr, "ps_refrost", "ps_5_0", 0, 0, &bm, &em)) && bm)
      g_gpu.dev->CreatePixelShader(bm->GetBufferPointer(), bm->GetBufferSize(), nullptr, &g_gd.ps_refrost);
    else log_line("look", std::string("glass refrost: ") + (em ? static_cast<const char*>(em->GetBufferPointer()) : "?"));
    rel(bm); rel(em);
  }
  g_gd.ready = true; g_gd.failed = false;
  log_line("look", "glass on the material: compiled");
  return true;
}
void winwatch_release();
void glass_draw_release() {
  winwatch_release();
  rel(g_gd.ps_mask); rel(g_gd.ps_refrost); rel(g_gd.mrtv); rel(g_gd.msrv); rel(g_gd.mtex); rel(g_gd.grtv); rel(g_gd.gsrv); rel(g_gd.gtex);
  rel(g_gd.dnow_srv); rel(g_gd.dnow); rel(g_gd.game_depth); rel(g_gd.scene_rtv);
  rel(g_gd.ps); rel(g_gd.cb); rel(g_gd.lin); rel(g_gd.dual); rel(g_gd.behind_srv); rel(g_gd.behind); rel(g_gd.depth_srv); rel(g_gd.depth);
  g_gd.timer.release(); g_gd.ready = false;
}

// From the Draw wrappers, AFTER the game's own draw with a glass shader: the same draw again with ours.
// ---- which windows are open (the maintainer 2026-11-10 "geamurile se curata cand le deschizi? ... mergi pe 2": from the glass
// itself). Each glass draw's vertex constants hold its mesh's place against the camera (rows 0-2: model -> camera-relative
// world, the glass vertex shader's TEXCOORD1). Taken against the windshield's (the biggest glass, fixed in the cab), the
// place of a door window does not move with the camera or the head - it moves only when the window slides down.
// Step 1 (this): read back and log every glass piece's offset from the windshield when it changes, to see in game what a
// window opening does; step 2: the open fraction per window into the model (airing the cab, the seal wiping the glass).
struct WinWatch {
  static const int RING = 3, SLOTS = 24, BYTES = 48;
  ID3D11Buffer* stage[RING] = {};
  uint64_t key[RING][SLOTS] = {}; int count[RING] = {}; unsigned long frame[RING] = {}; bool pending[RING] = {};
  int cur = 0; unsigned long cur_frame = 0;
  struct Seen { uint64_t key = 0; float off[3] = {}; bool have = false; int logs = 0; };
  Seen seen[SLOTS];
  long lines = 0;
  uint64_t base_key = 0;
} g_ww;
void winwatch_release() { for (auto*& w : g_ww.stage) rel(w); }

void winwatch_read(ID3D11DeviceContext* c) {
  WinWatch& W = g_ww;
  for (int n = 1; n <= WinWatch::RING; ++n) {
    const int i = (W.cur + n) % WinWatch::RING;
    if (!W.pending[i]) continue;
    D3D11_MAPPED_SUBRESOURCE m{};
    if (c->Map(W.stage[i], 0, D3D11_MAP_READ, D3D11_MAP_FLAG_DO_NOT_WAIT, &m) != S_OK || !m.pData) continue;
    // the base: the biggest glass ever seen (most indices), the same piece every frame - a frame without it is skipped
    // (1.61 log: frames drew different sets of glass, the biggest of each frame changed and everything 'MOVED')
    for (int s = 0; s < W.count[i]; ++s) if ((W.key[i][s] >> 32) > (W.base_key >> 32)) W.base_key = W.key[i][s];
    const float* base = nullptr;
    for (int s = 0; s < W.count[i]; ++s) if (W.key[i][s] == W.base_key) base = reinterpret_cast<const float*>(static_cast<const char*>(m.pData) + s * WinWatch::BYTES);
    if (base) {
      for (int s = 0; s < W.count[i]; ++s) {
        const float* r = reinterpret_cast<const float*>(static_cast<const char*>(m.pData) + s * WinWatch::BYTES);
        // this piece's origin, in the windshield's own axes (rows 0-2 of the base: its rotation; .w: translations)
        const float d[3] = {r[3] - base[3], r[7] - base[7], r[11] - base[11]};
        float off[3];
        for (int a = 0; a < 3; ++a) off[a] = base[0 + a] * d[0] + base[4 + a] * d[1] + base[8 + a] * d[2];
        WinWatch::Seen* e = nullptr;
        for (auto& x : W.seen) if (x.key == W.key[i][s]) { e = &x; break; }
        if (!e) for (auto& x : W.seen) if (!x.key) { x.key = W.key[i][s]; e = &x; break; }
        if (!e) continue;
        const float mv = e->have ? std::fabs(off[0] - e->off[0]) + std::fabs(off[1] - e->off[1]) + std::fabs(off[2] - e->off[2]) : 1.0f;
        if (mv > 0.02f && e->logs < 40 && W.lines < 400) {
          ++e->logs; ++W.lines;
          char b[200];
          std::snprintf(b, sizeof b, "window watch: glass of %u indices (from %u) at %.3f %.3f %.3f from the windshield%s",
                        (unsigned)(W.key[i][s] >> 32), (unsigned)(W.key[i][s] & 0xffffffff), off[0], off[1], off[2], e->have ? " - MOVED" : "");
          log_line("look", b);
          std::memcpy(e->off, off, sizeof off); e->have = true;
        }
      }
    }
    c->Unmap(W.stage[i], 0);
    W.pending[i] = false;
  }
}
// at each glass draw into the scene: copy its vertex constants' rows 0-2 (48 bytes) for reading back
void winwatch_draw(ID3D11DeviceContext* c, UINT count, UINT start) {
  WinWatch& W = g_ww;
  if (!W.stage[0]) {
    D3D11_BUFFER_DESC d{}; d.ByteWidth = WinWatch::SLOTS * WinWatch::BYTES; d.Usage = D3D11_USAGE_STAGING; d.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    for (auto*& s : W.stage) if (FAILED(g_gpu.dev->CreateBuffer(&d, nullptr, &s))) return;
  }
  if (W.cur_frame != g_rframe) {                      // a new frame: close the last one's copies, read what is ready
    if (W.count[W.cur]) { W.pending[W.cur] = true; W.frame[W.cur] = W.cur_frame; }
    winwatch_read(c);
    W.cur = (W.cur + 1) % WinWatch::RING;
    W.pending[W.cur] = false; W.count[W.cur] = 0;
    W.cur_frame = g_rframe;
  }
  if (W.count[W.cur] >= WinWatch::SLOTS) return;
  ID3D11Buffer* b = nullptr; UINT first = 0, num = 0;
  ID3D11DeviceContext1* c1 = nullptr;
  c->QueryInterface(__uuidof(ID3D11DeviceContext1), reinterpret_cast<void**>(&c1));
  if (c1) { c1->VSGetConstantBuffers1(0, 1, &b, &first, &num); c1->Release(); } else c->VSGetConstantBuffers(0, 1, &b);
  if (!b) return;
  D3D11_BUFFER_DESC bd{}; b->GetDesc(&bd);
  const UINT left = first * 16;
  if (left + WinWatch::BYTES <= bd.ByteWidth) {
    D3D11_BOX box{left, 0, 0, left + WinWatch::BYTES, 1, 1};
    c->CopySubresourceRegion(W.stage[W.cur], 0, W.count[W.cur] * WinWatch::BYTES, 0, 0, b, 0, &box);
    W.key[W.cur][W.count[W.cur]] = ((uint64_t)count << 32) | start;
    ++W.count[W.cur];
  }
  b->Release();
}

template <class Redraw> void glass_redraw(ID3D11DeviceContext* c, Redraw redraw, UINT count = 1000, UINT start = 0) {
  if (t_inside || !g_on.load(std::memory_order_relaxed)) return;
  {                                                // diagnostics: the glass draws' sizes (index / vertex counts), once
    static std::vector<UINT> seen;
    if (seen.size() < 24 && std::find(seen.begin(), seen.end(), count) == seen.end()) { seen.push_back(count); log_line("look", "glass draw of " + std::to_string(count) + " indices"); }
  }
  {                                                // a dashboard screen is drawn with the glass shader too, its picture at t6 is a
    ID3D11ShaderResourceView* b = nullptr;         // texture the game renders into; a window's t6 is an ordinary texture
    c->PSGetShaderResources(6, 1, &b);
    D3D11_TEXTURE2D_DESC bd{};
    const bool screen = b && tex_desc(b, bd) && (bd.BindFlags & D3D11_BIND_RENDER_TARGET);
    static int told = 0;
    if (told < 12) { ++told; log_line("look", "glass draw of " + std::to_string(count) + " indices, its picture " + std::to_string(bd.Width) + "x" + std::to_string(bd.Height) + (screen ? " rendered by the game: a screen, left alone" : "")); }
    rel(b);
    if (screen) return;
  }
  Params pd;
  { std::lock_guard<std::mutex> lk(g_mu); pd = g_p; }
  if (count <= 12 && pd.glass_debug != 6) return;   // a single quad: the cover glass of the nav screen (it was frosted)
  Params p;
  { std::lock_guard<std::mutex> lk(g_mu); p = g_p; }
  const GlassOut gl = glass_out();
  const Feed fd = feed();
  if (!p.glass_on || !(gl.active || p.glass_debug || p.glass_show_ice >= 0 || p.glass_show_fog >= 0) || !fd.cam || !fd.interior) return;
  if (!g_gpu.dev || !glass_draw_make()) return;
  // only the main view's scene: the mirrors draw the same glass into their own, smaller targets (a copy from there,
  // remade every frame at another size, flickered - the maintainer 2026-11-10 "are uneori flickering")
  ID3D11RenderTargetView* rt = nullptr; ID3D11DepthStencilView* ds = nullptr;
  c->OMGetRenderTargets(1, &rt, &ds);
  D3D11_TEXTURE2D_DESC td{};
  const bool main = rt && tex_desc(rt, td) && td.Width == g_lights_w && td.Height == g_lights_h && td.Format == DXGI_FORMAT_R16G16B16A16_FLOAT;
  if (!main) { ++g_gstats.not_main; rel(rt); rel(ds); return; }
  winwatch_draw(c, count, start);                 // which windows are open (log only for now)
  {                                                // diagnostics: frames in a row without our glass, and why
    ++g_gstats.drawn;
    if (g_gstats.last_frame && g_rframe > g_gstats.last_frame + 1) g_gstats.frames_missed += (long)(g_rframe - g_gstats.last_frame - 1);
    g_gstats.last_frame = g_rframe;
    if (g_rframe - g_gstats.last_report >= 600) {
      g_gstats.last_report = g_rframe;
      log_line("look", "glass stats: frames without our glass " + std::to_string(g_gstats.frames_missed.load()) + ", glass draws outside the forward phase " +
                       std::to_string(g_gstats.off_forward.load()) + ", into another target " + std::to_string(g_gstats.not_main.load()) + ", drawn " + std::to_string(g_gstats.drawn.load()) +
                       ", caught with a stale target flag " + std::to_string(g_gstats.stale_flag.load()) + ", the runtime took our draw entries back " + std::to_string(g_missed_slot.load()) + " times");
    }
  }
  t_inside = true;
  if (g_gd.copied_frame != g_rframe) {
    if (!g_gd.behind || g_gd.bd.Width != td.Width || g_gd.bd.Height != td.Height || g_gd.bd.Format != td.Format) {
      rel(g_gd.behind_srv); rel(g_gd.behind);
      D3D11_TEXTURE2D_DESC d = td;
      d.MipLevels = 0; d.ArraySize = 1; d.SampleDesc.Count = 1; d.Usage = D3D11_USAGE_DEFAULT; d.CPUAccessFlags = 0;
      d.BindFlags = D3D11_BIND_SHADER_RESOURCE | D3D11_BIND_RENDER_TARGET; d.MiscFlags = D3D11_RESOURCE_MISC_GENERATE_MIPS;
      if (FAILED(g_gpu.dev->CreateTexture2D(&d, nullptr, &g_gd.behind)) || FAILED(g_gpu.dev->CreateShaderResourceView(g_gd.behind, nullptr, &g_gd.behind_srv))) rel(g_gd.behind);
      g_gd.bd = td;
    }
    ID3D11Resource* r = nullptr;
    rt->GetResource(&r);
    if (r && g_gd.behind) { c->CopySubresourceRegion(g_gd.behind, 0, 0, 0, 0, r, 0, nullptr); c->GenerateMips(g_gd.behind_srv); }
    rel(r);
    // the depth buffer too: a copy we can read (typeless twin of its format)
    ID3D11Resource* dr = nullptr;
    if (ds) ds->GetResource(&dr);
    ID3D11Texture2D* dt = nullptr;
    if (dr) { dr->QueryInterface(__uuidof(ID3D11Texture2D), reinterpret_cast<void**>(&dt)); rel(dr); }
    if (dt) {
      D3D11_TEXTURE2D_DESC x{}; dt->GetDesc(&x);
      DXGI_FORMAT tl = DXGI_FORMAT_UNKNOWN, sv = DXGI_FORMAT_UNKNOWN;
      switch (x.Format) {
        case DXGI_FORMAT_D32_FLOAT_S8X24_UINT: case DXGI_FORMAT_R32G8X24_TYPELESS: tl = DXGI_FORMAT_R32G8X24_TYPELESS; sv = DXGI_FORMAT_R32_FLOAT_X8X24_TYPELESS; break;
        case DXGI_FORMAT_D24_UNORM_S8_UINT: case DXGI_FORMAT_R24G8_TYPELESS: tl = DXGI_FORMAT_R24G8_TYPELESS; sv = DXGI_FORMAT_R24_UNORM_X8_TYPELESS; break;
        case DXGI_FORMAT_D32_FLOAT: case DXGI_FORMAT_R32_TYPELESS: tl = DXGI_FORMAT_R32_TYPELESS; sv = DXGI_FORMAT_R32_FLOAT; break;
        default: break;
      }
      static bool told = false;
      if (!told) { told = true; log_line("look", "glass: the depth buffer is format " + std::to_string((int)x.Format) + (tl != DXGI_FORMAT_UNKNOWN ? ", read through a copy" : ", not readable: gauges / screens not told from windows")); }
      if (tl != DXGI_FORMAT_UNKNOWN && x.SampleDesc.Count == 1) {
        if (!g_gd.depth || g_gd.dd.Width != x.Width || g_gd.dd.Height != x.Height || g_gd.dd.Format != x.Format) {
          rel(g_gd.depth_srv); rel(g_gd.depth);
          D3D11_TEXTURE2D_DESC d = x;
          d.Format = tl; d.BindFlags = D3D11_BIND_SHADER_RESOURCE; d.MiscFlags = 0; d.Usage = D3D11_USAGE_DEFAULT; d.CPUAccessFlags = 0; d.MipLevels = 1; d.ArraySize = 1;
          D3D11_SHADER_RESOURCE_VIEW_DESC vd{}; vd.Format = sv; vd.ViewDimension = D3D11_SRV_DIMENSION_TEXTURE2D; vd.Texture2D.MipLevels = 1;
          if (FAILED(g_gpu.dev->CreateTexture2D(&d, nullptr, &g_gd.depth)) || FAILED(g_gpu.dev->CreateShaderResourceView(g_gd.depth, &vd, &g_gd.depth_srv))) {
            rel(g_gd.depth); log_line("look", "glass: no copy of the depth buffer: the glass of gauges and screens is not told from windows");
          }
          rel(g_gd.dnow_srv); rel(g_gd.dnow);
          if (FAILED(g_gpu.dev->CreateTexture2D(&d, nullptr, &g_gd.dnow)) || FAILED(g_gpu.dev->CreateShaderResourceView(g_gd.dnow, &vd, &g_gd.dnow_srv))) rel(g_gd.dnow);
          g_gd.dd = x;
        }
        if (g_gd.depth) c->CopyResource(g_gd.depth, dt);
        if (p.glass_mirror_pass && g_gd.depth && g_gd.dnow && g_gd.ps_mask && g_gd.ps_refrost) {   // the mirrors pass: the mask of this frame
          D3D11_TEXTURE2D_DESC md{};
          if (g_gd.mtex) g_gd.mtex->GetDesc(&md);
          if (!g_gd.mtex || md.Width != td.Width || md.Height != td.Height) {
            rel(g_gd.mrtv); rel(g_gd.msrv); rel(g_gd.mtex); rel(g_gd.grtv); rel(g_gd.gsrv); rel(g_gd.gtex);
            D3D11_TEXTURE2D_DESC d{}; d.Width = td.Width; d.Height = td.Height; d.MipLevels = 1; d.ArraySize = 1; d.SampleDesc.Count = 1;
            d.Usage = D3D11_USAGE_DEFAULT; d.BindFlags = D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE;
            d.Format = DXGI_FORMAT_R16G16B16A16_FLOAT;
            bool ok = SUCCEEDED(g_gpu.dev->CreateTexture2D(&d, nullptr, &g_gd.mtex)) && SUCCEEDED(g_gpu.dev->CreateRenderTargetView(g_gd.mtex, nullptr, &g_gd.mrtv)) &&
                      SUCCEEDED(g_gpu.dev->CreateShaderResourceView(g_gd.mtex, nullptr, &g_gd.msrv));
            d.Format = DXGI_FORMAT_R32_FLOAT;
            ok = ok && SUCCEEDED(g_gpu.dev->CreateTexture2D(&d, nullptr, &g_gd.gtex)) && SUCCEEDED(g_gpu.dev->CreateRenderTargetView(g_gd.gtex, nullptr, &g_gd.grtv)) &&
                 SUCCEEDED(g_gpu.dev->CreateShaderResourceView(g_gd.gtex, nullptr, &g_gd.gsrv));
            if (!ok) { rel(g_gd.mrtv); rel(g_gd.msrv); rel(g_gd.mtex); rel(g_gd.grtv); rel(g_gd.gsrv); rel(g_gd.gtex); log_line("look", "glass: no mask for the mirrors"); }
          }
          if (g_gd.mrtv && g_gd.grtv) {
            const float none[4] = {0, 0, 0, 1}, zero[4] = {};
            c->ClearRenderTargetView(g_gd.mrtv, none); c->ClearRenderTargetView(g_gd.grtv, zero);
            rel(g_gd.game_depth); g_gd.game_depth = dt; dt->AddRef();
            rel(g_gd.scene_rtv); g_gd.scene_rtv = rt; rt->AddRef();
            g_gd.mask_frame = g_rframe;
          }
        }
      }
      rel(dt);
    }
    g_gd.copied_frame = g_rframe;
  }
  rel(rt); rel(ds);
  const float W = (float)(g_gd.bd.Width ? g_gd.bd.Width : 1), H = (float)(g_gd.bd.Height ? g_gd.bd.Height : 1);
  const bool force = p.glass_debug == 3;           // debug: full ice, whatever the model says
  float cam_right = 0;                             // the camera's offset to the right of the truck's middle line
  if (fd.cam && fd.truck) {
    const double a = fd.heading * 6.283185307;
    cam_right = (float)((fd.pos[0] - fd.truck_pos[0]) * std::cos(a) - (fd.pos[2] - fd.truck_pos[2]) * std::sin(a));
  }
  float k[24] = {force ? 0.0f : (p.glass_show_fog >= 0 ? p.glass_show_fog : gl.fog_ws), force ? 1.0f : (p.glass_show_ice >= 0 ? p.glass_show_ice : gl.ice_ws), (float)(force ? 0 : p.glass_debug), p.glass_reach, W, H, 1 / W, 1 / H, fd.interior ? 1.0f : 0.0f, (float)now_s(), gl.seed, (p.glass_show_fog >= 0 ? p.glass_show_fog : gl.fog_side), g_fi.es_ray[0], g_fi.es_ray[1], g_fi.es_ray[2], g_fi.es_ray[3],
                (float)std::cos(fd.heading * 6.283185307), (float)-std::sin(fd.heading * 6.283185307), cam_right, (force ? 1.0f : (p.glass_show_ice >= 0 ? p.glass_show_ice : gl.ice_side)), gl.t_ws, gl.t_sd, gl.heat, (float)count};
  D3D11_MAPPED_SUBRESOURCE m{};
  if (SUCCEEDED(c->Map(g_gd.cb, 0, D3D11_MAP_WRITE_DISCARD, 0, &m)) && m.pData) { std::memcpy(m.pData, k, sizeof k); c->Unmap(g_gd.cb, 0); }
  // swap in ours, keep everything else of the game's draw, then put the game's back
  ID3D11PixelShader* game_ps = nullptr; ID3D11ClassInstance* ci[256]; UINT nci = 256;
  c->PSGetShader(&game_ps, ci, &nci);
  ID3D11Buffer* old_cb = nullptr; ID3D11ShaderResourceView* old_srv[2] = {}; ID3D11SamplerState* old_s = nullptr;
  c->PSGetConstantBuffers(1, 1, &old_cb); c->PSGetShaderResources(8, 2, old_srv); c->PSGetSamplers(2, 1, &old_s);
  if (g_gd.draws == 0) g_gd.timer.collect(c);
  c->PSSetShader(g_gd.ps, nullptr, 0);
  c->PSSetConstantBuffers(1, 1, &g_gd.cb);
  ID3D11DeviceContext1* c1 = nullptr;
  c->QueryInterface(__uuidof(ID3D11DeviceContext1), reinterpret_cast<void**>(&c1));
  ID3D11Buffer* vs_cb = nullptr; UINT vs_first = 0, vs_num = 0;
  ID3D11Buffer* old_b2 = nullptr; UINT b2_first = 0, b2_num = 0;
  if (c1) { c1->VSGetConstantBuffers1(0, 1, &vs_cb, &vs_first, &vs_num); c1->PSGetConstantBuffers1(2, 1, &old_b2, &b2_first, &b2_num); }
  else { c->VSGetConstantBuffers(0, 1, &vs_cb); c->PSGetConstantBuffers(2, 1, &old_b2); }
  if (c1 && vs_num) c1->PSSetConstantBuffers1(2, 1, &vs_cb, &vs_first, &vs_num); else c->PSSetConstantBuffers(2, 1, &vs_cb);
  ID3D11ShaderResourceView* ours[2] = {g_gd.behind_srv, g_gd.depth_srv};
  c->PSSetShaderResources(8, 2, ours);
  c->PSSetSamplers(2, 1, &g_gd.lin);
  // the blend: 1.62 draws its glass with dual-source blend already (kept as it is); 1.61's light pass is added, so
  // ours goes on with its own dual-source state and the game's comes back after
  ID3D11BlendState* game_bs = nullptr; FLOAT game_bf[4] = {}; UINT game_mask = 0;
  c->OMGetBlendState(&game_bs, game_bf, &game_mask);
  D3D11_BLEND_DESC gbd{};
  if (game_bs) game_bs->GetDesc(&gbd);
  const bool own_blend = gbd.RenderTarget[0].DestBlend != D3D11_BLEND_SRC1_COLOR;
  if (own_blend) c->OMSetBlendState(g_gd.dual, nullptr, 0xffffffff);
  redraw();
  if (g_gd.mask_frame == g_rframe) {               // the same draw into our mask (no blend: the last glass of a pixel wins)
    ID3D11RenderTargetView* grt = nullptr; ID3D11DepthStencilView* gds = nullptr;
    c->OMGetRenderTargets(1, &grt, &gds);
    ID3D11RenderTargetView* mr[2] = {g_gd.mrtv, g_gd.grtv};
    c->OMSetBlendState(nullptr, nullptr, 0xffffffff);
    c->OMSetRenderTargets(2, mr, gds);
    c->PSSetShader(g_gd.ps_mask, nullptr, 0);
    redraw();
    c->OMSetRenderTargets(1, &grt, gds);
    rel(grt); rel(gds);
  }
  if (own_blend || g_gd.mask_frame == g_rframe) c->OMSetBlendState(game_bs, game_bf, game_mask);
  rel(game_bs);
  c->PSSetShader(game_ps, nci ? ci : nullptr, nci);
  c->PSSetConstantBuffers(1, 1, &old_cb); c->PSSetShaderResources(8, 2, old_srv); c->PSSetSamplers(2, 1, &old_s);
  if (c1 && b2_num) c1->PSSetConstantBuffers1(2, 1, &old_b2, &b2_first, &b2_num); else c->PSSetConstantBuffers(2, 1, &old_b2);
  rel(vs_cb); rel(old_b2); if (c1) c1->Release();
  rel(game_ps); for (UINT i = 0; i < nci; ++i) rel(ci[i]); rel(old_cb); rel(old_srv[0]); rel(old_srv[1]); rel(old_s);
  if (++g_gd.draws <= 3) log_line("look", "glass: drawn on the game's glass (#" + std::to_string(g_gd.draws) + ")");
  t_inside = false;
}

// end of the forward phase (the game turns to its downsample): the frost again over what was drawn after the glass and
// behind it - the outside mirrors (drawn after the glass, they showed clear through a frozen window)
void glass_refrost(ID3D11DeviceContext* c, const char* where) {
  if (g_gd.mask_frame != g_rframe || !g_gd.ps_refrost || !g_gd.game_depth || !g_gd.dnow || !g_gd.depth || !g_gd.scene_rtv) return;
  if (!g_gpu.ready || !g_gpu.vs || !g_more.cbf) return;
  g_gd.mask_frame = ~0ul;
  c->CopyResource(g_gd.dnow, g_gd.game_depth);
  Saved s;
  save_state(c, s);
  bind_fullscreen(c);
  c->PSSetConstantBuffers(1, 1, &g_gd.cb);
  ID3D11ShaderResourceView* in[4] = {g_gd.msrv, g_gd.gsrv, g_gd.depth_srv, g_gd.dnow_srv};
  c->PSSetShaderResources(0, 4, in);
  c->PSSetShader(g_gd.ps_refrost, nullptr, 0);
  FLOAT bf[4] = {};
  c->OMSetBlendState(g_gd.dual, bf, 0xffffffff);
  c->OMSetRenderTargets(1, &g_gd.scene_rtv, nullptr);
  viewport(c, g_gd.bd.Width, g_gd.bd.Height);
  c->Draw(3, 0);
  unbind_srv(c);
  restore_state(c, s);
  if (++g_gd.refrosts <= 2) log_line("look", "glass: the frost put back over what was drawn behind the glass after it (the mirrors), #" + std::to_string(g_gd.refrosts) + ", " + where);
}
