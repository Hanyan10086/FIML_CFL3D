#=============================================================================
#  cmake/CFL3DSources.cmake
#
#  Source file lists. Each list is copied line by line from the corresponding
#  upstream makefile, nothing added or removed, so that the established
#  "which file goes into which target" boundary is preserved:
#
#      build/cfl/libs/makefile          -> CFL3D_LIBS_SRCS etc.
#      build/cflcmplx/libs/makefile     -> only difference: histout_img.F
#      build/cfl/seq/makefile           -> CFL3D_DIST_SRCS / CFL3D_MAIN_SRCS
#      build/precfl/seq/makefile        -> CFL3D_PRECFL3D_SRCS
#      build/ron/seq/makefile           -> CFL3D_RONNIE_SRCS
#      build/preron/seq/makefile        -> CFL3D_PRERONNIE_SRCS
#      build/mag/seq/makefile           -> CFL3D_MAGGIE_SRCS
#      build/split/seq/makefile         -> CFL3D_SPLITTER_SRCS
#      build/splitcmplx/seq/makefile    -> CFL3D_SPLITTERCMPLX_SRCS
#      build/tools/seq/makefile         -> CFL3D_TOOLS_* variables
#
#  Upstream symlinks the sources into the construction directories and
#  compiles them in place; here the absolute paths under source/ are used
#  directly, so no symlinks are needed and the source tree stays clean.
#=============================================================================

if(CFL3D_SOURCES_INCLUDED)
  return()
endif()
set(CFL3D_SOURCES_INCLUDED TRUE)

#-----------------------------------------------------------------------------
# Directory constants
#-----------------------------------------------------------------------------
set(CFL3D_SRC        "${CFL3D_ROOT}/source")
set(CFL3D_DIR_LIBS   "${CFL3D_SRC}/cfl3d/libs")
set(CFL3D_DIR_DIST   "${CFL3D_SRC}/cfl3d/dist")
set(CFL3D_DIR_PRE    "${CFL3D_SRC}/precfl3d")
set(CFL3D_DIR_RON    "${CFL3D_SRC}/ronnie")
set(CFL3D_DIR_MAG    "${CFL3D_SRC}/maggie")
set(CFL3D_DIR_SPL    "${CFL3D_SRC}/splitter")
set(CFL3D_DIR_TOOL   "${CFL3D_SRC}/tools")
set(CFL3D_DIR_HEADER "${CFL3D_ROOT}/header")

# Expand a list of file names into absolute paths (<dir>/<name>)
# Usage: cfl3d_resolve(<output variable> <directory> ${some file name list})
macro(cfl3d_resolve out_var dir)
  set(${out_var} "")
  foreach(_f ${ARGN})
    list(APPEND ${out_var} "${dir}/${_f}")
  endforeach()
endmacro()

