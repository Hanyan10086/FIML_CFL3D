#=============================================================================
#  cmake/CFL3DTargets.cmake
#
#  Target definition layer: reproduces how the 13 target groups of upstream
#  build/Makefile.in are compiled and linked.
#
#  The upstream "construction directory + one makefile per directory" layout
#  maps onto CMake as follows:
#
#      build/cfl/libs          -> static library cfl3d_common        (libcommon.a)
#      build/cflcmplx/libs     -> static library cfl3d_common_cmplx (libcommon_cmplx.a)
#      build/cfl/seq           -> static library cfl3d_dist_seq      (libdist_seq.a)
#      build/cfl/mpi           -> static library cfl3d_dist_mpi
#      build/cflcmplx/seq      -> static library cfl3d_dist_cmplx_seq
#      build/cflcmplx/mpi      -> static library cfl3d_dist_cmplx_mpi
#      all other directories   -> their respective executable targets
#
#  Why 4 copies of libdist but only 2 of libcommon?
#  That follows from how Makefile.in hands the macros down:
#      Zlibs      : CPPOPT = CPPOPT_SP                     (no -DDIST_MPI)
#      Zmpi       : CPPOPT = CPPOPT + CPPOPT_SP
#      Zcmplxlibs : CPPOPT = CPPOPT_SP + CPPOPT_CMPLX
#      Zcmplxmpi  : CPPOPT = CPPOPT + CPPOPT_SP + CPPOPT_CMPLX
#  So libcommon is shared between sequential and MPI (neither has -DDIST_MPI),
#  while libdist and the main program objects must be compiled 4 times
#  (seq/MPI x real/complex).
#
#  Library names differ from upstream in naming only, not in behaviour:
#  upstream construction directories are isolated, so the archive could simply
#  be called libcommon.a / libdist.a; CMake puts them all in one build
#  directory, hence the common / dist_seq suffixes.
#=============================================================================

if(CFL3D_TARGETS_INCLUDED)
  return()
endif()
set(CFL3D_TARGETS_INCLUDED TRUE)

set(CFL3D_INSTALL_TARGETS "")

#-----------------------------------------------------------------------------
# Windows / Intel: note on mgbl.F
#
# ifx (2026.x) used to drop the whole solver section of mgbl.F under
# -DDIST_MPI + optimisation, leaving cfl3d_mpi without the solver (it then
# crashed with an access violation and was ~3.5 MB instead of ~9.9 MB).  The
# trigger was the zero-fill loops in the host->node transfer block; they are
# now written as array assignments in source/cfl3d/dist/mgbl.F:
#     work(1:nvalsr) = 0.0 ; iwork(1:nvalsi) = 0
# With that change ifx keeps the full routine at -O2, so no per-file -Od is
# needed.  No special flags are required here.
#-----------------------------------------------------------------------------

#=============================================================================
# 1. Helper functions
#=============================================================================

# Basic macro set: the part of upstream CPPOPT_SP that is independent of
# seq/MPI and real/complex:
#     -DP3D_SINGLE -DLINUX -DINTEL [-DCGNS] -DDBLE_PRECSN
# Notes:
#   * P3D_SINGLE  only affects the precision used for PLOT3D output files
#                 (plot3d*.F), not the computation; upstream defines it
#                 unconditionally in CPPOPT_SP, so it defaults to ON.
#   * INTEL       is used only by source/cfl3d/libs/my_flush.F (no flush on
#                 Intel). Leaving it undefined on gfortran degrades it to an
#                 empty routine, which matches upstream.
#   * DBLE_PRECSN comes from PREC_MPI, equivalent to the upstream double
#                 precision build.
#   * CGNS        equivalent to the -DCGNS appended when -cgnsdir is given,
#                 together with the header search path.
function(cfl3d_apply_common_definitions tgt)
  target_compile_definitions(${tgt} PRIVATE LINUX)
  if(CFL3D_PLOT3D_SINGLE)
    target_compile_definitions(${tgt} PRIVATE P3D_SINGLE)
  endif()
  if(CFL3D_DOUBLE_PRECISION)
    target_compile_definitions(${tgt} PRIVATE DBLE_PRECSN)
  endif()
  if(CFL3D_FAMILY STREQUAL "Intel" OR CFL3D_FAMILY STREQUAL "IntelLLVM")
    target_compile_definitions(${tgt} PRIVATE INTEL)
  endif()
  if(CFL3D_CGNS)
    target_compile_definitions(${tgt} PRIVATE CGNS)
    target_include_directories(${tgt} PRIVATE "${CFL3D_CGNS_INCLUDE_DIR}")
  endif()
