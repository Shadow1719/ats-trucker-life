cmake_minimum_required(VERSION 3.20)
project(TruckerLifeCore VERSION 0.1.0 LANGUAGES CXX)

# The SPF repository is a full framework project.  We only need its public
# plugin API for this probe; configuring SPF itself would also configure its
# example plugins (MyPlugin) and signing/deployment machinery.
# Headers must match the SPF runtime shipped in the test package
# (build-spf-probe.yml downloads spf-framework_v1.2.5.zip). Cloning the
# default branch let the headers drift ahead of the runtime.
set(SPF_GIT_REF "v1.2.5" CACHE STRING "SPF-Framework tag whose public API headers the probe compiles against")
set(SPF_SOURCE_DIR "${CMAKE_BINARY_DIR}/_spf-framework-src-${SPF_GIT_REF}" CACHE PATH "Existing SPF source headers (SPF_GIT_REF)")
if(NOT EXISTS "${SPF_SOURCE_DIR}/include/SPF/SPF_API/SPF_Plugin.h")
  execute_process(
    COMMAND git clone --depth 1 --branch "${SPF_GIT_REF}" https://github.com/TrackAndTruckDevs/SPF-Framework.git "${SPF_SOURCE_DIR}"
    RESULT_VARIABLE SPF_CLONE_RESULT
    OUTPUT_QUIET
    ERROR_VARIABLE SPF_CLONE_ERROR
  )
  if(NOT SPF_CLONE_RESULT EQUAL 0)
    message(FATAL_ERROR "Failed to clone SPF-Framework: ${SPF_CLONE_ERROR}")
  endif
endif

add_library(spf_plugin_api INTERFACE)
target_include_directories(spf_plugin_api INTERFACE
  "${SPF_SOURCE_DIR}/include/SPF/SPF_API"
  "${SPF_SOURCE_DIR}/include"
  "${SPF_SOURCE_DIR}/vendor/scs-sdk/include"
)

add_library(TruckerLifeCore SHARED probe_plugin.cpp)

target_compile_features(TruckerLifeCore PRIVATE cxx_std_20)
target_link_libraries(TruckerLifeCore PRIVATE spf_plugin_api)

if(WIN32)
  target_link_libraries(TruckerLifeCore PRIVATE ws2_32)
endif

# Deliberately left at CMake's default multi-config layout
# ("${CMAKE_BINARY_DIR}/<Config>/TruckerLifeCore.dll", e.g. build/core/Release/TruckerLifeCore.dll):
# .github/workflows/build-spf-probe.yml checks the DLL at that exact path.
set_target_properties(TruckerLifeCore PROPERTIES
  PREFIX ""
  OUTPUT_NAME "TruckerLifeCore"
)

if(MSVC)
  target_compile_options(TruckerLifeCore PRIVATE /W4 /permissive-)
endif

# 0.9.47 (docs/MODULAR_BASE.md "The core"): the Trucker Life Base core - the same source without the parts Base does not
# have (light passes, shop, fleet, sleep dial, pump terminal, dialogue, police lights, the laptop page); base_stubs.hpp
option(TL_BASE "Build the Trucker Life Base core" OFF)
if(TL_BASE)
  target_compile_definitions(TruckerLifeCore PRIVATE TL_BASE=1)
endif

# SPF Probe build: API-only integration; do not configure the full SPF framework project.
option(SPF_BUILD_PHONE_MAP_TEST "Build the Windows phone texture regression test" OFF)
if(SPF_BUILD_PHONE_MAP_TEST AND WIN32)
  add_executable(phone_map_test test/test_phone_map.cpp)
  target_compile_features(phone_map_test PRIVATE cxx_std_20)
  target_link_libraries(phone_map_test PRIVATE spf_plugin_api)
endif

# : official NVIDIA headers, no PhysX library linked or shipped.
if(WIN32 AND MSVC)
  set(WALK_PHYSX_COMMIT "5e42a5f112351a223c19c17bb331e6c55037b8eb")
  set(WALK_PHYSX_ROOT "${CMAKE_BINARY_DIR}/_physx-3.4-headers" CACHE PATH "PhysX-3.4 source root (headers only)")
  if(NOT EXISTS "${WALK_PHYSX_ROOT}/PhysX_3.4/Include/PxScene.h")
    # like the SPF headers above: fetched once, only the two include folders (BSD-3, NVIDIAGameWorks/PhysX-3.4)
    execute_process(COMMAND git clone --depth 1 --filter=blob:none --sparse
                            https://github.com/NVIDIAGameWorks/PhysX-3.4.git "${WALK_PHYSX_ROOT}" RESULT_VARIABLE r1)
    execute_process(COMMAND git -C "${WALK_PHYSX_ROOT}" sparse-checkout set PhysX_3.4/Include PxShared/include)
    execute_process(COMMAND git -C "${WALK_PHYSX_ROOT}" fetch --depth 1 origin ${WALK_PHYSX_COMMIT})
    execute_process(COMMAND git -C "${WALK_PHYSX_ROOT}" checkout --detach ${WALK_PHYSX_COMMIT})
  endif
  if(NOT EXISTS "${WALK_PHYSX_ROOT}/PhysX_3.4/Include/PxScene.h")
    message(FATAL_ERROR "PhysX-3.4 headers missing: set WALK_PHYSX_ROOT (see from_gpt/ README)")
  endif
  target_include_directories(TruckerLifeCore SYSTEM PRIVATE "${WALK_PHYSX_ROOT}/PhysX_3.4/Include" "${WALK_PHYSX_ROOT}/PxShared/include")
  target_link_libraries(TruckerLifeCore PRIVATE psapi)
endif
option(SPF_BUILD_WALK_TEST "Build pure walk physics and native safety tests" OFF)
if(SPF_BUILD_WALK_TEST)
  enable_testing
  add_executable(walk_math_test test/walk_math_test.cpp)
  target_compile_features(walk_math_test PRIVATE cxx_std_20)
  add_test(NAME walk_math COMMAND walk_math_test)
endif


if(SPF_BUILD_WALK_TEST AND WIN32 AND MSVC)
  add_executable(walk_host_test test/walk_host_test.cpp)
  target_compile_features(walk_host_test PRIVATE cxx_std_20)
  target_include_directories(walk_host_test SYSTEM PRIVATE "${WALK_PHYSX_ROOT}/PhysX_3.4/Include" "${WALK_PHYSX_ROOT}/PxShared/include")
  target_link_libraries(walk_host_test PRIVATE spf_plugin_api ws2_32 psapi)
  add_test(NAME walk_host COMMAND walk_host_test)
endif

