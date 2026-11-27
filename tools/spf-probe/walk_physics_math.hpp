#pragma once
#include "walk_mode.hpp"
#include <limits>
namespace walk_physics {
inline bool finite(const walk::V3& p) { return std::isfinite(p.x) && std::isfinite(p.y) && std::isfinite(p.z); }
inline double dot(const walk::V3& a,const walk::V3& b) { return a.x*b.x+a.y*b.y+a.z*b.z; }
inline walk::V3 add(const walk::V3& a,const walk::V3& b) { return {a.x+b.x,a.y+b.y,a.z+b.z}; }
inline walk::V3 sub(const walk::V3& a,const walk::V3& b) { return {a.x-b.x,a.y-b.y,a.z-b.z}; }
inline walk::V3 mul(const walk::V3& a,double t) { return {a.x*t,a.y*t,a.z*t}; }
inline double length(const walk::V3& a) { return std::sqrt(dot(a,a)); }
// Remove only motion into the surface. Invalid normals stop movement, never generate a NaN camera.
inline walk::V3 slide(const walk::V3& delta,const walk::V3& normal) {
  const double nn=dot(normal,normal);
  if (!finite(delta)||!finite(normal)||nn<0.5||nn>1.5) return {};
  return sub(delta,mul(normal,(std::min)(0.0,dot(delta,normal))/nn));
}
// 2026-11-10 (the maintainer: "nu pot urca bordura. coliziune"): the body's capsule ended 5 cm above the feet, so a kerb's face
// stopped it. Its bottom now sits STEP_UP above the feet (the same rise Ground::update accepts), the top stays at the
// head: anything up to a kerb / a step goes under the capsule and the ground ray lifts the walker onto it.
constexpr double STEP_UP = 0.35, BODY_TOP = 1.85, BODY_R = 0.3;
struct Capsule { double centre; double half; };       // centre above the feet; half = the cylinder's half length
inline Capsule body_capsule() {
  const double bottom = STEP_UP, len = BODY_TOP - bottom;   // sphere to sphere
  return {bottom + len * 0.5, (len - 2 * BODY_R) * 0.5};
}
struct Ground {
  bool valid=false;
  double y=0;
  void reset() { valid=false; y=0; }
  // A missing / implausible hit preserves the last good height. Rise immediately to avoid clipping;
  // ease small descents, never accept a cliff or an overhead surface as an ordinary walking step.
  bool update(bool hit,double target,double normal_y,double dt) {
    if (!hit||!std::isfinite(target)||!std::isfinite(normal_y)||normal_y<0.65||normal_y>1.01) return false;
    if (valid && (target-y>STEP_UP || y-target>0.65)) return false;
    if (!valid) { y=target;valid=true;return true; }
    const double limit=1.5*std::clamp(std::isfinite(dt)?dt:0.0,0.0,0.25);
    y=target>=y?target:(std::max)(target,y-limit);
    return true;
  }
};
}
