#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""试算第 4 步：把每个样本的 u 插值到 80 个观测点（得到 HX），并准备观测值 y。

观测点：x = 1..8 共 8 个站位，每站离当地壁面 DS 里的 10 个距离。
  H(x)：每个样本 plot3dq.bin 的第 17 个变量 u/U_inf，从单元中心线性插值到观测点
  y   ：LES 的平均 u（labels/orig），同样线性插值，再乘 --scale（归一化换算，1.026）

用法（在 FIML 目录下）：
  python3 tools/trial_observe.py --template <template 目录> --iter <iter1 目录> \
      --les <labels/orig 目录> [--baseline <baseline 目录>]

输出（在 --iter 目录里）：
  obs_points.csv   80 个观测点：编号、站位、离壁距离、x、z
  y.csv            观测值（LES x scale）
  HX.csv           80 行 x N 列，每列一个样本
  HX_baseline.csv  基线（beta = 1）在观测点的 u（给了 --baseline 时）
  profiles.png     8 个站位的 u 剖面：LES、6 个样本、基线
"""

import argparse
import glob
import os
import sys

FIML_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FIML_DIR)

import numpy as np                                         # noqa: E402
from scipy.interpolate import LinearNDInterpolator        # noqa: E402
from scipy.spatial import Delaunay                         # noqa: E402

from fiml.solution import Solution                         # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from trial_make_samples import load_grid                   # noqa: E402

STATIONS = [1, 2, 3, 4, 5, 6, 7, 8]
DS = [0.05, 0.15, 0.30, 0.45, 0.60, 0.80, 1.00, 1.25, 1.50, 2.00]
U_VAR = 17                     # plot3dq.bin 里 u/U_inf 的编号


def obs_points(grid):
    """80 个观测点的 (x, z)：壁面高度取网格最下面一条节点线（k = 1）"""
    b = grid.blocks[0]
    xw, zw = b.x[0, 0, :], b.z[0, 0, :]
    pts, info = [], []
    for xs in STATIONS:
        z0 = np.interp(xs, xw, zw)
        for d in DS:
            pts.append([xs, z0 + d])
            info.append((xs, d))
    return np.array(pts), info


def read_les(les_dir):
    def col(name):
        return np.loadtxt(os.path.join(les_dir, 'CBFS_13700_%s.txt' % name),
                          skiprows=1)
    # LES 的 y 是竖直方向，对应 CFL3D 的 z
    return col('x'), col('y'), col('um')


def main():
    ap = argparse.ArgumentParser(description='u at the observation points '
                                 'for every sample (HX) and the LES data (y).')
    ap.add_argument('--template', required=True, help='template directory')
    ap.add_argument('--iter', required=True,
                    help='iteration directory holding sample_1, sample_2, ...')
    ap.add_argument('--les', required=True,
                    help='directory with CBFS_13700_x.txt, _y.txt, _um.txt')
    ap.add_argument('--scale', type=float, default=1.026,
                    help='factor applied to the LES u (default 1.026)')
    ap.add_argument('--sigma', type=float, default=0.05,
                    help='observation error std, only for the misfit printout')
    ap.add_argument('--baseline', default=None,
                    help='baseline run directory (optional)')
    args = ap.parse_args()

    grid = load_grid(args.template)
    pts, info = obs_points(grid)
    nobs = len(pts)

    # 观测值 y
    lx, ly, lu = read_les(args.les)
    y = LinearNDInterpolator(np.column_stack([lx, ly]), lu)(pts) * args.scale
    if not np.all(np.isfinite(y)):
        raise SystemExit('some observation points are outside the LES data')

    # 每个样本的 H(x)。所有样本的单元中心相同，三角化只做一次
    dirs = sorted(glob.glob(os.path.join(args.iter, 'sample_*')),
                  key=lambda d: int(d.rsplit('_', 1)[1]))
    if not dirs:
        raise SystemExit('no sample_* directories in %s' % args.iter)
    tri = None
    cols = []
    for d in dirs:
        sol = Solution(d, two_d=True)
        sol.check_grid(grid)            # 单元数和顺序与网格一致
        if tri is None:
            tri = Delaunay(np.column_stack([sol.x, sol.z]))
        cols.append(LinearNDInterpolator(tri, sol.var(U_VAR))(pts))
    hx = np.column_stack(cols)
    hb = None
    if args.baseline:
        sol = Solution(args.baseline, two_d=True)
        sol.check_grid(grid)
        hb = LinearNDInterpolator(tri, sol.var(U_VAR))(pts)

    # 写文件
    out = args.iter
    with open(os.path.join(out, 'obs_points.csv'), 'w') as f:
        f.write('n,station_x,height,x,z\n')
        for n in range(nobs):
            f.write('%d,%g,%g,%.5f,%.5f\n' % (n + 1, info[n][0], info[n][1],
                                              pts[n, 0], pts[n, 1]))
    with open(os.path.join(out, 'y.csv'), 'w') as f:
        f.write('n,y\n')
        for n in range(nobs):
            f.write('%d,%.6f\n' % (n + 1, y[n]))
    names = [os.path.basename(d) for d in dirs]
    with open(os.path.join(out, 'HX.csv'), 'w') as f:
        f.write('n,' + ','.join(names) + '\n')
        for n in range(nobs):
            f.write('%d,' % (n + 1) + ','.join('%.6f' % v for v in hx[n])
                    + '\n')
    if hb is not None:
        with open(os.path.join(out, 'HX_baseline.csv'), 'w') as f:
            f.write('n,baseline\n')
            for n in range(nobs):
                f.write('%d,%.6f\n' % (n + 1, hb[n]))

    # 失配 J = mean(((y - Hx) / sigma)^2)
    print('%d observation points, %d samples' % (nobs, len(dirs)))
    print('misfit J = mean(((y - Hx)/%g)^2):' % args.sigma)
    for k, name in enumerate(names):
        print('  %-10s %8.3f' % (name, np.mean(((y - hx[:, k]) / args.sigma)
                                              ** 2)))
    print('  %-10s %8.3f' % ('mean Hx', np.mean(((y - hx.mean(axis=1))
                                                  / args.sigma) ** 2)))
    if hb is not None:
        print('  %-10s %8.3f' % ('baseline', np.mean(((y - hb) / args.sigma)
                                                    ** 2)))
    print('wrote obs_points.csv, y.csv, HX.csv%s in %s'
          % (', HX_baseline.csv' if hb is not None else '', out))

    # 剖面图
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        return 0
    fig, axes = plt.subplots(1, len(STATIONS), figsize=(16, 4.5), sharey=True)
    for i, ax in enumerate(axes):
        s = slice(10 * i, 10 * i + 10)
        h = np.array(DS)
        for k in range(hx.shape[1]):
            ax.plot(hx[s, k], h, '-', color='0.6', lw=0.8,
                    label='samples' if k == 0 else None)
        if hb is not None:
            ax.plot(hb[s], h, 'b-', lw=1.5, label='baseline')
        ax.plot(y[s], h, 'ro', ms=4, label='LES x %.3f' % args.scale)
        ax.set_title('x = %g' % STATIONS[i])
        ax.set_xlabel('u')
        ax.grid(alpha=0.3)
    axes[0].set_ylabel('height above the wall')
    axes[0].legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(os.path.join(out, 'profiles.png'), dpi=110)
    print('saved %s' % os.path.join(out, 'profiles.png'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
