#=============================================================================
#  CFL3D 6.7  --  CMake build system
#
#  This file (together with the three *.cmake files under cmake/) is NEWLY
#  ADDED. Nothing under upstream source/, header/ or build/ is modified.
#  The upstream make system (build/Install + build/Makefile.in +
#  build/*/*/makefile) is left untouched.
#
#  How the three upstream mechanisms map onto CMake:
#
#   1) build/Install generates build/makefile by substituting platform and
#      compiler dependent values into the placeholders @FFLAG@, @PREC@,
#      @LFLAG@, @CPPOPT_SP@, @CPPOPT@, @CPPOPT_CMPLX@ ...
#      -> handled by the per-family flag blocks in
#         cmake/CFL3DCompilerSupport.cmake
#
#   2) Each construction directory creates symlinks (`ln -s`) to the .F
#      sources under source/ and compiles them in place, with all .mod files
#      forced into build/cfl/libs (via -module in FFLAG).
#      -> CMake builds the targets straight from the source paths, so no
#         symlinks are needed; all .mod files are collected through
#         CMAKE_Fortran_MODULE_DIRECTORY.
#
#   3) The top-level makefile hands CPPOPT/FFLAG/LFLAG down to the sub
#      makefiles on the command line, so the same sources get recompiled
#      with different macro sets in different targets.
#      -> reproduced via target_compile_definitions() per target; the
#         real/complex and seq/MPI variants get separate static libraries
#         (see cmake/CFL3DTargets.cmake).
#
#  Do not use the upstream build/ directory as the CMake binary dir
#  (that one belongs to the make system). Suggested usage:
#      cmake -S . -B build-cmake
#      cmake --build build-cmake -j
#  All executables end up in build-cmake/bin/.
#=============================================================================

#=============================================================================
#  Windows 原生构建 (native Windows / ifx + MS-MPI)
#-----------------------------------------------------------------------------
#  环境:  vcvars64.bat  ->  oneAPI setvars.bat  (每个新终端都要执行)
#  构建:  cmake -S . -B build-native -G Ninja -DCMAKE_Fortran_COMPILER=ifx
#         cmake --build build-native -j
#         cmake --install build-native        # 默认 -> build-native\portable
#  要点:  用普通 ifx (非 mpiifx) + 链接 MS-MPI 的 Fortran 桥接库
#         msmpifec.lib;msmpi.lib (只链 msmpi.lib 会缺大写名 MPI_INIT)。
#         CFL3D_STATIC_RUNTIME=ON 时加 -libs:static, 不依赖 Intel 运行库/DLL。
#  开关:  -DCFL3D_MPI_PROVIDER=auto|msmpi|intelmpi
#         -DCFL3D_BUILD_SEQ=ON (默认只开 MPI)   -DCFL3D_CGNS=OFF
#  其它:  非 Windows 走原 Linux 分支, 不受影响。
#=============================================================================

# Minimum required version: 3.15
#   * Every command used here (add_link_options, cmake_parse_arguments,
#     IN_LIST, add_dependencies on static libraries,
#     CMAKE_Fortran_MODULE_DIRECTORY) is available since 3.15.
#   * However, CMake < 3.20 does not know the separate IntelLLVM compiler ID
#     for ifx/mpiifx and may report "Intel" or even "unknown".
#     cmake/CFL3DCompilerSupport.cmake falls back to the compiler executable
#     name to correct that; -DCFL3D_COMPILER_FAMILY=IntelLLVM can also be
#     used to force it.
cmake_minimum_required(VERSION 3.15)

