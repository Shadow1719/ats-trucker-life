// 0.8.7: compiled and fed by probe_plugin.cpp (on_truck_data). The C++ twin of companion/bumps.py (BumpDetector): keep the
// numbers in step with the Python reference and its tests (companion/test_bumps.py).
//
// Feed it every truck-data frame (30-60 Hz) from the game thread, where probe_plugin.cpp already reads
// td.local_linear_acceleration for the camera:
//     g_bumps.feed(now_seconds, td.speed, td.local_linear_acceleration.y, nullptr, 0);
// (pass the wheels' suspension deflection array and count when SPF exposes it; without it the vertical
// acceleration alone decides, like the Python twin with deflections=None).
// Heartbeat JSON (sender thread): ,"road":{"bumps":<count>,"last":<strength m/s2>,"hard":<count of hard ones>}
// App side: spf_adapter maps road.bumps -> world.bumps; a new count = a jolt -> the driver says "rough patch".
//
// Thresholds are GPT REQ_019 E values - tune on the gaming PC with a smooth-road baseline per truck.

#pragma once
#include <atomic>
#include <cmath>

struct BumpDetector {
  float threshold = 3.0f, min_speed = 5.0f, defl_rate = 0.5f, window = 0.150f, debounce = 5.0f;
  float baseline_s = 0.5f, max_gap = 0.25f, hard = 6.0f;
  double t = -1, last_hit = -1e9, accel_t = -1e9, defl_t = -1e9;
  float base = 0, accel_s = 0, defl[8] = {0};
  int ndefl = 0;
  std::atomic<int> count{0}, hard_count{0};
  std::atomic<float> last{0};

  void reset(double now, float ay, const float* d, int n) {
    t = now; base = ay; last_hit = accel_t = defl_t = -1e9; accel_s = 0;
    ndefl = (d && n > 0 && n <= 8) ? n : 0;
    for (int i = 0; i < ndefl; ++i) defl[i] = d[i];
  }

  // returns true on a hit
  bool feed(double now, float speed, float ay, const float* d, int n) {
    if (t < 0 || now - t > max_gap || now <= t) { reset(now, ay, d, n); return false; }
    const float dt = (float)(now - t);
    t = now;
    const float residual = ay - base;
    base += (ay - base) * (dt / (baseline_s + dt));
    if (d && n == ndefl && n > 0) {
      float rate = 0;
      for (int i = 0; i < n; ++i) rate = std::fmax(rate, std::fabs(d[i] - defl[i]) / dt);
      if (rate > defl_rate) defl_t = now;
    }
    ndefl = (d && n > 0 && n <= 8) ? n : 0;
    for (int i = 0; i < ndefl; ++i) defl[i] = d[i];
    const bool fast = std::fabs(speed) > min_speed;
    if (std::fabs(residual) > threshold && fast) {
      accel_s = (now - accel_t <= window) ? std::fmax(accel_s, std::fabs(residual)) : std::fabs(residual);
      accel_t = now;
    }
    const bool wheels_ok = !d || n == 0 || std::fabs(accel_t - defl_t) <= window;
    if (now - accel_t <= window && wheels_ok && now - last_hit >= debounce && fast) {
      last_hit = now;
      last.store(accel_s);
      count.fetch_add(1);
      if (accel_s > hard) hard_count.fetch_add(1);
      accel_t = -1e9;
      return true;
    }
    return false;
  }
};
