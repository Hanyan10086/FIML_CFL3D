#=============================================================================
#  cmake/CFL3DCompilerSupport.cmake
#
#  Compiler support layer: translates the compiler dependent branches of the
#  upstream build/Install script plus the FFLAG / FFLAG_SPEC / PREC / PREC_MPI
#  / LFLAG / CPPOPT* variables of build/Makefile.in into CMake flag sets.
#
#  Upstream build/Install, for Linux (FARCH=LINUX) + linux_compiler_flags=Intel:
#      FFLAG      = -O2 -w -ip -fno-alias -xHost -traceback -fpe0
#      FFLAG     += -module $CURLIB/$(CFLLIBSD)      <- see section 5 below
#      FFLAG_SPEC = $FFLAG
#      PREC       = -r8                              <- double precision only
#      LFLAG      = -z muldefs -xHost -traceback -fpe0
#      CPPOPT_F   = -DFASTIO                         <- only with -fastio
#      CPPOPT     = $(CPPOPT_F) $(MPI_INCDIR) -DDIST_MPI -DDBLE_PRECSN
#      CPPOPT_SP  = -DP3D_SINGLE -DLINUX -DINTEL [-DCGNS <CGNS_INCDIR>] -DDBLE_PRECSN
#      CPPOPT_CMPLX = -DCMPLX
#      FTN        = mpiifort
#
#  Upstream mixes optimization / diagnostics / precision / linking into the
#  two variables FFLAG and LFLAG. This file splits them semantically into
#  four groups; cmake/CFL3DTargets.cmake then assembles them per target.
#
#  Macro assembly rules (this mirrors Makefile.in one for one):
#      libcommon (real)   <- CPPOPT_SP
#      libcommon (complex)<- CPPOPT_SP + CPPOPT_CMPLX
#      cfl3d_seq          <- CPPOPT_SP
#      cfl3d_mpi          <- CPPOPT + CPPOPT_SP
#      cfl3dcmplx_seq     <- CPPOPT_SP + CPPOPT_CMPLX
#      cfl3dcmplx_mpi     <- CPPOPT + CPPOPT_SP + CPPOPT_CMPLX
#      precfl3d / ronnie / preronnie / maggie / splitter / splittercmplx / tools
#                         <- CPPOPT_SP
#  In other words: -DDIST_MPI and -DFASTIO appear only on MPI targets, and
#  -DCMPLX only on cfl3dcmplx_* and the complex libcommon. Note that
#  splittercmplx does NOT get -DCMPLX: its complex part comes from the
#  *_cmplx.F variant sources, which is the established upstream behaviour.
#=============================================================================

if(CFL3D_COMPILER_SUPPORT_INCLUDED)
  return()
endif()
set(CFL3D_COMPILER_SUPPORT_INCLUDED TRUE)

#-----------------------------------------------------------------------------
# 1. Compiler family
#
#    Resolution order: explicit user setting > CMAKE_Fortran_COMPILER_ID >
#    compiler executable name fallback.
#
#    CMake >= 3.20 reports ifx / mpiifx as the separate IntelLLVM family;
#    3.15 .. 3.19 report it as Intel, or even unknown. The two families do not
#    accept the same flags (ifx rejects -ip and -fno-alias), so the compiler
#    executable name is used as an extra correction, preventing ifort-only
#    flags from being handed to ifx on an old CMake / new compiler combo.
#-----------------------------------------------------------------------------
if(CMAKE_Fortran_COMPILER_ID STREQUAL "GNU")
  set(_cfl3d_family_auto "GNU")
elseif(CMAKE_Fortran_COMPILER_ID STREQUAL "IntelLLVM")
  set(_cfl3d_family_auto "IntelLLVM")   # oneAPI ifx / mpiifx
elseif(CMAKE_Fortran_COMPILER_ID STREQUAL "Intel")
  set(_cfl3d_family_auto "Intel")       # classic ifort / mpiifort
else()
  set(_cfl3d_family_auto "Generic")
endif()