endfunction()

# Single configuration entry point: cfl3d_configure_target(<target> [MPI] [CMPLX])
function(cfl3d_configure_target tgt)
  cmake_parse_arguments(ARG "MPI;CMPLX" "" "" ${ARGN})

  cfl3d_apply_common_definitions(${tgt})

  # Corresponds to CPPOPT: -DDIST_MPI and the optional -DFASTIO
  if(ARG_MPI)
    target_compile_definitions(${tgt} PRIVATE DIST_MPI)
    if(CFL3D_FASTIO)
      target_compile_definitions(${tgt} PRIVATE FASTIO)
    endif()
    # When the Fortran compiler is an MPI wrapper, mpif.h and the MPI library
    # are supplied by the wrapper itself.  Otherwise (e.g. oneAPI ifx + MS-MPI
    # on Windows, or plain gfortran + OpenMPI on Linux) find_package(MPI) was
    # used and the include directory / import library must be attached here.
    if(CFL3D_USE_EXTERNAL_MPI)
      if(CFL3D_MPI_INCLUDE_DIRS)
        # Explicit provider (msmpi / intelmpi): attach mpif.h and import lib
        target_include_directories(${tgt} PRIVATE ${CFL3D_MPI_INCLUDE_DIRS})
        target_link_libraries(${tgt} PRIVATE ${CFL3D_MPI_LIBRARIES})
      elseif(TARGET MPI::MPI_Fortran)
        target_link_libraries(${tgt} PRIVATE MPI::MPI_Fortran)
      else()
        target_include_directories(${tgt} PRIVATE ${MPI_Fortran_INCLUDE_DIRS})
        target_link_libraries(${tgt} PRIVATE ${MPI_Fortran_LIBRARIES})
      endif()
    endif()
  endif()

  # Corresponds to CPPOPT_CMPLX: -DCMPLX
  if(ARG_CMPLX)
    target_compile_definitions(${tgt} PRIVATE CMPLX)
  endif()

  # Corresponds to -lcgns in upstream LLIBS / LLIBS_SEQ
  if(CFL3D_CGNS)
    target_link_libraries(${tgt} PRIVATE "${CFL3D_CGNS_LIBRARY}")
  endif()
endfunction()

#=============================================================================
# 2. libcommon -- build/cfl/libs and build/cflcmplx/libs
#=============================================================================

# ---- 2.1 real libcommon.a ( EXEC_CFLLIBS / Zlibs ) ----
#
# libcommon has no switch of its own: it is built exactly when at least one
# of its consumers is enabled, i.e. one of the four cfl3d solvers, precfl3d,
# or the complex libdist (which reuses its module_*.o / module_*.mod files).
# maggie / ronnie / splitter / tools do not link it.
if(CFL3D_BUILD_SEQ OR CFL3D_BUILD_MPI OR CFL3D_BUILD_CFLCMPLX OR CFL3D_BUILD_PRECFL3D)
  add_library(cfl3d_common STATIC
    ${CFL3D_LIBS_SRCS}
    ${CFL3D_LIBS_F90_SRCS}     # the 4 module_*.F90, ordering handled by CMake
    ${CFL3D_LIBS_SPEC_SRCS})   # addx.F
  set_target_properties(cfl3d_common PROPERTIES OUTPUT_NAME common)
  cfl3d_configure_target(cfl3d_common)
  list(APPEND CFL3D_INSTALL_TARGETS cfl3d_common)
endif()

# ---- 2.2 complex libcommon.a ( EXEC_CFLCMPLXLIBS / Zcmplxlibs ) ----
#
# Source list = real one + histout_img.F, and it does NOT contain the four
# module_*.F90 files. This is not an omission but upstream design: both
# construction directories share one -module directory (build/cfl/libs), so
# the complex build reuses the .mod files produced by the real build. Here the
# two targets likewise share CMAKE_Fortran_MODULE_DIRECTORY, and
# add_dependencies guarantees that the real build finishes first.
#
# Built only with CFL3D_BUILD_CFLCMPLX=ON: its two consumers are
# cfl3dcmplx_seq / cfl3dcmplx_mpi, so with the switch OFF the whole complex
# variant (common_cmplx + both complex libdist copies) is skipped.
if(CFL3D_BUILD_CFLCMPLX)
  add_library(cfl3d_common_cmplx STATIC
    ${CFL3D_LIBS_SRCS}
    ${CFL3D_LIBS_CMPLX_EXTRA_SRCS}
    ${CFL3D_LIBS_SPEC_SRCS})
  set_target_properties(cfl3d_common_cmplx PROPERTIES OUTPUT_NAME common_cmplx)
  cfl3d_configure_target(cfl3d_common_cmplx CMPLX)
  add_dependencies(cfl3d_common_cmplx cfl3d_common)
