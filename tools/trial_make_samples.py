#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""试算用：由状态向量 W 生成每个样本的 fiml_beta.dat（CBFS 手动 EnKF-MDA 试算）。

参数化（与对话里约定的试算设置一致）：
    beta(x) = exp( sum_m  W[m, s] * phi_m(x) )
    phi_m(x) = SIGMA * exp( -|x - c_m|^2 / (2 L^2) )
10 个模态 phi_m 是放在分离区的高斯包（KL 模态做好之前的替代品），
每个样本 s 的状态向量就是 W 的第 s 列（10 个数）。

两种用法：
  1) 第 1 步，抽先验：不给 --w，脚本抽 10 x N 个标准正态数作为 W，
     存成 <out>/W.csv，再生成每个样本的 beta
       python3 tools/trial_make_samples.py --template <template 目录> --out <prior 目录>
  2) 以后各轮：给 --w，用你算好的 W（例如分析步得到的 W_a）生成 beta
       python3 tools/trial_make_samples.py --template <template 目录> --out <目录> --w W_a.csv

输出（都在 --out 目录里）：
  W.csv              状态向量，10 行（模态）x N 列（样本）
  sample_<s>/fiml_beta.dat
  beta_minmax.txt    每个样本 beta 的 min/max，第 3 步和 cfl3d.out 对照用
  modes.txt          10 个模态的中心、宽度、幅值（记录用）
  samples.png        各样本的 log(beta) 图（有 matplotlib 时）
