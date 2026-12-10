# -*- coding: utf-8 -*-
"""读 CFL3D 写出的 PLOT3D 文件（plot3dg.bin 和 plot3dq.bin）。

inp 的 PLOT3D OUTPUT 里 IPTYPE = 2 时（CBFS 和驼峰的 inp 都是这样），
CFL3D 调用 plot3t.F 写这两个文件，都是单精度：
  plot3dg.bin  单元中心坐标（不是网格节点！plot3t.F 第 203-216 行用 8 个
               角点平均得到）。2D 时只有 x、z 两个坐标（第 548-557 行），
               后面跟 iblank 整数数组。
  plot3dq.bin  “函数文件”：每个单元 ifunct 个变量（关键字 ifunct 31 就是
               31 个），变量的编号见 plot3t.F 的 "Modify Here" 一段，
               例如 17 = u/U_inf，18 = w/U_inf（IALPH = 0 时）。
两个文件的头都是：记录 1 = 块数；记录 2 = 每块的维数
  （网格文件 2D: jw kw；3D: iw jw kw；函数文件再多一个变量个数）；
之后每块一个数据记录，数组 i 最快、然后 j、然后 k（PLOT3D 的约定）。

本模块把它们统一换成 CFL3D 内部的单元顺序（j 最快、k、i），所以读出的
每个变量都和 grid.Grid 的单元、和 fiml_beta.dat 的值一一对应。
"""

import os

import numpy as np

from . import fortran_io


def _to_cfl3d_order(a, nvar, iw, jw, kw):
    """把 PLOT3D 顺序（i 最快、j、k）的 nvar 个数组换成 (nvar, ncell)，
    每行按 j 最快、k、i 排列"""
    return a.reshape(nvar, kw, jw, iw).transpose(0, 3, 1, 2).reshape(nvar, -1)


def read_plot3d_grid(path, two_d):
    """读 PLOT3D 坐标文件（CFL3D 输出的 plot3dg.bin）。

    two_d = True 时按 2D 文件读（每块只有 x、z）。返回列表，每块一个 dict：
      dims (iw, jw, kw)；x, y, z（2D 时 y 为 None）；iblank（没有时为 None）
    每个数组都是一维，按 CFL3D 单元顺序。
    """
    recs, e = fortran_io.read_records(path)
    nblk = int(fortran_io.ints(recs[0], e)[0])
    nd = 2 if two_d else 3
    dims = fortran_io.ints(recs[1], e)
    if dims.size != nd * nblk or len(recs) != 2 + nblk:
        raise ValueError('%s: not a %s PLOT3D grid file with %d block(s)'
                         % (path, '2D' if two_d else '3D', nblk))
    dims = dims.reshape(nblk, nd)
    blocks = []
    for n in range(nblk):
        if two_d:
            iw = 1
            jw, kw = [int(v) for v in dims[n]]
        else:
            iw, jw, kw = [int(v) for v in dims[n]]
        npt = iw * jw * kw
        rec = recs[2 + n]
        prec, has_ib = fortran_io.real_size(len(rec), nd, npt)
        if prec is None:
            raise ValueError('%s: block %d record has %d bytes, which does not '
                             'fit dims %s' % (path, n + 1, len(rec),
                                              (iw, jw, kw)))
        a = _to_cfl3d_order(fortran_io.reals(rec, nd * npt, prec, e), nd,
                            iw, jw, kw)
        ib = None
        if has_ib:
            ib = np.frombuffer(rec, dtype=e + 'i4', count=npt,
                               offset=nd * npt * prec)
            ib = _to_cfl3d_order(ib, 1, iw, jw, kw)[0]
        if two_d:
            blocks.append({'dims': (iw, jw, kw), 'x': a[0], 'y': None,
                           'z': a[1], 'iblank': ib})
        else:
            blocks.append({'dims': (iw, jw, kw), 'x': a[0], 'y': a[1],
                           'z': a[2], 'iblank': ib})
    return blocks