endif()

#=============================================================================
# 3. libdist -- build/cfl/{seq,mpi} and build/cflcmplx/{seq,mpi}
#
#    Note: the upstream makefiles declare object level dependencies of four
#    libdist files on the libcommon modules:
#        qout.o     : module_kwstm.o module_profileout.o module_contour.o
#        pointers.o : module_kwstm.o
#        mgbl.o     : module_kwstm.o
#        setup.o    : module_kwstm.o
#    In CMake those modules are produced by another target, so
#    add_dependencies is used consistently to enforce "libcommon first, then
#    libdist".
#
#    Each of the four copies has exactly one consumer (one of the four cfl3d
#    main programs) and is therefore built only when that consumer is on:
#        CFL3D_BUILD_SEQ      -> 3.1
#        CFL3D_BUILD_MPI      -> 3.2
#        CFL3D_BUILD_CFLCMPLX -> 3.3, plus 3.4 together with CFL3D_BUILD_MPI
#    Without these guards every dist source is compiled four times even when
#    only one solver variant was asked for.
#=============================================================================

# ---- 3.1 sequential, real ( libdist.a of Zseq ) -- cfl3d_seq only ----
if(CFL3D_BUILD_SEQ)
  add_library(cfl3d_dist_seq STATIC ${CFL3D_DIST_SRCS})
  set_target_properties(cfl3d_dist_seq PROPERTIES OUTPUT_NAME dist_seq)
  cfl3d_configure_target(cfl3d_dist_seq)
  add_dependencies(cfl3d_dist_seq cfl3d_common)
endif()

# ---- 3.2 parallel, real ( Zmpi ) -- cfl3d_mpi only ----
if(CFL3D_BUILD_MPI)
  add_library(cfl3d_dist_mpi STATIC ${CFL3D_DIST_SRCS})
  set_target_properties(cfl3d_dist_mpi PROPERTIES OUTPUT_NAME dist_mpi)
  cfl3d_configure_target(cfl3d_dist_mpi MPI)
  add_dependencies(cfl3d_dist_mpi cfl3d_common)
endif()

# ---- 3.3 sequential, complex ( Zcmplxseq ) -- cfl3dcmplx_seq only ----
if(CFL3D_BUILD_CFLCMPLX)
  add_library(cfl3d_dist_cmplx_seq STATIC ${CFL3D_DIST_SRCS})
  set_target_properties(cfl3d_dist_cmplx_seq PROPERTIES OUTPUT_NAME dist_cmplx_seq)
  cfl3d_configure_target(cfl3d_dist_cmplx_seq CMPLX)
  add_dependencies(cfl3d_dist_cmplx_seq cfl3d_common_cmplx cfl3d_common)
endif()

# ---- 3.4 parallel, complex ( Zcmplxmpi ) -- cfl3dcmplx_mpi only ----
if(CFL3D_BUILD_CFLCMPLX AND CFL3D_BUILD_MPI)
  add_library(cfl3d_dist_cmplx_mpi STATIC ${CFL3D_DIST_SRCS})
  set_target_properties(cfl3d_dist_cmplx_mpi PROPERTIES OUTPUT_NAME dist_cmplx_mpi)
  cfl3d_configure_target(cfl3d_dist_cmplx_mpi MPI CMPLX)
  add_dependencies(cfl3d_dist_cmplx_mpi cfl3d_common_cmplx cfl3d_common)
endif()

#=============================================================================
# 4. cfl3d main programs (4 variants)
#
#    Main program objects = ccomplex.F(libs) + development.F(dist) +
#    main.F(dist). Upstream requires ccomplex to come first (CRAY inlining
#    order), which is kept here.
#=============================================================================

