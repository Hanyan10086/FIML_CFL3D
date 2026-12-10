#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第 2 步测试一：用 beta 场跑 CFL3D，检查 Python -> CFL3D -> Python 整条链路。

准备两个样本，同时运行（case.yaml 里 run.restart 为 true 时都从模板里的
基线 restart.bin 续算，为 false 时都冷启动、从头算）：
  beta_one   beta = 1 的对照：结果应与基线相同，残差应停在基线收敛的水平
  beta_rand  光滑随机 beta 场：检查 CFL3D 读到了 beta、流场有响应
然后逐项检查两次运行，读出 u，存数据和图。

用法（在 FIML 目录下）：
  python3 tools/test_one_sample.py cases/CBFS/case.yaml
  python3 tools/test_one_sample.py cases/CBFS/case.yaml --ncyc 500 --sigma 0.5
  python3 tools/test_one_sample.py cases/CBFS/case.yaml --prepare-only
--prepare-only 只建样本目录不运行，可以先进目录看看文件对不对。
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
    ap = argparse.ArgumentParser(description='Run CFL3D with beta = 1 and '
                                 'with a random beta field, and check both.')
    ap.add_argument('case_yaml', help='case file, e.g. cases/CBFS/case.yaml')
    ap.add_argument('--out', default=None,
                    help='output directory (default runs/<case>_test_one)')
    ap.add_argument('--ncyc', type=int, default=None,
                    help='iterations of each run: after the restart, or in '
                    'total for a cold start (default: run.ncyc in the case '
                    'file)')
    ap.add_argument('--prepare-only', action='store_true',
                    help='only create the sample directories')
    ap.add_argument('--plot-box', type=float, nargs=4, default=None,
                    metavar=('XMIN', 'XMAX', 'ZMIN', 'ZMAX'),
                    help='region shown in the figures')
    testfields.add_args(ap)
    args = ap.parse_args()

    case = Case(args.case_yaml)
    print(case.summary())
    print()
    grid = case.grid
    print(grid.summary())
    print()
    ncyc = case.ncyc if args.ncyc is None else args.ncyc
    if ncyc < 1:
        raise SystemExit('NCYC must be >= 1')
    out = os.path.abspath(args.out or os.path.join(
        FIML_DIR, 'runs', case.name + '_test_one'))
    if not os.path.isdir(out):
        os.makedirs(out)

    # ---- 1. 两个 beta 场 --------------------------------------------------
    beta_rand, modes, coeffs, centers = testfields.beta_from_args(grid, args)
    print('random beta: %d bumps, sigma %.3g, seed %d -> beta in [%.4f, %.4f]'
          % (args.nmodes, args.sigma, args.seed, beta_rand.min(),
             beta_rand.max()))
    try:                       # 有 DAFI 时核对：与 DAFI 的对数正态场相同
        import dafi.random_field as rf
        b2 = rf.LogNormal(modes, 1.0).reconstruct_func(coeffs[:, None])[:, 0]
        print('same field from dafi.random_field.LogNormal: max difference '
              '%.2e' % np.abs(b2 - beta_rand).max())
    except Exception as err:
        print('(dafi not usable here (%s); skipped the LogNormal cross-check)'
              % err.__class__.__name__)
    np.savez(os.path.join(out, 'beta_rand.npz'), beta=beta_rand, modes=modes,
             coeffs=coeffs, centers=centers)
    samples = [('beta_one', np.ones(grid.ncell)), ('beta_rand', beta_rand)]

    # ---- 2. 准备样本目录 --------------------------------------------------
    dirs = []
    for name, beta in samples:
        d = os.path.join(out, name)
        info = runner.prepare_sample(case, d, beta, ncyc)
        print('prepared %s: NCYC = %d, beta min/max = %.5f / %.5f'
              % (d, info['ncyc'], info['beta']['bmin'], info['beta']['bmax']))
        dirs.append(d)
    if args.prepare_only:
        print('\n--prepare-only: nothing was run. To run one sample by hand:')
        print('  cd %s && %s' % (dirs[0], case.command.replace(
            '{inp}', case.inp_name)))
        return 0

    # ---- 3. 运行并检查 -----------------------------------------------------
    print()
    runner.run_samples(case, dirs)
    print()
    checks = [runner.check_run(case, d) for d in dirs]
    for c in checks:
        print(c.report())
    if not all(c.ok for c in checks):
        print('\nAt least one run FAILED; see the messages above and the '
              'files in the sample directories.')
        return 1

    # 对照组：续算时残差应停在基线收敛的水平（冷启动时残差本来就从高处
    # 往下降，这个检查没有意义，只打印最后的残差）
    h = runner.read_res(os.path.join(dirs[0], case.inp.files['residual']))
    new = h['logres'][-ncyc:]
    if case.restart:
        start = h['logres'][-ncyc - 1] if len(h['logres']) > ncyc else new[0]
        print('\nbeta = 1 control: log10(res) %.3f at restart, max %.3f, '
              'end %.3f' % (start, new.max(), new[-1]))
        if new.max() > start + 1.0:
            print('  WARNING: the residual of the control run rose by more '
                  'than a factor 10. Is the restart file really the '
                  'converged baseline of this inp?')
    else:
        print('\nbeta = 1 control (cold start): log10(res) %.3f at the end '
              'of %d iterations' % (new[-1], ncyc))

    # ---- 4. 读 u，比较两个样本 ---------------------------------------------
    iu = case.var_index('u')
    u = {}
    for (name, _), d in zip(samples, dirs):
        sol = solution.Solution(d, case.inp.files['plt3dg'],
                                case.inp.files['plt3dq'], two_d=grid.i2d)
        sol.check_grid(grid)
        u[name] = sol.var(iu)
    du = u['beta_rand'] - u['beta_one']
    i = int(np.argmax(np.abs(du)))
    w = grid.weights
    print('\nu(beta_rand) - u(beta_one): max |du| = %.4e at (x, z) = '
          '(%.4f, %.4f); area-weighted rms = %.4e'
          % (abs(du[i]), grid.x[i], grid.z[i],
             np.sqrt(np.sum(w * du ** 2) / np.sum(w))))
    np.savez(os.path.join(out, 'u_fields.npz'), x=grid.x, y=grid.y, z=grid.z,
             weights=w, beta=beta_rand, u_one=u['beta_one'],
             u_rand=u['beta_rand'])
    print('saved %s' % os.path.join(out, 'u_fields.npz'))

    # ---- 5. 画图 ------------------------------------------------------------
    if grid.i2d:
        plot(case, grid, dirs, beta_rand, u, du, ncyc, out, args.plot_box)
    return 0


