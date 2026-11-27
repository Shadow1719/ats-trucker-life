#include "../walk_physics_math.hpp"
#include "../washer_math.hpp"
#include "../walk_mode.hpp"
#include <cstdio>
#include <cstdlib>
using namespace walk_physics;
#define CHECK(x) do { if (!(x)) { std::fprintf(stderr,"FAIL line %d: %s\n",__LINE__,#x);std::exit(1); } } while(0)
bool near(double a,double b) { return std::fabs(a-b)<1e-8; }
int main() {
  Ground g; CHECK(!g.update(false,0,1,0.1));CHECK(!g.valid);
  CHECK(g.update(true,120,1,0.1));CHECK(near(g.y,120));
  CHECK(g.update(true,120.2,1,0.1));CHECK(near(g.y,120.2));
  CHECK(g.update(true,119.8,1,0.1));CHECK(near(g.y,120.05));
  CHECK(!g.update(false,-10000,1,0.1));CHECK(near(g.y,120.05));
  CHECK(!g.update(true,std::numeric_limits<double>::quiet_NaN(),1,0.1));
  CHECK(!g.update(true,120,0.3,0.1));CHECK(near(g.y,120.05));
  CHECK(!g.update(true,121,1,0.1));CHECK(!g.update(true,118,1,0.1));
  CHECK(g.update(true,119.9,1,-1));CHECK(near(g.y,120.05));
  CHECK(g.update(true,119.9,1,10));CHECK(near(g.y,119.9));
  auto v=slide({1,0,1},{-1,0,0});CHECK(near(v.x,0)&&near(v.z,1));
  v=slide({-1,0,1},{-1,0,0});CHECK(near(v.x,-1)&&near(v.z,1));
  v=slide({1,0,1},{-0.7071067811865,0,-0.7071067811865});CHECK(length(v)<1e-8);
  v=slide({1,0,1},{0,0,0});CHECK(length(v)==0);
  // Corner: a second plane removes the residual motion, never reverses into the first wall.
  v=slide(slide({1,0,1},{-1,0,0}),{0,0,-1});CHECK(length(v)==0);
  v=slide({1,0,0},{-0.6,0.8,0});CHECK(v.y>0&&dot(v,{-0.6,0.8,0})> -1e-8);CHECK(length(v)<=1);
  g.reset();CHECK(!g.valid);
  // 2026-11-10: the washer's grip by the aim (up 0.10, down -0.30), hysteresis 0.05; without the mid pictures, half way
  using namespace washer;
  CHECK(pose_for(0.30f,MID,true,0.10f,-0.30f)==HIGH);CHECK(pose_for(-0.50f,MID,true,0.10f,-0.30f)==LOW);
  CHECK(pose_for(-0.10f,HIGH,true,0.10f,-0.30f)==MID);CHECK(pose_for(0.07f,HIGH,true,0.10f,-0.30f)==HIGH);
  CHECK(pose_for(0.12f,MID,true,0.10f,-0.30f)==MID);CHECK(pose_for(0.16f,MID,true,0.10f,-0.30f)==HIGH);
  CHECK(pose_for(-0.27f,LOW,true,0.10f,-0.30f)==LOW);CHECK(pose_for(-0.24f,LOW,true,0.10f,-0.30f)==MID);
  CHECK(pose_for(-0.12f,HIGH,false,0.10f,-0.30f)==HIGH);CHECK(pose_for(-0.16f,HIGH,false,0.10f,-0.30f)==LOW);
  CHECK(pose_for(-0.08f,LOW,false,0.10f,-0.30f)==LOW);CHECK(pose_for(-0.04f,LOW,false,0.10f,-0.30f)==HIGH);
  CHECK(pose_for(0.0f,MID,false,0.10f,-0.30f)!=MID);
  { Regrip r=regrip_at(0);CHECK(r.drop==0&&!r.new_pose&&!r.done);
    r=regrip_at(0.16f);CHECK(r.drop>0.99f&&r.new_pose);r=regrip_at(0.10f);CHECK(r.drop>0.3f&&r.drop<1&&!r.new_pose);
    r=regrip_at(0.30f);CHECK(r.drop>0&&r.drop<1&&r.new_pose&&!r.done);r=regrip_at(0.5f);CHECK(r.drop==0&&r.done); }
  // 2026-11-10: the pre-trip starts at the nose (box front z0 = -4.6 here), not at the left front wheel by the door
  CHECK(walk::at_nose(0.0, -5.5, -4.6)); CHECK(walk::at_nose(1.2, -6.0, -4.6));
  CHECK(!walk::at_nose(-2.1, -1.5, -4.6));          /* the driver's door, behind the front wheel */
  CHECK(!walk::at_nose(-1.6, -3.0, -4.6));          /* beside the left front wheel */
  CHECK(!walk::at_nose(0.0, -8.0, -4.6));           /* too far in front */
  // 2026-11-10: a kerb (0.2 m) passes under the body's capsule; its top is still the head
  { const walk_physics::Capsule c = walk_physics::body_capsule();
    CHECK(c.centre - c.half - walk_physics::BODY_R > 0.2 + 1e-6);
    CHECK(std::fabs(c.centre + c.half + walk_physics::BODY_R - walk_physics::BODY_TOP) < 1e-9 && c.half > 0);
    walk_physics::Ground g; CHECK(g.update(true, 0.0, 1.0, 0.016)); CHECK(g.update(true, 0.2, 1.0, 0.016) && g.y == 0.2); }
  std::puts("PASS walk_math: ground hold / smoothing / slopes / cliffs / NaN / slide / corners / washer grips / pre-trip nose / kerbs");
}
