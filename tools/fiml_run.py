#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""EnKF-MDA 反演的命令行：建样本、运行、观测、分析，一步一个子命令。

用法（在 FIML 目录下）：
  python3 tools/fiml_run.py <子命令> cases/CBFS/case.yaml [--work 目录] [选项]

子命令：
  init              建 KL 模态和观测（工作目录里还没有的话），抽先验系数
                    omega ~ N(0, 1)，写 iter_0/W.csv
  prepare --iter k  按 iter_k/W.csv 建 N 个样本目录（beta = exp(modes omega)）
  run     --iter k  运行还没 OK 的样本（--force 全部重跑），逐个检查
  observe --iter k  算每个样本在观测点上的值 HX、每个样本的失配 J，画剖面
  analyze --iter k  EnKF-MDA 分析，写 iter_{k+1}/W.csv
  plot    --iter k  画这一轮 beta 的集合平均和标准差（全场）
  status            每一轮做到了哪一步
  auto              从当前进度一直做到最后一轮（出错就停）
  mean   [--iter k] 用第 k 轮（默认最后一轮，即后验）log beta 的集合平均跑一个
                    算例，同时跑一个 beta = 1 的基线，比较两者的 J 并画剖面

run 和 observe 会按 case.yaml 的 run.convergence 判断每个样本是否收敛，
没收敛的样本只列出来（剖面图里画成橙色虚线），照样参加分析。

