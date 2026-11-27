// 0.9.68 (dev, LAB; the maintainer 2026-11-07: "Clasele adr - examen = loading screen si 1-2-3 intrebari reale cu variante de
// raspuns. Nu nimeresti, nu iei examenul" and "Fara easy. Poti pune o bifa undeva de hint"): the course test - one
// question at a time over the game (a dark veil, a panel in the middle), the answers as buttons; the mouse is ours
// while it shows. The app holds the questions and grades them; the core only draws and reports the click.
//   QUIZ show\t<title>\t<question>\t<answer 1>|<answer 2>|...(2-4)\t<hint: the right one 0-3, or -1>\t<"1 / 3">
//   QUIZ result\t<title>\t<text>\t<1 passed | 0 failed>      the end, with one OK button
//   QUIZ hide
// A click queues the event "quiz" {seq, pick: i} (an answer) or {seq, act: "done"} (OK). Only a picture: no game write.
#pragma once
#include <mutex>
#include <string>
#include <vector>

struct QuizView {
  bool on = false, result = false, passed = false, answered = false;
  std::string title, text, progress;
  std::vector<std::string> answers;
  int hint = -1;
  double start = 0;
};
inline std::mutex g_quiz_mu;
inline QuizView g_quiz;
inline int g_quiz_seq = 0;
inline bool g_quiz_mouse = false;

inline std::vector<std::string> quiz_split(const std::string& s, char sep) {
  std::vector<std::string> out;
  size_t a = 0;
  while (true) {
    const size_t b = s.find(sep, a);
    out.push_back(s.substr(a, b == std::string::npos ? std::string::npos : b - a));
    if (b == std::string::npos) break;
    a = b + 1;
  }
  return out;
}

inline void handle_quiz(const std::string& line) {       // network thread
  std::lock_guard<std::mutex> lk(g_quiz_mu);
  if (line == "QUIZ hide") { g_quiz.on = false; return; }
  auto f = quiz_split(line, '\t');
  auto clip = [](std::string v, size_t n) {
    for (char& c : v) if ((unsigned char)c < 32) c = ' ';
    return v.size() > n ? v.substr(0, n) : v;
  };
  if (f[0] == "QUIZ show" && f.size() >= 4) {
    QuizView q;
    q.title = clip(f[1], 80);
    q.text = clip(f[2], 400);
    for (auto& a : quiz_split(f[3], '|')) if (!a.empty() && q.answers.size() < 4) q.answers.push_back(clip(a, 160));
    q.hint = f.size() > 4 ? std::atoi(f[4].c_str()) : -1;
    if (q.hint >= (int)q.answers.size()) q.hint = -1;
    q.progress = f.size() > 5 ? clip(f[5], 16) : "";
    q.on = q.answers.size() >= 2;
    q.start = lights_now();
    g_quiz = q;
  } else if (f[0] == "QUIZ result" && f.size() >= 4) {
    QuizView q;
    q.result = true;
    q.title = clip(f[1], 80);
    q.text = clip(f[2], 400);
    q.passed = f[3] == "1";
    q.on = true;
    q.start = lights_now();
    g_quiz = q;
  }
}

inline void quiz_mouse(SPF_UI_API* ui, bool want) {      // render thread
  if (want == g_quiz_mouse) return;
  g_quiz_mouse = want;
  if (ui->UI_SetMouseBlockState) ui->UI_SetMouseBlockState(want, want, want);
  if (ui->UI_SetMouseOverride) ui->UI_SetMouseOverride(want);
}