# Fallback correction based on the compiler executable name
# (CFL3D_FORTRAN_COMPILER_NAME comes from the top level CMakeLists.txt)
if(DEFINED CFL3D_FORTRAN_COMPILER_NAME)
  if(CFL3D_FORTRAN_COMPILER_NAME MATCHES "ifx")
    if(_cfl3d_family_auto STREQUAL "Intel" OR _cfl3d_family_auto STREQUAL "Generic")
      set(_cfl3d_family_auto "IntelLLVM")
    endif()
  elseif(CFL3D_FORTRAN_COMPILER_NAME MATCHES "ifort")
    if(_cfl3d_family_auto STREQUAL "Generic")
      set(_cfl3d_family_auto "Intel")
    endif()
  elseif(CFL3D_FORTRAN_COMPILER_NAME MATCHES "gfortran")
    if(_cfl3d_family_auto STREQUAL "Generic")
      set(_cfl3d_family_auto "GNU")
    endif()
  endif()
endif()

# An explicit -DCFL3D_COMPILER_FAMILY=... from the top level wins
if(CFL3D_COMPILER_FAMILY AND NOT CFL3D_COMPILER_FAMILY STREQUAL "auto")
  set(CFL3D_FAMILY "${CFL3D_COMPILER_FAMILY}")
  message(STATUS "CFL3D: compiler family forced to ${CFL3D_FAMILY}")
else()
  set(CFL3D_FAMILY "${_cfl3d_family_auto}")
endif()

if(CFL3D_FAMILY STREQUAL "Generic")
  message(WARNING
    "CFL3D: cannot determine the Fortran compiler family (ID='${CMAKE_Fortran_COMPILER_ID}',"
    "executable='${CFL3D_FORTRAN_COMPILER_NAME}'), falling back to Generic:\n"
    "       only -O2/-O0 and -r8 are used, no family specific flags;\n"
    "       .F preprocessing and link-time duplicate symbol tolerance must be\n"
    "       checked manually. For gfortran, pass -DCFL3D_COMPILER_FAMILY=GNU.")
endif()

#-----------------------------------------------------------------------------
# 2. Optimization level (first part of upstream FFLAG)
#
#    Upstream comment: gfortran -O3 is roughly equivalent to ifort -O2.
#    With -no_opt upstream swaps -O2 for -O0 (only implemented for Intel).
#-----------------------------------------------------------------------------
if(CFL3D_NO_OPT)
  set(CFL3D_OPT_FLAG "-O0")
elseif(CFL3D_FAMILY STREQUAL "GNU")
  set(CFL3D_OPT_FLAG "-O3")
else()
  set(CFL3D_OPT_FLAG "-O2")
endif()

#-----------------------------------------------------------------------------
# 3. Family specific flags (rest of upstream FFLAG / LFLAG)
#
#    Item by item (upstream -> here):
#      ifort   : -O2 -w -ip -fno-alias -xHost -traceback -fpe0
#      ifx     : -O2 -w -xHost -traceback -fpe0
#                (ifx rejects -ip / -fno-alias: the former is ifx default
#                 behaviour, the latter was removed and produces diagnostics)
#      gfortran: -O3 -w -fbacktrace -march=native
#                (-ip -> covered by -O3; -fno-alias -> gfortran default;
#                 -fpe0 -> upstream table says gfortran does not trap by
#                 default, so it is omitted)
#
#    The ISA flag (-xHost / -march=native) is not hard-coded: it is the
#    cache variable CFL3D_ARCH_FLAG -- empty for Intel by default, see the
#    block below.
#-----------------------------------------------------------------------------
set(CFL3D_Fortran_FLAGS_REQUIRED "")
set(CFL3D_LINK_OPTIONS_REQUIRED "")

