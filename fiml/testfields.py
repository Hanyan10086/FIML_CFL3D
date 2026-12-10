# -*- coding: utf-8 -*-
"""只用于测试的光滑随机 beta 场（正式反演时 beta 来自 KL 模态，见第 3 步）。

做法与 DAFI 的对数正态场相同：
    beta(x) = exp( sum_m  w_m * phi_m(x) ),   w_m ~ N(0, 1)
这里的“模态” phi_m 不是 KL 模态，而是放在随机位置的高斯包：
    phi_m(x) = sigma * exp( -|x - c_m|^2 / (2 L^2) )
所以 log(beta) 在包的中心附近的标准差约为 sigma。上式就是
dafi.random_field.LogNormal(modes, median=1.0).reconstruct_func(w)。
"""

import numpy as np


def bump_modes(grid, nmodes=8, length=None, sigma=0.3, seed=0, box=None):
    """生成 nmodes 个高斯包模态，返回 (modes, centers)。

    modes    (ncell, nmodes)
    centers  (nmodes, 3) 各包中心的坐标
    length   包的宽度 L；默认取计算域对角线长度的 5%
    box      (xmin, xmax, zmin, zmax)：只在这个范围内的单元里挑包的中心；
             默认整个计算域
    2D 网格只用 x、z 算距离。
    """
    rng = np.random.RandomState(seed)
    c = grid.centers
    pts = c[:, [0, 2]] if grid.i2d else c
    if length is None:
        length = 0.05 * np.linalg.norm(pts.max(axis=0) - pts.min(axis=0))
    cand = np.arange(grid.ncell)
    if box is not None:
        xmin, xmax, zmin, zmax = box
        cand = cand[(c[:, 0] >= xmin) & (c[:, 0] <= xmax) &
                    (c[:, 2] >= zmin) & (c[:, 2] <= zmax)]
        if cand.size == 0:
            raise ValueError('no cell centers inside box %s' % (box,))
    pick = rng.choice(cand, size=nmodes, replace=False)
    modes = np.empty((grid.ncell, nmodes))
    for m, i in enumerate(pick):
        r2 = np.sum((pts - pts[i]) ** 2, axis=1)
        modes[:, m] = sigma * np.exp(-0.5 * r2 / length ** 2)
    return modes, c[pick]


def lognormal_beta(modes, coeffs):
    """beta = exp(modes @ coeffs)，即中位数为 1 的对数正态场"""
    return np.exp(modes.dot(coeffs))


def random_beta(grid, nmodes=8, length=None, sigma=0.3, seed=0, box=None):
    """一个测试用的随机 beta 场。返回 (beta, modes, coeffs, centers)。"""
    modes, centers = bump_modes(grid, nmodes, length, sigma, seed, box)
    coeffs = np.random.RandomState(seed + 1).normal(size=nmodes)
    return lognormal_beta(modes, coeffs), modes, coeffs, centers


def add_args(parser):
    """给测试脚本加上生成随机 beta 的命令行参数（两个测试脚本共用，
    参数相同就得到同一个 beta 场）"""
    g = parser.add_argument_group('test beta field')
    g.add_argument('--nmodes', type=int, default=8,
                   help='number of Gaussian bumps (default 8)')
    g.add_argument('--sigma', type=float, default=0.3,
                   help='std of log(beta) at a bump center (default 0.3)')
    g.add_argument('--length', type=float, default=None,
                   help='bump width L (default 5%% of the domain diagonal)')
    g.add_argument('--seed', type=int, default=0,
                   help='random seed (default 0)')
    g.add_argument('--box', type=float, nargs=4, default=None,
                   metavar=('XMIN', 'XMAX', 'ZMIN', 'ZMAX'),
                   help='put the bump centers only inside this box')


def beta_from_args(grid, args):
    """按命令行参数生成随机 beta，返回 (beta, modes, coeffs, centers)"""
    return random_beta(grid, args.nmodes, args.length, args.sigma, args.seed,
                       args.box)