#=============================================================================
# 1. libcommon -- corresponds to FSRC_LIBS in build/cfl/libs/makefile
#    (real version; order identical to the upstream makefile)
#=============================================================================
set(_cfl3d_libs_names
  add2x.F        resadd.F       blocki_d.F     blockj_d.F
  init_mast.F    blockk_d.F     mreal.F        barth3d.F
  outbuf.F       get_bvals.F    qface.F        xmukin.F
  rotateq2_d.F   abciz.F        diagk.F        wkstn.F
  abcjz.F        colldat.F      dlutr.F        abckz.F
  collv.F        dlutrp.F       init.F         q8vrev.F
  collx.F        dsmin.F        initvist.F     lamfix.F
  collxtb.F      expand.F       int2.F         bc9999.F
  extra.F        extrae.F       lead.F
  amafi.F        ffluxl.F       l2norm.F       bc_xmera.F
  amafj.F        dabciz.F       fhat.F         l2norm2.F
  amafk.F        dabcjz.F       fill.F         blkmax.F
  avgint.F       dabckz.F       loadgr.F       newfit.F
  blocki.F       dfbtr.F        getdhdr.F      ld_qc.F
  blockj.F       dfbtrp.F       gfluxl.F       project.F
  blockk.F       dfhat.F        grdmove.F      q8sdot.F
  bsub.F         dfluxpm.F      hfluxl.F       q8smax.F
  bsubp.F        diagi.F        q8smin.F       spalart.F
  ccf.F          diagj.F        hole.F         global0.F
  tau2x.F        tdq.F          tinvr.F        tmetric.F
  trace.F        trans.F        transmc.F      transp.F
  vlutrp.F       xe.F           xlim.F         unld_qc.F
  xtbatb.F       rie1d.F        rie1de.F       rotateq.F
  rotateq0.F     rotatmc.F      rotatp.F       twoeqn.F
  rp3d.F         setblk.F       setdqc0.F      triv.F
  setqc0.F       swafi.F        swafj.F        swafk.F
  af3f.F         resid.F        update.F       cellvol.F
  chkrap.F       chksym.F       gfluxv.F       hfluxv.F
  ffluxv.F       bcchk.F        blomax.F       dird.F
  direct.F       ctime1.F       dthole.F       diagnos.F
  fa2xi.F        fa2xj.F        fa2xk.F        ffluxr.F
  gfluxr.F       hfluxr.F       fluxm.F        fluxp.F
  force.F        coll2q.F       collq.F        collqc0.F
  collapse.F     collxt.F       rotate.F       rsmooth.F
  shear.F        topol2.F       xe2.F          vlutr.F
  rechk.F        metric.F       invert.F       ld_datj.F
  ld_datk.F      ld_dati.F      topol.F        arc.F
  wmag.F         chkrot.F       chkrotj_d.F    chkrotk_d.F
  chkroti_d.F    int2_d.F       i2x.F          i2xj_d.F
  i2xk_d.F       i2xi_d.F       i2xs.F         i2xsj_d.F
  i2xsk_d.F      i2xsi_d.F      readdat.F      cblki.F
  cblkj.F        cblkk.F        cblki_d.F      cblkj_d.F
  cblkk_d.F      bc2005.F       bc2005j_d.F    bc2005k_d.F
  bc2005i_d.F    pre_blockbc.F  pre_blocki.F   pre_blockj.F
  pre_blockk.F   bc_info.F      bc1000.F       bc1001.F
  bc1002.F       bc1003.F       bc1005.F       bc1008.F
  bc1011.F       bc1012.F       bc1013.F       bc2002.F
  bc2003.F       bc2004.F       bc2006.F       bc2007.F
  bc2008.F       bc2102.F       rotateqb.F     rpatch.F
  delv.F         xupdt.F        intrbc.F       fa.F
  tau.F          histout.F      csurf.F        csout.F
  mvdat.F        getibk.F       pre_embed.F    pre_period.F
  pre_patch.F    pre_cblki.F    pre_cblkj.F    pre_cblkk.F
  global.F       global2.F      bc.F           getibk0.F
  rpatch0.F      cntsurf.F      cctogp.F       bc2009.F
  modread.F      genforce.F     rotsurf.F      mms.F
  trnsurf.F      tfiedge.F      tfiface.F      tfivol.F
  arclen.F       deform.F       bc_delt.F      getsurf.F
  setcorner.F    prolim.F       prolim2.F      readkey.F
  parser.F       ae_pred.F      collmod.F      init_ae.F
  aesurf.F       chkdef.F       moddefl.F      xyzintr.F
  delintr.F      rcfl.F         ccomplex.F     setseg.F
  cgnstools.F    fmaps.F        getdelt.F      rsurf.F
  avghole.F      augmntq.F      blnkfr.F       gradinfo.F
  rb_pred.F      rb_corr.F      init_rb.F      init_trim.F
  pltmode.F      bcnonin.F      initnonin.F    resnonin.F
  my_flush.F     bc2016.F       gfluxv1.F      hfluxv1.F
  ffluxv1.F      sijrate2d.F    threeeqn.F     lesdiag.F
  sijrate3d.F    foureqn.F      bc2026.F       bc2019.F
  u_doubleprime.F bc2010.F)

# F90SRC_LIBS: the four Fortran 90 modules. The upstream ar order for
# libcommon is
#   ar ... $(FOBJ_LIBS) $(F90OBJ_LIBS) $(FOBJ_SPEC)
# The dependency between modules (module_kwstm needs module_profileout) is
# resolved automatically by CMake.
set(_cfl3d_libs_f90_names
  module_profileout.F90
  module_contour.F90
  module_kwstm.F90
  module_stm_2005.F90)

# FSRC_SPEC = addx.F (compiled with FFLAG_SPEC; identical to FFLAG upstream)
set(_cfl3d_libs_spec_names addx.F)

