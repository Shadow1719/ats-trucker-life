// 0.8.98: ONE look for every prompt of ours (the maintainer: "make them all look the same - it is odd that some look one way and
// some another: the get-out prompt, the fridge prompt"): the kitchen / CB radio, the pre-trip zones, the app's own
// prompts (repair offer, flat tyre, knock), the door, the shop. Included by hud_overlay.hpp.
// 2026-11-04 (the maintainer picked option 03 of GPT's REQ_112 designs): our own "orbit capsule" - a round dial on the left
// (the key, or three dots for something done by standing there, or a warning triangle) whose ring fills while it is
// done, and a navy capsule with the text beside it. Every size is a part of H (screen height / 18 = 60 px at 1080p),
// every colour from the app's Dashboard palette.
#pragma once

#include <algorithm>
#include <cctype>
#include <chrono>
#include <cmath>
#include <string>
#include <vector>

namespace tlprompt {
// the palette as #AARRGGBB (GPT's spec); the draw list wants ImGui's packed A-B-G-R, so swap R and B
constexpr uint32_t abgr(uint32_t c) { return (c & 0xFF00FF00u) | ((c & 0xFFu) << 16) | ((c >> 16) & 0xFFu); }
constexpr uint32_t NAVY = abgr(0xFF161D25), EDGE = abgr(0xFF243040), TEXT = abgr(0xFFE6EDF3), MUTED = abgr(0xFF8B99A9),
                   TEAL = abgr(0xFF5BD1D7), CORAL = abgr(0xFFF29787), WARN_BG = abgr(0xFF2D2023), INK = abgr(0xFF0F1419);
constexpr float ANCHOR_Y = 0.86f;      // the panel's centre, as a part of the screen height
constexpr float INK_TOP = 0.20f;       // the font's line top -> the top of its capital letters, as a part of its size
constexpr float PI = 3.14159265f;

// 0.9.61 (the maintainer 2026-11-06: "the other 2 prompt skins too, with an option to switch"): 1 = 01 Split tile, 2 = 02
// Instrument strip, 3 = 03 Orbit capsule (the default) - "PROMPTSTYLE <n>" from the app
inline std::atomic<int> g_style{3};
constexpr uint32_t PAPER = abgr(0xFFE6EDF3), PEACH = abgr(0xFFF6D5C7);

inline uint32_t fade(uint32_t c, float a) {   // the appearance: every colour times the panel's opacity
  const uint32_t al = (uint32_t)((float)(c >> 24) * (std::max)(0.0f, (std::min)(1.0f, a)) + 0.5f);
  return (c & 0x00FFFFFFu) | (al << 24);
}

// the label cut with "..." at the capsule's right edge (never smaller text)
inline std::string fit(SPF_UI_API* ui, float fs, const std::string& s, float maxw) {
  if (!ui->UI_CalcTextSizeWithFont) return s;
  float w = 0, h = 0;
  ui->UI_CalcTextSizeWithFont(SPF_FONT_BOLD, fs, s.c_str(), &w, &h);
  if (w <= maxw) return s;
  std::string t = s;
  while (!t.empty()) {
    do t.pop_back(); while (!t.empty() && ((unsigned char)t.back() & 0xC0) == 0x80);   // whole UTF-8 characters
    if (!t.empty() && ((unsigned char)t.back() & 0x80)) t.pop_back();
    while (!t.empty() && t.back() == ' ') t.pop_back();
    ui->UI_CalcTextSizeWithFont(SPF_FONT_BOLD, fs, (t + "...").c_str(), &w, &h);
    if (w <= maxw) return t + "...";
  }
  return "...";
}

inline void text(SPF_UI_API* ui, SPF_DrawList_Handle dl, float fs, float x, float ink_top, uint32_t col, const std::string& s) {
  const float y = ink_top - INK_TOP * fs;
  if (ui->UI_DrawList_AddTextWithFont) ui->UI_DrawList_AddTextWithFont(dl, SPF_FONT_BOLD, fs, x, y, col, s.c_str(), 0);
  else if (ui->UI_DrawList_AddText) ui->UI_DrawList_AddText(dl, x, y, col, s.c_str());
}

inline void arc(SPF_UI_API* ui, SPF_DrawList_Handle dl, float cx, float cy, float r, float deg0, float deg1, uint32_t col, float th) {
  if (deg1 <= deg0) return;
  if (deg1 - deg0 >= 359.9f || !ui->UI_DrawList_PathArcTo || !ui->UI_DrawList_PathStroke) {
    if (deg1 - deg0 >= 359.9f) ui->UI_DrawList_AddCircle(dl, cx, cy, r, col, 72, th);
    return;
  }
  const int n = (std::max)(1, (int)std::ceil((deg1 - deg0) / 5.0f));   // at most 5 degrees a segment
  ui->UI_DrawList_PathClear(dl);
  ui->UI_DrawList_PathArcTo(dl, cx, cy, r, deg0 * PI / 180.0f, deg1 * PI / 180.0f, n);
  ui->UI_DrawList_PathStroke(dl, col, SPF_DRAW_FLAG_NONE, th);
}

// the warning triangle with its exclamation, centred at (cx, cy), half-size r
inline void warn_mark(SPF_UI_API* ui, SPF_DrawList_Handle dl, float cx, float cy, float r, uint32_t tri, uint32_t mark, float H) {
  if (ui->UI_DrawList_AddTriangleFilled) ui->UI_DrawList_AddTriangleFilled(dl, cx, cy - r, cx + r, cy + r, cx - r, cy + r, tri);
  const float k = r / (0.22f * H);
  if (ui->UI_DrawList_AddLine) ui->UI_DrawList_AddLine(dl, cx, cy - 0.07f * H * k, cx, cy + 0.075f * H * k, mark, 0.045f * H * k);
  ui->UI_DrawList_AddCircleFilled(dl, cx, cy + 0.15f * H * k, 0.025f * H * k, mark, 12);
}

// the key's letters centred on cx with their ink top at top (shrunk to fit maxw)
inline void key_glyph(SPF_UI_API* ui, SPF_DrawList_Handle dl, float fs, float cx, float top, float maxw, uint32_t col,
                      const std::string& glyph) {
  float kw = 0, kh = 0;
  if (ui->UI_CalcTextSizeWithFont) {
    ui->UI_CalcTextSizeWithFont(SPF_FONT_BOLD, fs, glyph.c_str(), &kw, &kh);
    if (kw > maxw) { const float f = fs * maxw / kw; top += (fs - f) * 0.5f; fs = f; ui->UI_CalcTextSizeWithFont(SPF_FONT_BOLD, fs, glyph.c_str(), &kw, &kh); }
  }
  text(ui, dl, fs, cx - kw / 2, top, col, glyph);
}

struct Look { SPF_UI_API* ui; SPF_DrawList_Handle dl; float H, x0, y0, a; bool warn, hold, dots, caption; float progress, p;
              std::string glyph, label, cap; };

// 01 Split tile: a teal key tile, a navy label surface, a vertical gauge on the right
inline void draw_split(const Look& L) {
  auto X = [&](float u) { return L.x0 + u * L.H; };
  auto Y = [&](float v) { return L.y0 + v * L.H; };
  SPF_UI_API* ui = L.ui; SPF_DrawList_Handle dl = L.dl; const float H = L.H, a = L.a;
  ui->UI_DrawList_AddRectFilled(dl, X(0), Y(0), X(1), Y(1), fade(L.warn ? CORAL : TEAL, a), 0.10f * H, SPF_DRAW_FLAG_NONE);
  ui->UI_DrawList_AddRectFilled(dl, X(1.10f), Y(0), X(9.00f), Y(1), fade(L.warn ? WARN_BG : NAVY, a), 0.10f * H, SPF_DRAW_FLAG_NONE);
  const float lw = 0.025f * H;
  if (ui->UI_DrawList_AddRect)
    ui->UI_DrawList_AddRect(dl, X(1.10f) + lw / 2, Y(0) + lw / 2, X(9.00f) - lw / 2, Y(1) - lw / 2, fade(EDGE, a),
                            0.10f * H - lw / 2, SPF_DRAW_FLAG_NONE, lw);
  if (L.warn) warn_mark(ui, dl, X(0.50f), Y(0.47f), 0.26f * H, fade(INK, a), fade(CORAL, a), H);
  else if (L.dots) for (float u : {0.38f, 0.50f, 0.62f}) ui->UI_DrawList_AddCircleFilled(dl, X(u), Y(0.50f), 0.028f * H, fade(INK, a), 12);
  else key_glyph(ui, dl, 0.46f * H, X(0.50f), Y(0.28f), 0.80f * H, fade(INK, a), L.glyph);
  if (L.warn) {
    if (ui->UI_DrawList_AddLine) ui->UI_DrawList_AddLine(dl, X(8.55f), Y(0.27f), X(8.55f), Y(0.73f), fade(CORAL, a), 0.06f * H);
  } else if (L.progress >= 0.0f) {
    ui->UI_DrawList_AddRectFilled(dl, X(8.55f), Y(0.20f), X(8.64f), Y(0.80f), fade(EDGE, a), 0.045f * H, SPF_DRAW_FLAG_NONE);
    if (L.p > 0.0f)
      ui->UI_DrawList_AddRectFilled(dl, X(8.55f), Y(0.80f - 0.60f * L.p), X(8.64f), Y(0.80f), fade(TEAL, a),
                                    (std::min)(0.045f, 0.30f * L.p) * H, SPF_DRAW_FLAG_NONE);
  } else if (!L.dots) {
    ui->UI_DrawList_AddCircleFilled(dl, X(8.595f), Y(0.50f), 0.045f * H, fade(TEAL, a), 16);
  }
  const float tx = X(1.40f), maxw = (8.25f - 1.40f) * H;
  if (L.caption) {
    text(ui, dl, 0.18f * H, tx, Y(0.16f), fade(TEXT, a), L.cap);
    text(ui, dl, 0.34f * H, tx, Y(0.46f), fade(TEXT, a), fit(ui, 0.34f * H, L.label, maxw));
  } else {
    text(ui, dl, 0.36f * H, tx, Y(0.32f), fade(TEXT, a), fit(ui, 0.36f * H, L.label, maxw));
  }
}

// 02 Instrument strip: a pale plate, a dark inset key, ten progress cells along the top edge
inline void draw_strip(const Look& L) {
  auto X = [&](float u) { return L.x0 + u * L.H; };
  auto Y = [&](float v) { return L.y0 + v * L.H; };
  SPF_UI_API* ui = L.ui; SPF_DrawList_Handle dl = L.dl; const float H = L.H, a = L.a;
  ui->UI_DrawList_AddRectFilled(dl, X(0), Y(0), X(9), Y(1), fade(L.warn ? PEACH : PAPER, a), 0.08f * H, SPF_DRAW_FLAG_NONE);
  const float lw = 0.025f * H;
  if (ui->UI_DrawList_AddRect)
    ui->UI_DrawList_AddRect(dl, X(0) + lw / 2, Y(0) + lw / 2, X(9) - lw / 2, Y(1) - lw / 2, fade(INK, a), 0.08f * H - lw / 2,
                            SPF_DRAW_FLAG_NONE, lw);
  if (ui->UI_DrawList_AddLine) ui->UI_DrawList_AddLine(dl, X(1.05f), Y(0.22f), X(1.05f), Y(0.78f), fade(MUTED, a), 0.025f * H);
  if (L.warn) {
    warn_mark(ui, dl, X(0.52f), Y(0.47f), 0.27f * H, fade(INK, a), fade(PEACH, a), H);
  } else if (L.dots) {
    ui->UI_DrawList_AddCircleFilled(dl, X(0.52f), Y(0.50f), 0.19f * H, fade(NAVY, a), 32);
    for (float u : {0.40f, 0.52f, 0.64f}) ui->UI_DrawList_AddCircleFilled(dl, X(u), Y(0.50f), 0.028f * H, fade(PAPER, a), 12);
  } else {
    ui->UI_DrawList_AddRectFilled(dl, X(0.20f), Y(0.18f), X(0.84f), Y(0.82f), fade(NAVY, a), 0.08f * H, SPF_DRAW_FLAG_NONE);
    key_glyph(ui, dl, 0.34f * H, X(0.52f), Y(0.33f), 0.56f * H, fade(PAPER, a), L.glyph);
  }
  if (L.warn) {
    ui->UI_DrawList_AddRectFilled(dl, X(1.30f), Y(0.05f), X(8.65f), Y(0.10f), fade(INK, a), 0.0f, SPF_DRAW_FLAG_NONE);
  } else if (L.progress >= 0.0f) {
    const int done = (int)std::floor(10.0f * L.p + 1e-4f);
    for (int i = 0; i < 10; ++i)
      ui->UI_DrawList_AddRectFilled(dl, X(1.30f + 0.74f * i), Y(0.05f), X(1.30f + 0.74f * i + 0.69f), Y(0.10f),
                                    fade(i < done ? INK : MUTED, a), 0.0f, SPF_DRAW_FLAG_NONE);
  } else if (!L.dots) {
    ui->UI_DrawList_AddRectFilled(dl, X(1.30f), Y(0.05f), X(1.99f), Y(0.10f), fade(INK, a), 0.0f, SPF_DRAW_FLAG_NONE);
  }
  const float tx = X(1.30f), maxw = (8.70f - 1.30f) * H;
  if (L.caption) {
    text(ui, dl, 0.18f * H, tx, Y(0.16f), fade(INK, a), L.cap);
    text(ui, dl, 0.34f * H, tx, Y(0.46f), fade(INK, a), fit(ui, 0.34f * H, L.label, maxw));
  } else {
    text(ui, dl, 0.36f * H, tx, Y(0.32f), fade(INK, a), fit(ui, 0.36f * H, L.label, maxw));
  }
}

// key: "F" (press) / "Hold F" (hold, the ring fills) / "" (done by standing there: three dots) / "!" (a warning, no key)
// progress < 0 = nothing being done yet, 0..1 = how far
inline void draw(SPF_UI_API* ui, float vw, float vh, const std::string& key, const std::string& label, float progress = -1.0f) {
  if (!ui || label.empty() || !ui->UI_GetForegroundDrawList || !ui->UI_DrawList_AddRectFilled || !ui->UI_DrawList_AddCircleFilled) return;
  { std::lock_guard<std::mutex> lk(g_state_mutex); if (g_state.paused) return; }   // 2026-11-05 (the maintainer: "F Get out" over
                                                                                     // the Job completed screen): never over the game's own screens
  SPF_DrawList_Handle dl = ui->UI_GetForegroundDrawList();
  const bool warn = key == "!", hold = key.rfind("Hold ", 0) == 0, dots = key.empty();
  const std::string glyph = hold ? key.substr(5) : key;
  const bool caption = hold || (dots && progress >= 0.0f);
  const float p = (std::max)(0.0f, (std::min)(1.0f, progress));

  // appearance (150 ms): the opacity 0 -> 1 and the capsule sliding in from 0.10 H to the left; the dial stays put.
  // A prompt is "new" when it was not drawn for a quarter of a second; one entry per text, so two prompts in the
  // same frame do not restart each other.
  struct Seen { std::string id; std::chrono::steady_clock::time_point shown, seen; };
  static std::vector<Seen> seen_list;
  const auto now = std::chrono::steady_clock::now();
  const std::string id = key + "\t" + label;
  auto age = [&](std::chrono::steady_clock::time_point t0) { return std::chrono::duration<float>(now - t0).count(); };
  seen_list.erase(std::remove_if(seen_list.begin(), seen_list.end(), [&](const Seen& e) { return age(e.seen) > 0.25f; }),
                  seen_list.end());
  auto it = std::find_if(seen_list.begin(), seen_list.end(), [&](const Seen& e) { return e.id == id; });
  if (it == seen_list.end()) { seen_list.push_back({id, now, now}); it = seen_list.end() - 1; }
  it->seen = now;
  const float t = (std::min)(1.0f, age(it->shown) / 0.15f);
  const float a = t, ease = 1.0f - (1.0f - t) * (1.0f - t) * (1.0f - t);

  const float H = (std::max)(42.0f, vh / 18.0f);
  const float x0 = vw * 0.5f - 4.5f * H, y0 = vh * ANCHOR_Y - 0.5f * H;
  auto X = [&](float u) { return x0 + u * H; };
  auto Y = [&](float v) { return y0 + v * H; };
  const float slide = -0.10f * H * (1.0f - ease);

  // 0.9.61: the other two looks (their own appearance: 01 rises 0.08 H into place, 02 only fades in)
  const int style = g_style.load();
  if (style == 1 || style == 2) {
    std::string cap = hold ? "HOLD " + glyph : "AUTOMATIC";
    for (auto& c : cap) c = (char)std::toupper((unsigned char)c);
    Look L{ui, dl, H, x0, style == 1 ? y0 + 0.08f * H * (1.0f - ease) : y0, a, warn, hold, dots, caption, progress, p,
           glyph, label, cap};
    if (style == 1) draw_split(L); else draw_strip(L);
    return;
  }

  // the label capsule
  const float lw = 0.025f * H;
  ui->UI_DrawList_AddRectFilled(dl, X(1.20f) + slide, Y(0.10f), X(9.00f) + slide, Y(0.90f), fade(warn ? WARN_BG : NAVY, a),
                                0.40f * H, SPF_DRAW_FLAG_NONE);
  if (ui->UI_DrawList_AddRect)
    ui->UI_DrawList_AddRect(dl, X(1.20f) + slide + lw / 2, Y(0.10f) + lw / 2, X(9.00f) + slide - lw / 2, Y(0.90f) - lw / 2,
                            fade(warn ? CORAL : EDGE, a), 0.40f * H - lw / 2, SPF_DRAW_FLAG_NONE, lw);

  // the dial: its disk, the ring's track, the ring
  const float cx = X(0.50f), cy = Y(0.50f), rr = 0.40f * H, rt = 0.05f * H;
  ui->UI_DrawList_AddCircleFilled(dl, cx, cy, 0.48f * H, fade(warn ? WARN_BG : NAVY, a), 48);
  if (ui->UI_DrawList_AddCircle) ui->UI_DrawList_AddCircle(dl, cx, cy, rr, fade(EDGE, a), 72, rt);
  if (warn) arc(ui, dl, cx, cy, rr, -90.0f, 270.0f, fade(CORAL, a), rt);                       // all round, no meaning
  else if (progress >= 0.0f) { if (p > 0.0f) arc(ui, dl, cx, cy, rr, -90.0f, -90.0f + 360.0f * p, fade(TEAL, a), rt); }
  else if (!dots) arc(ui, dl, cx, cy, rr, -90.0f, -30.0f, fade(TEAL, a), rt);                  // ready to press

  // in the dial: the warning triangle, the three dots, or the key
  if (warn) {
    const float tx = cx, ty = Y(0.47f), r = 0.22f * H;
    if (ui->UI_DrawList_AddTriangleFilled)
      ui->UI_DrawList_AddTriangleFilled(dl, tx, ty - r, tx + r, ty + r, tx - r, ty + r, fade(CORAL, a));
    if (ui->UI_DrawList_AddLine) ui->UI_DrawList_AddLine(dl, tx, ty - 0.07f * H, tx, ty + 0.075f * H, fade(INK, a), 0.045f * H);
    ui->UI_DrawList_AddCircleFilled(dl, tx, ty + 0.15f * H, 0.025f * H, fade(INK, a), 12);
  } else if (dots) {
    for (float u : {0.38f, 0.50f, 0.62f}) ui->UI_DrawList_AddCircleFilled(dl, X(u), cy, 0.028f * H, fade(TEAL, a), 12);
  } else {
    float fs = 0.38f * H, kw = 0, kh = 0;
    if (ui->UI_CalcTextSizeWithFont) {
      ui->UI_CalcTextSizeWithFont(SPF_FONT_BOLD, fs, glyph.c_str(), &kw, &kh);
      if (kw > 0.56f * H) {                                   // a long key name ("Enter") shrinks to fit inside the ring
        fs *= 0.56f * H / kw;
        ui->UI_CalcTextSizeWithFont(SPF_FONT_BOLD, fs, glyph.c_str(), &kw, &kh);
      }
    }
    const float top = cy - (0.50f - 0.31f) * H * (fs / (0.38f * H));   // ink top 0.31 H at the full size, kept centred
    text(ui, dl, fs, cx - kw / 2, top, fade(TEXT, a), glyph);
  }

  // the text: one line, or a small caption over it while it is held / being done
  const float tx = X(1.55f) + slide, maxw = (8.65f - 1.55f) * H;
  if (caption) {
    std::string cap = hold ? "HOLD " + glyph : "AUTOMATIC";
    for (auto& c : cap) c = (char)std::toupper((unsigned char)c);
    text(ui, dl, 0.16f * H, tx, Y(0.23f), fade(MUTED, a), cap);
    text(ui, dl, 0.30f * H, tx, Y(0.49f), fade(TEXT, a), fit(ui, 0.30f * H, label, maxw));
  } else {
    text(ui, dl, 0.34f * H, tx, Y(0.33f), fade(TEXT, a), fit(ui, 0.34f * H, label, maxw));
  }
}

// "Hold [F]: lean in" -> key "Hold F", label "lean in"; "Look at the X" -> no key
inline void split(const std::string& text, std::string& key, std::string& label) {
  key.clear(); label = text;
  const size_t a = text.find('['), b = text.find(']');
  if (a == std::string::npos || b == std::string::npos || b < a) return;
  const std::string k = text.substr(a + 1, b - a - 1), before = text.substr(0, a);
  std::string rest = text.substr(b + 1);
  while (!rest.empty() && (rest[0] == ':' || rest[0] == ' ')) rest.erase(0, 1);
  std::string pre = before;
  while (!pre.empty() && pre.back() == ' ') pre.pop_back();
  key = pre.empty() ? k : pre + " " + k;
  label = rest.empty() ? text : rest;
}
}  // namespace tlprompt
