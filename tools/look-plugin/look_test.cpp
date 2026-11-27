// look_passes.hpp on a real D3D11 device (WARP). The "game": a lights pass (2 RGBA16F targets + depth) with attributes_0 at
// t12, then it turns to the next target. The scene in attributes_0.w: a floor, a wall standing on it, the sky (0).
// Our pass must darken the floor at the wall's foot, leave the open floor and the sky alone, never touch alpha, keep the
// left half clean with split=1, put back every state it touched and stay away while off.
// Build + run: C:\ade\probe-build\build_ao_test.bat -> AO-TEST-OK
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <d3d11.h>
#include <d3d11_1.h>
#include <d3dcompiler.h>
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <ctime>
#include <fstream>
#include <mutex>
#include <sstream>
#include <string>
#include <vector>

namespace {
void log_line(const char* tag, const std::string& msg) { std::printf("[%s] %s\n", tag, msg.c_str()); }
#include "look_passes.hpp"
}  // namespace

static int g_fail = 0;
static void check(bool ok, const char* what) {
  std::printf("%s %s\n", ok ? "ok  " : "FAIL", what);
  if (!ok) ++g_fail;
}
static const UINT W = 480, H = 270;
static const float TANY = 0.45f, TANX = TANY * W / H;

static float scene_depth(UINT x, UINT y) {
  const float nx = ((x + 0.5f) / W) * 2 - 1, ny = 1 - ((y + 0.5f) / H) * 2;
  const float rx = nx * TANX, ry = ny * TANY;
  float z = 0;                                       // the sky
  if (ry < -0.01f) z = -2.0f / ry;                   // the floor, 2 m under the camera
  const float wall = 8.0f;                           // a wall at z = 8, x from -3 to 3, 3 m high above the floor
  const float wx = rx * wall, wy = ry * wall;
  if (wx > -3 && wx < 3 && wy > -2 && wy < 1 && (z == 0 || z > wall)) z = wall;
  return z;
}

