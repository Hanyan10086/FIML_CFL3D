# -*- coding: utf-8 -*-
"""读 CFL3D 的输入网格，计算单元中心和单元面积（2D）/体积（3D）。

单元的编号顺序与 CFL3D 内部、与 fiml_beta.dat 完全一致：
  块按网格顺序排；块内 j 最快，然后 k，然后 i。
程序里所有数组都按 [i, k, j] 的下标存放（numpy 默认的 C 顺序），
这样 .ravel() 展平以后正好是 j 最快、k 其次、i 最慢。

支持两种网格文件（由 inp 里 NGRID 的符号决定，见 CFL3D setup.F）：
  PLOT3D 格式（NGRID < 0）  记录 1: 网格个数；记录 2: 每个网格的
      (idim, jdim, kdim)；之后每个网格一个记录: x, y, z，
      每个数组 i 最快、然后 j、然后 k（rp3d.F 第 92-95 行）
  CFL3D 格式（NGRID > 0）   每个网格两个记录: (jdim, kdim, idim)；
      x, y, z，每个数组 j 最快、然后 k、然后 i（rcfl.F 第 92-95 行）
精度（单/双）由记录长度自动判断。
"""

import numpy as np

from . import fortran_io


class Block(object):
    """一个网格（最细层）的节点坐标。x, y, z 的形状都是 (idim, kdim, jdim)。"""

    def __init__(self, igrid, nbl, x, y, z):
        self.igrid = igrid      # 第几个网格（从 1 数）
        self.nbl = nbl          # CFL3D 块号（最细层），写 fiml_beta.dat 时用
        self.x = x
        self.y = y
        self.z = z
        self.idim, self.kdim, self.jdim = x.shape

    @property
    def cell_shape(self):
        """单元数 (ic, kc, jc) = (idim-1, kdim-1, jdim-1)，与数组下标顺序相同"""
        return (self.idim - 1, self.kdim - 1, self.jdim - 1)

    @property
    def ncell(self):
        ic, kc, jc = self.cell_shape
        return ic * kc * jc

    def cell_centers(self):
        """单元中心 = 8 个角点的平均（与 CFL3D plot3t.F 第 203-216 行的
        算法相同）。返回 (ncell, 3) 的数组，三列是 x, y, z。"""
        def avg(a):
            return 0.125 * (a[:-1, :-1, :-1] + a[1:, :-1, :-1]
                            + a[:-1, 1:, :-1] + a[:-1, :-1, 1:]
                            + a[1:, 1:, :-1] + a[1:, :-1, 1:]
                            + a[:-1, 1:, 1:] + a[1:, 1:, 1:])
        return np.column_stack([avg(self.x).ravel(), avg(self.y).ravel(),
                                avg(self.z).ravel()])

    def cell_areas_xz(self):
        """2D 网格（x-z 平面）的单元面积，带符号，形状 (ncell,)。

        四边形面积 = 两条对角线叉积的一半：
          d1 = P(j+1,k+1) - P(j,k),  d2 = P(j,k+1) - P(j+1,k)
          A  = (d1x*d2z - d1z*d2x) / 2
        j 沿 +x、k 沿 +z 时面积为正。只用 i=1 那一层节点（2D 网格的两层
        节点 x、z 相同）。
        """
        x = self.x[0]                     # 形状 (kdim, jdim)，下标 [k, j]
        z = self.z[0]
        d1x = x[1:, 1:] - x[:-1, :-1]
        d1z = z[1:, 1:] - z[:-1, :-1]
        d2x = x[1:, :-1] - x[:-1, 1:]
        d2z = z[1:, :-1] - z[:-1, 1:]
        area = 0.5 * (d1x * d2z - d1z * d2x)          # 形状 (kc, jc)
        ic = self.idim - 1
        return np.tile(area.ravel(), ic)              # 2D 时 ic = 1

    def cell_volumes(self):
        """3D 单元体积，带符号，形状 (ncell,)。

        把六面体沿对角线 P000-P111 分成 6 个四面体再求和（四面体顶点是
        P000、P111 和绕这条对角线一圈的 6 个角点中相邻的两个）。
        这里 Pabc 的 a、b、c 分别是 i、k、j 方向的 0/1 偏移。
        """
        P = np.stack([self.x, self.y, self.z], axis=-1)   # (idim,kdim,jdim,3)

        def corner(a, b, c):
            return P[a:a + self.idim - 1, b:b + self.kdim - 1,
                     c:c + self.jdim - 1]

        p000 = corner(0, 0, 0)
        d = corner(1, 1, 1) - p000                       # 对角线向量
        ring = [corner(0, 0, 1), corner(0, 1, 1), corner(0, 1, 0),
                corner(1, 1, 0), corner(1, 0, 0), corner(1, 0, 1)]
        vol = np.zeros(p000.shape[:-1])
        for m in range(6):
            a = ring[m] - p000
            b = ring[(m + 1) % 6] - p000
            vol += np.einsum('...i,...i->...', np.cross(a, b), d)
        return (vol / 6.0).ravel()