#-----------------------------------------------------------------------------
# Automatic Fortran compiler detection
# (must run BEFORE project(), otherwise it has no effect)
#
# Priority:
#   1) explicit command line: -DCMAKE_Fortran_COMPILER=mpiifx   (highest)
#   2) environment variable FC (CMake honours it by itself, not touched here)
#   3) MPI wrappers:  mpif90 -> mpifort -> mpiifx -> mpiifort
#                              -> mpiif90 -> mpigfortran
#   4) plain compilers: gfortran -> ifx -> ifort
#
# Why MPI wrappers come first: the upstream make system compiles *every*
# target with an MPI wrapper (FTN=mpiifort in Install, including the
# sequential targets, which simply do not define -DDIST_MPI and do not link
# the MPI library). One compiler therefore serves both seq and MPI targets,
# and mpif90 / mpifort bring the mpif.h search path along automatically.
#-----------------------------------------------------------------------------
if(NOT CMAKE_Fortran_COMPILER AND NOT DEFINED ENV{FC})
  # On Windows the Intel MPI wrappers are batch files (mpiifx.bat / mpiifort.bat),
  # so those spellings are listed explicitly in addition to the bare names.
  set(_cfl3d_fc_candidates
      mpif90 mpifort mpiifx mpiifort mpiif90 mpigfortran
      mpiifx.bat mpiifort.bat mpif90.bat mpiifort.bat mpif90.cmd mpiifort.cmd
      gfortran ifx ifort)
  set(_cfl3d_fc_found "")
  foreach(_cand IN LISTS _cfl3d_fc_candidates)
    find_program(CFL3D_FC_${_cand}_PATH NAMES ${_cand})
    if(CFL3D_FC_${_cand}_PATH)
      set(_cfl3d_fc_found "${CFL3D_FC_${_cand}_PATH}")
      break()
    endif()
  endforeach()

  if(_cfl3d_fc_found)
    set(CMAKE_Fortran_COMPILER "${_cfl3d_fc_found}" CACHE FILEPATH "Fortran compiler" FORCE)
    message(STATUS "CFL3D: auto-detected Fortran compiler: ${_cfl3d_fc_found}")
  else()
    message(STATUS "CFL3D: no mpif90/mpifort/gfortran found in PATH, letting CMake detect")
  endif()
endif()

#-----------------------------------------------------------------------------
# Default build type: Release
#
# Single-config generators (Ninja / Makefiles) leave CMAKE_BUILD_TYPE empty,
# and CMake >= 3.31 may default it to Debug (observed with CMake 4.x).  Set it
# BEFORE project() so the generator default cannot win; an explicit
# -DCMAKE_BUILD_TYPE=... is already in the cache and is left untouched.
#-----------------------------------------------------------------------------
if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release CACHE STRING
      "Build type (Release / Debug / RelWithDebInfo / MinSizeRel)")
  set_property(CACHE CMAKE_BUILD_TYPE PROPERTY STRINGS
               Release Debug RelWithDebInfo MinSizeRel)
endif()

project(CFL3D VERSION 6.7 LANGUAGES Fortran)

set(CFL3D_ROOT "${CMAKE_CURRENT_SOURCE_DIR}")
list(APPEND CMAKE_MODULE_PATH "${CFL3D_ROOT}/cmake")

# Compiler executable name: used for the compiler family fallback and for the
# MPI wrapper check
get_filename_component(_cfl3d_fc_name "${CMAKE_Fortran_COMPILER}" NAME)
string(TOLOWER "${_cfl3d_fc_name}" CFL3D_FORTRAN_COMPILER_NAME)

if(CFL3D_FORTRAN_COMPILER_NAME MATCHES "^mpi")
  set(CFL3D_FORTRAN_IS_MPI_WRAPPER TRUE)
else()
  set(CFL3D_FORTRAN_IS_MPI_WRAPPER FALSE)
endif()