inline void quiz_frame(SPF_UI_API* ui, float vw, float vh) {   // render thread
  QuizView q;
  {
    std::lock_guard<std::mutex> lk(g_quiz_mu);
    q = g_quiz;
  }
  quiz_mouse(ui, q.on && !q.answered);
  if (!q.on || !ui->UI_GetForegroundDrawList || !ui->UI_DrawList_AddTextWithFont) return;
  SPF_DrawList_Handle dl = ui->UI_GetForegroundDrawList();
  const float s = (std::max)(0.7f, vh / 1080.0f);
  const float k = (float)(std::min)(1.0, (lights_now() - q.start) / 0.3);
  auto col = [&](int r, int g, int b, float a) { return lights_rgba(r, g, b, a * k); };
  ui->UI_DrawList_AddRectFilled(dl, 0, 0, vw, vh, col(0, 0, 0, 0.72f), 0, SPF_DRAW_FLAG_NONE);
  const float pw = (std::min)(vw * 0.62f, 980 * s), px0 = (vw - pw) / 2, px1 = px0 + pw;
  const float bh = 54 * s, gap = 12 * s;
  const int n = q.result ? 1 : (int)q.answers.size();
  const float ph = 150 * s + 60 * s + n * (bh + gap), py0 = (vh - ph) / 2, py1 = py0 + ph;
  ui->UI_DrawList_AddRectFilled(dl, px0, py0, px1, py1, col(16, 19, 25, 0.97f), 12 * s, SPF_DRAW_FLAG_NONE);
  ui->UI_DrawList_AddRectFilled(dl, px0, py0, px0 + 5 * s, py1, col(79, 227, 166, 0.95f), 0, SPF_DRAW_FLAG_NONE);
  const float tx = px0 + 32 * s, wrap = pw - 64 * s;
  ui->UI_DrawList_AddTextWithFont(dl, SPF_FONT_BOLD, 22 * s, tx, py0 + 22 * s, col(79, 227, 166, 1), q.title.c_str(), 0);
  if (!q.progress.empty()) {
    float w = 0, h = 0;
    if (ui->UI_CalcTextSizeWithFont) ui->UI_CalcTextSizeWithFont(SPF_FONT_BOLD, 20 * s, q.progress.c_str(), &w, &h);
    ui->UI_DrawList_AddTextWithFont(dl, SPF_FONT_BOLD, 20 * s, px1 - 32 * s - w, py0 + 24 * s, col(185, 195, 210, 1),
                                    q.progress.c_str(), 0);
  }
  ui->UI_DrawList_AddTextWithFont(dl, SPF_FONT_REGULAR, 26 * s, tx, py0 + 62 * s, col(236, 239, 244, 1), q.text.c_str(), wrap);
  float mx = -1, my = -1;
  if (ui->UI_GetMousePos) ui->UI_GetMousePos(&mx, &my);
  const bool click = ui->UI_IsMouseClicked && ui->UI_IsMouseClicked(SPF_MOUSE_BUTTON_LEFT);
  float y = py1 - n * (bh + gap) - 14 * s;
  for (int i = 0; i < n; ++i, y += bh + gap) {
    const char* label = q.result ? "OK" : q.answers[i].c_str();
    const float x0 = tx, x1 = px1 - 32 * s, y0 = y, y1 = y + bh;
    const bool hov = !q.answered && mx >= x0 && mx <= x1 && my >= y0 && my <= y1;
    ui->UI_DrawList_AddRectFilled(dl, x0, y0, x1, y1, hov ? col(58, 66, 80, 1) : col(32, 37, 46, 0.95f), 8 * s,
                                  SPF_DRAW_FLAG_NONE);
    const bool hint = !q.result && i == q.hint;
    ui->UI_DrawList_AddRect(dl, x0, y0, x1, y1, hint ? col(79, 227, 166, 1) : col(90, 100, 116, 0.8f), 8 * s,
                            SPF_DRAW_FLAG_NONE, (hint ? 3.0f : 1.5f) * s);
    ui->UI_DrawList_AddTextWithFont(dl, q.result ? SPF_FONT_BOLD : SPF_FONT_REGULAR, 22 * s, x0 + 20 * s,
                                    y0 + (bh - 22 * s) / 2, col(236, 239, 244, 1), label, x1 - x0 - 70 * s);
    if (hint) {                                           // the Hint box ticked: a drawn tick on the right answer
      const float cx = x1 - 34 * s, cy = (y0 + y1) / 2;
      const uint32_t g = col(79, 227, 166, 1);
      ui->UI_DrawList_AddLine(dl, cx - 10 * s, cy, cx - 3 * s, cy + 8 * s, g, 4 * s);
      ui->UI_DrawList_AddLine(dl, cx - 3 * s, cy + 8 * s, cx + 12 * s, cy - 10 * s, g, 4 * s);
    }
    if (hov && click) {
      int seq;
      {
        std::lock_guard<std::mutex> lk(g_quiz_mu);
        seq = ++g_quiz_seq;
        g_quiz.answered = true;                           // one click per question: the app sends the next one
        if (q.result) g_quiz.on = false;
      }
      snapshot_and_queue("quiz", q.result ? "{\"seq\":" + std::to_string(seq) + ",\"act\":\"done\"}"
                                          : "{\"seq\":" + std::to_string(seq) + ",\"pick\":" + std::to_string(i) + "}");
      log_line("quiz", q.result ? std::string("OK clicked") : "answer " + std::to_string(i) + " clicked");
    }
  }
  if (!q.answered) draw_inv_cursor(ui);
}
