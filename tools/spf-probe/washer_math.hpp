// 2026-11-10: the pressure washer's grip by the aim and its re-grip (washer.hpp) - pure, tested by test/walk_math_test.cpp
#pragma once

namespace washer {

enum Pose { HIGH = 0, MID = 1, LOW = 2, NPOSE = 3 };
// pure: the grip for this pitch. cur = the grip now (hysteresis 0.05 rad so it never flickers at a line); without the
// mid pictures the line between high and low is half way.
inline int pose_for(float pitch, int cur, bool have_mid, float up, float down) {
  const float h = 0.05f;
  if (!have_mid) {
    const float mid = 0.5f * (up + down);
    if (cur == HIGH) return pitch < mid - h ? LOW : HIGH;
    if (cur == LOW) return pitch > mid + h ? HIGH : LOW;
    return pitch >= mid ? HIGH : LOW;
  }
  if (cur == HIGH && pitch > up - h) return HIGH;
  if (cur == LOW && pitch < down + h) return LOW;
  if (cur == MID && pitch <= up + h && pitch >= down - h) return MID;
  return pitch > up ? HIGH : (pitch < down ? LOW : MID);
}

// pure: the re-grip. t = seconds since it began; out: how far down the hands are (0 = in place, 1 = out of sight) and
// whether the new grip is the one drawn. Down 0.16 s, up 0.22 s, eased.
struct Regrip { float drop; bool new_pose; bool done; };
inline Regrip regrip_at(float t) {
  const float dn = 0.16f, up = 0.22f;
  auto ease = [](float u) { u = u < 0 ? 0 : (u > 1 ? 1 : u); return u * u * (3 - 2 * u); };
  if (t < dn) return {ease(t / dn), false, false};
  if (t < dn + up) return {1.0f - ease((t - dn) / up), true, false};
  return {0.0f, true, true};
}

}  // namespace washer