# The only difference of the complex libcommon compared to the real one:
#   FSRC_LIBS in build/cflcmplx/libs/makefile has one extra file
#   histout_img.F, and it does NOT contain the four module_*.F90 files
#   (they reuse the .mod files produced by the real build, because upstream
#   lets every target share one and the same -module directory).
set(_cfl3d_libs_cmplx_extra_names histout_img.F)

cfl3d_resolve(CFL3D_LIBS_SRCS          "${CFL3D_DIR_LIBS}" ${_cfl3d_libs_names})
cfl3d_resolve(CFL3D_LIBS_F90_SRCS      "${CFL3D_DIR_LIBS}" ${_cfl3d_libs_f90_names})
cfl3d_resolve(CFL3D_LIBS_SPEC_SRCS     "${CFL3D_DIR_LIBS}" ${_cfl3d_libs_spec_names})
cfl3d_resolve(CFL3D_LIBS_CMPLX_EXTRA_SRCS "${CFL3D_DIR_LIBS}" ${_cfl3d_libs_cmplx_extra_names})

#=============================================================================
# 2. libdist -- corresponds to FSRC_DIST in build/cfl/{seq,mpi}/makefile
#    (cflcmplx/{seq,mpi} use a byte-for-byte identical FSRC_DIST)
#=============================================================================
set(_cfl3d_dist_names
  bc_blkint.F    findmin_new.F  plot3d.F       rrest.F
  bc_patch.F     forceout.F     plot3t.F       rrestg.F
  calyplus.F     pointers.F     setup.F        writ_buf.F
  mgblk.F        qinter.F       prntcp.F       newalpha.F
  cputim.F       patcher.F      qout.F         termn8.F
  dynptch.F      plot3c.F       resp.F         usrint.F
  wrest.F        wrestg.F       pre_bc.F       bc_embed.F
  updateg.F      compg2n.F      resetg.F       bc_period.F
  yplusout.F     sizer.F        cfl3d.F        trnsfr_vals.F
  updatedg.F     ae_corr.F      mgbl.F         setslave.F
  umalloc.F      reass.F        qoutavg.F      plot3davg.F
  qout_coarse.F  qout_2d.F      plot3d_2d.F    plot3d_coarse.F)

cfl3d_resolve(CFL3D_DIST_SRCS "${CFL3D_DIR_DIST}" ${_cfl3d_dist_names})

# FSRC_MAIN = ccomplex.F development.F main.F
# Upstream comment: "for inlining on cray, ccomplex must appear first in
# fsrc_main". ccomplex.F comes from source/cfl3d/libs (not dist).
# The order is kept as is.
set(CFL3D_MAIN_SRCS
  "${CFL3D_DIR_LIBS}/ccomplex.F"
  "${CFL3D_DIR_DIST}/development.F"
  "${CFL3D_DIR_DIST}/main.F")

# libdist has explicit object level dependencies on the libcommon modules
# (besides HEAD_DIST in the upstream makefile, qout.o/pointers.o/mgbl.o/setup.o
# depend on module_*). Those cross-target dependencies are reproduced with
# add_dependencies in CFL3DTargets.cmake.

#=============================================================================
# 3. precfl3d -- corresponds to SOURCE in build/precfl/seq/makefile
#    Three source directories: source/precfl3d, source/cfl3d/dist,
#    source/cfl3d/libs (upstream lncode names every file explicitly; the same
#    is done here instead of using a *.F wildcard)
#=============================================================================
set(CFL3D_PRECFL3D_SRCS
  # --- source/precfl3d/*.F (that directory holds 3 files only) ---
  "${CFL3D_DIR_PRE}/get_cmd_args.F"
  "${CFL3D_DIR_PRE}/usrint.F"
  "${CFL3D_DIR_PRE}/main.F"
  # --- source/cfl3d/dist ---
  "${CFL3D_DIR_DIST}/sizer.F"         # note: sizer.F comes from dist, not from precfl3d
  "${CFL3D_DIR_DIST}/pointers.F"
  "${CFL3D_DIR_DIST}/compg2n.F"
  "${CFL3D_DIR_DIST}/umalloc.F"
  "${CFL3D_DIR_DIST}/termn8.F"
  # --- source/cfl3d/libs ---
  "${CFL3D_DIR_LIBS}/rpatch0.F"
  "${CFL3D_DIR_LIBS}/outbuf.F"
  "${CFL3D_DIR_LIBS}/getibk0.F"
  "${CFL3D_DIR_LIBS}/global.F"
  "${CFL3D_DIR_LIBS}/global2.F"
  "${CFL3D_DIR_LIBS}/cntsurf.F"
  "${CFL3D_DIR_LIBS}/lead.F"
  "${CFL3D_DIR_LIBS}/pre_patch.F"
  "${CFL3D_DIR_LIBS}/pre_blockbc.F"
  "${CFL3D_DIR_LIBS}/pre_embed.F"
  "${CFL3D_DIR_LIBS}/pre_period.F"
  "${CFL3D_DIR_LIBS}/getdhdr.F"
  "${CFL3D_DIR_LIBS}/global0.F"
  "${CFL3D_DIR_LIBS}/readkey.F"
  "${CFL3D_DIR_LIBS}/parser.F"
  "${CFL3D_DIR_LIBS}/ccomplex.F"
  "${CFL3D_DIR_LIBS}/cgnstools.F"
  "${CFL3D_DIR_LIBS}/setseg.F"
  "${CFL3D_DIR_LIBS}/my_flush.F")