#-----------------------------------------------------------------------------
# Executable switches (the 13 target groups of upstream Install; build only
# what you need)
#
# A switch controls both the executable and the library copies that only that
# executable needs (see cmake/CFL3DTargets.cmake, sections 2..4):
#     CFL3D_BUILD_SEQ      -> cfl3d_seq    + libcommon / libdist_seq
#     CFL3D_BUILD_MPI      -> cfl3d_mpi    + libcommon / libdist_mpi
#     CFL3D_BUILD_CFLCMPLX -> cfl3dcmplx_* + common_cmplx / dist_cmplx_*
#     CFL3D_BUILD_PRECFL3D -> precfl3d     + libcommon (shared)
# So OFF really means "not compiled"; libcommon itself is built whenever at
# least one of its consumers is on (maggie / ronnie / splitter / tools do not
# use it).
#
# Note: option() only writes the cache entry on the FIRST configure. If an old
# build directory already holds CFL3D_BUILD_*:BOOL=ON, changing the default
# here has no effect -- clear it (rm -rf <build> or cmake -U "CFL3D_BUILD_*")
# or override it on the command line.
#-----------------------------------------------------------------------------
option(CFL3D_BUILD_SEQ      "Build cfl3d_seq (sequential solver)"                     OFF)
option(CFL3D_BUILD_MPI      "Build cfl3d_mpi (MPI parallel solver)"                  ON)
option(CFL3D_BUILD_CFLCMPLX "Build cfl3dcmplx_seq / cfl3dcmplx_mpi (complex)"       OFF)
option(CFL3D_BUILD_PRECFL3D "Build precfl3d (memory usage estimator)"                ON)
option(CFL3D_BUILD_RONNIE   "Build ronnie / preronnie (mesh deformation)"            ON)
option(CFL3D_BUILD_MAGGIE   "Build maggie (overset grid hole cutting)"               ON)
option(CFL3D_BUILD_SPLITTER "Build splitter / splittercmplx (grid blocking)"         ON)
option(CFL3D_BUILD_TOOLS    "Build cfl3d_tools (22 pre/post-processing utilities)"   ON)

# Windows + Intel Fortran: link the Intel Fortran run-time and the MSVC C
# run-time statically, so the executables need no libifcore*/libmmd*/VCRUNTIME
# DLLs.  Only the MS-MPI (or Intel MPI) DLL remains, which the target machine
# is expected to provide.  Ignored for other compilers/platforms.
option(CFL3D_STATIC_RUNTIME "Statically link the Intel Fortran/CRT run-time (Windows/Intel)" ON)

#-----------------------------------------------------------------------------
# MPI backend / provider
#
# Classic path: every target is compiled with an MPI wrapper (mpif90 / mpiifx)
# which supplies mpif.h and links the MPI library by itself.  A plain compiler
# (ifx / ifort / gfortran) can be used as well -- on Windows that is the normal
# way to combine Intel oneAPI with Microsoft MPI (MS-MPI).
#
# CFL3D_MPI_PROVIDER selects how the MPI include directory / library are found
# when the compiler is NOT an MPI wrapper:
#     auto      -> on Windows prefer MS-MPI, otherwise find_package(MPI)
#     msmpi     -> force Microsoft MPI (needs the MS-MPI SDK)
#     intelmpi  -> force Intel MPI (oneAPI)
#
# MS-MPI with Intel Fortran needs no source or compiler-flag tricks: link the
# Fortran import library msmpifec.lib, which carries the Fortran name-mangling
# bridges (MPI_INIT / mpi_init / mpi_init__ all resolve), together with the
# base import library msmpi.lib.  Linking only msmpi.lib (the C import library)
# would leave ifx's upper-cased MPI_INIT unresolved.
#-----------------------------------------------------------------------------
set(CFL3D_MPI_PROVIDER "auto" CACHE STRING "MPI provider: auto / msmpi / intelmpi")
set_property(CACHE CFL3D_MPI_PROVIDER PROPERTY STRINGS auto msmpi intelmpi)

set(CFL3D_USE_EXTERNAL_MPI FALSE)
set(CFL3D_MPI_INCLUDE_DIRS "")
set(CFL3D_MPI_LIBRARIES "")
set(CFL3D_MPI_PROVIDER_ACTUAL "none")

