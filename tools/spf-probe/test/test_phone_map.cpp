// The real phone map page against a fake texture/draw API, no ATS or GPU required.
#include <windows.h>
#include <SPF/SPF_API/SPF_UI_API.h>
#include <SPF/SPF_API/SPF_Icons.h>
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <map>
#include <string>
#include <vector>

SPF_UI_API* g_ui = nullptr;
std::atomic<bool> g_app_connected{true};
constexpr uint32_t INK = 0xffffffff, MUTED = 0xffaaaaaa;
uint32_t rgba(int r,int g,int b,int a=255) {return r|(g<<8)|(b<<16)|(uint32_t(a)<<24);}
uint32_t fade(uint32_t c,float) {return c;}
std::string kv(const std::map<std::string,std::string>& m,const char* k,const char* def="") {
  auto i=m.find(k);return i==m.end()?def:i->second;
}
struct Projection {void map(float x,float y,float& X,float& Y)const {X=x*2;Y=y*2;}};
struct Pen {
  SPF_UI_API* ui; SPF_DrawList_Handle dl=nullptr;float s=1,a=1;const Projection* pj=nullptr;
  void center(SPF_Font,float,float,float,uint32_t,const std::string&) {}
};
#include "../phone_map.hpp"

static int loaded=0,destroyed=0,drawn=0;
static float first_x=0, first_y=0, right_x=0, bottom_y=0;
void* load(const void*,size_t,int* w,int* h) {*w=288;*h=528;return reinterpret_cast<void*>(uintptr_t(++loaded));}
void destroy(void*) {++destroyed;}
void quad(SPF_DrawList_Handle,void*,float x,float y,float rx,float,float,float by,float,float,
          float,float,float,float,float,float,float,float,uint32_t) {++drawn;first_x=x;first_y=y;right_x=rx;bottom_y=by;}
void check(bool b) {if(!b){std::fprintf(stderr,"phone map check failed\n");std::exit(1);}}
int main(int argc,char** argv) {
  check(argc==2);SetEnvironmentVariableA("LOCALAPPDATA",argv[1]);
  SPF_UI_API ui{};ui.UI_CreateTextureFromMemory=load;ui.UI_DestroyTexture=destroy;ui.UI_DrawList_AddImageQuad=quad;
  g_ui=&ui;Pen p{&ui};
  std::map<std::string,std::string> m{{"map_ready","1"},{"map_slot","1"},{"map_rev","123"},
                                    {"map_at",std::to_string(std::time(nullptr))}};
  page_map(p,m,10,20,282,517);check(loaded==1 && drawn==1);check(first_x==10 && first_y==20 && right_x==292 && bottom_y==537);
  page_map(p,m,10,20,282,517);check(loaded==1 && drawn==2); // reuse GPU texture
  g_phone_map_retry=-1;m["map_rev"]="124";
  page_map(p,m,10,20,282,517);check(loaded==2 && destroyed==1); // replace, release old
  Projection projection;p.pj=&projection;
  page_map(p,m,10,20,282,517);check(first_x==20); // cab perspective path
  int before=drawn;g_app_connected=false;
  page_map(p,m,10,20,282,517);check(drawn==before);
  g_app_connected=true;m["map_at"]="1";
  page_map(p,m,10,20,282,517);check(drawn==before);
  m["map_at"]=std::to_string(std::time(nullptr));m["map_rev"]="../../bad";
  page_map(p,m,10,20,282,517);check(drawn==before);
  check(phone_map_load(&ui,2)==nullptr);
  check(phone_map_load(&ui,0)==nullptr); // fixture has invalid dimensions
  phone_map_release();check(destroyed==2);
  std::puts("phone map texture, replacement, projection, stale/disconnect and validation checks passed");
}