class Grid(object):
    """一个算例的全部块（最细层），以及按统一单元顺序拼起来的单元数据：

      blocks    Block 列表（网格顺序）
      i2d       是否 2D（inp 里 I2D = 1）
      ncell     单元总数
      offsets   第 n 块的单元在拼接数组里是 offsets[n]:offsets[n+1]
      centers   (ncell, 3) 单元中心 x, y, z
      weights   (ncell,) 单元面积（2D）或体积（3D），恒为正
    """

    def __init__(self, blocks, i2d):
        self.blocks = list(blocks)
        self.i2d = bool(i2d)
        ncells = [b.ncell for b in self.blocks]
        self.offsets = np.concatenate([[0], np.cumsum(ncells)]).astype(int)
        self.ncell = int(self.offsets[-1])
        self.centers = np.vstack([b.cell_centers() for b in self.blocks])

        signed = []
        for b in self.blocks:
            w = b.cell_areas_xz() if self.i2d else b.cell_volumes()
            # 同一个块里所有单元的面积/体积应该同号；出现 0 或异号说明
            # 网格有退化或翻转的单元
            if not (np.all(w > 0) or np.all(w < 0)):
                raise ValueError('grid %d: %d cells have zero or flipped '
                                 'area/volume' % (b.igrid, min(
                                     np.sum(w <= 0), np.sum(w >= 0))))
            signed.append(w)
        self.weights = np.abs(np.concatenate(signed))

        if self.i2d:
            for b in self.blocks:
                if b.idim != 2:
                    raise ValueError('I2D = 1 but grid %d has idim = %d'
                                     % (b.igrid, b.idim))
                # 2D 网格两层节点的 x、z 应完全相同
                dev = max(np.abs(b.x[1] - b.x[0]).max(),
                          np.abs(b.z[1] - b.z[0]).max())
                if dev > 1e-8 * (1.0 + np.abs(b.x).max()):
                    raise ValueError('grid %d: the two i-planes differ in x/z '
                                     '(max %.3g), not a 2D grid'
                                     % (b.igrid, dev))

    def block_slice(self, n):
        """第 n 个块（从 0 数）的单元在拼接数组中的位置"""
        return slice(self.offsets[n], self.offsets[n + 1])

    def split(self, field):
        """把第一维长度为 ncell 的数组切成每块一个，形状 (ic, kc, jc, ...)"""
        field = np.asarray(field)
        if field.shape[0] != self.ncell:
            raise ValueError('field has %d values, grid has %d cells'
                             % (field.shape[0], self.ncell))
        return [field[self.block_slice(n)].reshape(b.cell_shape
                                                   + field.shape[1:])
                for n, b in enumerate(self.blocks)]

    @property
    def x(self):
        return self.centers[:, 0]

    @property
    def y(self):
        return self.centers[:, 1]

    @property
    def z(self):
        return self.centers[:, 2]

    def summary(self):
        out = ['%d block(s), %d cells in total, %s'
               % (len(self.blocks), self.ncell, '2D (x-z plane)' if self.i2d
                  else '3D')]
        for n, b in enumerate(self.blocks):
            ic, kc, jc = b.cell_shape
            out.append('  grid %d -> CFL3D block %d: nodes (I/J/K) = '
                       '(%d, %d, %d), cells (jc, kc, ic) = (%d, %d, %d)'
                       % (b.igrid, b.nbl, b.idim, b.jdim, b.kdim, jc, kc, ic))
        c = self.centers
        out.append('  cell centers: x in [%.4g, %.4g], y in [%.4g, %.4g], '
                   'z in [%.4g, %.4g]' % (c[:, 0].min(), c[:, 0].max(),
                                          c[:, 1].min(), c[:, 1].max(),
                                          c[:, 2].min(), c[:, 2].max()))
        out.append('  cell %s: min %.3e, max %.3e, sum %.6g'
                   % ('areas' if self.i2d else 'volumes', self.weights.min(),
                      self.weights.max(), self.weights.sum()))
        return '\n'.join(out)


