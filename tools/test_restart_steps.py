#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第 2 步测试二：从基线重启后要迭代多少步，流场才对新的 beta 收敛？

同一个随机 beta 场（参数与 test_one_sample.py 相同就是同一个场），
分别迭代 --ncyc-list 里的每个步数，每个步数一个样本目录，并行运行；
再加一个 beta = 1 的对照（迭代 --control-ncyc 步）。以步数最多的结果
为参考 u_ref，对每个步数 n 计算
    e(n)   = ||u_n - u_ref|| / ||u_ref - u_ctrl||
             即 beta 引起的速度变化里还没走完的比例（面积加权 L2 范数）
    max |u_n - u_ref|
并画出最长那次运行的残差历史和 e(n)。

用法（在 FIML 目录下）：
  python3 tools/test_restart_steps.py cases/CBFS/case.yaml
  python3 tools/test_restart_steps.py cases/CBFS/case.yaml \\
      --ncyc-list 500,1000,2000,4000,6000,8000 --metric-box 0 6 0 2
"""

import argparse
import os
import sys

FIML_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FIML_DIR)

import numpy as np                                         # noqa: E402

from fiml import runner, solution, testfields              # noqa: E402
from fiml.case import Case, CaseError                      # noqa: E402
from fiml.cfl3d_inp import InpError                        # noqa: E402


def main():
    ap = argparse.ArgumentParser(description='How many iterations after the '
                                 'restart are needed for a new beta field?')
    ap.add_argument('case_yaml', help='case file, e.g. cases/CBFS/case.yaml')
    ap.add_argument('--out', default=None,
                    help='output directory (default runs/<case>_restart_steps)')
    ap.add_argument('--ncyc-list', default='500,1000,2000,4000,6000,8000',
                    help='comma separated iteration counts '
                    '(default 500,1000,2000,4000,6000,8000)')
    ap.add_argument('--control-ncyc', type=int, default=200,
                    help='iterations of the beta = 1 control run (default 200)')
    ap.add_argument('--metric-box', type=float, nargs=4, default=None,
                    metavar=('XMIN', 'XMAX', 'ZMIN', 'ZMAX'),
                    help='compute e(n) only over cells inside this box')
    ap.add_argument('--prepare-only', action='store_true',
                    help='only create the sample directories')
    testfields.add_args(ap)
    args = ap.parse_args()

    case = Case(args.case_yaml)
    if not case.restart:
        # 这个测试问的是“续算多少步够”，对照组也只续算 --control-ncyc 步；
        # 冷启动时这两样都没有意义
        raise SystemExit('ERROR: %s has run.restart: false (cold start). This '
                         'test measures how many iterations are needed after '
                         'a restart; set run.restart: true to use it.'
                         % case.yaml_path)
    grid = case.grid
    print(case.summary())
    print()
    print(grid.summary())
    print()
    steps = sorted(set(int(s) for s in args.ncyc_list.split(',') if s.strip()))
    if len(steps) < 2 or steps[0] < 1 or args.control_ncyc < 1:
        raise SystemExit('need at least two step counts >= 1 in --ncyc-list '
                         'and --control-ncyc >= 1')
    out = os.path.abspath(args.out or os.path.join(
        FIML_DIR, 'runs', case.name + '_restart_steps'))
    if not os.path.isdir(out):
        os.makedirs(out)

    beta, modes, coeffs, centers = testfields.beta_from_args(grid, args)
    print('random beta: beta in [%.4f, %.4f]' % (beta.min(), beta.max()))
    np.savez(os.path.join(out, 'beta_rand.npz'), beta=beta, modes=modes,
             coeffs=coeffs, centers=centers)

    jobs = [('control_%d' % args.control_ncyc, np.ones(grid.ncell),
             args.control_ncyc)]
    jobs += [('ncyc_%d' % n, beta, n) for n in steps]
    dirs = []
    for name, b, n in jobs:
        d = os.path.join(out, name)
        runner.prepare_sample(case, d, b, n)
        dirs.append(d)
        print('prepared %s (NCYC = %d)' % (d, n))
    if args.prepare_only:
        return 0

    # 先跑步数多的，总的墙钟时间最短
    order = [dirs[0]] + dirs[1:][::-1]
    print()
    runner.run_samples(case, order)
    print()
    checks = [runner.check_run(case, d) for d in dirs]
    for c in checks:
        print(c.report())
    if not all(c.ok for c in checks):
        print('\nAt least one run FAILED; see the messages above.')
        return 1

    # ---- 速度场的收敛 -------------------------------------------------------
    iu = case.var_index('u')
    u = []
    for d in dirs:
        sol = solution.Solution(d, case.inp.files['plt3dg'],
                                case.inp.files['plt3dq'], two_d=grid.i2d)
        sol.check_grid(grid)
        u.append(sol.var(iu))
    u_ctrl, u_n, u_ref = u[0], u[1:], u[-1]
    w = grid.weights.copy()
    if args.metric_box is not None:
        x0, x1, z0, z1 = args.metric_box
        w[(grid.x < x0) | (grid.x > x1) | (grid.z < z0) | (grid.z > z1)] = 0.0
        if not np.any(w > 0):
            raise SystemExit('no cell inside --metric-box')

    def norm(a):
        return np.sqrt(np.sum(w * a ** 2))

    total = norm(u_ref - u_ctrl)
    seconds = [float(c.info.get('seconds', 'nan')) for c in checks[1:]]
    print('\nchange caused by beta (||u_ref - u_ctrl||) = %.4e' % total)
    print('%8s %12s %14s %10s' % ('ncyc', 'e(n)', 'max|u_n-u_ref|',
                                  'seconds'))
    e = []
    for n, un, s in zip(steps, u_n, seconds):
        e.append(norm(un - u_ref) / total if total > 0 else 0.0)
        mask = w > 0
        print('%8d %12.4e %14.4e %10.0f'
              % (n, e[-1], np.abs(un - u_ref)[mask].max(), s))
    print('(e(n) of the last line is 0 by definition; it is the reference)')
    np.savez(os.path.join(out, 'restart_steps.npz'), steps=steps, e=e,
             seconds=seconds, u=np.array(u), x=grid.x, z=grid.z,
             weights=grid.weights)

    plot(case, dirs[-1], steps, e, out)
    return 0


def plot(case, longest_dir, steps, e, out):
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        print('(matplotlib not available, no figure)')
        return
    h = runner.read_res(os.path.join(longest_dir, case.inp.files['residual']))
    ncyc = steps[-1]
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    ax = axes[0]
    k0 = max(len(h['it']) - ncyc - 200, 0)
    ax.plot(h['it'][k0:] - h['it'][-ncyc - 1], h['logres'][k0:])
    ax.axvline(0, color='k', ls=':')
    ax.set_xlabel('iterations after the restart')
    ax.set_ylabel('log10(residual)')
    ax.set_title('residual, NCYC = %d' % ncyc)
    ax = axes[1]
    ax.semilogy(steps[:-1], e[:-1], 'o-')
    ax.set_xlabel('iterations after the restart (n)')
    ax.set_ylabel('e(n)')
    ax.set_title('remaining part of the beta-induced change in u')
    ax.grid(True, which='both', alpha=0.3)
    fig.tight_layout()
    path = os.path.join(out, 'restart_steps.png')
    fig.savefig(path, dpi=120)
    print('saved %s' % path)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (CaseError, InpError, runner.RunnerError) as err:
        # 配置或模板的问题：只打印说明，不打印 Python 的调用栈
        print('ERROR: %s' % err)
        sys.exit(2)
