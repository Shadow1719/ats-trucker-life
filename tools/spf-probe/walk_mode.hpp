// 0.8.0: walk-around - get out and walk round the parked truck in first person (the player's handoff, clean-room).
//
// The game's own developer free camera is the eyes; the probe keeps it to a walking person every frame:
// * eye height above the ground (the truck's wheel contact: wheel y - radius, from the telemetry constants),
// * at most `speed` m/s across the ground (the free camera flies much faster: each frame the move is cut back),
// * within `radius` m of the truck / trailer, never inside them (boxes from the wheels, the hook and margins),
// * a small head bob while walking (optional).
// Out of the cab = the driver's door (left, US); back in only near the door (optional) - the app sends WALK start /
// WALK stop on the pre-trip key. The developer mode is switched on by the probe only if the free camera needs it and
// switched off again after. Walking ends at once if the truck moves, the parking brake is released, another camera is
// chosen or the game is in multiplayer.
//
// Coordinates: SCS world (x east, y up, z south), heading 0 = north, counter-clockwise. Vehicle-local (SCS): x right,
// y up, z BACKWARD (forward is -z) - the wheel / hook / cabin constants are in it.
#pragma once
#include <algorithm>
#include <cmath>

namespace walk {

struct V3 { double x = 0, y = 0, z = 0; };

// local (SCS vehicle space) -> world, around the placement's position and heading (pitch / roll ignored: parked)
inline V3 to_world(const V3& pos, double heading, const V3& l) {
  const double a = heading * 2.0 * 3.14159265358979, c = std::cos(a), s = std::sin(a);
  return {pos.x + l.x * c + l.z * s, pos.y + l.y, pos.z - l.x * s + l.z * c};
}
inline V3 to_local(const V3& pos, double heading, const V3& w) {
  const double a = heading * 2.0 * 3.14159265358979, c = std::cos(a), s = std::sin(a);
  const double dx = w.x - pos.x, dz = w.z - pos.z;
  return {dx * c - dz * s, w.y - pos.y, dx * s + dz * c};
}

// A vehicle's footprint in its own space (x right, z backward): a box.
struct Box {
  double x0 = -1.3, x1 = 1.3, z0 = -3.0, z1 = 3.0;   // z0 = front (smaller z), z1 = rear
  V3 pos; double heading = 0; bool valid = false;
};

// The box from the wheels: width = outer wheel + tyre; front / rear = first / last axle + overhangs.
template <class Wheels>
inline Box box_from_wheels(const Wheels* w, unsigned n, double front_over, double rear_over, double extra_front_z,
                           bool use_extra) {
  Box b;
  if (!w || n == 0) return b;
  double xmax = 0, zmin = 1e9, zmax = -1e9;
  for (unsigned i = 0; i < n; ++i) {
    xmax = (std::max)(xmax, std::fabs(static_cast<double>(w[i].position.x)) + 0.2);
    zmin = (std::min)(zmin, static_cast<double>(w[i].position.z));
    zmax = (std::max)(zmax, static_cast<double>(w[i].position.z));
  }
  b.x0 = -(std::max)(1.1, xmax); b.x1 = (std::max)(1.1, xmax);
  b.z0 = zmin - front_over;
  if (use_extra) b.z0 = (std::min)(b.z0, extra_front_z - front_over);   // a trailer: in front of the kingpin
  b.z1 = zmax + rear_over;
  b.valid = true;
  return b;
}

// 2026-11-10: the pre-trip's trigger - at the truck's nose (the box's front z0, its middle), in front of the bumper,
// well away from the driver's door (the maintainer: "incurca urcatul in cabina"). x / z in the truck's own space.
inline bool at_nose(double x, double z, double z0) {
  return std::hypot(x, z - (z0 - 0.8)) < 2.0 && z < z0 + 0.3;
}

// Ground under the vehicle in its own space: the wheels' contact (y - radius), averaged.
template <class Wheels>
inline double ground_y(const Wheels* w, unsigned n) {
  if (!w || n == 0) return 0.0;
  double s = 0;
  for (unsigned i = 0; i < n; ++i) s += static_cast<double>(w[i].position.y) - static_cast<double>(w[i].radius);
  return s / n;
}

// Distance (on the ground) from a world point to a box, and the nearest point on the box edge.
inline double box_dist(const Box& b, const V3& w, V3* nearest_local, V3* local_out) {
  const V3 l = to_local(b.pos, b.heading, w);
  if (local_out) *local_out = l;
  const double cx = std::clamp(l.x, b.x0, b.x1), cz = std::clamp(l.z, b.z0, b.z1);
  if (nearest_local) *nearest_local = {cx, l.y, cz};
  return std::hypot(l.x - cx, l.z - cz);
}

// Pushed out of a box (inflated by margin) to the nearest side.
inline bool push_out(const Box& b, double margin, V3* w) {
  if (!b.valid) return false;
  V3 l = to_local(b.pos, b.heading, *w);
  const double x0 = b.x0 - margin, x1 = b.x1 + margin, z0 = b.z0 - margin, z1 = b.z1 + margin;
  if (l.x <= x0 || l.x >= x1 || l.z <= z0 || l.z >= z1) return false;
  const double dl = l.x - x0, dr = x1 - l.x, df = l.z - z0, dk = z1 - l.z;
  const double m = (std::min)((std::min)(dl, dr), (std::min)(df, dk));
  if (m == dl) l.x = x0; else if (m == dr) l.x = x1; else if (m == df) l.z = z0; else l.z = z1;
  const double y = w->y;
  *w = to_world(b.pos, b.heading, l);
  w->y = y;
  return true;
}

struct Config {
  double eye = 1.75, speed = 1.4, radius = 25.0, margin = 0.35, door_m = 3.0, bob = 1.0;
  bool collide = true, need_door = true;
};

// One frame: from the last accepted point `prev` and where the free camera went (`want`), the point to keep.
// `ground` is the world height of the ground. Returns the new point; `moved` = metres walked this frame.
inline V3 constrain(const Config& c, const V3& prev, const V3& want, double dt, double ground, const Box& truck,
                    const Box& trailer, double* stride, double* moved) {
  V3 n = want;
  double dx = want.x - prev.x, dz = want.z - prev.z;
  const double d = std::hypot(dx, dz), lim = c.speed * (std::max)(0.0, (std::min)(dt, 0.25));
  if (d > lim && d > 1e-9) { dx *= lim / d; dz *= lim / d; }
  n.x = prev.x + dx; n.z = prev.z + dz;
  if (c.collide) { push_out(truck, c.margin, &n); push_out(trailer, c.margin, &n); }
  // the tether: within radius of the nearest of truck / trailer
  V3 nl_t, nl_r, l_t, l_r;
  const double dt_ = truck.valid ? box_dist(truck, n, &nl_t, &l_t) : 1e9;
  const double dr_ = trailer.valid ? box_dist(trailer, n, &nl_r, &l_r) : 1e9;
  const double dmin = (std::min)(dt_, dr_);
  if (dmin < 1e8 && dmin > c.radius) {
    const Box& b = dt_ <= dr_ ? truck : trailer;
    const V3& near_l = dt_ <= dr_ ? nl_t : nl_r;
    const V3& l = dt_ <= dr_ ? l_t : l_r;
    const double k = c.radius / dmin;
    const V3 pulled = {near_l.x + (l.x - near_l.x) * k, 0, near_l.z + (l.z - near_l.z) * k};
    const V3 w2 = to_world(b.pos, b.heading, pulled);
    n.x = w2.x; n.z = w2.z;
  }
  const double step = std::hypot(n.x - prev.x, n.z - prev.z);
  if (moved) *moved = step;
  if (stride) *stride += step;
  // 0.8.71 (the maintainer: "below 60 FPS the walk gets jerky"): the bob no longer snaps to nothing on a frame without a step
  // (at a low frame rate frames with and without a step alternate) - its weight eases in / out over ~0.2 s
  static double bob_w = 0.0;
  const double target = step > 1e-4 ? 1.0 : 0.0, ease = (std::min)(1.0, (std::max)(0.0, dt) / 0.2);
  bob_w += (target - bob_w) * ease;
  const double bob = c.bob > 0 && stride ? 0.025 * c.bob * std::sin(*stride * 3.14159265358979 / 0.75) : 0.0;
  n.y = ground + c.eye + bob * bob_w;
  return n;
}

}  // namespace walk