def plot(case, grid, dirs, beta, u, du, ncyc, out, box):
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        print('(matplotlib not available, no figure)')
        return
    from fiml import plotting
    fig, axes = plt.subplots(4, 1, figsize=(12, 15))
    lo, hi = plotting.symmetric_limits(np.log(beta))
    plotting.field(axes[0], grid, np.log(beta), 'log(beta), random sample',
                   cmap='RdBu_r', vmin=lo, vmax=hi, box=box)
    plotting.field(axes[1], grid, u['beta_one'], 'u / U_inf, beta = 1',
                   box=box)
    lo, hi = plotting.symmetric_limits(du)
    plotting.field(axes[2], grid, du, 'u(beta_rand) - u(beta = 1)',
                   cmap='RdBu_r', vmin=lo, vmax=hi, box=box)
    ax = axes[3]
    for d, name in zip(dirs, ('beta = 1', 'random beta')):
        h = runner.read_res(os.path.join(d, case.inp.files['residual']))
        n0 = max(len(h['it']) - ncyc - 200, 0)      # 带上基线最后 200 步
        ax.plot(h['it'][n0:], h['logres'][n0:], label=name)
    if case.restart:                                 # 冷启动没有重启点
        ax.axvline(h['it'][-ncyc - 1] if len(h['it']) > ncyc else h['it'][0],
                   color='k', ls=':', label='restart')
    ax.set_xlabel('iteration')
    ax.set_ylabel('log10(residual)')
    ax.legend()
    ax.set_title('residual history')
    fig.tight_layout()
    path = os.path.join(out, 'test_one_sample.png')
    fig.savefig(path, dpi=120)
    print('saved %s' % path)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (CaseError, InpError, runner.RunnerError) as err:
        # 配置或模板的问题：只打印说明，不打印 Python 的调用栈
        print('ERROR: %s' % err)
        sys.exit(2)