# ---- locate MS-MPI (force with msmpi; tried first for auto on Windows) ------
set(CFL3D_MSMPI_FOUND FALSE)
if(WIN32 AND (CFL3D_MPI_PROVIDER STREQUAL "msmpi"
              OR CFL3D_MPI_PROVIDER STREQUAL "auto"))
  find_path(CFL3D_MSMPI_INCLUDE_DIR
    NAMES mpif.h
    HINTS "$ENV{MSMPI_INC}"
    PATHS "C:/Program Files (x86)/Microsoft SDKs/MPI/Include"
          "C:/Program Files/Microsoft SDKs/MPI/Include")
  set(_msmpi_libdir "C:/Program Files (x86)/Microsoft SDKs/MPI/Lib/x64")
  if(NOT CMAKE_SIZEOF_VOID_P EQUAL 8)
    set(_msmpi_libdir "C:/Program Files (x86)/Microsoft SDKs/MPI/Lib/x86")
  endif()
  find_library(CFL3D_MSMPI_FORTRAN_LIBRARY
    NAMES msmpifec msmpifmc
    HINTS "$ENV{MSMPI_LIB64}" "$ENV{MSMPI_LIB32}"
    PATHS "${_msmpi_libdir}")
  find_library(CFL3D_MSMPI_LIBRARY
    NAMES msmpi
    HINTS "$ENV{MSMPI_LIB64}" "$ENV{MSMPI_LIB32}"
    PATHS "${_msmpi_libdir}")
  if(CFL3D_MSMPI_INCLUDE_DIR AND CFL3D_MSMPI_FORTRAN_LIBRARY
     AND CFL3D_MSMPI_LIBRARY)
    set(CFL3D_MSMPI_FOUND TRUE)
  elseif(CFL3D_MPI_PROVIDER STREQUAL "msmpi")
    message(FATAL_ERROR
      "CFL3D: CFL3D_MPI_PROVIDER=msmpi but the MS-MPI SDK was not found.\n"
      "  Need mpif.h ($ENV{MSMPI_INC}), msmpifec.lib and msmpi.lib\n"
      "  ($ENV{MSMPI_LIB64}). Install the Microsoft MPI SDK, or use\n"
      "  -DCFL3D_MPI_PROVIDER=auto / intelmpi.")
  endif()
endif()

if(CFL3D_BUILD_MPI AND NOT CFL3D_FORTRAN_IS_MPI_WRAPPER AND CFL3D_MSMPI_FOUND)
  set(CFL3D_USE_EXTERNAL_MPI TRUE)
  set(CFL3D_MPI_INCLUDE_DIRS "${CFL3D_MSMPI_INCLUDE_DIR}")
  if(CMAKE_SIZEOF_VOID_P EQUAL 8)
    list(APPEND CFL3D_MPI_INCLUDE_DIRS "${CFL3D_MSMPI_INCLUDE_DIR}/x64")
  else()
    list(APPEND CFL3D_MPI_INCLUDE_DIRS "${CFL3D_MSMPI_INCLUDE_DIR}/x86")
  endif()
  # Fortran bridge library first, then the base (C) import library.
  set(CFL3D_MPI_LIBRARIES
      "${CFL3D_MSMPI_FORTRAN_LIBRARY}"
      "${CFL3D_MSMPI_LIBRARY}")
  set(CFL3D_MPI_PROVIDER_ACTUAL "msmpi")
  message(STATUS "CFL3D: using Microsoft MPI (MS-MPI)")
  message(STATUS "CFL3D:   MPI include = ${CFL3D_MPI_INCLUDE_DIRS}")
  message(STATUS "CFL3D:   MPI library = ${CFL3D_MPI_LIBRARIES}")
elseif(CFL3D_BUILD_MPI AND NOT CFL3D_FORTRAN_IS_MPI_WRAPPER
       AND WIN32 AND CFL3D_MPI_PROVIDER STREQUAL "intelmpi")
  find_path(CFL3D_INTELMPI_INCLUDE_DIR
    NAMES mpif.h
    HINTS "$ENV{I_MPI_ROOT}/include" "$ENV{ONEAPI_ROOT}/mpi/latest/include"
    PATHS "C:/Program Files (x86)/Intel/oneAPI/mpi/latest/include")
  find_library(CFL3D_INTELMPI_LIBRARY
    NAMES impi
    HINTS "$ENV{I_MPI_ROOT}/lib" "$ENV{ONEAPI_ROOT}/mpi/latest/lib"
    PATHS "C:/Program Files (x86)/Intel/oneAPI/mpi/latest/lib")
  if(CFL3D_INTELMPI_INCLUDE_DIR AND CFL3D_INTELMPI_LIBRARY)
    set(CFL3D_USE_EXTERNAL_MPI TRUE)
    set(CFL3D_MPI_INCLUDE_DIRS "${CFL3D_INTELMPI_INCLUDE_DIR}")
    set(CFL3D_MPI_LIBRARIES "${CFL3D_INTELMPI_LIBRARY}")
    set(CFL3D_MPI_PROVIDER_ACTUAL "intelmpi")
    message(STATUS "CFL3D: using Intel MPI")
    message(STATUS "CFL3D:   MPI include = ${CFL3D_MPI_INCLUDE_DIRS}")
    message(STATUS "CFL3D:   MPI library = ${CFL3D_MPI_LIBRARIES}")
  else()
    message(FATAL_ERROR "CFL3D: CFL3D_MPI_PROVIDER=intelmpi but impi.lib / mpif.h were not found.")
  endif()
