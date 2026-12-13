cmake_minimum_required(VERSION 3.25)

# kontakt-loader: loads an NKI into Kontakt (VST3) the way a user would (an OLE file drop on the
# editor) and writes Kontakt's settled component state. Windows only for now.

set(VST3SDK "${CMAKE_CURRENT_SOURCE_DIR}/third_party/vst3sdk" CACHE PATH "Steinberg VST3 SDK (MIT)")
set(SMTG_ENABLE_VSTGUI_SUPPORT OFF CACHE BOOL "" FORCE)
list(APPEND CMAKE_MODULE_PATH "${VST3SDK}/cmake/modules")
include(SMTG_VST3_SDK)

project(kontakt_loader VERSION 0.1.0 LANGUAGES CXX)

smtg_setup_platform_toolset()
set(ROOT "${VST3SDK}")
set(SDK_ROOT "${VST3SDK}")
set(public_sdk_SOURCE_DIR "${SDK_ROOT}/public.sdk")
set(pluginterfaces_SOURCE_DIR "${SDK_ROOT}/pluginterfaces")
include_directories(${SDK_ROOT})

smtg_create_lib_base_target()
smtg_create_pluginterfaces_target()
smtg_create_public_sdk_common_target()
smtg_create_public_sdk_hosting_target()

# Pure logic (job lines, JSON, state check, settle decision): no Windows or VST3 dependencies.
add_library(loader_core STATIC loader/src/protocol.cpp loader/src/settle.cpp)
target_compile_features(loader_core PUBLIC cxx_std_17)
target_compile_options(loader_core PUBLIC $<$<CXX_COMPILER_ID:MSVC>:/utf-8 /W4>)

add_executable(kontakt-loader
    loader/src/main.cpp
    loader/src/host.cpp
    ${SDK_ROOT}/public.sdk/source/vst/hosting/plugprovider.cpp
    ${SDK_ROOT}/public.sdk/source/vst/hosting/module_win32.cpp
    ${SDK_ROOT}/public.sdk/source/common/memorystream.cpp
)
target_compile_features(kontakt-loader PRIVATE cxx_std_17)
target_compile_options(kontakt-loader PRIVATE $<$<CXX_COMPILER_ID:MSVC>:/utf-8>)
target_compile_definitions(kontakt-loader PRIVATE UNICODE _UNICODE NOMINMAX)
target_link_libraries(kontakt-loader PRIVATE loader_core sdk_hosting ole32 shell32 user32)

enable_testing()
add_executable(loader_tests loader/tests/loader_tests.cpp)
target_link_libraries(loader_tests PRIVATE loader_core)
add_test(NAME loader_tests COMMAND loader_tests)