"""

import argparse
import os
import sys

FIML_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FIML_DIR)

import numpy as np                                         # noqa: E402

from fiml import beta_io                                   # noqa: E402
from fiml import grid as gridmod                           # noqa: E402
from fiml.cfl3d_inp import Cfl3dInput                      # noqa: E402

# ---- 试算设置 ------------------------------------------------------------
# 10 个模态的中心 (x, z)：2 行 x 5 列，离当地壁面 0.2 和 0.8（按 CBFS 网格
# 的壁面算好的，第 6-10 号比 1-5 号高 0.6）
CENTERS = np.array([
    [0.5, 1.169], [1.5, 0.910], [2.5, 0.358], [3.5, 0.200], [4.5, 0.200],
    [0.5, 1.769], [1.5, 1.510], [2.5, 0.958], [3.5, 0.800], [4.5, 0.800]])
SIGMA = 0.4      # 模态幅值：包中心处 log(beta) 的标准差
LENGTH = 0.4     # 模态宽度 L


def load_grid(template_dir):
    """读模板目录里的 inp 和网格，返回 grid.Grid（单元中心按统一顺序）"""
    inps = [f for f in os.listdir(template_dir) if f.endswith('.inp')]
    if len(inps) != 1:
        raise SystemExit('need exactly one .inp file in %s, found %s'
                         % (template_dir, inps))
    inp = Cfl3dInput(os.path.join(template_dir, inps[0]))
    return gridmod.load_grid(os.path.join(template_dir, inp.files['grid']),
                             'plot3d' if inp.ngrid < 0 else 'cfl3d',
                             inp.block_numbers(), inp.dims, inp.i2d == 1)


def modes(grid):
    """模态矩阵 Phi，形状 (ncell, 10)：第 m 列是 phi_m 在每个单元中心的值"""
    phi = np.empty((grid.ncell, len(CENTERS)))
    for m, (xc, zc) in enumerate(CENTERS):
        r2 = (grid.x - xc) ** 2 + (grid.z - zc) ** 2
        phi[:, m] = SIGMA * np.exp(-0.5 * r2 / LENGTH ** 2)
    return phi


def read_w(path):
    """读 W.csv：第一行是表头，第一列是模态号，其余每列一个样本"""
    rows = []
    with open(path) as f:
        f.readline()
        for line in f:
            if line.strip():
                rows.append([float(v) for v in line.split(',')[1:]])
    return np.array(rows)


def write_w(path, w):
    ns = w.shape[1]
    with open(path, 'w') as f:
        f.write('mode,' + ','.join('sample_%d' % (s + 1) for s in range(ns))
                + '\n')
        for m in range(w.shape[0]):
            f.write('%d,' % (m + 1) + ','.join('%.6f' % v for v in w[m])
                    + '\n')


def main():
    ap = argparse.ArgumentParser(description='Make fiml_beta.dat for each '
                                 'sample from the state vectors W.')
    ap.add_argument('--template', required=True,
                    help='template directory (inp and grid)')
    ap.add_argument('--out', required=True, help='output directory')
    ap.add_argument('--w', default=None,
                    help='W.csv to use; without it a prior W is drawn')
    ap.add_argument('--nsamples', type=int, default=6,
                    help='number of samples when drawing the prior (6)')
    ap.add_argument('--seed', type=int, default=2026,
                    help='random seed when drawing the prior (2026)')
    args = ap.parse_args()

    # 1. 网格：41472 个单元中心，顺序 j 最快、然后 k
    grid = load_grid(args.template)
    print(grid.summary())

    # 2. 状态向量 W
    if args.w:
        w = read_w(args.w)
        print('W read from %s: %d modes x %d samples'
              % (args.w, w.shape[0], w.shape[1]))
    else:
        # 取到 6 位小数，和 W.csv 里存的完全一致（以后用 --w 读回能复现）
        w = np.round(np.random.RandomState(args.seed).normal(
            size=(len(CENTERS), args.nsamples)), 6)
        print('prior W drawn with seed %d: %d modes x %d samples'
              % (args.seed, w.shape[0], w.shape[1]))
    if w.shape[0] != len(CENTERS):
        raise SystemExit('W has %d rows, the parametrisation has %d modes'
                         % (w.shape[0], len(CENTERS)))
    if not os.path.isdir(args.out):
        os.makedirs(args.out)
    write_w(os.path.join(args.out, 'W.csv'), w)

    # 3. beta = exp(Phi W)，每列一个样本
    phi = modes(grid)
    beta = np.exp(phi.dot(w))

    # 4. 每个样本写一个 fiml_beta.dat，并记下 min/max
    far = (grid.x < -2.0) | (grid.x > 8.0)
    lines = ['sample  beta_min  beta_max  max|beta-1| far from the modes']
    for s in range(w.shape[1]):
        d = os.path.join(args.out, 'sample_%d' % (s + 1))
        if not os.path.isdir(d):
            os.makedirs(d)
        st = beta_io.write_beta(os.path.join(d, beta_io.BETA_FILE), grid,
                                beta[:, s])
        dev = np.abs(beta[far, s] - 1.0).max()
        lines.append('%6d  %8.5f  %8.5f  %.1e'
                     % (s + 1, st['bmin'], st['bmax'], dev))
    text = '\n'.join(lines)
    print(text)
    with open(os.path.join(args.out, 'beta_minmax.txt'), 'w') as f:
        f.write(text + '\n')
    with open(os.path.join(args.out, 'modes.txt'), 'w') as f:
        f.write('phi_m(x) = %g * exp(-|x - c_m|^2 / (2 * %g^2))\n'
                % (SIGMA, LENGTH))
        for m, (xc, zc) in enumerate(CENTERS):
            f.write('mode %2d: x_c = %.3f, z_c = %.3f\n' % (m + 1, xc, zc))

    # 5. 画图（只看分离区附近）
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        from fiml import plotting
    except ImportError:
        print('(matplotlib not available, no figure)')
        return 0
    ns = w.shape[1]
    nrow = (ns + 1) // 2
    fig, axes = plt.subplots(nrow, 2, figsize=(13, 3 * nrow), squeeze=False)
    for s, ax in enumerate(axes.ravel()):
        if s >= ns:
            ax.axis('off')
            continue
        plotting.field(ax, grid, np.log(beta[:, s]),
                       'sample %d: log(beta)' % (s + 1), cmap='RdBu_r',
                       vmin=-1.5, vmax=1.5, box=(-1, 9, 0, 3))
        ax.plot(CENTERS[:, 0], CENTERS[:, 1], 'k+')
        ax.set_aspect('equal')
    fig.tight_layout()
    path = os.path.join(args.out, 'samples.png')
    fig.savefig(path, dpi=110)
    print('saved %s' % path)
    return 0


if __name__ == '__main__':
    sys.exit(main())
