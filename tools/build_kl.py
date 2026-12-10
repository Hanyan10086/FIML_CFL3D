#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按 case.yaml 的 prior 一段计算 beta 先验的 KL 模态，存盘并出图。

只需算一次：之后生成先验样本、每一轮分析都读这个文件。
改了 prior 的参数（或换了网格）要重新算。

用法（在 FIML 目录下）：
  python3 tools/build_kl.py cases/CBFS/case.yaml
  python3 tools/build_kl.py cases/CBFS/case.yaml --out runs/CBFS --plot-box -2 9 0 3.5

输出（--out 目录，默认 runs/<case>）：
  kl_modes.npz   模态（每个单元的 sqrt(lambda) * phi）、特征值、方差占比、参数
  kl_modes.png   先验标准差 s(x)、前几个模态、方差占比曲线、两个先验样本
"""

import argparse
import os
import sys

FIML_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FIML_DIR)

import numpy as np                                         # noqa: E402

from fiml import kl                                        # noqa: E402
from fiml.case import Case, CaseError                      # noqa: E402
from fiml.cfl3d_inp import InpError                        # noqa: E402


def main():
    ap = argparse.ArgumentParser(description='Compute the KL modes of the '
                                 'beta prior (prior section of case.yaml).')
    ap.add_argument('case_yaml', help='case file, e.g. cases/CBFS/case.yaml')
    ap.add_argument('--out', default=None,
                    help='output directory (default runs/<case>)')
    ap.add_argument('--nplot', type=int, default=4,
                    help='number of modes to plot (default 4)')
    ap.add_argument('--plot-box', type=float, nargs=4, default=None,
                    metavar=('XMIN', 'XMAX', 'ZMIN', 'ZMAX'),
                    help='region shown in the figure (default: prior region '
                    'plus a margin)')
    args = ap.parse_args()

    case = Case(args.case_yaml)
    cfg = kl.read_config(case)
    grid = case.grid
    print(grid.summary())
    print()
    out = os.path.abspath(args.out or os.path.join(FIML_DIR, 'runs',
                                                   case.name))
    if not os.path.isdir(out):
        os.makedirs(out)

    modes = kl.compute(grid, cfg)
    print(modes.summary())
    path = os.path.join(out, kl.KL_FILE)
    kl.save(path, modes, grid)
    print('saved %s' % path)
    plot(grid, modes, out, args.nplot, args.plot_box)
    return 0


def plot(grid, modes, out, nplot, box):
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        print('(matplotlib not available, no figure)')
        return
    from fiml import plotting
    if box is None:
        x0, x1, z0, z1 = modes.config['region']
        zmin, zmax = grid.z.min(), grid.z.max()
        box = (x0 - 1.0, x1 + 1.0, max(z0, zmin) - 0.1, min(z1, zmax) + 0.3)
    nplot = min(nplot, modes.nmodes)
    panels = 1 + nplot + 1 + 2           # s(x)、模态、方差占比、两个样本
    nrow = (panels + 1) // 2
    fig, axes = plt.subplots(nrow, 2, figsize=(13, 3.2 * nrow))
    axes = axes.ravel()
    plotting.field(axes[0], grid, modes.sigma, 'prior std of log(beta), s(x)',
                   cmap='viridis', box=box)
    for m in range(nplot):
        f = modes.modes[:, m]
        lo, hi = plotting.symmetric_limits(f)
        plotting.field(axes[1 + m], grid, f, 'mode %d: sqrt(lambda) * phi '
                       '(lambda = %.3g)' % (m + 1, modes.eigvals[m]),
                       cmap='RdBu_r', vmin=lo, vmax=hi, box=box)
    ax = axes[1 + nplot]
    n = np.arange(1, modes.nmodes + 1)
    ax.plot(n, modes.coverage, color='#2a6fdb', lw=2)
    ax.set_xlabel('number of modes')
    ax.set_ylabel('fraction of the prior variance')
    ax.set_ylim(0, 1)
    ax.grid(alpha=0.3)
    ax.set_title('variance kept by the first n modes')
    rng = np.random.RandomState(0)
    lim = 3.0 * modes.config['sigma']
    for s in range(2):
        lb = modes.log_beta(rng.normal(size=modes.nmodes))
        plotting.field(axes[2 + nplot + s], grid, lb,
                       'log(beta), prior sample %d (seed 0)' % (s + 1),
                       cmap='RdBu_r', vmin=-lim, vmax=lim, box=box)
    for ax in axes[panels:]:
        ax.set_visible(False)
    fig.tight_layout()
    path = os.path.join(out, 'kl_modes.png')
    fig.savefig(path, dpi=110)
    print('saved %s' % path)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (CaseError, InpError, kl.PriorError) as err:
        print('ERROR: %s' % err)
        sys.exit(2)
