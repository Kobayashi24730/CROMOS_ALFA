cmake_minimum_required(VERSION 3.16)
project(cromos_core LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_package(PkgConfig QUIET)
if(PkgConfig_FOUND)
    pkg_check_modules(PQXX libpqxx)
endif()

find_package(libpqxx CONFIG QUIET)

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

if(libpqxx_FOUND)
    target_link_libraries(cromos_core PUBLIC libpqxx::pqxx)
elseif(PQXX_FOUND)
    target_include_directories(cromos_core PUBLIC ${PQXX_INCLUDE_DIRS})
    target_link_libraries(cromos_core PUBLIC ${PQXX_LIBRARIES})
    target_link_directories(cromos_core PUBLIC ${PQXX_LIBRARY_DIRS})
else()
    message(FATAL_ERROR "libpqxx nao encontrado. Instale via vcpkg/MSYS2/sistema e configure CMAKE_PREFIX_PATH.")
endif()

option(BUILD_PYTHON_MODULE "Compila o modulo Python pybind11" OFF)

if(BUILD_PYTHON_MODULE)
    find_package(Python3 COMPONENTS Interpreter Development.Module REQUIRED)
    find_package(pybind11 CONFIG REQUIRED)

    pybind11_add_module(cromos_core_py MODULE
        src/bindings.cpp
    )

    target_link_libraries(cromos_core_py PRIVATE cromos_core)
    set_target_properties(cromos_core_py PROPERTIES OUTPUT_NAME "cromos_core")
endif()