# ---- ISA selection (upstream -xHost / -march=native) ------------------------
#
# Upstream build/Install hard-codes -xHost in FFLAG / LFLAG for the
# Linux+Intel configuration. -xHost means "generate code for the CPU of the
# machine that runs the compiler", so the resulting binary is bound to the
# *compilation* host. That assumption does not hold on a cluster, where the
# build is typically done on a login node while the solver runs on compute
# nodes of a different CPU generation -- and where the CPU may not even be an
# Intel one. The executable then aborts right at startup with
#
#     Please verify that both the operating system and the processor support
#     Intel(R) X87, CMOV, MMX, FXSAVE, SSE, SSE2, SSE3, SSSE3, SSE4_1,
#     SSE4_2, POPCNT and AVX instructions.
#
# The flag is therefore a cache variable, and the Intel default is EMPTY: no
# ISA option is passed, the compiler uses its own generic machine default, and
# the executable runs on any node of the cluster. A site that knows exactly on
# which nodes the code will run can switch it back on per build:
#
#     -DCFL3D_ARCH_FLAG=-xHost              (upstream: CPU of the build host)
#     -DCFL3D_ARCH_FLAG=-xAVX               (Sandy Bridge and newer)
#     -DCFL3D_ARCH_FLAG=-xCORE-AVX2         (Haswell and newer)
#     -DCFL3D_ARCH_FLAG=-axAVX,CORE-AVX2    (multi-ISA binary, selected at run time)
#     -DCFL3D_ARCH_FLAG=                    (Intel: the default, no ISA flag)
#
# GNU keeps -march=native as its default, since that is the usual choice for a
# gfortran build; it carries exactly the same host-binding caveat, so pass
# -DCFL3D_ARCH_FLAG= (empty) to drop it there as well.
if(NOT DEFINED CFL3D_ARCH_FLAG)
  if(CFL3D_FAMILY STREQUAL "GNU")
    set(CFL3D_ARCH_FLAG "-march=native" CACHE STRING
        "ISA flag passed to the Fortran compiler (empty string = none)")
  else()
    # Intel / IntelLLVM / Generic: no ISA flag (upstream -xHost dropped)
    set(CFL3D_ARCH_FLAG "" CACHE STRING
        "ISA flag passed to the Fortran compiler (empty string = none)")
  endif()
endif()

if(CFL3D_FAMILY STREQUAL "Intel" OR CFL3D_FAMILY STREQUAL "IntelLLVM")
  # ---- Windows (Intel oneAPI ifx / ifort + MS-MPI) ------------------------
  # Intel Fortran on Windows spells a few switches differently and does not
  # understand the GNU-style linker option -Wl,-z,muldefs:
  #     Linux            Windows
  #     -w               /w
  #     -r8              /real-size:64        (see the precision block below)
  #     -fpe0            /fpe:0
  #     -traceback       /traceback
  #     -ip, -fno-alias  (optimization only -> omitted on Windows, safe)
  # The duplicate ccomplex/ccabs symbols that -Wl,-z,muldefs tolerates only
  # appear with -DCMPLX, so on Windows the equivalent linker relaxation is
  # added only for the complex build, as /force:multiple.
  if(WIN32)
    list(APPEND CFL3D_Fortran_FLAGS_REQUIRED /w)
    list(APPEND CFL3D_LINK_OPTIONS_REQUIRED /traceback /fpe:0)
    if(CFL3D_STATIC_RUNTIME)
      # Removes the dependency on the Intel Fortran / MSVC run-time DLLs.
      list(APPEND CFL3D_Fortran_FLAGS_REQUIRED -libs:static)
      list(APPEND CFL3D_LINK_OPTIONS_REQUIRED -libs:static)
    endif()
    if(CFL3D_BUILD_CFLCMPLX)
      list(APPEND CFL3D_LINK_OPTIONS_REQUIRED "-Qoption,link,/force:multiple")
    endif()
  else()
    if(CFL3D_FAMILY STREQUAL "Intel")
      list(APPEND CFL3D_Fortran_FLAGS_REQUIRED -w -ip -fno-alias)
    else()
      list(APPEND CFL3D_Fortran_FLAGS_REQUIRED -w)
    endif()
    list(APPEND CFL3D_LINK_OPTIONS_REQUIRED "-Wl,-z,muldefs")
    list(APPEND CFL3D_Fortran_FLAGS_REQUIRED -traceback -fpe0)
    list(APPEND CFL3D_LINK_OPTIONS_REQUIRED -traceback -fpe0)
  endif()
  if(CFL3D_ARCH_FLAG)
    list(APPEND CFL3D_Fortran_FLAGS_REQUIRED "${CFL3D_ARCH_FLAG}")
    list(APPEND CFL3D_LINK_OPTIONS_REQUIRED "${CFL3D_ARCH_FLAG}")
  endif()