elseif(CFL3D_BUILD_MPI AND NOT CFL3D_FORTRAN_IS_MPI_WRAPPER)
  find_package(MPI COMPONENTS Fortran QUIET)
  if(MPI_Fortran_FOUND)
    set(CFL3D_USE_EXTERNAL_MPI TRUE)
    set(CFL3D_MPI_PROVIDER_ACTUAL "find_package(MPI)")
    message(STATUS "CFL3D: compiler is not an MPI wrapper, using find_package(MPI)")
    message(STATUS "CFL3D:   MPI include = ${MPI_Fortran_INCLUDE_DIRS}")
    message(STATUS "CFL3D:   MPI library = ${MPI_Fortran_LIBRARIES}")
  endif()
endif()

if(CFL3D_FORTRAN_IS_MPI_WRAPPER)
  set(CFL3D_MPI_BACKEND_LABEL "compiler wrapper (${CFL3D_FORTRAN_COMPILER_NAME})")
elseif(CFL3D_USE_EXTERNAL_MPI)
  set(CFL3D_MPI_BACKEND_LABEL "${CFL3D_MPI_PROVIDER_ACTUAL} [${CFL3D_MPI_LIBRARIES}]")
else()
  set(CFL3D_MPI_BACKEND_LABEL "none")
endif()

#-----------------------------------------------------------------------------
# Compile time behaviour switches (upstream Install command line options)
#
# Note on NOREDIRECT: upstream Install lists -noredirect in its usage text but
# never implements that branch (grep finds no hit in the script). It is
# provided here following the semantics of `#if defined NOREDIRECT` in
# main.F, defaulting to OFF to match the actual upstream behaviour.
#-----------------------------------------------------------------------------
option(CFL3D_DOUBLE_PRECISION "Double precision ( Install default, -r8 + -DDBLE_PRECSN )" ON)
option(CFL3D_FASTIO           "Enable FASTIO for MPI ( Install -fastio, -DFASTIO )"       OFF)
option(CFL3D_NOREDIRECT       "Disable main input file redirection (-DNOREDIRECT)"        OFF)
option(CFL3D_PLOT3D_SINGLE    "Write PLOT3D output in single precision (-DP3D_SINGLE)"    ON)
option(CFL3D_NO_OPT           "Little optimization / fast compilation ( Install -no_opt )" OFF)

#-----------------------------------------------------------------------------
# CGNS (equivalent to upstream Install -cgnsdir=DIR ; OFF by default)
#
# Upstream expects: cgnslib_f.h in the CGNS prefix root, and libcgns.a in a
# version dependent sub-directory (e.g. LINUX / LINUX64 / lib).
# CFL3D_CGNS_ROOT points at that prefix.
#-----------------------------------------------------------------------------
option(CFL3D_CGNS    "Enable CGNS grid reading / solution writing ( needs libcgns )" OFF)
set(CFL3D_CGNS_ROOT "" CACHE PATH "CGNS prefix: contains cgnslib_f.h and libcgns.a")

#-----------------------------------------------------------------------------
# Compiler family (normally left at auto)
#
# Auto detection is based on CMAKE_Fortran_COMPILER_ID. With an older CMake
# (< 3.20) and ifx / mpiifx, CMake may report Intel or unknown; in that case
# cmake/CFL3DCompilerSupport.cmake corrects it using the compiler executable
# name. If it still cannot be determined, force it here.
#-----------------------------------------------------------------------------
set(CFL3D_COMPILER_FAMILY "auto" CACHE STRING
    "Compiler family: auto / GNU / Intel / IntelLLVM / Generic")
set_property(CACHE CFL3D_COMPILER_FAMILY PROPERTY STRINGS auto GNU Intel IntelLLVM Generic)

#-----------------------------------------------------------------------------
# Global output and module directories
#-----------------------------------------------------------------------------
set(CFL3D_BIN_DIR "${CMAKE_BINARY_DIR}/bin")
set(CMAKE_RUNTIME_OUTPUT_DIRECTORY "${CFL3D_BIN_DIR}")