def read_grid_file(path, fmt=None):
    """读网格文件，返回 [(x, y, z), ...]，每个数组形状 (idim, kdim, jdim)。

    fmt = 'plot3d'（inp 里 NGRID < 0）或 'cfl3d'（NGRID > 0）；
    None 时自动判断：PLOT3D 格式第一个记录是 1 个整数（4 字节），
    CFL3D 格式第一个记录是 3 个整数（12 字节）。
    """
    recs, e = fortran_io.read_records(path)
    if fmt is None:
        fmt = 'plot3d' if len(recs[0]) == 4 else 'cfl3d'
    out = []
    if fmt == 'plot3d':
        ngrid = int(fortran_io.ints(recs[0], e)[0])
        dims = fortran_io.ints(recs[1], e)
        if dims.size != 3 * ngrid or len(recs) < 2 + ngrid:
            raise ValueError('%s: not a multi-block 3D PLOT3D grid file '
                             'with %d grid(s)' % (path, ngrid))
        dims = dims.reshape(ngrid, 3)                   # (idim, jdim, kdim)
        for g in range(ngrid):
            idim, jdim, kdim = [int(v) for v in dims[g]]
            npt = idim * jdim * kdim
            rec = recs[2 + g]
            prec, _ = fortran_io.real_size(len(rec), 3, npt)
            if prec is None:
                raise ValueError('%s: grid %d record has %d bytes, which does '
                                 'not fit dims %s' % (path, g + 1, len(rec),
                                                      (idim, jdim, kdim)))
            a = fortran_io.reals(rec, 3 * npt, prec, e)
            # 文件里 i 最快 => 按 (3, kdim, jdim, idim) 排；再换成 [i, k, j]
            a = a.reshape(3, kdim, jdim, idim).transpose(0, 3, 1, 2)
            out.append((a[0].copy(), a[1].copy(), a[2].copy()))
    elif fmt == 'cfl3d':
        if len(recs) % 2 != 0:
            raise ValueError('%s: odd number of records for a CFL3D-format '
                             'grid file' % path)
        for g in range(len(recs) // 2):
            jdim, kdim, idim = [int(v) for v in
                                fortran_io.ints(recs[2 * g], e)]
            npt = idim * jdim * kdim
            rec = recs[2 * g + 1]
            prec, _ = fortran_io.real_size(len(rec), 3, npt,
                                           allow_iblank=False)
            if prec is None:
                raise ValueError('%s: grid %d record has %d bytes, which does '
                                 'not fit dims %s' % (path, g + 1, len(rec),
                                                      (idim, jdim, kdim)))
            # 文件里 j 最快、然后 k、然后 i => 直接就是 (3, idim, kdim, jdim)
            a = fortran_io.reals(rec, 3 * npt, prec, e)
            a = a.reshape(3, idim, kdim, jdim)
            out.append((a[0].copy(), a[1].copy(), a[2].copy()))
    else:
        raise ValueError('unknown grid format %r' % fmt)
    return out


def load_grid(path, fmt, block_numbers, dims, i2d):
    """读网格并检查它与 inp 一致，返回 Grid。

    block_numbers  每个网格最细层的 CFL3D 块号（Cfl3dInput.block_numbers()）
    dims           inp 里每个网格的 (idim, jdim, kdim)，用来核对
    i2d            inp 里的 I2D
    """
    arrays = read_grid_file(path, fmt)
    if len(arrays) != len(block_numbers):
        raise ValueError('%s has %d grid(s), the inp file says %d'
                         % (path, len(arrays), len(block_numbers)))
    blocks = []
    for g, (x, y, z) in enumerate(arrays):
        b = Block(g + 1, block_numbers[g], x, y, z)
        if (b.idim, b.jdim, b.kdim) != tuple(dims[g]):
            raise ValueError('grid %d in %s has dims (I/J/K) %s, the inp file '
                             'says %s' % (g + 1, path,
                                          (b.idim, b.jdim, b.kdim),
                                          tuple(dims[g])))
        blocks.append(b)
    return Grid(blocks, i2d)
