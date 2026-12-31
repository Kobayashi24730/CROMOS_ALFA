cmake_minimum_required(VERSION 3.16)
project(cromo_term_core LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_package(PkgConfig QUIET)
find_package(libpqxx CONFIG QUIET)

if(NOT libpqxx_FOUND AND PkgConfig_FOUND)
    pkg_check_modules(PQXX QUIET libpqxx)
endif()

add_library(cromo_term_core_lib STATIC
    src/acoes.cpp
    src/database.cpp
    src/eventos.cpp
    src/memoria.cpp
    src/mensage.cpp
    src/sessoes_config.cpp
)

set_target_properties(cromo_term_core_lib PROPERTIES POSITION_INDEPENDENT_CODE ON)

target_include_directories(cromo_term_core_lib PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/include
)

if(TARGET pqxx::pqxx)
    target_link_libraries(cromo_term_core_lib PUBLIC pqxx::pqxx)
elseif(TARGET libpqxx::pqxx)
    target_link_libraries(cromo_term_core_lib PUBLIC libpqxx::pqxx)
elseif(PQXX_FOUND)
    set_target_properties(cromo_term_core_lib PROPERTIES POSITION_INDEPENDENT_CODE ON)

target_include_directories(cromo_term_core_lib PUBLIC ${PQXX_INCLUDE_DIRS})
    target_link_directories(cromo_term_core_lib PUBLIC ${PQXX_LIBRARY_DIRS})
    target_link_libraries(cromo_term_core_lib PUBLIC ${PQXX_LIBRARIES})
else()
    find_library(PQXX_LIB NAMES pqxx libpqxx HINTS "${CMAKE_PREFIX_PATH}/lib" "C:/msys64/ucrt64/lib" REQUIRED)
    find_library(PQ_LIB   NAMES pq libpq     HINTS "${CMAKE_PREFIX_PATH}/lib" "C:/msys64/ucrt64/lib")
    target_link_libraries(cromo_term_core_lib PUBLIC "${PQXX_LIB}")
    if(PQ_LIB)
        target_link_libraries(cromo_term_core_lib PUBLIC "${PQ_LIB}")
    endif()
endif()

option(BUILD_PYTHON_MODULE "Compila o modulo Python pybind11" OFF)
option(BUILD_CLI "Compila o executavel nativo native/memory/main.cpp" OFF)

if(BUILD_CLI AND EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/main.cpp")
    add_executable(cromo_term_cli main.cpp)
    target_link_libraries(cromo_term_cli PRIVATE cromo_term_core_lib)
endif()

if(BUILD_PYTHON_MODULE)
    find_package(Python3 COMPONENTS Interpreter Development.Module REQUIRED)
    find_package(pybind11 CONFIG REQUIRED)

    pybind11_add_module(cromo_term_core MODULE
        src/bindings.cpp
    )

    target_link_libraries(cromo_term_core PRIVATE cromo_term_core_lib)
    set_target_properties(cromo_term_core PROPERTIES OUTPUT_NAME "cromo_term_core")
endif()