elseif(CFL3D_FAMILY STREQUAL "GNU")
  list(APPEND CFL3D_Fortran_FLAGS_REQUIRED -w -fbacktrace)
  if(CFL3D_ARCH_FLAG)
    list(APPEND CFL3D_Fortran_FLAGS_REQUIRED "${CFL3D_ARCH_FLAG}")
  endif()

  # CFL3D is Fortran 77 code that calls the *same* external procedure with
  # different actual argument types. Example, with -DCMPLX active:
  #     temp = ccmaxcr(temp, 0.)               <- COMPLEX(8) first argument
  #     temp = ccmaxcr(damp1(j,k,i)*re,small)  <- REAL(8) first argument
  # Since ccmaxcr has an implicit interface, GCC >= 10 diagnoses the mismatch
  # and fails the build; ifort does not check it at all. Both relaxations
  # were introduced in GCC 10, hence the version gate (GCC 10 itself is
  # included: gating on > 10 would leave GCC 10 users with the error). Older
  # gfortran does not accept these options at all and would abort with
  # "unrecognized command line option".
  if(CMAKE_Fortran_COMPILER_VERSION VERSION_GREATER_EQUAL 10)
    list(APPEND CFL3D_Fortran_FLAGS_REQUIRED -fallow-argument-mismatch)
    list(APPEND CFL3D_Fortran_FLAGS_REQUIRED -fallow-invalid-boz)
    message(STATUS "CFL3D: gfortran ${CMAKE_Fortran_COMPILER_VERSION} >= 10, adding "
                   "-fallow-argument-mismatch -fallow-invalid-boz")
  else()
    message(STATUS "CFL3D: gfortran ${CMAKE_Fortran_COMPILER_VERSION} < 10, "
                   "-fallow-* not available, skipping them")
  endif()

  # The upstream GNU makefile leaves LFLAG empty. However the cfl3d_seq/mpi
  # main program objects contain ccomplex.o while libcommon.a also contains a
  # ccomplex.o member (with -DCMPLX both define ccabs/ccmax/...), so pulling
  # that member in would cause duplicate definitions. Upstream covers this on
  # Intel with -z muldefs; the equivalent option is added here for GNU to
  # avoid sporadic link failures.
  list(APPEND CFL3D_LINK_OPTIONS_REQUIRED "-Wl,--allow-multiple-definition")
endif()

#-----------------------------------------------------------------------------
# 4. Precision (upstream PREC / PREC_MPI)
#
#    Upstream Install: do_dou=yes -> PREC="-r8", PREC_MPI="-DDBLE_PRECSN".
#    With -single both are empty (single precision). Unrelated to the always
#    present -DP3D_SINGLE of CPPOPT_SP: that one only controls the precision
#    used when writing PLOT3D output files (see `#ifdef P3D_SINGLE` in
#    source/cfl3d/dist/plot3d*.F).
#-----------------------------------------------------------------------------
if(CFL3D_DOUBLE_PRECISION)
  if(CFL3D_FAMILY STREQUAL "GNU")
    set(CFL3D_PRECISION_FLAG "-fdefault-real-8")
  elseif(WIN32)
    # Intel Fortran on Windows spelling of -r8
    set(CFL3D_PRECISION_FLAG "/real-size:64")
  else()
    set(CFL3D_PRECISION_FLAG "-r8")
  endif()
  set(CFL3D_PRECISION_LABEL "double (${CFL3D_PRECISION_FLAG} + -DDBLE_PRECSN)")
else()
  set(CFL3D_PRECISION_FLAG "")
  set(CFL3D_PRECISION_LABEL "single (no precision flag, no -DDBLE_PRECSN)")
