#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""试算第 5 步：EnKF-MDA 的一次分析（更新）。公式与 DAFI inverse.py 第 255-289 行
EnKF_MDA.analysis 相同：

  Xp   = W  - mean(W)            状态偏差         (nmode x N)
  Hp   = HX - mean(HX)           观测空间的偏差   (nobs  x N)
  PH^T = Xp Hp^T / (N-1)                          (nmode x nobs)
  HPH^T= Hp Hp^T / (N-1)                          (nobs  x nobs)
  K    = PH^T (HPH^T + alpha R)^-1                (nmode x nobs)
  y_j  = y + sqrt(alpha) * eps_j,  eps_j ~ N(0, R)  每个样本一组扰动
  W_a  = W + K (Y - HX)

用法（在 FIML 目录下）：
  python3 tools/trial_enkf_mda.py --w <prior/W.csv> --hx <iter1/HX.csv> \
      --y <iter1/y.csv> --out <iter1 目录> [--sigma 0.05] [--alpha 4] [--seed 1]

输出（在 --out 目录里）：
  W_a.csv          更新后的状态向量，格式与 W.csv 相同（下一轮用它生成 beta）
  K.csv            卡尔曼增益
  y_perturbed.csv  每个样本用的扰动观测
  analysis.npz     全部中间量（Xp, Hp, PHT, HPHT, K, eps, dW ...），供核对
"""

import argparse
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from trial_make_samples import read_w, write_w             # noqa: E402


def read_table(path):
    """读 CSV：第一行表头，第一列编号，其余列是数"""
    rows = []
    with open(path) as f:
        f.readline()
        for line in f:
            if line.strip():
                rows.append([float(v) for v in line.split(',')[1:]])
    return np.array(rows)


def write_table(path, a, head):
    with open(path, 'w') as f:
        f.write(head + '\n')
        for n in range(a.shape[0]):
            f.write('%d,' % (n + 1) + ','.join('%.8g' % v for v in a[n])
                    + '\n')


def main():
    ap = argparse.ArgumentParser(description='One EnKF-MDA analysis step.')
    ap.add_argument('--w', required=True, help='W.csv of this iteration')
    ap.add_argument('--hx', required=True, help='HX.csv of this iteration')
    ap.add_argument('--y', required=True, help='y.csv (observations)')
    ap.add_argument('--out', required=True, help='output directory')
    ap.add_argument('--sigma', type=float, default=0.05,
                    help='observation error std (default 0.05)')
    ap.add_argument('--alpha', type=float, default=4.0,
                    help='MDA inflation = number of MDA steps (default 4)')
    ap.add_argument('--seed', type=int, default=1,
                    help='seed of the observation perturbations (default 1)')
    args = ap.parse_args()

    w = read_w(args.w)                       # (nmode, N)
    hx = read_table(args.hx)                 # (nobs, N)
    y = read_table(args.y)[:, 0]             # (nobs,)
    nmode, ns = w.shape
    nobs = len(y)
    if hx.shape != (nobs, ns):
        raise SystemExit('HX is %s, expected (%d, %d)' % (hx.shape, nobs, ns))
    r = args.sigma ** 2 * np.eye(nobs)       # R = sigma^2 I
    a = args.alpha
    print('%d modes, %d observations, %d samples; sigma = %g, alpha = %g'
          % (nmode, nobs, ns, args.sigma, a))

    # 1-2. 均值和偏差
    xp = w - w.mean(axis=1, keepdims=True)
    hp = hx - hx.mean(axis=1, keepdims=True)
    # 3. 协方差
    pht = xp.dot(hp.T) / (ns - 1.0)
    hpht = hp.dot(hp.T) / (ns - 1.0)
    # 4. 卡尔曼增益
    mat = hpht + a * r
    print('condition number of (HPH^T + alpha R): %.3e' % np.linalg.cond(mat))
    k = pht.dot(np.linalg.inv(mat))
    # 5. 扰动观测
    eps = np.random.RandomState(args.seed).normal(
        scale=args.sigma, size=(nobs, ns))
    yp = y[:, None] + np.sqrt(a) * eps
    # 6. 更新
    dw = k.dot(yp - hx)
    wa = w + dw

    # 输出
    if not os.path.isdir(args.out):
        os.makedirs(args.out)
    write_w(os.path.join(args.out, 'W_a.csv'), wa)
    write_table(os.path.join(args.out, 'K.csv'), k,
                'mode,' + ','.join('obs_%d' % (n + 1) for n in range(nobs)))
    write_table(os.path.join(args.out, 'y_perturbed.csv'), yp,
                'n,' + ','.join('sample_%d' % (s + 1) for s in range(ns)))
    np.savez(os.path.join(args.out, 'analysis.npz'), W=w, HX=hx, y=y, R=r,
             alpha=a, Xp=xp, Hp=hp, PHT=pht, HPHT=hpht, K=k, eps=eps, Y=yp,
             dW=dw, W_a=wa)

    np.set_printoptions(precision=3, suppress=True, linewidth=120)
    print('\nmean W  before: %s' % w.mean(axis=1))
    print('mean W  after : %s' % wa.mean(axis=1))
    print('std  W  before: %s' % w.std(axis=1, ddof=1))
    print('std  W  after : %s' % wa.std(axis=1, ddof=1))
    print('\nmisfit of the mean forecast, mean(((y - mean HX)/sigma)^2) = %.3f'
          % np.mean(((y - hx.mean(axis=1)) / args.sigma) ** 2))
    print('wrote W_a.csv, K.csv, y_perturbed.csv, analysis.npz in %s'
          % args.out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