# Note: the link line in upstream build/precfl/seq/makefile does NOT contain
# libcommon.a (LLIBS only holds the CGNS library), so pointers.F reports an
# undefined reference to kws_get_nummem. Upstream documentation works around
# this by manually typing an extra link command (see the CFL3D build notes).
# CFL3DTargets.cmake makes precfl3d link libcommon explicitly -- this is a fix.

#=============================================================================
# 4. ronnie -- corresponds to SOURCE in build/ron/seq/makefile (40 files)
#    Sources: source/ronnie, source/cfl3d/dist, source/cfl3d/libs
#=============================================================================
set(CFL3D_RONNIE_SRCS
  # --- source/ronnie ---
  "${CFL3D_DIR_RON}/ronnie.F"
  "${CFL3D_DIR_RON}/setup.F"
  "${CFL3D_DIR_RON}/sizer.F"
  "${CFL3D_DIR_RON}/termn8.F"
  "${CFL3D_DIR_RON}/usrint.F"
  "${CFL3D_DIR_RON}/main.F"
  # --- source/cfl3d/dist ---
  "${CFL3D_DIR_DIST}/cputim.F"
  "${CFL3D_DIR_DIST}/writ_buf.F"
  "${CFL3D_DIR_DIST}/umalloc.F"
  "${CFL3D_DIR_DIST}/patcher.F"
  # --- source/cfl3d/libs ---
  "${CFL3D_DIR_LIBS}/lead.F"
  "${CFL3D_DIR_LIBS}/pre_patch.F"
  "${CFL3D_DIR_LIBS}/collx.F"
  "${CFL3D_DIR_LIBS}/global2.F"
  "${CFL3D_DIR_LIBS}/arc.F"
  "${CFL3D_DIR_LIBS}/avgint.F"
  "${CFL3D_DIR_LIBS}/collapse.F"
  "${CFL3D_DIR_LIBS}/diagnos.F"
  "${CFL3D_DIR_LIBS}/direct.F"
  "${CFL3D_DIR_LIBS}/dsmin.F"
  "${CFL3D_DIR_LIBS}/expand.F"
  "${CFL3D_DIR_LIBS}/extra.F"
  "${CFL3D_DIR_LIBS}/extrae.F"
  "${CFL3D_DIR_LIBS}/invert.F"
  "${CFL3D_DIR_LIBS}/loadgr.F"
  "${CFL3D_DIR_LIBS}/newfit.F"
  "${CFL3D_DIR_LIBS}/project.F"
  "${CFL3D_DIR_LIBS}/rechk.F"
  "${CFL3D_DIR_LIBS}/rp3d.F"
  "${CFL3D_DIR_LIBS}/shear.F"
  "${CFL3D_DIR_LIBS}/topol.F"
  "${CFL3D_DIR_LIBS}/topol2.F"
  "${CFL3D_DIR_LIBS}/trace.F"
  "${CFL3D_DIR_LIBS}/xe.F"
  "${CFL3D_DIR_LIBS}/xe2.F"
  "${CFL3D_DIR_LIBS}/outbuf.F"
  "${CFL3D_DIR_LIBS}/transp.F"
  "${CFL3D_DIR_LIBS}/rotatp.F"
  "${CFL3D_DIR_LIBS}/ccomplex.F"
  "${CFL3D_DIR_LIBS}/my_flush.F")