工作目录默认 runs/<算例名>；各文件的含义见 fiml/inversion.py 开头的说明。
case.yaml 里要有 prior、observations、inversion 三段。
"""

import argparse
import os
import sys

FIML_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FIML_DIR)

import numpy as np                                         # noqa: E402

from fiml import inversion, kl, obs, runner                # noqa: E402
from fiml.case import Case, CaseError                      # noqa: E402
from fiml.cfl3d_inp import InpError                        # noqa: E402
from fiml.inversion import InversionError                  # noqa: E402

ERRORS = (CaseError, InpError, kl.PriorError, obs.ObsError, InversionError,
          runner.RunnerError)


# ----------------------------------------------------------------------
# 各子命令
# ----------------------------------------------------------------------
def _work_opt(inv):
    """提示下一条命令时带上 --work（不是默认目录时）"""
    default = os.path.join(FIML_DIR, 'runs', inv.case.name)
    return '' if inv.work == os.path.abspath(default) else ' --work ' + inv.work


def cmd_init(inv, args):
    w = inv.init(force=args.force)
    print('prior coefficients: %d modes x %d samples (seed %d) -> %s'
          % (w.shape[0], w.shape[1], inv.cfg['seed'],
             inv.path(0, inversion.W_FILE)))
    print('next: python3 tools/fiml_run.py prepare %s%s --iter 0'
          % (inv.case.yaml_path, _work_opt(inv)))


def cmd_prepare(inv, args):
    k = args.iter
    info = inv.prepare(k, force=args.force)
    print('iteration %d: %d samples prepared, NCYC = %d on the finest level '
          '(%d iterations in total), %s'
          % (k, len(info['beta']), info['ncyc'], info['ncyc_total'],
             info['start']))
    for s, b in enumerate(info['beta']):
        print('  sample_%-4d beta min %.4f  max %.4f' % (s + 1, b['bmin'],
                                                          b['bmax']))
    plot_samples(inv, k)
    print('next: python3 tools/fiml_run.py run %s%s --iter %d'
          % (inv.case.yaml_path, _work_opt(inv), k))


def cmd_run(inv, args):
    k = args.iter
    checks = inv.run(k, force=args.force)
    return report_runs(checks, k)


def report_runs(checks, k):
    nok = sum(1 for c in checks if c is not None and c.ok)
    for c in checks:
        if c is not None and not c.ok:
            print(c.report())
    report_convergence(checks)
    print('iteration %d: %d of %d runs OK' % (k, nok, len(checks)))
    return 0 if nok == len(checks) else 1


def report_convergence(checks, names=None):
    """列出跑完（OK）但没收敛的样本。没收敛不算失败，只提示。"""
    rows = []
    for s, c in enumerate(checks):
        if c is not None and c.ok and c.converged is False:
            name = names[s] if names else 'sample_%d' % (s + 1)
            rows.append('  %-12s %s' % (name, '; '.join(c.conv['why'])))
    if rows:
        print('not converged (criteria: run.convergence in case.yaml; '
              'these runs are still used):')
        print('\n'.join(rows))


def cmd_observe(inv, args):
    k = args.iter
    hx, info = inv.observe(k)
    print('iteration %d: HX written (%d observations x %d samples)'
          % (k, hx.shape[0], hx.shape[1]))
    print_misfit(info)
    if info.get('not_converged'):
        print('not converged: samples %s (used in the analysis anyway; '
              'see the run check for details)' % info['not_converged'])
    plot_profiles(inv, k, hx, info.get('not_converged') or [])


def print_misfit(info):
    j = np.array(info['J'])
    print('misfit J = mean(((y - Hx)/sigma)^2): samples min %.4f, median '
          '%.4f, max %.4f; mean forecast %.4f'
          % (j.min(), np.median(j), j.max(), info['J_mean']))


def cmd_analyze(inv, args):
    k = args.iter
    wa, d = inv.analyze(k, force=args.force)
    w = np.load(inv.path(k, inversion.ANALYSIS))['W']
    np.set_printoptions(precision=3, suppress=True, linewidth=110)
    print('iteration %d analyzed: alpha = %g, cond(HPH^T + alpha R) = %.3e'
          % (k, inv.cfg['iterations'], d['cond']))
    print('mean omega change (first 10 modes): %s'
          % (wa.mean(axis=1) - w.mean(axis=1))[:10])
    print('spread of omega (mean std over modes): before %.3f, after %.3f'
          % (w.std(axis=1, ddof=1).mean(), wa.std(axis=1, ddof=1).mean()))
    print('wrote %s' % inv.path(k + 1, inversion.W_FILE))


def cmd_plot(inv, args):
    plot_beta_stats(inv, args.iter)


def cmd_mean(inv, args):
    k = inv.last if args.iter is None else args.iter
    print('iteration %d: running the ensemble-mean beta (geometric mean, '
          'exp(mean of log beta)) and the baseline (beta = 1)' % k)
    res = inv.run_mean(k, force=args.force)
    bmin, bmax = res['beta']
    print('ensemble-mean beta: min %.4f, max %.4f' % (bmin, bmax))
    names = ['baseline', 'mean beta']
    bad = [c for c in res['checks'] if not c.ok]
    for c in bad:
        print(c.report())
    if bad:
        print('%d of 2 runs failed' % len(bad))
        return 1
    for name, c in zip(names, res['checks']):
        print('  %-10s %-16s %s' % (name, os.path.relpath(c.sample_dir,
                                                           inv.work) + '/',
                                     c.info.get('convergence', '')))
    j = res['J']
    text = ('misfit J = mean(((y - Hx)/sigma)^2): baseline %.4f, mean beta '
            '%.4f' % (j['baseline'], j['mean']))
    if 'ensemble' in j:
        text += ' (ensemble mean forecast of iteration %d: %.4f)' % (
            k, j['ensemble'])
    print(text)
    print('wrote %s' % os.path.join(inv.mean_dir(k), inversion.HX_FILE))
    plot_mean(inv, k, res)
    return 0


def cmd_status(inv, args):
    print('work directory: %s' % inv.work)
    print('%d samples, %d analysis steps (iterations 0..%d)'
          % (inv.cfg['nsamples'], inv.cfg['iterations'], inv.last))
    for k, text in inv.status():
        print('  iter_%d: %s' % (k, text))


def cmd_auto(inv, args):
    """从当前进度一直做到最后一轮"""
    if not os.path.isfile(inv.path(0, inversion.W_FILE)):
        cmd_init(inv, args)
    args.force = False          # auto 从不重做已经有结果的步骤
    for k in range(inv.last + 1):
        args.iter = k
        if not os.path.isfile(inv.path(k, inversion.W_FILE)):
            raise InversionError('iter_%d/W.csv missing' % k)
        if inv.is_observed(k):
            if k < inv.last and not os.path.isfile(
                    inv.path(k + 1, inversion.W_FILE)):
                print('\n=== iteration %d: analyze ===' % k)
                cmd_analyze(inv, args)
            continue
        if not inv.is_prepared(k):
            print('\n=== iteration %d: prepare ===' % k)
            cmd_prepare(inv, args)
        print('\n=== iteration %d: run ===' % k)
        if cmd_run(inv, args) != 0:
            print('stopped: some runs of iteration %d failed' % k)
            return 1
        print('\n=== iteration %d: observe ===' % k)
        cmd_observe(inv, args)
        if k < inv.last:
            print('\n=== iteration %d: analyze ===' % k)
            cmd_analyze(inv, args)
    print('\ninversion finished: iter_%d holds the posterior samples'
          % inv.last)
    plot_beta_stats(inv, inv.last)
    print('next (one run with the posterior mean beta, compared with the '
          'baseline): python3 tools/fiml_run.py mean %s%s'
          % (inv.case.yaml_path, _work_opt(inv)))
    return 0


# ----------------------------------------------------------------------
# 图
# ----------------------------------------------------------------------
def _plt():
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        return plt
    except ImportError:
        print('(matplotlib not available, no figure)')
        return None


def _box(inv):
    x0, x1, z0, z1 = inv.kl_modes().config['region']
    g = inv.case.grid
    return (x0 - 1.0, x1 + 1.0, max(z0, g.z.min()) - 0.1,
            min(z1, g.z.max()) + 0.3)


def plot_samples(inv, k, nshow=4):
    """前几个样本的 log(beta)"""
    plt = _plt()
    if plt is None:
        return
    from fiml import plotting
    m = inv.kl_modes()
    w = inv.read_w(k)
    nshow = min(nshow, w.shape[1])
    lim = 3.0 * m.config['sigma']
    fig, axes = plt.subplots((nshow + 1) // 2, 2,
                             figsize=(13, 3.2 * ((nshow + 1) // 2)),
                             squeeze=False)
    for s in range(nshow):
        plotting.field(axes.flat[s], inv.case.grid, m.log_beta(w[:, s]),
                       'iteration %d, sample_%d: log(beta)' % (k, s + 1),
                       cmap='RdBu_r', vmin=-lim, vmax=lim, box=_box(inv))
    for ax in axes.flat[nshow:]:
        ax.set_visible(False)
    fig.tight_layout()
    path = inv.path(k, 'beta_samples.png')
    fig.savefig(path, dpi=100)
    plt.close(fig)
    print('saved %s' % path)


def plot_beta_stats(inv, k):
    """集合平均的 log(beta)（即 beta 的几何平均）和样本间的标准差"""
    plt = _plt()
    if plt is None:
        return
    from fiml import plotting
    m = inv.kl_modes()
    lb = m.log_beta(inv.read_w(k))                    # (ncell, N)
    mean = lb.mean(axis=1)
    std = lb.std(axis=1, ddof=1)
    fig, axes = plt.subplots(2, 1, figsize=(12, 7.5))
    lim = max(np.abs(mean).max(), 1e-6)
    cb = plotting.field(axes[0], inv.case.grid, mean,
                        'iteration %d: ensemble mean of log(beta)' % k,
                        cmap='RdBu_r', vmin=-lim, vmax=lim, box=_box(inv))
    ticks = np.log([0.5, 0.75, 1.0, 1.5, 2.0, 3.0])
    ticks = ticks[np.abs(ticks) <= lim]
    cb.set_ticks(ticks)
    cb.set_ticklabels(['beta=%.3g' % v for v in np.exp(ticks)])
    plotting.field(axes[1], inv.case.grid, std,
                   'iteration %d: ensemble std of log(beta)' % k,
                   cmap='viridis', vmin=0, box=_box(inv))
    fig.tight_layout()
    path = inv.path(k, 'beta_mean.png')
    fig.savefig(path, dpi=110)
    plt.close(fig)
    print('beta of the ensemble mean: min %.4f, max %.4f'
          % (np.exp(mean).min(), np.exp(mean).max()))
    print('saved %s' % path)


def draw_profiles(inv, title, path, curves):
    """按站位给观测点时，在每个站位画剖面：观测值（黑点）和 curves。
    curves 是 [(hx, 样式 dict, 图例文字), ...]，hx 长度为观测数；
    图例文字为 None 的曲线不进图例。"""
    o = inv.observations()
    if 'stations' not in o.config:
        print('(observation points from a points file: no profile figure)')
        return
    plt = _plt()
    if plt is None:
        return
    stations = o.config['stations']
    nh = len(o.config['heights'])
    width = np.diff(sorted(stations)).min() if len(stations) > 1 else 1.0
    scale = 0.8 * width / max(np.abs(o.y).max(), 1e-12)
    xw, zw = obs.wall_line(inv.case.grid)
    fig, ax = plt.subplots(figsize=(12, 4.5))
    ax.plot(xw, zw, color='#444444', lw=1.2)
    for s, xs in enumerate(stations):
        sl = slice(s * nh, (s + 1) * nh)
        z = o.points[sl, 1]
        ax.axvline(xs, color='#bbbbbb', lw=0.6)
        for hx, style, label in curves:
            ax.plot(xs + scale * hx[sl], z, label=label if s == 0 else None,
                    **style)
        ax.plot(xs + scale * o.y[sl], z, 'o', ms=4, color='black',
                label='observation y' if s == 0 else None)
    p = o.points
    ax.set_xlim(p[:, 0].min() - 1.5, p[:, 0].max() + 1.5)
    ax.set_ylim(min(zw.min(), p[:, 1].min()) - 0.1, p[:, 1].max() + 0.5)
    ax.set_xlabel('x_station + %.3g * %s' % (scale, o.variable))
    ax.set_ylabel('z')
    ax.set_title(title)
    ax.legend(loc='upper right')
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)
    print('saved %s' % path)


def plot_profiles(inv, k, hx, not_converged=()):
    """各站的观测值、每个样本的 HX（没收敛的样本画成橙色虚线）、集合平均"""
    curves = []
    first = True
    for n in range(hx.shape[1]):
        if n + 1 in not_converged:
            continue
        curves.append((hx[:, n], {'ls': '-', 'lw': 0.6, 'color': '#9db8e8'},
                       'samples' if first else None))
        first = False
    first = True
    for n in range(hx.shape[1]):
        if n + 1 not in not_converged:
            continue
        curves.append((hx[:, n], {'ls': '--', 'lw': 1.2, 'color': '#e8892a'},
                       'not converged' if first else None))
        first = False
    curves.append((hx.mean(axis=1), {'ls': '-', 'lw': 2.0, 'color': '#2a6fdb'},
                   'ensemble mean'))
    o = inv.observations()
    draw_profiles(inv, 'iteration %d: %s at the observation points'
                  % (k, o.variable), inv.path(k, 'profiles.png'), curves)


def plot_mean(inv, k, res):
    """基线、集合平均 beta 的单独运行、观测值"""
    hx, j = res['hx'], res['J']
    curves = [(hx[:, 0], {'ls': '--', 'lw': 1.4, 'color': '#777777'},
               'baseline, beta = 1 (J = %.3g)' % j['baseline']),
              (hx[:, 1], {'ls': '-', 'lw': 2.0, 'color': '#2a6fdb'},
               'ensemble-mean beta of iteration %d (J = %.3g)'
               % (k, j['mean']))]
    o = inv.observations()
    draw_profiles(inv, '%s at the observation points: baseline and the '
                  'ensemble-mean beta' % o.variable,
                  os.path.join(inv.mean_dir(k), 'profiles_mean.png'), curves)


# ----------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description='EnKF-MDA inversion of beta '
                                 'with CFL3D, one step per command.')
    ap.add_argument('command', choices=['init', 'prepare', 'run', 'observe',
                                        'analyze', 'plot', 'status', 'auto',
                                        'mean'])
    ap.add_argument('case_yaml', help='case file, e.g. cases/CBFS/case.yaml')
    ap.add_argument('--work', default=None,
                    help='work directory (default runs/<case>)')
    ap.add_argument('--iter', type=int, default=None,
                    help='iteration number (prepare, run, observe, analyze, '
                    'plot; mean: default the last iteration)')
    ap.add_argument('--force', action='store_true',
                    help='redo a step whose results already exist')
    args = ap.parse_args()

    case = Case(args.case_yaml)
    work = args.work or os.path.join(FIML_DIR, 'runs', case.name)
    inv = inversion.Inversion(case, work)
    if args.command in ('prepare', 'run', 'observe', 'analyze', 'plot'):
        if args.iter is None:
            raise InversionError('%s needs --iter' % args.command)
    if args.iter is not None and not 0 <= args.iter <= inv.last:
        raise InversionError('--iter must be between 0 and %d' % inv.last)
    func = globals()['cmd_' + args.command]
    return func(inv, args) or 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except ERRORS as err:
        print('ERROR: %s' % err)
        sys.exit(2)