# ---- 4.1 cfl3d_seq ----
if(CFL3D_BUILD_SEQ)
  add_executable(cfl3d_seq ${CFL3D_MAIN_SRCS})
  cfl3d_configure_target(cfl3d_seq)
  # NOREDIRECT applies to the cfl3d main program only (stated in upstream docs)
  if(CFL3D_NOREDIRECT)
    target_compile_definitions(cfl3d_seq PRIVATE NOREDIRECT)
  endif()
  target_link_libraries(cfl3d_seq PRIVATE cfl3d_dist_seq cfl3d_common)
  list(APPEND CFL3D_INSTALL_TARGETS cfl3d_seq)
endif()

# ---- 4.2 cfl3d_mpi ----
if(CFL3D_BUILD_MPI)
  add_executable(cfl3d_mpi ${CFL3D_MAIN_SRCS})
  cfl3d_configure_target(cfl3d_mpi MPI)
  if(CFL3D_NOREDIRECT)
    target_compile_definitions(cfl3d_mpi PRIVATE NOREDIRECT)
  endif()
  target_link_libraries(cfl3d_mpi PRIVATE cfl3d_dist_mpi cfl3d_common)
  list(APPEND CFL3D_INSTALL_TARGETS cfl3d_mpi)
endif()

# ---- 4.3 cfl3dcmplx_seq ----
#
# The real cfl3d_common is linked in at the end: the complex libcommon does
# not contain the four module_*.F90 files (see 2.2), while qout/pointers/
# mgbl/setup in libdist need those module implementations (kws_plot /
# kws_get_nummem / kws_init). The upstream make system is missing this link
# (same situation as precfl3d missing libcommon); it is fixed here by relying
# on library order: cfl3d_common_cmplx, listed first, satisfies the symbols,
# so cfl3d_common is only pulled in for the module_*.o members and never
# mixes in the real precision physics routines.
if(CFL3D_BUILD_CFLCMPLX)
  add_executable(cfl3dcmplx_seq ${CFL3D_MAIN_SRCS})
  cfl3d_configure_target(cfl3dcmplx_seq CMPLX)
  if(CFL3D_NOREDIRECT)
    target_compile_definitions(cfl3dcmplx_seq PRIVATE NOREDIRECT)
  endif()
  target_link_libraries(cfl3dcmplx_seq PRIVATE
    cfl3d_dist_cmplx_seq
    cfl3d_common_cmplx
    cfl3d_common)
  list(APPEND CFL3D_INSTALL_TARGETS cfl3dcmplx_seq)

  # ---- 4.4 cfl3dcmplx_mpi ----
  if(CFL3D_BUILD_MPI)
    add_executable(cfl3dcmplx_mpi ${CFL3D_MAIN_SRCS})
    cfl3d_configure_target(cfl3dcmplx_mpi MPI CMPLX)
    if(CFL3D_NOREDIRECT)
      target_compile_definitions(cfl3dcmplx_mpi PRIVATE NOREDIRECT)
    endif()
    target_link_libraries(cfl3dcmplx_mpi PRIVATE
      cfl3d_dist_cmplx_mpi
      cfl3d_common_cmplx
      cfl3d_common)
    list(APPEND CFL3D_INSTALL_TARGETS cfl3dcmplx_mpi)
  endif()
endif()

#=============================================================================
# 5. precfl3d -- build/precfl/seq
#
#    Fix for an upstream defect (no numerical behaviour is changed):
#      The link line in upstream build/precfl/seq/makefile has no libcommon.a,
#      while dist/pointers.F uses kws_get_nummem from module_kwstm. An
#      undefined reference is therefore unavoidable, and upstream
#      documentation works around it by manually adding a link command (see
#      the CFL3D build notes). Here precfl3d simply links cfl3d_common.
#=============================================================================
if(CFL3D_BUILD_PRECFL3D)
  add_executable(precfl3d ${CFL3D_PRECFL3D_SRCS})
  cfl3d_configure_target(precfl3d)
  target_link_libraries(precfl3d PRIVATE cfl3d_common)
  list(APPEND CFL3D_INSTALL_TARGETS precfl3d)
endif()

#=============================================================================
# 6. ronnie / preronnie -- build/ron/seq, build/preron/seq
#    These targets do not use the module_* modules, so they need no libcommon
#    (matching upstream).
#=============================================================================
if(CFL3D_BUILD_RONNIE)
  add_executable(ronnie ${CFL3D_RONNIE_SRCS})
  cfl3d_configure_target(ronnie)
  list(APPEND CFL3D_INSTALL_TARGETS ronnie)

  add_executable(preronnie ${CFL3D_PRERONNIE_SRCS})
  cfl3d_configure_target(preronnie)
  list(APPEND CFL3D_INSTALL_TARGETS preronnie)