#=============================================================================
# 5. preronnie -- corresponds to SOURCE in build/preron/seq/makefile (9 files)
#=============================================================================
set(CFL3D_PRERONNIE_SRCS
  "${CFL3D_DIR_RON}/main_pre.F"
  "${CFL3D_DIR_RON}/termn8.F"
  "${CFL3D_DIR_RON}/usrint.F"
  "${CFL3D_DIR_RON}/sizer.F"
  "${CFL3D_DIR_DIST}/umalloc.F"
  "${CFL3D_DIR_LIBS}/global2.F"
  "${CFL3D_DIR_LIBS}/outbuf.F"
  "${CFL3D_DIR_LIBS}/ccomplex.F"
  "${CFL3D_DIR_LIBS}/my_flush.F")

#=============================================================================
# 6. maggie -- corresponds to SOURCE in build/mag/seq/makefile
#    It also needs header/mag1.h (maggie.F contains 21 `include 'mag1.h'`
#    statements; upstream symlinks header/mag1.h into the construction
#    directory, here an include path is used instead).
#=============================================================================
cfl3d_resolve(CFL3D_MAGGIE_SRCS "${CFL3D_DIR_MAG}" maggie.F cputim.F wkstn.F)

#=============================================================================
# 7. splitter / splittercmplx
#    Correspond to SOURCE in build/split/seq/makefile and
#    build/splitcmplx/seq/makefile. Both share 23 files from
#    source/splitter; the difference is four *_cmplx.F variants:
#        outgrd.F    -> outgrd_cmplx.F
#        ingrd.F     -> ingrd_cmplx.F
#        splitter.F  -> splitter_cmplx.F
#        main.F      -> main_cmplx.F
#    The complex version additionally compiles umalloc_c.F.
#    Note: upstream splittercmplx uses CPPOPT_SP, which does NOT contain
#    -DCMPLX; the complex behaviour comes entirely from those *_cmplx.F
#    variant files. That upstream behaviour is kept here.
#=============================================================================
set(CFL3D_SPLITTER_SRCS
  "${CFL3D_DIR_SPL}/cfl3d_to_tlns3d.F"
  "${CFL3D_DIR_SPL}/mapblk.F"
  "${CFL3D_DIR_SPL}/movseg.F"
  "${CFL3D_DIR_SPL}/spltsg.F"
  "${CFL3D_DIR_SPL}/getdhdr.F"
  "${CFL3D_DIR_SPL}/mapin.F"
  "${CFL3D_DIR_SPL}/outgrd.F"
  "${CFL3D_DIR_SPL}/termn8.F"
  "${CFL3D_DIR_SPL}/ipadd.F"
  "${CFL3D_DIR_SPL}/mapout.F"
  "${CFL3D_DIR_SPL}/renmbr.F"
  "${CFL3D_DIR_SPL}/tlns3d_to_cfl3d.F"
  "${CFL3D_DIR_SPL}/ipfix.F"
  "${CFL3D_DIR_SPL}/mapsplt.F"
  "${CFL3D_DIR_SPL}/shortinp.F"
  "${CFL3D_DIR_SPL}/splitter.F"
  "${CFL3D_DIR_SPL}/iprvsg.F"
  "${CFL3D_DIR_SPL}/mkintr.F"
  "${CFL3D_DIR_SPL}/sizer.F"
  "${CFL3D_DIR_DIST}/umalloc.F"
  "${CFL3D_DIR_SPL}/mkseg.F"
  "${CFL3D_DIR_SPL}/splt2.F"
  "${CFL3D_DIR_SPL}/ingrd.F"
  "${CFL3D_DIR_LIBS}/readkey.F"
  "${CFL3D_DIR_LIBS}/parser.F"
  "${CFL3D_DIR_LIBS}/outbuf.F"
  "${CFL3D_DIR_LIBS}/my_flush.F"
  "${CFL3D_DIR_SPL}/main.F")

