// 0.8.85: the engine smoke's colour, live (the maintainer 2026-10-28: "after X engine damage it starts smoking", "different
// smoke colours", in-house). The smoke itself is a native particle hookup on the exhaust (our mod part "Engine smoke":
// unit/hookup/smoke_new.sii -> our sprite model /model/particle/tl_smoke.pmd, whose one look samples OUR texture
// /model/particle/tl_pipe - W x H, a size nothing else in the game uses). The game draws the puffs; the texture decides
// how they look. Here, the same technique as the cab phone's screen (screen_stream.hpp, 0.8.74): the game keeps its own
// texture, ours is a separate dynamic one, and whenever the engine binds the game's sprite texture to a pixel shader,
// ours goes in its place. Ours holds one soft puff (a fixed alpha mask) tinted with the colour and opacity asked for:
// alpha 0 = no smoke at all, white = coolant, blue-grey = oil, charcoal = fuel; the app's fault model decides, the
// probe only paints. Changes fade over a few frames. Commands (probe_plugin.cpp "SMOKE ..."):
//   SMOKE set r=<0..1> g= b= a=     the colour and opacity wanted
//   SMOKE preset white|blue|black|off   the three looks at a default opacity, or nothing
//   SMOKE on | off                  the swap itself (off = the game's own texture = the shipped one, transparent)
//   SMOKE status                    one log line
// Included by screen_stream.hpp (inside probe_plugin.cpp's anonymous namespace, after log_line).
#ifdef _WIN32
namespace smoke {

constexpr UINT W = 260, H = 260;             // the shipped texture's size (its marker: unique in the game)
std::atomic<bool> g_on{true};
std::mutex g_mu;                             // g_target
float g_target[4] = {0.55f, 0.55f, 0.57f, 0.0f};   // rgb, alpha wanted (network thread writes, render thread reads)
float g_cur[4] = {0.55f, 0.55f, 0.57f, 0.0f};      // what the texture holds now (render thread only)
std::atomic<bool> g_dirty{true};
std::atomic<ID3D11Resource*> g_game{nullptr};               // the game's sprite texture (one reference)
std::atomic<ID3D11ShaderResourceView*> g_ours{nullptr};     // our live texture's view (one reference)
ID3D11Texture2D* g_tex = nullptr;            // our dynamic texture (one reference; render thread + release)
std::atomic<int> g_gen{0};
std::atomic<long> g_binds{0}, g_writes{0};
std::vector<uint8_t> g_mask;                 // the puff: W x H alpha, made once

// A soft, slightly irregular puff: a radial falloff with a little hashed noise at the rim (the particle shader draws it
// as a camera-facing sprite that grows and fades by the hookup's own values).
void make_mask() {
  g_mask.assign((size_t)W * H, 0);
  const float cx = (W - 1) * 0.5f, cy = (H - 1) * 0.5f, r0 = (std::min)(cx, cy);
  for (UINT y = 0; y < H; ++y)
    for (UINT x = 0; x < W; ++x) {
      const float dx = (x - cx) / r0, dy = (y - cy) / r0;
      const float d = std::sqrt(dx * dx + dy * dy);
      uint32_t h = (x * 73856093u) ^ (y * 19349663u);        // a fixed hash: the same puff every time, no flicker
      h ^= h >> 13; h *= 0x5bd1e995u; h ^= h >> 15;
      const float noise = ((h & 0xffff) / 65535.0f - 0.5f) * 0.18f;
      float a = 1.0f - (d + noise);                           // 1 at the centre, 0 at the rim
      a = a <= 0 ? 0 : a >= 1 ? 1 : a;
      a = a * a * (3 - 2 * a);                                // smooth
      g_mask[(size_t)y * W + x] = (uint8_t)(a * 255.0f + 0.5f);
    }
}

// From the device's CreateTexture2D wrapper (screen_stream.hpp), after the game made its texture of our size: ours next
// to it, dynamic, in the format the game asked for (sRGB or not), so the engine's view of ours samples the same way.
bool adopt(ID3D11Device* dev, const D3D11_TEXTURE2D_DESC* d, ID3D11Texture2D* game,
           HRESULT(STDMETHODCALLTYPE* orig_tex)(ID3D11Device*, const D3D11_TEXTURE2D_DESC*, const D3D11_SUBRESOURCE_DATA*, ID3D11Texture2D**),
           HRESULT(STDMETHODCALLTYPE* orig_srv)(ID3D11Device*, ID3D11Resource*, const D3D11_SHADER_RESOURCE_VIEW_DESC*, ID3D11ShaderResourceView**)) {
  const bool srgb = d->Format == DXGI_FORMAT_R8G8B8A8_UNORM_SRGB || d->Format == DXGI_FORMAT_BC3_UNORM_SRGB ||
                    d->Format == DXGI_FORMAT_BC1_UNORM_SRGB || d->Format == DXGI_FORMAT_BC7_UNORM_SRGB || d->Format == DXGI_FORMAT_B8G8R8A8_UNORM_SRGB;
  D3D11_TEXTURE2D_DESC m{};
  m.Width = W; m.Height = H; m.MipLevels = 1; m.ArraySize = 1;
  m.Format = srgb ? DXGI_FORMAT_R8G8B8A8_UNORM_SRGB : DXGI_FORMAT_R8G8B8A8_UNORM;
  m.SampleDesc.Count = 1; m.Usage = D3D11_USAGE_DYNAMIC; m.BindFlags = D3D11_BIND_SHADER_RESOURCE; m.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
  ID3D11Texture2D* ours = nullptr;
  ID3D11ShaderResourceView* view = nullptr;
  if (FAILED(orig_tex(dev, &m, nullptr, &ours)) || !ours ||
      FAILED((orig_srv ? orig_srv(dev, ours, nullptr, &view) : dev->CreateShaderResourceView(ours, nullptr, &view))) || !view) {
    if (ours) ours->Release();
    log_line("smoke", "our live smoke texture could not be made: the game's own (transparent) stays");
    return false;
  }
  if (g_mask.empty()) make_mask();
  game->AddRef();
  if (ID3D11Resource* old = g_game.exchange(game)) old->Release();
  if (ID3D11ShaderResourceView* old = g_ours.exchange(view)) old->Release();
  {
    std::lock_guard<std::mutex> lk(g_mu);
    if (g_tex) g_tex->Release();
    g_tex = ours;
  }
  g_dirty = true;
  const int gen = ++g_gen;
  log_line("smoke", "the smoke sprite texture (#" + std::to_string(gen) + ", " + std::to_string(W) + "x" + std::to_string(H) +
                    ", format " + std::to_string((int)d->Format) + (srgb ? " sRGB" : "") + ", mips " + std::to_string(d->MipLevels) +
                    "): ours goes in its place at draw time");
  return true;
}

// On the context that is about to bind it: the texture's pixels, moved a step towards what is wanted.
void write(ID3D11DeviceContext* c) {
  float want[4];
  { std::lock_guard<std::mutex> lk(g_mu); std::memcpy(want, g_target, sizeof want); }
  bool moving = false;
  for (int i = 0; i < 4; ++i) {
    const float d = want[i] - g_cur[i];
    if (std::fabs(d) > 0.002f) { g_cur[i] += d * 0.15f; moving = true; } else g_cur[i] = want[i];
  }
  if (!moving && !g_dirty.exchange(false)) return;
  ID3D11Texture2D* tex = nullptr;
  { std::lock_guard<std::mutex> lk(g_mu); tex = g_tex; if (tex) tex->AddRef(); }
  if (!tex) return;
  D3D11_MAPPED_SUBRESOURCE m{};
  if (SUCCEEDED(c->Map(tex, 0, D3D11_MAP_WRITE_DISCARD, 0, &m)) && m.pData) {
    const uint8_t r = (uint8_t)(g_cur[0] * 255.0f + 0.5f), g = (uint8_t)(g_cur[1] * 255.0f + 0.5f), b = (uint8_t)(g_cur[2] * 255.0f + 0.5f);
    const float a = g_cur[3] < 0 ? 0 : g_cur[3] > 1 ? 1 : g_cur[3];
    for (UINT y = 0; y < H; ++y) {
      uint8_t* row = static_cast<uint8_t*>(m.pData) + (size_t)y * m.RowPitch;
      const uint8_t* mask = g_mask.data() + (size_t)y * W;
      for (UINT x = 0; x < W; ++x) {
        row[x * 4] = r; row[x * 4 + 1] = g; row[x * 4 + 2] = b;
        row[x * 4 + 3] = (uint8_t)(mask[x] * a + 0.5f);
      }
    }
    c->Unmap(tex, 0);
    ++g_writes;
  }
  tex->Release();
}

void set_target(float r, float g, float b, float a) {
  std::lock_guard<std::mutex> lk(g_mu);
  g_target[0] = r; g_target[1] = g; g_target[2] = b; g_target[3] = a;
  g_dirty = true;
}

void handle(const std::string& a) {
  std::istringstream in(a);
  std::string cmd;
  in >> cmd;
  if (cmd == "on") { g_on = true; log_line("smoke", "on: the swap is live"); return; }
  if (cmd == "off") { g_on = false; log_line("smoke", "off: the game's own (transparent) sprite"); return; }
  if (cmd == "preset") {
    std::string p; in >> p;
    if (p == "white") set_target(0.92f, 0.92f, 0.90f, 0.45f);
    else if (p == "blue") set_target(0.55f, 0.62f, 0.78f, 0.35f);
    else if (p == "black") set_target(0.10f, 0.10f, 0.10f, 0.55f);
    else if (p == "off") set_target(0.55f, 0.55f, 0.57f, 0.0f);
    else { log_line("smoke", "preset? white | blue | black | off"); return; }
    log_line("smoke", "preset " + p);
    return;
  }
  if (cmd == "set") {
    float t[4];
    { std::lock_guard<std::mutex> lk(g_mu); std::memcpy(t, g_target, sizeof t); }
    std::string kv;
    while (in >> kv) {
      const auto eq = kv.find('=');
      if (eq == std::string::npos) continue;
      const std::string k = kv.substr(0, eq);
      float v = 0;
      try { v = std::stof(kv.substr(eq + 1)); } catch (...) { continue; }
      v = v < 0 ? 0 : v > 1 ? 1 : v;
      if (k == "r") t[0] = v; else if (k == "g") t[1] = v; else if (k == "b") t[2] = v; else if (k == "a") t[3] = v;
    }
    set_target(t[0], t[1], t[2], t[3]);
    return;
  }
  if (cmd == "status") {
    char buf[200];
    float t[4];
    { std::lock_guard<std::mutex> lk(g_mu); std::memcpy(t, g_target, sizeof t); }
    std::snprintf(buf, sizeof buf, "status: %s, texture #%d %s, binds %ld, writes %ld, wanted %.2f %.2f %.2f a %.2f, now a %.2f",
                  g_on.load() ? "on" : "off", g_gen.load(), g_game.load() ? "seen" : "not seen yet", g_binds.load(), g_writes.load(),
                  t[0], t[1], t[2], t[3], g_cur[3]);
    log_line("smoke", buf);
    return;
  }
  log_line("smoke", "? " + a);
}

void release() {
  if (ID3D11Resource* r = g_game.exchange(nullptr)) r->Release();
  if (ID3D11ShaderResourceView* v = g_ours.exchange(nullptr)) v->Release();
  std::lock_guard<std::mutex> lk(g_mu);
  if (g_tex) { g_tex->Release(); g_tex = nullptr; }
}

}  // namespace smoke
#endif
