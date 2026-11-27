// Integration test: compile the actual probe implementation into an isolated host.
// No OnLoad, sender thread, autostart or game process is used.
#include "../probe_plugin.cpp"
#include <cstdlib>
#define CHECK(x) do { if (!(x)) { std::fprintf(stderr,"FAIL line %d: %s\n",__LINE__,#x);std::exit(1); } } while(0)
static unsigned camera_writes=0;
static SPF_CameraType active_camera=SPF_CAMERA_INTERIOR;
static float px=-45000,py=12,pz=30000;
static void select_camera(SPF_CameraType t) { ++camera_writes;active_camera=t; }
static bool current_camera(SPF_CameraType* t) { *t=active_camera;return true; }
static bool position(float* x,float* y,float* z) { *x=px;*y=py;*z=pz;return true; }
static void set_position(float x,float y,float z) { ++camera_writes;px=x;py=y;pz=z; }
int main() {
  SPF_Camera_API camera{};camera.Cam_SwitchTo=select_camera;camera.Cam_GetCurrentCamera=current_camera;
  camera.Cam_GetFreePosition=position;camera.Cam_SetFreePosition=set_position;camera.Cam_GetCameraWorldCoordinates=position;
  g_cam=&camera;g_mp=0;g_walk_world_loaded=true;
  g_state.have_truck=true;g_state.truck.wheel_count=2;
  g_state.truck.wheels[0].position={-1,0,-2};g_state.truck.wheels[0].radius=0.5f;
  g_state.truck.wheels[1].position={1,0,2};g_state.truck.wheels[1].radius=0.5f;
  g_state.truck_data.world_placement.position={-45000,10,30000};g_state.truck_data.parking_brake=true;
  handle_walk_cmd("physics 1");walk_frame();CHECK(g_walk_physics_active);
  handle_walk_cmd("physics 2");CHECK(g_walk_physics_requested.load());
  handle_walk_cmd("physics 0 extra");CHECK(g_walk_physics_requested.load());
  handle_walk_cmd("start 1.75 1.4 25 1 0 0 3");walk_frame();CHECK(g_walk.phase==4);   // 0.8.39: out behind the fade
  g_walk.t_phase=mono_s()-0.3;walk_frame();CHECK(g_walk.phase==1);
  CHECK(g_walk_native.status.find("not ATS 1.61.3.18")!=std::string::npos);            // core 0.9.6: exact build only
  walk_frame();CHECK(g_walk.phase==3);
  g_walk.t_phase=mono_s()-0.2;walk_frame();CHECK(g_walk.phase==2);
  const auto before=g_walk.prev;px+=1;g_walk.t_last=mono_s()-0.1;walk_frame();
  CHECK(walk_physics::finite(g_walk.prev));CHECK(std::hypot(g_walk.prev.x-before.x,g_walk.prev.z-before.z)<=0.15);
  // A previously acquired floor survives native loss and prevents horizontal travel over missing geometry.
  g_walk.physical_ground.valid=true;g_walk.physical_ground.y=20;
  const auto held=g_walk.prev;px+=1;g_walk.t_last=mono_s()-0.1;walk_frame();
  CHECK(g_walk.prev.x==held.x&&g_walk.prev.z==held.z);CHECK(std::fabs(g_walk.prev.y-21.75)<1e-6);
  handle_walk_cmd("physics 0");walk_frame();CHECK(!g_walk_physics_active&&!g_walk.physical_ground.valid);
  // A world change cancels walking without touching the old camera.
  const unsigned old_writes=camera_writes;g_walk_world_changed=true;walk_frame();CHECK(g_walk.phase==0&&camera_writes==old_writes);
  // Multiplayer / unknown block every phase, including switching / verification.
  for (int mp:{-2,-1,1,2}) for (int phase:{0,1,2,3}) {
    g_walk.phase=phase;g_walk.pending_start=true;g_mp=mp;
    const unsigned writes=camera_writes;walk_frame();CHECK(g_walk.phase==0&&camera_writes==writes);
  }
  g_mp=0;g_walk.phase=0;g_walk.pending_start=false;
  g_walk_world_loaded=false;handle_walk_cmd("start 1.75 1.4 25 1 0 0 3");
  const unsigned unloaded_writes=camera_writes;walk_frame();CHECK(g_walk.phase==0&&camera_writes==unloaded_writes);
  g_walk_world_loaded=true;
  handle_walk_cmd("start 1.75 1.4 25 1 0 0 3");walk_frame();g_walk.t_phase=mono_s()-0.3;walk_frame();   // fade -> 1
  walk_frame();g_walk.t_phase=mono_s()-0.2;walk_frame();
  CHECK(g_walk.phase==2);handle_walk_cmd("stop");walk_frame();CHECK(g_walk.phase==5);   // 0.8.39: in behind the fade
  g_walk.t_phase=mono_s()-0.5;walk_frame();CHECK(g_walk.phase==0);
  std::puts("PASS walk_host: options / camera transitions / legacy fallback / last-good / reload / MP all phases / stop");
}
