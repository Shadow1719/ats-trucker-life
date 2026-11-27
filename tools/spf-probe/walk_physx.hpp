#pragma once
// The walk's ground / walls backend off Windows (a stub): on Windows our own scene queries do it (world_query.hpp).
#include "walk_physics_math.hpp"
#include <string>
namespace walk_physx {
struct Native {
 std::string status="off: no scene queries on this platform";
 void invalidate() {} bool discover(double,const walk::V3&) {return false;}
 bool ground(const walk::V3&,const walk::V3&,double,double*,double*,bool*) {return false;}
 bool move(const walk::V3&,walk::V3*,double,const walk::V3&,bool*) {return false;}
};
}