set(CFL3D_SPLITTERCMPLX_SRCS
  "${CFL3D_DIR_SPL}/cfl3d_to_tlns3d.F"
  "${CFL3D_DIR_SPL}/mapblk.F"
  "${CFL3D_DIR_SPL}/movseg.F"
  "${CFL3D_DIR_SPL}/spltsg.F"
  "${CFL3D_DIR_SPL}/getdhdr.F"
  "${CFL3D_DIR_SPL}/mapin.F"
  "${CFL3D_DIR_SPL}/outgrd_cmplx.F"
  "${CFL3D_DIR_SPL}/termn8.F"
  "${CFL3D_DIR_SPL}/ipadd.F"
  "${CFL3D_DIR_SPL}/mapout.F"
  "${CFL3D_DIR_SPL}/renmbr.F"
  "${CFL3D_DIR_SPL}/tlns3d_to_cfl3d.F"
  "${CFL3D_DIR_SPL}/ipfix.F"
  "${CFL3D_DIR_SPL}/mapsplt.F"
  "${CFL3D_DIR_SPL}/shortinp.F"
  "${CFL3D_DIR_SPL}/splitter_cmplx.F"
  "${CFL3D_DIR_SPL}/iprvsg.F"
  "${CFL3D_DIR_SPL}/mkintr.F"
  "${CFL3D_DIR_SPL}/sizer.F"
  "${CFL3D_DIR_DIST}/umalloc.F"
  "${CFL3D_DIR_SPL}/mkseg.F"
  "${CFL3D_DIR_SPL}/splt2.F"
  "${CFL3D_DIR_SPL}/ingrd_cmplx.F"
  "${CFL3D_DIR_DIST}/umalloc_c.F"
  "${CFL3D_DIR_LIBS}/readkey.F"
  "${CFL3D_DIR_LIBS}/parser.F"
  "${CFL3D_DIR_LIBS}/outbuf.F"
  "${CFL3D_DIR_LIBS}/my_flush.F"
  "${CFL3D_DIR_SPL}/main_cmplx.F")

#=============================================================================
# 8. cfl3d_tools -- corresponds to build/tools/seq/makefile
#
#    First a support library libs.a (called LIBS upstream) is built from
#    these 9 files:
#        SOURCELIBS = umalloc_c.F umalloc_r.F readkey.F global0.F
#                     cgnstools.F termn8.F parser.F outbuf.F my_flush.F
#    Then the 22 stand-alone utilities are linked one by one. Entries below
#    are "executable name|source file name".
#
#    CGNS dependent tools (without CGNS no valid main program can be built,
#    so they are excluded by default):
#        plot3dg_to_cgns, cgns_to_cfl3dinput, cgns_readhist
#=============================================================================
set(CFL3D_TOOLS_SUPPORT_SRCS
  "${CFL3D_DIR_DIST}/umalloc_c.F"
  "${CFL3D_DIR_DIST}/umalloc_r.F"
  "${CFL3D_DIR_LIBS}/readkey.F"
  "${CFL3D_DIR_LIBS}/global0.F"
  "${CFL3D_DIR_LIBS}/cgnstools.F"
  "${CFL3D_DIR_DIST}/termn8.F"
  "${CFL3D_DIR_LIBS}/parser.F"
  "${CFL3D_DIR_LIBS}/outbuf.F"
  "${CFL3D_DIR_LIBS}/my_flush.F")

set(CFL3D_TOOLS_EXES
  "grid_perturb_cmplx|grid_perturb_cmplx.F"
  "grid_perturb|grid_perturb.F"
  "Get_FD|Get_FD.F"
  "moovmaker|moovmaker.F"
  "plot3dg_to_cgns|plot3dg_to_cgns.F"
  "XINTOUT_to_ovrlp|XINTOUT_to_ovrlp.F"
  "p3d_to_INGRID|p3d_to_INGRID.F"
  "INGRID_to_p3d|INGRID_to_p3d.F"
  "cfl3d_to_pegbc|cfl3d_to_pegbc.F"
  "everyother_xyz|everyother_xyz.F"
  "initialize_field|initialize_field.F"
  "p3d_to_cfl3drst|p3d_to_cfl3drst.F"
  "v6_restart_mod|v6_restart_mod.F"
  "v6inpdoubhalf|v6inpdoubhalf.F"
  "cgns_to_cfl3dinput|cgns_to_cfl3dinput.F"
  "cgns_readhist|cgns_readhist.F"
  "v6_ronnie_mod|v6_ronnie_mod.F90"
  "cfl3d_to_nmf|cfl3d_to_nmf.F"
  "cfl3dinp_to_FVBND|cfl3dinp_to_FVBND.F"
  "nmf_to_cfl3dinput|nmf_to_cfl3dinput.F"
  "gridswitchijk|gridswitchijk.F"
  "v6inpswitchijk|v6inpswitchijk.F")

# The 3 tools that need CGNS to compile/link (skipped when CGNS is OFF)
set(CFL3D_TOOLS_CGNS_ONLY plot3dg_to_cgns cgns_to_cfl3dinput cgns_readhist)
