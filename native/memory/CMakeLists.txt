cmake_minimum_required(VERSION 3.16)
project(cromos_core LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_package(PkgConfig QUIET)
find_package(libpqxx CONFIG QUIET)

if(NOT libpqxx_FOUND AND PkgConfig_FOUND)
    pkg_check_modules(PQXX QUIET libpqxx)
endif()

add_library(cromos_core STATIC
    src/acoes.cpp
    src/database.cpp
    src/eventos.cpp
    src/memoria.cpp
    src/mensage.cpp
    src/sessoes_config.cpp
)

target_include_directories(cromos_core PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/include
)

if(TARGET pqxx::pqxx)
    target_link_libraries(cromos_core PUBLIC pqxx::pqxx)
elseif(TARGET libpqxx::pqxx)
    target_link_libraries(cromos_core PUBLIC libpqxx::pqxx)
elseif(PQXX_FOUND)
    target_include_directories(cromos_core PUBLIC ${PQXX_INCLUDE_DIRS})
    target_link_directories(cromos_core PUBLIC ${PQXX_LIBRARY_DIRS})
    target_link_libraries(cromos_core PUBLIC ${PQXX_LIBRARIES})
else()
    find_library(PQXX_LIB NAMES pqxx libpqxx HINTS "${CMAKE_PREFIX_PATH}/lib" "C:/msys64/ucrt64/lib" REQUIRED)
    find_library(PQ_LIB   NAMES pq libpq     HINTS "${CMAKE_PREFIX_PATH}/lib" "C:/msys64/ucrt64/lib")
    target_link_libraries(cromos_core PUBLIC "${PQXX_LIB}")
    if(PQ_LIB)
        target_link_libraries(cromos_core PUBLIC "${PQ_LIB}")
    endif()
endif()

option(BUILD_PYTHON_MODULE "Compila o modulo Python pybind11" OFF)
option(BUILD_CLI "Compila o executavel nativo native/memory/main.cpp" OFF)

if(BUILD_CLI AND EXISTS "{CMAKE_CURRENT_SOURCE_DIR}/main.cpp")
    add_executable(cromos_cli src/main.cpp)
    target_link_libraries(cromos_cli PRIVATE cromos_core)
endif()

if(BUILD_PYTHON_MODULE)
    find_package(Python3 COMPONENTS Interpreter Development.Module REQUIRED)
    find_package(pybind11 CONFIG REQUIRED)

    pybind11_add_module(cromos_core_py MODULE
        src/bindings.cpp
    )

    target_link_libraries(cromos_core_py PRIVATE cromos_core)
    set_target_properties(cromos_core_py PROPERTIES OUTPUT_NAME "cromos_core")
endif()