def read_plot3d_q(path):
    """读 PLOT3D 函数文件或 q 文件（CFL3D 输出的 plot3dq.bin）。

    两种文件靠记录个数区分：
      函数文件（ifunct > 0）  记录数 = 2 + 块数
      q 文件                  每块前多一个 (mach, alpha, re, time) 记录，
                              记录数 = 2 + 2*块数
    返回列表，每块一个 dict：dims (iw, jw, kw)；data，形状 (nvar, ncell)，
    按 CFL3D 单元顺序；第 m 个变量（从 1 数）是 data[m-1]。
    """
    recs, e = fortran_io.read_records(path)
    nblk = int(fortran_io.ints(recs[0], e)[0])
    dims = fortran_io.ints(recs[1], e)
    per = dims.size // nblk
    if dims.size != per * nblk:
        raise ValueError('%s: bad dimension record' % path)
    if len(recs) == 2 + nblk:
        is_q = False                    # 函数文件：维数里含变量个数
        if per not in (3, 4):
            raise ValueError('%s: bad dimension record of a function file'
                             % path)
    elif len(recs) == 2 + 2 * nblk:
        is_q = True                     # q 文件：变量个数由数据长度推出
        if per not in (2, 3):
            raise ValueError('%s: bad dimension record of a q file' % path)
    else:
        raise ValueError('%s: unexpected number of records (%d) for %d '
                         'block(s)' % (path, len(recs), nblk))
    dims = dims.reshape(nblk, per)
    blocks = []
    for n in range(nblk):
        d = [int(v) for v in dims[n]]
        if is_q:
            if per == 2:
                iw, jw, kw = 1, d[0], d[1]
            else:
                iw, jw, kw = d
            rec = recs[3 + 2 * n]
            npt = iw * jw * kw
            nvar = None
            for prec in (4, 8):
                for nv in (4, 5):
                    if len(rec) == nv * npt * prec:
                        nvar, use_prec = nv, prec
            if nvar is None:
                raise ValueError('%s: q record of block %d does not fit dims'
                                 % (path, n + 1))
            prec = use_prec
        else:
            if per == 3:
                iw, jw, kw, nvar = 1, d[0], d[1], d[2]
            else:
                iw, jw, kw, nvar = d
            rec = recs[2 + n]
            npt = iw * jw * kw
            prec, _ = fortran_io.real_size(len(rec), nvar, npt,
                                           allow_iblank=False)
            if prec is None:
                raise ValueError('%s: block %d record has %d bytes, which '
                                 'does not fit dims %s with %d variables'
                                 % (path, n + 1, len(rec), (iw, jw, kw),
                                    nvar))
        a = fortran_io.reals(rec, nvar * npt, prec, e)
        blocks.append({'dims': (iw, jw, kw),
                       'data': _to_cfl3d_order(a, nvar, iw, jw, kw)})
    return blocks


class Solution(object):
    """一次 CFL3D 运行的输出：单元中心坐标和函数文件里的变量。

      x, z（以及 3D 时的 y）  单元中心坐标，一维，CFL3D 单元顺序
      data                    (nvar, ncell)
      var(m)                  第 m 个变量（从 1 数，编号同 plot3t.F）
    """

    def __init__(self, run_dir, plt3dg='plot3dg.bin', plt3dq='plot3dq.bin',
                 two_d=True):
        self.run_dir = run_dir
        gb = read_plot3d_grid(os.path.join(run_dir, plt3dg), two_d)
        qb = read_plot3d_q(os.path.join(run_dir, plt3dq))
        if len(gb) != len(qb):
            raise ValueError('%s: %d blocks in %s but %d in %s'
                             % (run_dir, len(gb), plt3dg, len(qb), plt3dq))
        for n in range(len(gb)):
            if gb[n]['dims'] != qb[n]['dims']:
                raise ValueError('%s: block %d dims differ between %s %s and '
                                 '%s %s' % (run_dir, n + 1, plt3dg,
                                            gb[n]['dims'], plt3dq,
                                            qb[n]['dims']))
        nvars = set(b['data'].shape[0] for b in qb)
        if len(nvars) != 1:
            raise ValueError('%s: blocks have different numbers of variables'
                             % run_dir)
        self.dims = [b['dims'] for b in gb]
        self.ncells = [b['data'].shape[1] for b in qb]
        self.x = np.concatenate([b['x'] for b in gb])
        self.z = np.concatenate([b['z'] for b in gb])
        self.y = None if two_d else np.concatenate([b['y'] for b in gb])
        self.data = np.hstack([b['data'] for b in qb])
        self.nvar = self.data.shape[0]
        self.ncell = self.data.shape[1]

    def var(self, m):
        """第 m 个变量（从 1 数），一维数组"""
        if not 1 <= m <= self.nvar:
            raise ValueError('variable %d asked, the file has %d'
                             % (m, self.nvar))
        return self.data[m - 1]

    def check_grid(self, grid, rtol=1e-5):
        """核对输出与 grid（grid.Grid）是同一套单元、同样的顺序：
        单元数相同，单元中心坐标在单精度误差内一致。"""
        if self.ncell != grid.ncell:
            raise ValueError('the output has %d cells but the grid has %d '
                             '(PLOT3D OUTPUT must write every grid whole, '
                             'in grid order)' % (self.ncell, grid.ncell))
        scale = max(np.ptp(grid.x), np.ptp(grid.z))
        dev = max(np.abs(self.x - grid.x).max(), np.abs(self.z - grid.z).max())
        if dev > rtol * scale:
            raise ValueError('cell centers in the output differ from the grid '
                             'by up to %.3g (cell order mismatch?)' % dev)
        return dev
