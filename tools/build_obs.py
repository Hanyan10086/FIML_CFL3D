#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按 case.yaml 的 observations 一段建观测：观测点、y、sigma、H，存盘并出图。

只需建一次：之后每一轮都用同一个 obs.npz 算 H(x)。
给了 --check 时，再把这些已经算完的运行目录（比如基线）插值到观测点，
打印失配 J = mean(((y - Hx) / sigma)^2)，并画进剖面图。

用法（在 FIML 目录下）：
  python3 tools/build_obs.py cases/CBFS/case.yaml
  python3 tools/build_obs.py cases/CBFS/case.yaml --check /path/to/baseline

输出（--out 目录，默认 runs/<case>）：
  obs.npz          观测点、y、sigma、H（稀疏矩阵）、参数
  obs_points.csv   观测点表：x、z、y、sigma、编号、说明（前两列可直接当
                   observations.points_file 用）
  obs.png          观测点位置；按站位给观测点时还有各站的剖面
"""

import argparse
import os
import sys

FIML_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FIML_DIR)

import numpy as np                                         # noqa: E402

from fiml import obs                                       # noqa: E402
from fiml.case import Case, CaseError                      # noqa: E402
from fiml.cfl3d_inp import InpError                        # noqa: E402


def main():
    ap = argparse.ArgumentParser(description='Build the observations '
                                 '(observations section of case.yaml).')
    ap.add_argument('case_yaml', help='case file, e.g. cases/CBFS/case.yaml')
    ap.add_argument('--out', default=None,
                    help='output directory (default runs/<case>)')
    ap.add_argument('--check', nargs='+', default=[], metavar='RUN_DIR',
                    help='finished run directories (with plot3dg.bin and '
                    'plot3dq.bin) to compare with the observations')
    ap.add_argument('--plot-box', type=float, nargs=4, default=None,
                    metavar=('XMIN', 'XMAX', 'ZMIN', 'ZMAX'),
                    help='region shown in the figure')
    args = ap.parse_args()

    case = Case(args.case_yaml)
    ob = obs.build(case)
    print(ob.summary())
    out = os.path.abspath(args.out or os.path.join(FIML_DIR, 'runs',
                                                   case.name))
    if not os.path.isdir(out):
        os.makedirs(out)
    path = os.path.join(out, obs.OBS_FILE)
    obs.save(path, ob)
    obs.write_csv(os.path.join(out, 'obs_points.csv'), ob)
    print('saved %s and obs_points.csv' % path)

    checks = []
    for d in args.check:
        hx = ob.model_values(case, d)
        checks.append((os.path.basename(os.path.normpath(d)), hx))
        print('%s: misfit J = %.4f' % (d, ob.misfit(hx)[0]))
    plot(case, ob, checks, out, args.plot_box)
    return 0


def plot(case, ob, checks, out, box):
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        print('(matplotlib not available, no figure)')
        return
    grid = case.grid
    xw, zw = obs.wall_line(grid)
    p = ob.points
    if box is None:
        box = (p[:, 0].min() - 1.5, p[:, 0].max() + 1.5,
               min(zw.min(), p[:, 1].min()) - 0.1, p[:, 1].max() + 0.5)
    stations = ob.config.get('stations')
    nrow = 2 if stations else 1
    fig, axes = plt.subplots(nrow, 1, figsize=(12, 4.2 * nrow), squeeze=False)
    ax = axes[0, 0]
    ax.plot(xw, zw, color='#444444', lw=1.2, label='lower wall (k = 1)')
    ax.plot(p[:, 0], p[:, 1], 'o', ms=4, color='#2a6fdb',
            label='observation points (%d)' % ob.nobs)
    ax.set_xlim(box[0], box[1])
    ax.set_ylim(box[2], box[3])
    ax.set_aspect('equal')
    ax.set_xlabel('x')
    ax.set_ylabel('z')
    ax.set_title('observation points')
    ax.legend(loc='upper right')

    if stations:
        # 各站剖面：横坐标 x_station + scale * (值)，纵坐标 z
        ax = axes[1, 0]
        nh = len(ob.config['heights'])
        width = np.diff(sorted(stations)).min() if len(stations) > 1 else 1.0
        scale = 0.8 * width / max(np.abs(ob.y).max(), 1e-12)
        colors = ['#e0702b', '#2a9d5c', '#8a4fd1', '#c23b3b']
        ax.plot(xw, zw, color='#444444', lw=1.2)
        for s, xs in enumerate(stations):
            sl = slice(s * nh, (s + 1) * nh)
            z = p[sl, 1]
            ax.axvline(xs, color='#bbbbbb', lw=0.6)
            ax.plot(xs + scale * ob.y[sl], z, 'o', ms=4, color='black',
                    label='reference y' if s == 0 else None)
            for c, (name, hx) in enumerate(checks[:len(colors)]):
                ax.plot(xs + scale * hx[sl], z, '-', lw=1.6,
                        color=colors[c], label=name if s == 0 else None)
        ax.set_xlim(box[0], box[1])
        ax.set_ylim(box[2], box[3])
        ax.set_xlabel('x_station + %.3g * %s' % (scale, ob.variable))
        ax.set_ylabel('z')
        ax.set_title('%s at the observation points (black: reference x '
                     'scale; lines: runs given with --check)' % ob.variable)
        ax.legend(loc='upper right')
    fig.tight_layout()
    path = os.path.join(out, 'obs.png')
    fig.savefig(path, dpi=110)
    print('saved %s' % path)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (CaseError, InpError, obs.ObsError) as err:
        print('ERROR: %s' % err)
        sys.exit(2)