int main() {
  std::setvbuf(stdout, nullptr, _IONBF, 0);
  ID3D11Device* dev = nullptr;
  ID3D11DeviceContext* ctx = nullptr;
  D3D_FEATURE_LEVEL want[] = {D3D_FEATURE_LEVEL_11_1, D3D_FEATURE_LEVEL_11_0};
  if (FAILED(D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_WARP, nullptr, 0, want, 2, D3D11_SDK_VERSION, &dev, nullptr, &ctx))) { std::puts("no WARP"); return 2; }
  auto tex = [&](DXGI_FORMAT f, UINT bind, const void* data, UINT pitch) {
    D3D11_TEXTURE2D_DESC d{W, H, 1, 1, f, {1, 0}, D3D11_USAGE_DEFAULT, bind, 0, 0};
    D3D11_SUBRESOURCE_DATA s{data, pitch, 0};
    ID3D11Texture2D* t = nullptr;
    dev->CreateTexture2D(&d, data ? &s : nullptr, &t);
    return t;
  };
  std::vector<float> a0(W * H * 4, 0.0f);
  for (UINT y = 0; y < H; ++y)
    for (UINT x = 0; x < W; ++x) a0[(y * W + x) * 4 + 3] = scene_depth(x, y);
  // the test's attributes_0 is RGBA32F to fill: the game's RGBA16F is what the pass demands, so it is converted by a draw-free copy
  std::vector<uint16_t> a16(W * H * 4, 0);
  auto to_half = [](float f) -> uint16_t {
    if (f <= 0) return 0;
    int e; float m = std::frexp(f, &e);              // f = m * 2^e, m in [0.5, 1)
    int he = e - 1 + 15; int hm = (int)((m * 2 - 1) * 1024 + 0.5f);
    if (hm == 1024) { hm = 0; ++he; }
    return (uint16_t)((he << 10) | hm);
  };
  for (size_t i = 0; i < a0.size(); ++i) a16[i] = to_half(a0[i]);
  ID3D11Texture2D* attr = tex(DXGI_FORMAT_R16G16B16A16_FLOAT, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE, a16.data(), W * 8);
  ID3D11RenderTargetView* rv_attr = nullptr;
  dev->CreateRenderTargetView(attr, nullptr, &rv_attr);
  ID3D11ShaderResourceView* sv_attr = nullptr;
  dev->CreateShaderResourceView(attr, nullptr, &sv_attr);
  ID3D11Texture2D* diff = tex(DXGI_FORMAT_R16G16B16A16_FLOAT, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE, nullptr, 0);
  ID3D11Texture2D* spec = tex(DXGI_FORMAT_R16G16B16A16_FLOAT, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE, nullptr, 0);
  ID3D11Texture2D* next = tex(DXGI_FORMAT_R16G16B16A16_FLOAT, D3D11_BIND_RENDER_TARGET, nullptr, 0);
  ID3D11RenderTargetView *rv_diff = nullptr, *rv_spec = nullptr, *rv_next = nullptr;
  dev->CreateRenderTargetView(diff, nullptr, &rv_diff);
  dev->CreateRenderTargetView(spec, nullptr, &rv_spec);
  dev->CreateRenderTargetView(next, nullptr, &rv_next);
  ID3D11Texture2D* depth = nullptr;
  { D3D11_TEXTURE2D_DESC d{W, H, 1, 1, DXGI_FORMAT_D32_FLOAT_S8X24_UINT, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_DEPTH_STENCIL, 0, 0}; dev->CreateTexture2D(&d, nullptr, &depth); }
  ID3D11DepthStencilView* dsv = nullptr;
  dev->CreateDepthStencilView(depth, nullptr, &dsv);
  ID3D11Texture2D* read = nullptr;
  { D3D11_TEXTURE2D_DESC d{W, H, 1, 1, DXGI_FORMAT_R16G16B16A16_FLOAT, {1, 0}, D3D11_USAGE_STAGING, 0, D3D11_CPU_ACCESS_READ, 0}; dev->CreateTexture2D(&d, nullptr, &read); }

  auto half_f = [](uint16_t h) -> float {
    const int e = (h >> 10) & 31, m = h & 1023;
    if (e == 0) return m / 16777216.0f;
    return std::ldexp(1.0f + m / 1024.0f, e - 15);
  };
  auto pixel = [&](UINT x, UINT y, int ch) {
    ctx->CopyResource(read, diff);
    D3D11_MAPPED_SUBRESOURCE m{};
    ctx->Map(read, 0, D3D11_MAP_READ, 0, &m);
    const uint16_t v = reinterpret_cast<const uint16_t*>(static_cast<const char*>(m.pData) + m.RowPitch * y)[x * 4 + ch];
    ctx->Unmap(read, 0);
    return half_f(v);
  };
  ID3D11ShaderResourceView* nullptr_srv[1] = {};
  float clear[4] = {1, 1, 1, 0.25f};
  auto game_frame = [&] {
    ctx->ClearRenderTargetView(rv_diff, clear);
    ID3D11RenderTargetView* gbuf[4] = {rv_attr, rv_spec, rv_next, nullptr};
    ao::on_rt(ctx, 4, gbuf, dsv);                    // the G-buffer: attributes_0 is its first target
    ID3D11RenderTargetView* two[2] = {rv_diff, rv_spec};
    ao::on_rt(ctx, 2, two, dsv);                     // what the wrapper does, before the real call
    ctx->OMSetRenderTargets(2, two, dsv);
    ctx->PSSetShaderResources(12, 1, nullptr_srv);   // the game has unbound it by the time the lights pass ends
    ao::on_rt(ctx, 1, &rv_next, dsv);                // the lights pass ends: our passes run here
    ctx->OMSetRenderTargets(1, &rv_next, dsv);
  };
  ao::set_device(dev);

  // off: nothing
  game_frame();
  check(ao::g_runs.load() == 0 && !ao::g_gpu.ready, "off: it never ran");
  check(pixel(240, 260, 0) == 1.0f, "off: diffuse_lighting untouched");

  // find the pixel rows for the checks: the wall's foot and open floor far in front of it
  const UINT cx = W / 2;
  UINT foot = 0;
  for (UINT y = 0; y < H; ++y) if (scene_depth(cx, y) == 8.0f) foot = y;
  check(foot > 0 && foot < H - 40, "the scene has a wall with a floor under it");
  const UINT foot_y = foot + 3;                      // the floor, just in front of the wall
  const UINT open_y = H - 12;                        // the floor, near the camera, nothing around
  const UINT wall_side_x = 8;                        // far left of the wall: floor or sky, never the wall

  // state check: the game's state before our run comes back after it
  ao::handle("on");
  ao::handle("set split=0");
  D3D11_VIEWPORT gv{0, 0, (float)W, (float)H, 0, 1};
  ctx->RSSetViewports(1, &gv);
  ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_POINTLIST);
  ID3D11ShaderResourceView* junk = sv_attr;
  ctx->PSSetShaderResources(3, 1, &junk);
  game_frame();
  check(ao::g_runs.load() == 1, "on: it ran once, when the lights pass ended");
  check(ao::g_gpu.ready, "our HLSL compiled");
  check(ao::g_gpu.w == W && ao::g_gpu.h == H, "the size comes from the lights' target");
  D3D11_PRIMITIVE_TOPOLOGY tp{};
  ctx->IAGetPrimitiveTopology(&tp);
  check(tp == D3D11_PRIMITIVE_TOPOLOGY_POINTLIST, "the topology is back");
  ID3D11ShaderResourceView* s3 = nullptr; ID3D11ShaderResourceView* s12 = nullptr;
  ctx->PSGetShaderResources(3, 1, &s3); ctx->PSGetShaderResources(12, 1, &s12);
  check(s3 == sv_attr && s12 == nullptr, "the game's textures are back as they were (t3, t12)");
  if (s3) s3->Release();
  if (s12) s12->Release();
  ID3D11BlendState* bs = nullptr; FLOAT bf[4]; UINT mask = 0;
  ctx->OMGetBlendState(&bs, bf, &mask);
  check(bs == nullptr, "the game's blend state is back");
  if (bs) bs->Release();

  const float at_foot = pixel(cx, foot_y, 0), at_open = pixel(cx, open_y, 0), sky = pixel(cx, 2, 0), alpha = pixel(cx, foot_y, 3);
  std::printf("     floor at the wall's foot %.3f, open floor %.3f, sky %.3f, alpha %.3f\n", at_foot, at_open, sky, alpha);
  check(at_foot < 0.85f, "the floor at the wall's foot is darker");
  check(at_open > 0.97f, "the open floor is not darkened (no self-occlusion)");
  check(sky == 1.0f, "the sky is not touched");
  check(alpha == 0.25f, "alpha (the game reads diffuse_lighting.w) is not touched");

  // split: the left half clean
  ao::handle("set split=1");
  UINT left_foot_x = 0;
  for (UINT x = 0; x < cx; ++x) if (scene_depth(x, foot) == 8.0f) { left_foot_x = x; break; }
  game_frame();
  check(left_foot_x > 0 && pixel(left_foot_x + 4, foot_y, 0) == 1.0f, "split: the left half has no AO");
  check(pixel(W - left_foot_x - 5, foot_y, 0) < 0.85f, "split: the right half has it");
  ao::handle("set split=0");
  (void)wall_side_x;

  // the grade: an sRGB8 target of the frame's size with a shader view, drawn after the lights; the back buffer has no view
  ID3D11Texture2D* ldr = tex(DXGI_FORMAT_R8G8B8A8_UNORM_SRGB, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE, nullptr, 0);
  ID3D11RenderTargetView* rv_ldr = nullptr;
  dev->CreateRenderTargetView(ldr, nullptr, &rv_ldr);
  ID3D11Texture2D* read8 = nullptr;
  { D3D11_TEXTURE2D_DESC d{W, H, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM_SRGB, {1, 0}, D3D11_USAGE_STAGING, 0, D3D11_CPU_ACCESS_READ, 0}; dev->CreateTexture2D(&d, nullptr, &read8); }
  auto ldr_px = [&](UINT x, UINT y, int ch) {
    ctx->CopyResource(read8, ldr);
    D3D11_MAPPED_SUBRESOURCE m{};
    ctx->Map(read8, 0, D3D11_MAP_READ, 0, &m);
    const int v = static_cast<const unsigned char*>(m.pData)[m.RowPitch * y + x * 4 + ch];
    ctx->Unmap(read8, 0);
    return v;
  };
  auto tonemap = [&](float r, float g, float b) {
    const float col[4] = {r, g, b, 1};
    ctx->ClearRenderTargetView(rv_ldr, col);         // linear values: the view encodes them
    ao::on_rt(ctx, 1, &rv_ldr, nullptr);
    ctx->OMSetRenderTargets(1, &rv_ldr, nullptr);
    ao::on_rt(ctx, 1, &rv_next, dsv);                // the game turns to the resize: the grade runs here
    ctx->OMSetRenderTargets(1, &rv_next, dsv);
  };
  ao::handle("set ao=0 grade=1 black=0 contrast=0 saturation=1 vibrance=0 warmth=0");
  tonemap(0.2f, 0.2f, 0.2f);
  const int same = ldr_px(40, 40, 0);
  check(ao::g_grade_runs.load() == 1, "the grade ran once, after the tonemap's draw");
  check(same >= 123 && same <= 125, "neutral dials leave the picture as it was (0.2 linear = 124)");
  ao::handle("set contrast=0.6");
  tonemap(0.05f, 0.05f, 0.05f);
  const int dark = ldr_px(40, 40, 0);
  tonemap(0.6f, 0.6f, 0.6f);
  const int bright = ldr_px(40, 40, 0);
  std::printf("     contrast: 0.05 linear (63 unchanged) -> %d, 0.6 linear (203 unchanged) -> %d\n", dark, bright);
  check(dark < 63 && bright > 203, "contrast: the shadows go down, the lights go up");
  ao::handle("set contrast=0 saturation=1.5");
  tonemap(0.6f, 0.3f, 0.3f);
  check(ldr_px(40, 40, 0) > 203 && ldr_px(40, 40, 1) < 149, "saturation: a muted red gets redder");
  ao::handle("set split=1");
  tonemap(0.6f, 0.3f, 0.3f);
  check(ldr_px(40, 40, 0) == 203 && ldr_px(W - 40, 40, 0) > 203, "split: left as the game drew it, right ours");
  ao::handle("set split=0 ao=1 grade=0");
  const long gr = ao::g_grade_runs.load();
  tonemap(0.2f, 0.2f, 0.2f);
  check(ao::g_grade_runs.load() == gr, "grade=0: it stays away");
  ao::handle("set grade=1");

  // the GPU's clock: results come back without waiting
  for (int i = 0; i < 12; ++i) { game_frame(); ctx->Flush(); Sleep(30); }
  ao::handle("status");
  check(ao::g_gpu.timer.samples > 0, "the GPU timer gives a result");

  // ---- 0.2: the game's constants (sun + camera), the atmosphere into the HDR scene, the white-out, the flash detector
  {
    float sun[260] = {};                             // def.apply.light.sun.*: direction light travels @0, plane @16, ambient @96, colour @112, es_ray @896
    const float dl = std::sqrt(0.6f * 0.6f + 0.8f * 0.8f);
    sun[0] = 0; sun[1] = 0.6f / dl; sun[2] = -0.8f / dl;
    sun[4] = 0; sun[5] = -1; sun[6] = 0; sun[7] = 2;
    sun[24] = 2; sun[25] = 2.5f; sun[26] = 3; sun[28] = 10; sun[29] = 9; sun[30] = 8;
    sun[224] = TANX; sun[225] = -TANY; sun[226] = -2 * TANX; sun[227] = 2 * TANY;
    float comp[36] = {};                             // def.compose.lighting.crefl: es_ray @48, envmap rows @64
    comp[12] = TANX; comp[13] = -TANY; comp[14] = -2 * TANX; comp[15] = 2 * TANY;
    comp[16] = 1; comp[21] = 1; comp[26] = 1;
    auto cbuf = [&](const float* f, UINT bytes) {
      D3D11_BUFFER_DESC d{bytes, D3D11_USAGE_DEFAULT, D3D11_BIND_CONSTANT_BUFFER, 0, 0, 0};
      D3D11_SUBRESOURCE_DATA s{f, 0, 0};
      ID3D11Buffer* b = nullptr;
      dev->CreateBuffer(&d, &s, &b);
      return b;
    };
    ID3D11Buffer* cb_sun = cbuf(sun, sizeof sun > 1040 ? 1040 : sizeof sun);
    ID3D11Buffer* cb_comp = cbuf(comp, 144);
    ID3D11Texture2D* scene = tex(DXGI_FORMAT_R16G16B16A16_FLOAT, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE, nullptr, 0);
    ID3D11RenderTargetView* rv_scene = nullptr;
    dev->CreateRenderTargetView(scene, nullptr, &rv_scene);
    ID3D11Texture2D* quarter = nullptr;
    { D3D11_TEXTURE2D_DESC d{W / 4, H / 4, 1, 1, DXGI_FORMAT_R16G16B16A16_FLOAT, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_RENDER_TARGET, 0, 0}; dev->CreateTexture2D(&d, nullptr, &quarter); }
    ID3D11RenderTargetView* rv_small = nullptr;
    dev->CreateRenderTargetView(quarter, nullptr, &rv_small);
    auto scene_px = [&](UINT x, UINT y, int ch) {
      ctx->CopyResource(read, scene);
      D3D11_MAPPED_SUBRESOURCE m{};
      ctx->Map(read, 0, D3D11_MAP_READ, 0, &m);
      const uint16_t v = reinterpret_cast<const uint16_t*>(static_cast<const char*>(m.pData) + m.RowPitch * y)[x * 4 + ch];
      ctx->Unmap(read, 0);
      return half_f(v);
    };
    const float grey[4] = {0.5f, 0.5f, 0.5f, 0.25f};
    auto full_frame = [&] {
      ctx->ClearRenderTargetView(rv_scene, grey);
      ID3D11RenderTargetView* gbuf[4] = {rv_attr, rv_spec, rv_next, nullptr};
      ao::on_rt(ctx, 4, gbuf, dsv);
      ID3D11RenderTargetView* two[2] = {rv_diff, rv_spec};
      ao::on_rt(ctx, 2, two, dsv);
      ctx->OMSetRenderTargets(2, two, dsv);
      ctx->PSSetConstantBuffers(0, 1, &cb_sun);
      ao::on_draw(ctx);                              // the sun's draw: what the Draw wrapper does
      ao::on_rt(ctx, 1, &rv_scene, dsv);             // the lights end, the compose starts
      ctx->OMSetRenderTargets(1, &rv_scene, dsv);
      ctx->PSSetConstantBuffers(0, 1, &cb_comp);
      ao::on_draw(ctx);
      ao::on_rt(ctx, 1, &rv_small, nullptr);         // the downsample: our light goes in before it
      ctx->OMSetRenderTargets(1, &rv_small, nullptr);
      ctx->Flush();
    };
    ao::handle("on");
    ao::handle("set ao=0 grade=0 taa=0 motion_blur=0 flash=0 atmosphere=1 haze=5 sun_glow=0.25 haze_ambient=0.2 shafts=0 split=0");
    for (int i = 0; i < 40 && !(ao::g_fi.sun && ao::g_fi.env); ++i) { full_frame(); Sleep(40); }   // the read-back is never waited for
    check(ao::g_fi.sun, "the sun's constants read back from the copy at its draw");
    check(ao::g_fi.env, "the camera's constants read back from the copy at the compose's draw");
    check(std::fabs(ao::g_fi.to_sun[1] + 0.6f) < 0.01f && std::fabs(ao::g_fi.to_sun[2] - 0.8f) < 0.01f, "towards the sun = minus the direction light travels");
    check(std::fabs(ao::g_fi.es_ray[0] - TANX) < 1e-4f && ao::g_fi.plane[3] == 2, "es_ray and the ground plane as the game gave them");
    full_frame();
    const UINT near_y = H - 3;
    UINT far_y = 0;
    for (UINT y = 0; y < H; ++y) if (scene_depth(4, y) > 60) far_y = y;   // the floor far away, at the left edge (no wall)
    const float near_v = scene_px(4, near_y, 1), far_v = scene_px(4, far_y, 1), a = scene_px(4, far_y, 3), sky = scene_px(4, 2, 1);
    std::printf("     atmosphere: near floor %.3f, far floor (%.0f m) %.3f, sky %.3f, alpha %.3f (all 0.5 before)\n", near_v, scene_depth(4, far_y), far_v, sky, a);
    check(std::fabs(far_v - 0.5f) > 4 * std::fabs(near_v - 0.5f) && std::fabs(far_v - 0.5f) > 0.05f, "the air changes the far floor, hardly the near one");
    check(a == 0.25f, "the scene's alpha stays");
    ao::handle("set split=1");
    full_frame();
    check(scene_px(4, far_y, 1) == 0.5f && std::fabs(scene_px(W - 5, far_y, 1) - 0.5f) > 0.05f, "split: the left half without the air");
    ao::handle("set split=0 atmosphere=0");
    full_frame();
    check(scene_px(4, far_y, 1) == 0.5f, "atmosphere=0: the scene untouched");

    // the white-out: the grade's pass carries it, even with the grade off
    ao::handle("set flash=1 grade=0");
    ao::handle("flash");
    ao::g_flash.start = ao::now_s() - 0.06;          // just past the attack: the peak (WARP is too slow to time it with a sleep)
    tonemap(0.2f, 0.2f, 0.2f);
    const int white = ldr_px(40, 40, 0);
    std::printf("     white-out at its peak: 124 -> %d\n", white);
    check(white > 230, "a flash makes the picture almost white");
    ao::g_flash.start = -100;
    tonemap(0.2f, 0.2f, 0.2f);
    check(std::abs(ldr_px(40, 40, 0) - 124) <= 1, "after the recovery the picture is the game's again");

    // the detector: a light already in view jumps x4 at night -> a flash; a light appearing out of nothing -> none
    ao::g_fi.to_sun[1] = 0.3f;                       // the sun below the horizon (night)
    ao::Params pp; pp.flash_on = 1;
    const int N = ao::More::GX * ao::More::GY;
    std::vector<float> pk(N, 0.01f);
    const int lamp = 18 * ao::More::GX + 30, other = 10 * ao::More::GX + 50;
    double t = 1000;
    const long before = ao::g_flash_count.load();
    for (int i = 0; i < 20; ++i) { pk[lamp] = 1.0f; ao::flash_frame(pk.data(), pp, t += 1.0 / 60); }
    pk[other] = 4.0f;                                 // a new light out of nothing (over a hill)
    ao::flash_frame(pk.data(), pp, t += 1.0 / 60);
    check(ao::g_flash_count.load() == before, "a light that was not there before is not a flash");
    pk[other] = 0.01f;
    for (int i = 0; i < 20; ++i) ao::flash_frame(pk.data(), pp, t += 1.0 / 60);
    pk[lamp] = 4.0f;                                  // the lights in view, suddenly x4
    ao::flash_frame(pk.data(), pp, t += 1.0 / 60);
    check(ao::g_flash_count.load() == before + 1, "a light in view jumping x4 is a flash");
    check(std::fabs(ao::g_flash.u - (30 + 0.5f) / ao::More::GX) < 1e-4f, "the white-out is centred on that light");
    ao::flash_frame(pk.data(), pp, t += 1.0 / 60);
    check(ao::g_flash_count.load() == before + 1, "one flash, not one per frame");
    ao::g_fi.to_sun[1] = -0.6f;
    ao::handle("set ao=1 grade=1 taa=1 motion_blur=1 haze=0.2 shafts=0.6 atmosphere=1");
    rv_scene->Release(); scene->Release(); rv_small->Release(); quarter->Release(); cb_sun->Release(); cb_comp->Release();
  }

  // the dashboard's screens: the game draws them with the same passes, smaller, into textures with mip levels
  {
    ao::handle("on");
    ao::handle("set ao=1 grade=1 taa=0 motion_blur=0 atmosphere=0 flash=0 split=0 contrast=0.6");
    auto small_tex = [&](UINT w, UINT h, DXGI_FORMAT f, UINT mips) {
      D3D11_TEXTURE2D_DESC d{w, h, mips, 1, f, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE, 0, 0};
      ID3D11Texture2D* t = nullptr;
      dev->CreateTexture2D(&d, nullptr, &t);
      return t;
    };
    ID3D11Texture2D* sa = small_tex(W / 4, H / 4, DXGI_FORMAT_R16G16B16A16_FLOAT, 1);
    ID3D11Texture2D* sd = small_tex(W / 4, H / 4, DXGI_FORMAT_R16G16B16A16_FLOAT, 1);
    ID3D11Texture2D* ss = small_tex(W / 4, H / 4, DXGI_FORMAT_R16G16B16A16_FLOAT, 1);
    ID3D11RenderTargetView *rva = nullptr, *rvd = nullptr, *rvs = nullptr;
    dev->CreateRenderTargetView(sa, nullptr, &rva); dev->CreateRenderTargetView(sd, nullptr, &rvd); dev->CreateRenderTargetView(ss, nullptr, &rvs);
    game_frame();                                    // the main view first: AO runs
    const long runs = ao::g_runs.load();
    ID3D11RenderTargetView* g4[4] = {rva, rvs, rvd, nullptr};
    ao::on_rt(ctx, 4, g4, dsv);                      // the screen's own G-buffer and lights
    ID3D11RenderTargetView* l2[2] = {rvd, rvs};
    ao::on_rt(ctx, 2, l2, dsv);
    ao::on_rt(ctx, 1, &rv_next, dsv);
    check(ao::g_runs.load() == runs, "a screen's small lights pass is left alone");
    game_frame();
    check(ao::g_runs.load() == runs + 1, "the main view's AO still runs after it (its depth view kept)");
    // a target of the view's size with mip levels is never the tonemap's (0.1 wrote noise onto such a screen)
    ID3D11Texture2D* scr = nullptr;
    { D3D11_TEXTURE2D_DESC d{W, H, 3, 1, DXGI_FORMAT_R8G8B8A8_UNORM_SRGB, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE, 0, D3D11_RESOURCE_MISC_GENERATE_MIPS}; dev->CreateTexture2D(&d, nullptr, &scr); }
    D3D11_RENDER_TARGET_VIEW_DESC rd{}; rd.Format = DXGI_FORMAT_R8G8B8A8_UNORM_SRGB; rd.ViewDimension = D3D11_RTV_DIMENSION_TEXTURE2D;
    ID3D11RenderTargetView* rv_scr = nullptr;
    dev->CreateRenderTargetView(scr, &rd, &rv_scr);
    const long gr = ao::g_grade_runs.load();
    ao::on_rt(ctx, 1, &rv_scr, nullptr);
    ao::on_rt(ctx, 1, &rv_next, dsv);
    check(ao::g_grade_runs.load() == gr, "a mip-mapped texture is not taken for the tonemap's target");
    ao::g_downsampled = false;                       // a target of the scene's size before this frame's downsample: not the tonemap's
    tonemap(0.2f, 0.2f, 0.2f);
    check(ao::g_grade_runs.load() == gr, "before the scene's 4x4 downsample nothing is taken for the tonemap's target");
    ao::g_downsampled = true;                        // what the game's downsample of the scene sets
    tonemap(0.2f, 0.2f, 0.2f);
    check(ao::g_grade_runs.load() == gr + 1, "the real tonemap target still gets the grade");
    rv_scr->Release(); scr->Release(); rva->Release(); rvd->Release(); rvs->Release(); sa->Release(); sd->Release(); ss->Release();
    ao::handle("set contrast=0.1 taa=1 motion_blur=1 atmosphere=1 flash=1");
  }

  // ---- 0.3: fog and ice on the glass, the defroster
  {
    ao::Params gp; gp.glass_on = 1; gp.glass_temp = -8; gp.glass_rh = 90;
    auto night_and_morning = [&](bool defrost, float& ice_after_night, float& ice_after_30, float& ice_after_60) {
      ao::g_gl = ao::Glass{};
      ao::g_gl.defrost = defrost;
      ao::Feed f; f.tel = true; f.cam = true; f.interior = true; f.engine_on = false; f.water_c = -8; f.speed = 0; f.game_min = 1000;
      ao::glass_tick(f, gp, ".", 1);                 // the evening: reads the test weather, starts
      ao::g_gl.ice_ws = ao::g_gl.ice_side = 0;       // a clean glass in the evening
      for (int h = 0; h < 8 * 12; ++h) { f.game_min += 5; ao::glass_tick(f, gp, ".", 2); }   // a night standing at -8 C
      ice_after_night = ao::g_gl.ice_ws;
      f.engine_on = true;
      for (int m = 0; m < 60; ++m) {                 // the engine runs, the coolant warms over the first 20 minutes
        f.water_c = (std::min)(85.0f, -8 + m * 4.7f);
        f.game_min += 1; ao::glass_tick(f, gp, ".", 2);
        if (m == 2) ice_after_30 = ao::g_gl.ice_ws;   // about 40 real seconds at the game's ~3x clock
      }
      ice_after_60 = ao::g_gl.ice_ws;
    };
    float n1, a30, a60, n2, b30, b60;
    night_and_morning(true, n1, a30, a60);
    night_and_morning(false, n2, b30, b60);
    std::printf("     ice on the windshield: after the night %.2f; with the defroster 2 min %.2f / 60 min %.2f; without 2 min %.2f / 60 min %.2f\n", n1, a30, a60, b30, b60);
    check(n1 > 0.6f, "a night standing at -8 C freezes the windshield");
    check(a60 < 0.05f, "engine warm + defroster: the ice is gone within the hour");
    check(a30 > 0.2f, "but not at once: some ice is still there after 2 game minutes");
    check(a30 < b30, "the defroster clears it faster than without");
    ao::Feed f2; f2.tel = true; f2.engine_on = false; f2.water_c = 20; f2.game_min = 5000; f2.speed = 20;
    ao::g_gl = ao::Glass{};
    ao::glass_tick(f2, gp, ".", 1);
    for (int i = 0; i < 120; ++i) { f2.game_min += 1; ao::glass_tick(f2, gp, ".", 2); }
    check(ao::g_gl.ice_ws < 0.71f, "driving: no new ice grows");

    // ON the glass material: a stand-in for the game's glass (same vertex output signature, dual-source blend) draws a
    // quad in the middle of the scene; our shader is drawn by the same draw again, nowhere else
    {
      const char* mock = R"(
struct VO { float4 col : COLOR0; float4 pos : SV_Position; float3 nrm : TEXCOORD0; float3 eye : TEXCOORD1; float2 uv : TEXCOORD2; };
VO vs_glass(uint id : SV_VertexID) {
  VO o; float2 t = float2(id & 1, id >> 1);
  o.pos = float4(lerp(-0.5, 0.5, t.x), lerp(0.5, -0.5, t.y), 0.5, 1); o.col = 1; o.nrm = float3(0, 0, -1);
  o.eye = float3(o.pos.xy, 1.5); o.uv = t; return o;
}
struct Dual { float4 a : SV_Target0; float4 m : SV_Target1; };
cbuffer Game : register(b0) { float4 g[24]; };
Dual ps_glass(VO i) { Dual o; o.a = float4(0.02, 0.02, 0.02, 0); o.m = float4(0.9, 0.9, 0.9, 1); return o; }
float4 ps_other(float4 p : SV_Position) : SV_Target { return 1; }
)";
      ID3DBlob *bv = nullptr, *bp = nullptr, *bo = nullptr, *er = nullptr;
      D3DCompile(mock, std::strlen(mock), "mock", nullptr, nullptr, "vs_glass", "vs_5_0", 0, 0, &bv, &er);
      D3DCompile(mock, std::strlen(mock), "mock", nullptr, nullptr, "ps_glass", "ps_5_0", 0, 0, &bp, &er);
      D3DCompile(mock, std::strlen(mock), "mock", nullptr, nullptr, "ps_other", "ps_5_0", 0, 0, &bo, &er);
      check(bv && bp && bo, "the stand-in glass compiled");
      check(ao::glass_signature(bp->GetBufferPointer(), bp->GetBufferSize()), "the glass's input signature is recognised");
      check(!ao::glass_signature(bo->GetBufferPointer(), bo->GetBufferSize()), "another shader's signature is not");
      ID3D11VertexShader* gvs = nullptr; ID3D11PixelShader* gps = nullptr;
      dev->CreateVertexShader(bv->GetBufferPointer(), bv->GetBufferSize(), nullptr, &gvs);
      dev->CreatePixelShader(bp->GetBufferPointer(), bp->GetBufferSize(), nullptr, &gps);
      { std::lock_guard<std::mutex> lk(ao::g_gshaders.mu); ao::g_gshaders.ps.push_back(gps); }   // what on_create_ps does for the game's
      float gcb[96] = {}; gcb[0] = 0.6f; gcb[1] = 0.6f; gcb[2] = 0.7f; gcb[5] = -1; gcb[8] = 3; gcb[9] = 2.8f; gcb[10] = 2.5f;
      D3D11_BUFFER_DESC cd{sizeof gcb, D3D11_USAGE_DEFAULT, D3D11_BIND_CONSTANT_BUFFER, 0, 0, 0};
      D3D11_SUBRESOURCE_DATA cs{gcb, 0, 0};
      ID3D11Buffer* gcbuf = nullptr; dev->CreateBuffer(&cd, &cs, &gcbuf);
      ID3D11Texture2D* sc = tex(DXGI_FORMAT_R16G16B16A16_FLOAT, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE, nullptr, 0);
      ID3D11RenderTargetView* rv_sc = nullptr; dev->CreateRenderTargetView(sc, nullptr, &rv_sc);
      D3D11_BLEND_DESC bdsc{}; bdsc.RenderTarget[0].BlendEnable = TRUE;
      bdsc.RenderTarget[0].SrcBlend = D3D11_BLEND_ONE; bdsc.RenderTarget[0].DestBlend = D3D11_BLEND_SRC1_COLOR; bdsc.RenderTarget[0].BlendOp = D3D11_BLEND_OP_ADD;
      bdsc.RenderTarget[0].SrcBlendAlpha = D3D11_BLEND_ZERO; bdsc.RenderTarget[0].DestBlendAlpha = D3D11_BLEND_ONE; bdsc.RenderTarget[0].BlendOpAlpha = D3D11_BLEND_OP_ADD;
      bdsc.RenderTarget[0].RenderTargetWriteMask = 7;
      ID3D11BlendState* dual = nullptr; dev->CreateBlendState(&bdsc, &dual);
      auto scene_px2 = [&](UINT x, UINT y, int ch) {
        ctx->CopyResource(read, sc);
        D3D11_MAPPED_SUBRESOURCE m{}; ctx->Map(read, 0, D3D11_MAP_READ, 0, &m);
        const uint16_t v = reinterpret_cast<const uint16_t*>(static_cast<const char*>(m.pData) + m.RowPitch * y)[x * 4 + ch];
        ctx->Unmap(read, 0); return half_f(v);
      };
      auto glass_frame = [&] {
        const float bg[4] = {0.5f, 0.5f, 0.5f, 1};
        ctx->ClearRenderTargetView(rv_sc, bg);
        ++ao::g_rframe;
        ctx->OMSetRenderTargets(1, &rv_sc, nullptr);
        D3D11_VIEWPORT vp{0, 0, (float)W, (float)H, 0, 1}; ctx->RSSetViewports(1, &vp);
        ctx->IASetInputLayout(nullptr); ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLESTRIP);
        ctx->VSSetShader(gvs, nullptr, 0); ctx->PSSetShader(gps, nullptr, 0);
        ctx->PSSetConstantBuffers(0, 1, &gcbuf);
        FLOAT bf[4] = {}; ctx->OMSetBlendState(dual, bf, 0xffffffff);
        ctx->Draw(4, 0);                               // the game's glass draw
        ao::g_cur_ps = gps;
        ao::glass_redraw(ctx, [&] { ctx->Draw(4, 0); });   // what the Draw wrapper does right after it
      };
      ao::handle("set glass=1 glass_debug=0 glass_reach=4.5");
      { std::lock_guard<std::mutex> lk(ao::g_glass_mu); ao::g_glass_out = ao::GlassOut{}; ao::g_glass_out.ice_ws = ao::g_glass_out.ice_side = 1; ao::g_glass_out.active = true; }
      { ao::Feed fi; fi.cam = true; fi.interior = true; ao::set_feed(fi); }
      glass_frame();
      const float on_glass = scene_px2(W / 2, H / 2, 1), off_glass = scene_px2(10, 10, 1);
      std::printf("     on the glass material: background 0.5, the game's glass alone 0.47, with ice %.3f; off the glass %.3f\n", on_glass, off_glass);
      check(on_glass > 0.55f, "ice is drawn on the glass's own draw, white over it");
      check(off_glass == 0.5f, "nothing outside the glass's pixels");
      ao::handle("set glass_debug=1");
      glass_frame();
      check(scene_px2(W / 2, H / 2, 0) > 2.0f && scene_px2(W / 2, H / 2, 1) < 0.2f, "debug: the glass painted red");
      { ao::Feed fo; fo.cam = true; fo.interior = false; ao::set_feed(fo); }
      glass_frame();
      check(std::fabs(scene_px2(W / 2, H / 2, 1) - 0.47f) < 0.01f, "outside the cab cameras: the glass is the game's");
      ao::handle("set glass_debug=0");
      { std::lock_guard<std::mutex> lk(ao::g_glass_mu); ao::g_glass_out = ao::GlassOut{}; }
      { std::lock_guard<std::mutex> lk(ao::g_gshaders.mu); ao::g_gshaders.ps.clear(); }
      ao::g_cur_ps = nullptr;
      ID3D11BlendState* nobs = nullptr; FLOAT bf0[4] = {}; ctx->OMSetBlendState(nobs, bf0, 0xffffffff);
      dual->Release(); rv_sc->Release(); sc->Release(); gcbuf->Release(); gps->Release(); gvs->Release(); bv->Release(); bp->Release(); bo->Release();
    }
    // 1.61.3.18 (his main PC): the glass in two passes - a tint (multiply blend) then the light (added) with a 2D at t6
    // and a cube at t7; learnt from that pair, drawn on with our own dual-source blend, the game's blend put back
    {
      const char* mock = R"(
struct VO { float4 col : COLOR0; float4 pos : SV_Position; float3 nrm : TEXCOORD0; float3 eye : TEXCOORD1; float2 uv : TEXCOORD2; };
VO vs_glass(uint id : SV_VertexID) {
  VO o; float2 t = float2(id & 1, id >> 1);
  o.pos = float4(lerp(-0.5, 0.5, t.x), lerp(0.5, -0.5, t.y), 0.5, 1); o.col = 1; o.nrm = float3(0, 0, -1);
  o.eye = float3(o.pos.xy, 1.5); o.uv = t; return o;
}
Texture2D t6 : register(t6); TextureCube t7 : register(t7); SamplerState s0 : register(s0);
float4 ps_tint(VO i) : SV_Target { return float4(0.9, 0.9, 0.9, 1); }
float4 ps_light(VO i) : SV_Target { return float4(0.02, 0.02, 0.02, 1) + 0 * t6.Sample(s0, i.uv) + 0 * t7.Sample(s0, i.nrm); }
)";
      ID3DBlob *bv = nullptr, *bt = nullptr, *bl = nullptr, *er = nullptr;
      D3DCompile(mock, std::strlen(mock), "mock", nullptr, nullptr, "vs_glass", "vs_5_0", 0, 0, &bv, &er);
      D3DCompile(mock, std::strlen(mock), "mock", nullptr, nullptr, "ps_tint", "ps_5_0", 0, 0, &bt, &er);
      D3DCompile(mock, std::strlen(mock), "mock", nullptr, nullptr, "ps_light", "ps_5_0", 0, 0, &bl, &er);
      check(bv && bt && bl, "the 1.61 stand-in glass compiled");
      ID3D11VertexShader* gvs = nullptr; ID3D11PixelShader *tint = nullptr, *light = nullptr;
      dev->CreateVertexShader(bv->GetBufferPointer(), bv->GetBufferSize(), nullptr, &gvs);
      dev->CreatePixelShader(bt->GetBufferPointer(), bt->GetBufferSize(), nullptr, &tint);
      dev->CreatePixelShader(bl->GetBufferPointer(), bl->GetBufferSize(), nullptr, &light);
      ID3D11Texture2D* sc = tex(DXGI_FORMAT_R16G16B16A16_FLOAT, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE, nullptr, 0);
      ID3D11RenderTargetView* rv_sc = nullptr; dev->CreateRenderTargetView(sc, nullptr, &rv_sc);
      ID3D11Texture2D* pic = nullptr; ID3D11ShaderResourceView* pic_v = nullptr;   // the window's picture: an ordinary texture
      { D3D11_TEXTURE2D_DESC d{4, 4, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_SHADER_RESOURCE, 0, 0};
        dev->CreateTexture2D(&d, nullptr, &pic); dev->CreateShaderResourceView(pic, nullptr, &pic_v); }
      ID3D11Texture2D* cube = nullptr; ID3D11ShaderResourceView* cube_v = nullptr;
      { D3D11_TEXTURE2D_DESC d{4, 4, 1, 6, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_SHADER_RESOURCE, 0, D3D11_RESOURCE_MISC_TEXTURECUBE};
        dev->CreateTexture2D(&d, nullptr, &cube); dev->CreateShaderResourceView(cube, nullptr, &cube_v); }
      auto blend = [&](D3D11_BLEND src, D3D11_BLEND dst) {
        D3D11_BLEND_DESC b{}; b.RenderTarget[0].BlendEnable = TRUE;
        b.RenderTarget[0].SrcBlend = src; b.RenderTarget[0].DestBlend = dst; b.RenderTarget[0].BlendOp = D3D11_BLEND_OP_ADD;
        b.RenderTarget[0].SrcBlendAlpha = D3D11_BLEND_ZERO; b.RenderTarget[0].DestBlendAlpha = D3D11_BLEND_ONE; b.RenderTarget[0].BlendOpAlpha = D3D11_BLEND_OP_ADD;
        b.RenderTarget[0].RenderTargetWriteMask = 15;
        ID3D11BlendState* s = nullptr; dev->CreateBlendState(&b, &s); return s;
      };
      ID3D11BlendState* mul = blend(D3D11_BLEND_ZERO, D3D11_BLEND_SRC_COLOR);
      ID3D11BlendState* add = blend(D3D11_BLEND_ONE, D3D11_BLEND_ONE);
      auto scene_px3 = [&](UINT x, UINT y, int ch) {
        ctx->CopyResource(read, sc);
        D3D11_MAPPED_SUBRESOURCE m{}; ctx->Map(read, 0, D3D11_MAP_READ, 0, &m);
        const uint16_t v = reinterpret_cast<const uint16_t*>(static_cast<const char*>(m.pData) + m.RowPitch * y)[x * 4 + ch];
        ctx->Unmap(read, 0); return half_f(v);
      };
      bool restored = true;
      auto frame161 = [&] {                            // what the DrawIndexed wrapper does for each of the two passes
        const float bg[4] = {0.5f, 0.5f, 0.5f, 1};
        ctx->ClearRenderTargetView(rv_sc, bg);
        ++ao::g_rframe;
        ctx->OMSetRenderTargets(1, &rv_sc, nullptr);
        ao::g_rt_scene_like = true;
        D3D11_VIEWPORT vp{0, 0, (float)W, (float)H, 0, 1}; ctx->RSSetViewports(1, &vp);
        ctx->IASetInputLayout(nullptr); ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLESTRIP);
        ctx->VSSetShader(gvs, nullptr, 0);
        FLOAT bf[4] = {};
        ctx->PSSetShader(tint, nullptr, 0); ctx->OMSetBlendState(mul, bf, 0xffffffff);
        ctx->Draw(4, 0);
        ao::glass_census(ctx, ao::scene_ps(ctx), 4, 0, 0);
        if (ao::is_glass_ps(ao::scene_ps(ctx))) ao::glass_redraw(ctx, [&] { ctx->Draw(4, 0); }, 1000, 0);   // a window's size (a 4-index quad is the nav cover)
        ctx->PSSetShader(light, nullptr, 0); ctx->OMSetBlendState(add, bf, 0xffffffff);
        ID3D11ShaderResourceView* v[2] = {pic_v, cube_v}; ctx->PSSetShaderResources(6, 2, v);
        ctx->Draw(4, 0);
        ao::glass_census(ctx, ao::scene_ps(ctx), 4, 0, 0);
        if (ao::is_glass_ps(ao::scene_ps(ctx))) ao::glass_redraw(ctx, [&] { ctx->Draw(4, 0); }, 1000, 0);   // a window's size (a 4-index quad is the nav cover)
        ID3D11BlendState* now = nullptr; FLOAT nf[4]; UINT nm = 0; ctx->OMGetBlendState(&now, nf, &nm);
        restored = restored && now == add; if (now) now->Release();
        ID3D11ShaderResourceView* none[2] = {}; ctx->PSSetShaderResources(6, 2, none);
        ao::g_rt_scene_like = false;
      };
      { std::lock_guard<std::mutex> lk(ao::g_glass_mu); ao::g_glass_out = ao::GlassOut{}; }
      frame161();
      check(std::fabs(scene_px3(W / 2, H / 2, 1) - 0.47f) < 0.01f, "1.61: the game's two passes alone, 0.5 x 0.9 + 0.02");
      check(ao::is_glass_ps(light) && !ao::is_glass_ps(tint), "1.61: the light pass after a tint of the same mesh is learnt as the glass, the tint is not");
      ao::handle("set glass=1 glass_debug=0 glass_reach=4.5");
      { std::lock_guard<std::mutex> lk(ao::g_glass_mu); ao::g_glass_out = ao::GlassOut{}; ao::g_glass_out.ice_ws = ao::g_glass_out.ice_side = 1; ao::g_glass_out.active = true; }
      { ao::Feed fi; fi.cam = true; fi.interior = true; ao::set_feed(fi); }
      frame161();
      const float on161 = scene_px3(W / 2, H / 2, 1);
      std::printf("     1.61 glass: the game's two passes 0.47, with ice %.3f\n", on161);
      check(on161 > 0.55f, "1.61: ice drawn on the glass's light pass");
      ao::handle("set glass_debug=1");
      frame161();
      check(scene_px3(W / 2, H / 2, 0) > 2.0f && scene_px3(W / 2, H / 2, 1) < 0.2f, "1.61: debug red covers the glass (our own dual-source blend, not the game's add)");
      check(restored, "1.61: the game's blend is back after our draw");
      // the U across the windshield comes from the cab's model space (the glass's own vertex constants), not from the
      // camera: model x = eye x - 0.575 here, so the middle of the screen is u = -0.5 (debug 4: red = u * 0.5 + 0.5, x3)
      {
        float rows[16] = {1, 0, 0, 0.575f, 0, 1, 0, 0, 0, 0, 1, 0};
        D3D11_BUFFER_DESC vd{sizeof rows, D3D11_USAGE_DEFAULT, D3D11_BIND_CONSTANT_BUFFER, 0, 0, 0};
        D3D11_SUBRESOURCE_DATA vs{rows, 0, 0};
        ID3D11Buffer* vcb = nullptr; dev->CreateBuffer(&vd, &vs, &vcb);
        ctx->VSSetConstantBuffers(0, 1, &vcb);
        ao::handle("set glass_debug=4");
        frame161();
        const float red = scene_px3(W / 2, H / 2, 0);
        std::printf("     debug 4 at the middle with the cab 0.575 m to the right: red %.3f (0.75 expected)\n", red);
        check(std::fabs(red - 0.75f) < 0.05f, "the U across the windshield is in the cab's model space");
        ID3D11Buffer* nob = nullptr; ctx->VSSetConstantBuffers(0, 1, &nob); vcb->Release();
      }
      ao::handle("set glass_debug=0");
      { std::lock_guard<std::mutex> lk(ao::g_glass_mu); ao::g_glass_out = ao::GlassOut{}; }
      { std::lock_guard<std::mutex> lk(ao::g_gshaders.mu); ao::g_gshaders.ps.clear(); }
      ao::g_prev_draw = ao::PrevDraw{};
      ID3D11BlendState* nobs = nullptr; FLOAT bf0[4] = {}; ctx->OMSetBlendState(nobs, bf0, 0xffffffff);
      mul->Release(); add->Release(); cube_v->Release(); cube->Release(); pic_v->Release(); pic->Release();
      rv_sc->Release(); sc->Release(); light->Release(); tint->Release(); gvs->Release(); bv->Release(); bt->Release(); bl->Release();
    }
    // the outside mirrors: drawn after the glass and behind it, they came out clear through a frozen window (his 1.61
    // shots). A stand-in glass (dual-source) at depth 0.5, then a blue 'mirror' behind it at 0.3 writing depth; at the end
    // of the forward phase the frost goes on again where the depth changed behind the glass
    {
      const char* mock = R"(
struct VO { float4 col : COLOR0; float4 pos : SV_Position; float3 nrm : TEXCOORD0; float3 eye : TEXCOORD1; float2 uv : TEXCOORD2; };
VO vs_glass(uint id : SV_VertexID) {
  VO o; float2 t = float2(id & 1, id >> 1);
  o.pos = float4(lerp(-0.5, 0.5, t.x), lerp(0.5, -0.5, t.y), 0.5, 1); o.col = 1; o.nrm = float3(0, 0, -1);
  o.eye = float3(o.pos.xy, 1.5); o.uv = t; return o;
}
float4 vs_mirror(uint id : SV_VertexID) : SV_Position { float2 t = float2(id & 1, id >> 1); return float4(lerp(-0.1, 0.1, t.x), lerp(0.1, -0.1, t.y), 0.3, 1); }
float4 vs_housing(uint id : SV_VertexID) : SV_Position { float2 t = float2(id & 1, id >> 1); return float4(lerp(-0.1, 0.1, t.x), lerp(0.1, -0.1, t.y), 0.45, 1); }
float4 vs_cover(uint id : SV_VertexID) : SV_Position { float2 t = float2(id & 1, id >> 1); return float4(lerp(-0.1, 0.1, t.x), lerp(0.1, -0.1, t.y), 0.497, 1); }
struct Dual { float4 a : SV_Target0; float4 m : SV_Target1; };
Dual ps_glass(VO i) { Dual o; o.a = float4(0.02, 0.02, 0.02, 0); o.m = float4(0.9, 0.9, 0.9, 1); return o; }
float4 ps_mirror(float4 p : SV_Position) : SV_Target { return float4(0, 0, 1, 1); }
)";
      ID3DBlob *bv = nullptr, *bp = nullptr, *bmv = nullptr, *bmp = nullptr, *er = nullptr;
      D3DCompile(mock, std::strlen(mock), "mock", nullptr, nullptr, "vs_glass", "vs_5_0", 0, 0, &bv, &er);
      D3DCompile(mock, std::strlen(mock), "mock", nullptr, nullptr, "ps_glass", "ps_5_0", 0, 0, &bp, &er);
      D3DCompile(mock, std::strlen(mock), "mock", nullptr, nullptr, "vs_mirror", "vs_5_0", 0, 0, &bmv, &er);
      D3DCompile(mock, std::strlen(mock), "mock", nullptr, nullptr, "ps_mirror", "ps_5_0", 0, 0, &bmp, &er);
      check(bv && bp && bmv && bmp, "the mirror stand-in compiled");
      ID3D11VertexShader *gvs = nullptr, *mvs = nullptr; ID3D11PixelShader *gps = nullptr, *mps = nullptr;
      dev->CreateVertexShader(bv->GetBufferPointer(), bv->GetBufferSize(), nullptr, &gvs);
      dev->CreatePixelShader(bp->GetBufferPointer(), bp->GetBufferSize(), nullptr, &gps);
      dev->CreateVertexShader(bmv->GetBufferPointer(), bmv->GetBufferSize(), nullptr, &mvs);
      dev->CreatePixelShader(bmp->GetBufferPointer(), bmp->GetBufferSize(), nullptr, &mps);
      { std::lock_guard<std::mutex> lk(ao::g_gshaders.mu); ao::g_gshaders.ps.push_back(gps); }
      ID3D11Texture2D* sc = tex(DXGI_FORMAT_R16G16B16A16_FLOAT, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE, nullptr, 0);
      ID3D11RenderTargetView* rv_sc = nullptr; dev->CreateRenderTargetView(sc, nullptr, &rv_sc);
      ID3D11Texture2D* dtex = nullptr; ID3D11DepthStencilView* dsv = nullptr;   // the game's depth: 32F + stencil, reversed Z
      { D3D11_TEXTURE2D_DESC d{W, H, 1, 1, DXGI_FORMAT_R32G8X24_TYPELESS, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_DEPTH_STENCIL, 0, 0};
        dev->CreateTexture2D(&d, nullptr, &dtex);
        D3D11_DEPTH_STENCIL_VIEW_DESC dv{}; dv.Format = DXGI_FORMAT_D32_FLOAT_S8X24_UINT; dv.ViewDimension = D3D11_DSV_DIMENSION_TEXTURE2D;
        dev->CreateDepthStencilView(dtex, &dv, &dsv); }
      auto dstate = [&](bool write) {
        D3D11_DEPTH_STENCIL_DESC d{}; d.DepthEnable = TRUE; d.DepthWriteMask = write ? D3D11_DEPTH_WRITE_MASK_ALL : D3D11_DEPTH_WRITE_MASK_ZERO; d.DepthFunc = D3D11_COMPARISON_GREATER_EQUAL;
        ID3D11DepthStencilState* s = nullptr; dev->CreateDepthStencilState(&d, &s); return s;
      };
      ID3D11DepthStencilState *ds_glass = dstate(false), *ds_mirror = dstate(true);
      D3D11_BLEND_DESC bdsc{}; bdsc.RenderTarget[0].BlendEnable = TRUE;
      bdsc.RenderTarget[0].SrcBlend = D3D11_BLEND_ONE; bdsc.RenderTarget[0].DestBlend = D3D11_BLEND_SRC1_COLOR; bdsc.RenderTarget[0].BlendOp = D3D11_BLEND_OP_ADD;
      bdsc.RenderTarget[0].SrcBlendAlpha = D3D11_BLEND_ZERO; bdsc.RenderTarget[0].DestBlendAlpha = D3D11_BLEND_ONE; bdsc.RenderTarget[0].BlendOpAlpha = D3D11_BLEND_OP_ADD;
      bdsc.RenderTarget[0].RenderTargetWriteMask = 15;
      ID3D11BlendState* dual = nullptr; dev->CreateBlendState(&bdsc, &dual);
      auto px = [&](UINT x, UINT y, int ch) {
        ctx->CopyResource(read, sc);
        D3D11_MAPPED_SUBRESOURCE m{}; ctx->Map(read, 0, D3D11_MAP_READ, 0, &m);
        const uint16_t v = reinterpret_cast<const uint16_t*>(static_cast<const char*>(m.pData) + m.RowPitch * y)[x * 4 + ch];
        ctx->Unmap(read, 0); return half_f(v);
      };
      auto frame = [&](bool refrost) {
        const float bg[4] = {0.5f, 0.5f, 0.5f, 1};
        ctx->ClearRenderTargetView(rv_sc, bg);
        ctx->ClearDepthStencilView(dsv, D3D11_CLEAR_DEPTH | D3D11_CLEAR_STENCIL, 0.0f, 0);
        ++ao::g_rframe;
        ctx->OMSetRenderTargets(1, &rv_sc, dsv);
        ao::g_rt_scene_like = true;
        D3D11_VIEWPORT vp{0, 0, (float)W, (float)H, 0, 1}; ctx->RSSetViewports(1, &vp);
        ctx->RSSetState(nullptr);
        ctx->IASetInputLayout(nullptr); ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLESTRIP);
        FLOAT bf[4] = {};
        ctx->VSSetShader(gvs, nullptr, 0); ctx->PSSetShader(gps, nullptr, 0);
        ctx->OMSetBlendState(dual, bf, 0xffffffff); ctx->OMSetDepthStencilState(ds_glass, 0);
        ctx->Draw(4, 0);
        ao::glass_redraw(ctx, [&] { ctx->Draw(4, 0); }, 1000, 0);
        ctx->VSSetShader(mvs, nullptr, 0); ctx->PSSetShader(mps, nullptr, 0);   // the mirror, after the glass, behind it
        ctx->OMSetBlendState(nullptr, bf, 0xffffffff); ctx->OMSetDepthStencilState(ds_mirror, 0);
        ctx->Draw(4, 0);
        ao::g_rt_scene_like = false;
        if (refrost) { ao::glass_refrost(ctx, "test"); }
        ctx->OMSetDepthStencilState(nullptr, 0);
      };
      ao::handle("set glass=1 glass_debug=0 glass_reach=4.5 glass_mirror_pass=1");
      { std::lock_guard<std::mutex> lk(ao::g_glass_mu); ao::g_glass_out = ao::GlassOut{}; ao::g_glass_out.ice_ws = ao::g_glass_out.ice_side = 1; ao::g_glass_out.active = true; }
      { ao::Feed fi; fi.cam = true; fi.interior = true; ao::set_feed(fi); }
      frame(false);
      const float clear_g = px(W / 2, H / 2, 1), frost_g = px(W / 2 - 60, H / 2, 1);
      frame(true);
      const float again_g = px(W / 2, H / 2, 1), round_g = px(W / 2 - 60, H / 2, 1), outside = px(10, 10, 1);
      std::printf("     mirror behind the frozen glass: without the pass green %.3f, with it %.3f (frost beside it %.3f / %.3f, outside %.3f)\n", clear_g, again_g, frost_g, round_g, outside);
      check(clear_g < 0.05f, "the stand-in mirror comes out clear through the frost without the pass (the bug)");
      check(again_g > 0.4f, "the frost goes on again over the mirror behind the glass");
      check(std::fabs(round_g - frost_g) < 0.01f, "the frost beside the mirror is not put on twice");
      check(outside == 0.5f, "nothing outside the glass");
      // drawn BEFORE the glass (opaque) at depth z: the VNL mirror a few cm past the door window must be frosted, a gauge's
      // face 1 cm behind its cover left alone (the eye is ~1.6 m from this glass: gap = 1.6 * (0.5 / z - 1))
      auto behind_test = [&](const char* vsname) -> float {
        ID3DBlob* bh = nullptr; D3DCompile(mock, std::strlen(mock), "mock", nullptr, nullptr, vsname, "vs_5_0", 0, 0, &bh, &er);
        ID3D11VertexShader* hvs = nullptr; if (bh) dev->CreateVertexShader(bh->GetBufferPointer(), bh->GetBufferSize(), nullptr, &hvs);
        const float bg[4] = {0.5f, 0.5f, 0.5f, 1};
        ctx->ClearRenderTargetView(rv_sc, bg);
        ctx->ClearDepthStencilView(dsv, D3D11_CLEAR_DEPTH | D3D11_CLEAR_STENCIL, 0.0f, 0);
        ++ao::g_rframe;
        ctx->OMSetRenderTargets(1, &rv_sc, dsv);
        ao::g_rt_scene_like = true;
        D3D11_VIEWPORT vp{0, 0, (float)W, (float)H, 0, 1}; ctx->RSSetViewports(1, &vp);
        ctx->IASetInputLayout(nullptr); ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLESTRIP);
        FLOAT bf[4] = {};
        ctx->VSSetShader(hvs, nullptr, 0); ctx->PSSetShader(mps, nullptr, 0);
        ctx->OMSetBlendState(nullptr, bf, 0xffffffff); ctx->OMSetDepthStencilState(ds_mirror, 0);
        ctx->Draw(4, 0);
        ctx->VSSetShader(gvs, nullptr, 0); ctx->PSSetShader(gps, nullptr, 0);
        ctx->OMSetBlendState(dual, bf, 0xffffffff); ctx->OMSetDepthStencilState(ds_glass, 0);
        ctx->Draw(4, 0);
        ao::glass_redraw(ctx, [&] { ctx->Draw(4, 0); }, 1000, 0);
        ao::g_rt_scene_like = false; ctx->OMSetDepthStencilState(nullptr, 0);
        const float hg = px(W / 2, H / 2, 1);
        if (hvs) hvs->Release(); if (bh) bh->Release();
        return hg;
      };
      const float hg = behind_test("vs_housing"), cg = behind_test("vs_cover");
      std::printf("     drawn before the glass: a housing ~17 cm past it green %.3f, a gauge face ~1 cm past it %.3f\n", hg, cg);
      check(hg > 0.4f, "a mirror housing a few cm past a door window is frosted, not taken for a gauge");
      check(cg < 0.05f, "a gauge's face 1 cm behind its cover glass is left alone");
      ao::handle("set glass_debug=9");
      frame(true);
      check(px(W / 2, H / 2, 0) > 2.0f && px(W / 2, H / 2, 1) < 0.2f && px(W / 2 - 60, H / 2, 0) < 2.0f, "debug 9: only the mirror behind the glass in magenta");
      ao::handle("set glass_debug=0");
      { std::lock_guard<std::mutex> lk(ao::g_glass_mu); ao::g_glass_out = ao::GlassOut{}; }
      { std::lock_guard<std::mutex> lk(ao::g_gshaders.mu); ao::g_gshaders.ps.clear(); }
      ID3D11BlendState* nobs = nullptr; FLOAT bf0[4] = {}; ctx->OMSetBlendState(nobs, bf0, 0xffffffff);
      ID3D11RenderTargetView* nort = nullptr; ctx->OMSetRenderTargets(1, &nort, nullptr);
      ds_glass->Release(); ds_mirror->Release(); dual->Release(); dsv->Release(); dtex->Release(); rv_sc->Release(); sc->Release();
      gps->Release(); gvs->Release(); mps->Release(); mvs->Release(); bv->Release(); bp->Release(); bmv->Release(); bmp->Release();
    }
    ao::handle("set cab_depth=3 grade=1 taa=1 motion_blur=1 atmosphere=1 flash=1 contrast=0.1");
  }

  // off again; a target of another shape does not arm it
  ao::handle("off");
  const long r = ao::g_runs.load();
  game_frame();
  check(ao::g_runs.load() == r, "off again: it stays away");
  check(pixel(cx, foot_y, 0) == 1.0f, "off again: diffuse_lighting untouched");
  ao::handle("on");
  ID3D11RenderTargetView* one[1] = {rv_diff};
  ao::on_rt(ctx, 1, one, dsv);
  ao::on_rt(ctx, 1, &rv_next, dsv);
  check(ao::g_runs.load() == r, "one target is not the lights pass");
  ao::handle("off");
  ao::release_gpu();
  std::puts(g_fail ? "AO-TEST-FAILED" : "AO-TEST-OK");
  return g_fail ? 1 : 0;
}
