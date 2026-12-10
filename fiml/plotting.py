# -*- coding: utf-8 -*-
"""画 2D 场的小工具（测试脚本和以后看反演结果都用）。

调用前先在脚本里设好 matplotlib 后端，例如
    import matplotlib; matplotlib.use('Agg')
这样在没有图形界面的虚拟机上也能存图。
"""

import numpy as np


def triangles(grid):
    """2D 网格：按结构网格的连接关系把相邻 4 个单元中心连成 2 个三角形。

    不用 Delaunay 三角化，是因为 Delaunay 会把台阶这类凹进去的壁面两侧
    的点连起来，画出不存在的流场。返回 (ntri, 3) 的单元编号数组。
    """
    if not grid.i2d:
        raise ValueError('triangles() is only for 2D grids')
    tris = []
    for n, b in enumerate(grid.blocks):
        ic, kc, jc = b.cell_shape
        idx = np.arange(grid.offsets[n], grid.offsets[n + 1]).reshape(kc, jc)
        p00 = idx[:-1, :-1].ravel()        # (j, k)
        p10 = idx[:-1, 1:].ravel()         # (j+1, k)
        p11 = idx[1:, 1:].ravel()          # (j+1, k+1)
        p01 = idx[1:, :-1].ravel()         # (j, k+1)
        tris.append(np.column_stack([p00, p10, p11]))
        tris.append(np.column_stack([p00, p11, p01]))
    return np.vstack(tris)


def field(ax, grid, values, title='', cmap='viridis', vmin=None, vmax=None,
          box=None, label=''):
    """在 ax 上画一个单元场（长度 grid.ncell），返回 colorbar。
    box = (xmin, xmax, zmin, zmax) 时只显示这个范围。"""
    import matplotlib.tri as mtri
    tri = mtri.Triangulation(grid.x, grid.z, triangles(grid))
    pc = ax.tripcolor(tri, values, shading='gouraud', cmap=cmap, vmin=vmin,
                      vmax=vmax)
    if box is not None:
        ax.set_xlim(box[0], box[1])
        ax.set_ylim(box[2], box[3])
    ax.set_title(title)
    ax.set_xlabel('x')
    ax.set_ylabel('z')
    cb = ax.figure.colorbar(pc, ax=ax)
    if label:
        cb.set_label(label)
    return cb


def symmetric_limits(values, floor=1e-12):
    """以 0 为中心的色标范围（画差值场用）"""
    a = max(np.abs(values).max(), floor)
    return -a, a