#-----------------------------------------------------------------------------
# Default install prefix: <build>/portable
#
# So that a plain
#     cmake --build <build-dir>
#     cmake --install <build-dir>
# produces a package under <build-dir>/portable without having to pass
# --prefix.  An explicit -DCMAKE_INSTALL_PREFIX=... on the command line (or a
# value already in the cache) still wins.
#-----------------------------------------------------------------------------
if(CMAKE_INSTALL_PREFIX_INITIALIZED_TO_DEFAULT)
  set(CMAKE_INSTALL_PREFIX "${CMAKE_BINARY_DIR}/portable"
      CACHE PATH "Install prefix (defaults to <build>/portable)" FORCE)
endif()

# Reproduces the upstream behaviour of a single shared -module directory
# (build/cfl/libs): the module_*.mod files produced by the real libcommon are
# reused by the complex build, which is why the complex source list does not
# (and upstream does not) list the four module_*.F90 files again.
set(CMAKE_Fortran_MODULE_DIRECTORY "${CMAKE_BINARY_DIR}/mod")

include(CFL3DCompilerSupport)
include(CFL3DSources)
include(CFL3DTargets)

#-----------------------------------------------------------------------------
# Configuration summary
#-----------------------------------------------------------------------------
message(STATUS "")
message(STATUS "================== CFL3D configuration ==================")
message(STATUS " Fortran compiler : ${CMAKE_Fortran_COMPILER_ID} ${CMAKE_Fortran_COMPILER_VERSION}"
                 " (family=${CFL3D_FAMILY})")
message(STATUS " Precision        : ${CFL3D_PRECISION_LABEL}")
if(CFL3D_ARCH_FLAG)
  message(STATUS " ISA flag         : ${CFL3D_ARCH_FLAG}")
else()
  message(STATUS " ISA flag         : (none)")
endif()
message(STATUS " PLOT3D single    : ${CFL3D_PLOT3D_SINGLE}")
message(STATUS " FASTIO           : ${CFL3D_FASTIO}")
message(STATUS " NOREDIRECT       : ${CFL3D_NOREDIRECT}")
message(STATUS " CGNS             : ${CFL3D_CGNS}")
message(STATUS " MPI backend      : ${CFL3D_MPI_BACKEND_LABEL}")
if(WIN32)
  message(STATUS " Static run-time  : ${CFL3D_STATIC_RUNTIME}")
endif()
message(STATUS " Targets          : seq=${CFL3D_BUILD_SEQ} mpi=${CFL3D_BUILD_MPI}"
                 " cmplx=${CFL3D_BUILD_CFLCMPLX} precfl3d=${CFL3D_BUILD_PRECFL3D}")
message(STATUS "                    ronnie=${CFL3D_BUILD_RONNIE} maggie=${CFL3D_BUILD_MAGGIE}"
                 " splitter=${CFL3D_BUILD_SPLITTER} tools=${CFL3D_BUILD_TOOLS}")
message(STATUS " Executables      : ${CFL3D_BIN_DIR}")
message(STATUS " Modules          : ${CMAKE_Fortran_MODULE_DIRECTORY}")
message(STATUS " Install prefix   : ${CMAKE_INSTALL_PREFIX}")
message(STATUS "==================================================")
message(STATUS "")

if(NOT CFL3D_FORTRAN_IS_MPI_WRAPPER AND NOT CFL3D_USE_EXTERNAL_MPI AND CFL3D_BUILD_MPI)
  message(WARNING
    "CFL3D: the selected Fortran compiler '${CFL3D_FORTRAN_COMPILER_NAME}' is not an\n"
    "       MPI wrapper and no MPI was found by find_package(MPI), so cfl3d_mpi /\n"
    "       cfl3dcmplx_mpi will fail to compile (no mpif.h). Either use an MPI\n"
    "       wrapper (-DCMAKE_Fortran_COMPILER=mpif90 / mpiifx), install an MPI with\n"
    "       Fortran bindings (on Windows: MS-MPI), or turn the MPI targets off:\n"
    "       -DCFL3D_BUILD_MPI=OFF.")
endif()