endif()

#-----------------------------------------------------------------------------
# 5. Module directory
#
#    Upstream forces every .mod into build/cfl/libs through
#    `-module $CURLIB/$(CFLLIBSD)` inside FFLAG (CURLIB is the directory in
#    which Install was executed, i.e. build/).
#    Here CMAKE_Fortran_MODULE_DIRECTORY (set in the top level file) takes
#    over and CMake automatically appends the matching -I search path to all
#    targets, so -module must not be passed again -- doing so would conflict
#    with CMake's module dependency handling.
#-----------------------------------------------------------------------------

#-----------------------------------------------------------------------------
# 6. Global configuration
#    Note: these lists may be empty (CFL3D_PRECISION_FLAG is empty in a single
#    precision build), so emptiness must be checked before calling
#    add_compile_options / add_link_options; otherwise CMake complains about
#    "no arguments" or passes an empty string as an option.
#-----------------------------------------------------------------------------
set(_cfl3d_compile_options "${CFL3D_Fortran_FLAGS_REQUIRED}")
if(CFL3D_OPT_FLAG)
  list(APPEND _cfl3d_compile_options "${CFL3D_OPT_FLAG}")
endif()
if(CFL3D_PRECISION_FLAG)
  list(APPEND _cfl3d_compile_options "${CFL3D_PRECISION_FLAG}")
endif()
add_compile_options(${_cfl3d_compile_options})

if(CFL3D_LINK_OPTIONS_REQUIRED)
  add_link_options(${CFL3D_LINK_OPTIONS_REQUIRED})
endif()

#-----------------------------------------------------------------------------
# 7. Locating CGNS
#
#    Upstream conventions:
#        <cgnsdir>/cgnslib_f.h          <- include search path = cgnsdir itself
#        <cgnsdir>/<SUBDIR>/libcgns.a   <- SUBDIR depends on the version
#                                          (2.4+ uses LINUX/LINUX64/... ,
#                                           2.3 and older use lib/)
#    The common sub-directories are listed as search suffixes so the user does
#    not have to rearrange files manually.
#-----------------------------------------------------------------------------
if(CFL3D_CGNS)
  set(_cgns_hints "")
  if(CFL3D_CGNS_ROOT)
    list(APPEND _cgns_hints "${CFL3D_CGNS_ROOT}")
  endif()
  if(DEFINED ENV{CGNS_ROOT})
    list(APPEND _cgns_hints "$ENV{CGNS_ROOT}")
  endif()

  find_path(CFL3D_CGNS_INCLUDE_DIR
    NAMES cgnslib_f.h
    HINTS ${_cgns_hints}
    PATH_SUFFIXES . include)

  find_library(CFL3D_CGNS_LIBRARY
    NAMES cgns
    HINTS ${_cgns_hints}
    PATH_SUFFIXES . lib lib64 LINUX LINUX64)

  if(NOT CFL3D_CGNS_INCLUDE_DIR OR NOT CFL3D_CGNS_LIBRARY)
    message(FATAL_ERROR
      "CFL3D: CFL3D_CGNS is ON but cgnslib_f.h or libcgns.a was not found.\n"
      "  Expected layout (matching upstream Install -cgnsdir=DIR):\n"
      "      <DIR>/cgnslib_f.h\n"
      "      <DIR>/<SUBDIR>/libcgns.a     (SUBDIR e.g. LINUX / LINUX64)\n"
      "  Pass -DCFL3D_CGNS_ROOT=<DIR>, or disable with -DCFL3D_CGNS=OFF.\n"
      "  Note: most distributions ship only the shared CGNS library, which\n"
      "  also depends on HDF5; upstream documentation suggests building an\n"
      "  older static libcgns.a yourself.")
  endif()

  message(STATUS "CFL3D: CGNS include = ${CFL3D_CGNS_INCLUDE_DIR}")
  message(STATUS "CFL3D: CGNS library = ${CFL3D_CGNS_LIBRARY}")
endif()