endif()

#=============================================================================
# 7. maggie -- build/mag/seq
#    maggie.F contains 21 `include 'mag1.h'` (Fortran INCLUDE statements);
#    upstream symlinks header/mag1.h into the construction directory, here an
#    include path is used instead.
#=============================================================================
if(CFL3D_BUILD_MAGGIE)
  add_executable(maggie ${CFL3D_MAGGIE_SRCS})
  cfl3d_configure_target(maggie)
  target_include_directories(maggie PRIVATE "${CFL3D_DIR_HEADER}")
  list(APPEND CFL3D_INSTALL_TARGETS maggie)
endif()

#=============================================================================
# 8. splitter / splittercmplx -- build/split/seq, build/splitcmplx/seq
#    The complex version carries no -DCMPLX (upstream behaviour); its complex
#    part comes from the *_cmplx.F variant files.
#=============================================================================
if(CFL3D_BUILD_SPLITTER)
  add_executable(splitter ${CFL3D_SPLITTER_SRCS})
  cfl3d_configure_target(splitter)
  list(APPEND CFL3D_INSTALL_TARGETS splitter)

  add_executable(splittercmplx ${CFL3D_SPLITTERCMPLX_SRCS})
  cfl3d_configure_target(splittercmplx)
  list(APPEND CFL3D_INSTALL_TARGETS splittercmplx)
endif()

#=============================================================================
# 9. cfl3d_tools -- build/tools/seq (22 stand-alone utilities)
#
#    Each utility = its own source file + the support library libs.a (9
#    files). Upstream compiles and archives those 9 files inside the same
#    makefile; here they form a separate static library cfl3d_tools_support,
#    because recompiling them for every utility would be wasteful and none of
#    them carries -DCMPLX / -DDIST_MPI, so sharing is safe.
#=============================================================================
if(CFL3D_BUILD_TOOLS)
  add_library(cfl3d_tools_support STATIC ${CFL3D_TOOLS_SUPPORT_SRCS})
  set_target_properties(cfl3d_tools_support PROPERTIES OUTPUT_NAME tools_support)
  cfl3d_configure_target(cfl3d_tools_support)

  foreach(_entry IN LISTS CFL3D_TOOLS_EXES)
    string(REPLACE "|" ";" _pair "${_entry}")
    list(GET _pair 0 _tool_exe)
    list(GET _pair 1 _tool_file)

    # With CGNS OFF the whole body of those 3 tools falls inside
    # `#if defined CGNS`, so linking must fail; skip them outright (this is
    # where the upstream "libcgns.a is required" constraint shows up).
    if(NOT CFL3D_CGNS AND _tool_exe IN_LIST CFL3D_TOOLS_CGNS_ONLY)
      message(STATUS "CFL3D: skipping CGNS tool ${_tool_exe} (CFL3D_CGNS=OFF)")
      continue()
    endif()

    add_executable(${_tool_exe} "${CFL3D_DIR_TOOL}/${_tool_file}")
    cfl3d_configure_target(${_tool_exe})
    target_link_libraries(${_tool_exe} PRIVATE cfl3d_tools_support)
    list(APPEND CFL3D_INSTALL_TARGETS ${_tool_exe})
  endforeach()
endif()

#=============================================================================
# 10. Install rules
#     Corresponds to the bin/ directory built by hand in the upstream
#     documentation (symlinking the executables out of the construction
#     directories). Here simply use:
#         cmake --install <build-dir> --prefix <prefix>
#     The executables end up in <prefix>/bin.
#=============================================================================
if(CFL3D_INSTALL_TARGETS)
  install(TARGETS ${CFL3D_INSTALL_TARGETS}
          RUNTIME DESTINATION bin
          ARCHIVE DESTINATION lib)
else()
  message(WARNING "CFL3D: every target switch is OFF, nothing to build.")
endif()

#=============================================================================
# 11. No run-time bundling
#
#     With CFL3D_STATIC_RUNTIME=ON (the Windows/Intel default) the executables
#     link the Intel Fortran / CRT run-time statically, so nothing has to be
#     shipped beside them.  MS-MPI (or Intel MPI) is expected to be installed
#     on the target machine, which also provides mpiexec.  A plain
#         cmake --install <build-dir>
#     therefore just installs the executables (and the static libraries) into
#     <build-dir>/portable by default.
#=============================================================================
