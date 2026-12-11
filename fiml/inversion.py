# -*- coding: utf-8 -*-
"""EnKF-MDA 反演：工作目录、每一轮的各个步骤、分析公式。

工作目录（默认 runs/<算例名>）的结构：
  kl_modes.npz、obs.npz   先验的 KL 模态和观测（init 时没有就自动建）
  iter_0/                 第 0 轮（先验样本）
    W.csv                 这一轮的样本系数 omega（模态数 x 样本数）
    prepared.json         prepare 记下的信息（W.csv 的指纹、每个样本的 beta 范围）
    sample_1 ... sample_N CFL3D 运行目录
    HX.csv                observe：每个样本在观测点上的模型值（观测数 x 样本数）
    observed.json         observe 记下的信息（W.csv 的指纹、每个样本的 J）
    analysis.npz          analyze：分析时的全部中间量
  iter_1/W.csv            第 0 轮分析后的系数，依此类推
  ...
  iter_<Na>/              最后一轮：后验样本（只运行和观测，不再分析）
  mean_iter_<k>/          命令 mean：用第 k 轮 log beta 的集合平均跑的算例
    run/                  CFL3D 运行目录
    HX.csv、mean.json     观测点上的值（基线、平均 beta）和两者的 J
  baseline/               beta = 1 的算例（命令 mean 用来对比，各轮共用）

每一轮的步骤：prepare -> run -> observe -> analyze（最后一轮没有 analyze）。
每一步都从文件判断前一步是否做完，并用 W.csv 的指纹（sha1）保证
HX.csv 和 W.csv 对应的是同一组样本。

EnKF-MDA 的分析公式与 DAFI 的 inverse.EnKF_MDA.analysis 相同：
    W' = W - mean(W),  HX' = HX - mean(HX)                （按样本求平均）
    P H^T = W' HX'^T / (N - 1),  H P H^T = HX' HX'^T / (N - 1)
    K = P H^T (H P H^T + alpha R)^-1
    Y_j = y + sqrt(alpha) eps_j,  eps_j ~ N(0, R)          （每轮重新抽）
    W_a = W + K (Y - HX)
alpha = N_a（同化次数），R = diag(sigma^2)。
"""

import hashlib
import json
import os

import numpy as np

from . import kl, obs, runner

W_FILE = 'W.csv'
HX_FILE = 'HX.csv'
PREPARED = 'prepared.json'
OBSERVED = 'observed.json'
ANALYSIS = 'analysis.npz'
MEAN_INFO = 'mean.json'
BASELINE_DIR = 'baseline'


class InversionError(Exception):
    pass


# ----------------------------------------------------------------------
# 读 case.yaml 的 inversion 一段
# ----------------------------------------------------------------------
def read_config(case):
    v = case.cfg.get('inversion')
    if not v:
        raise InversionError('%s has no "inversion" section'
                             % case.yaml_path)
    try:
        cfg = {'nsamples': int(v['nsamples']),
               'iterations': int(v['iterations']),
               'seed': int(v['seed'])}
    except KeyError as err:
        raise InversionError('%s: missing entry inversion.%s'
                             % (case.yaml_path, err.args[0]))
    if cfg['nsamples'] < 2:
        raise InversionError('inversion.nsamples must be >= 2')
    if cfg['iterations'] < 1:
        raise InversionError('inversion.iterations must be >= 1')
    if cfg['seed'] < 0:
        raise InversionError('inversion.seed must be >= 0')
    return cfg


# ----------------------------------------------------------------------
# 表格文件
# ----------------------------------------------------------------------
def write_matrix(path, a, row_name, col_prefix):
    """(nrow, ncol) 的矩阵写成 CSV：第一行表头，第一列行号（从 1 数）。
    用 %.17g，读回来与原来的数完全相同。"""
    a = np.atleast_2d(a)
    with open(path, 'w') as f:
        f.write(row_name + ',' + ','.join('%s%d' % (col_prefix, s + 1)
                                          for s in range(a.shape[1])) + '\n')
        for n in range(a.shape[0]):
            f.write('%d,' % (n + 1) + ','.join('%.17g' % x for x in a[n])
                    + '\n')


def read_matrix(path):
    rows = []
    with open(path) as f:
        f.readline()
        for line in f:
            if line.strip():
                rows.append([float(x) for x in line.split(',')[1:]])
    return np.array(rows)


def sha1(path):
    h = hashlib.sha1()
    with open(path, 'rb') as f:
        h.update(f.read())
    return h.hexdigest()


# ----------------------------------------------------------------------
# 分析
# ----------------------------------------------------------------------
def enkf_mda_analysis(w, hx, y, sigma, alpha, rng):
    """一次 EnKF-MDA 分析。

    w      (nmodes, N)  预报的样本系数
    hx     (nobs, N)    样本在观测点上的模型值
    y      (nobs,)      观测值
    sigma  (nobs,)      观测误差标准差
    alpha  MDA 的放大系数（= 同化次数）
    rng    numpy.random.RandomState，用来抽观测扰动
    返回 (w_a, d)，d 里是中间量（K、扰动后的观测 Y 等）
    """
    nmodes, ns = w.shape
    nobs = len(y)
    if hx.shape != (nobs, ns):
        raise InversionError('HX is %s, expected (%d, %d)'
                             % (hx.shape, nobs, ns))
    wp = w - w.mean(axis=1, keepdims=True)
    hp = hx - hx.mean(axis=1, keepdims=True)
    pht = wp.dot(hp.T) / (ns - 1.0)
    hpht = hp.dot(hp.T) / (ns - 1.0)
    r = np.diag(sigma ** 2)
    mat = hpht + alpha * r
    # K = P H^T mat^-1；mat 对称，用解方程代替求逆
    k = np.linalg.solve(mat, pht.T).T
    eps = rng.normal(size=(nobs, ns)) * sigma[:, None]
    yp = y[:, None] + np.sqrt(alpha) * eps
    dw = k.dot(yp - hx)
    d = {'K': k, 'PHT': pht, 'HPHT': hpht, 'R': r, 'eps': eps, 'Y': yp,
         'dW': dw, 'cond': float(np.linalg.cond(mat))}
    return w + dw, d


# ----------------------------------------------------------------------
# 工作目录
# ----------------------------------------------------------------------
class Inversion(object):
    """一个算例的一次反演（一个工作目录）"""

    def __init__(self, case, work):
        self.case = case
        self.work = os.path.abspath(work)
        self.cfg = read_config(case)
        self._kl = None
        self._obs = None

    # ---- 路径 ----------------------------------------------------------
    def iter_dir(self, k):
        return os.path.join(self.work, 'iter_%d' % k)

    def sample_dirs(self, k):
        return [os.path.join(self.iter_dir(k), 'sample_%d' % (s + 1))
                for s in range(self.cfg['nsamples'])]

    def path(self, k, name):
        return os.path.join(self.iter_dir(k), name)

    @property
    def last(self):
        """最后一轮的编号 = 同化次数（这一轮只运行后验样本，不再分析）"""
        return self.cfg['iterations']

    # ---- 先验和观测 -----------------------------------------------------
    def kl_modes(self, build=False):
        """读工作目录里的 kl_modes.npz；build=True 时没有就新建。
        文件里的参数与 case.yaml 的 prior 一段不一致时报错。"""
        if self._kl is None:
            cfg = kl.read_config(self.case)
            path = os.path.join(self.work, kl.KL_FILE)
            if not os.path.isfile(path):
                if not build:
                    raise InversionError('%s not found: run init first'
                                         % path)
                print('building the KL modes (%s) ...' % kl.KL_FILE)
                m = kl.compute(self.case.grid, cfg)
                print(m.summary())
                kl.save(path, m, self.case.grid)
            m = kl.load(path, self.case.grid)
            if json.loads(json.dumps(cfg)) != m.config:
                raise InversionError(
                    'the prior section of %s differs from the one used for '
                    '%s. Changing the prior in the middle of an inversion is '
                    'not allowed: start a new work directory, or delete the '
                    'file to rebuild it' % (self.case.yaml_path, path))
            self._kl = m
        return self._kl

    def observations(self, build=False):
        if self._obs is None:
            cfg = obs.read_config(self.case)
            path = os.path.join(self.work, obs.OBS_FILE)
            if not os.path.isfile(path):
                if not build:
                    raise InversionError('%s not found: run init first'
                                         % path)
                print('building the observations (%s) ...' % obs.OBS_FILE)
                o = obs.build(self.case, cfg)
                print(o.summary())
                obs.save(path, o)
                obs.write_csv(os.path.join(self.work, 'obs_points.csv'), o)
            o = obs.load(path, self.case.grid)
            if json.loads(json.dumps(cfg)) != o.config:
                raise InversionError(
                    'the observations section of %s differs from the one '
                    'used for %s: start a new work directory, or delete the '
                    'file to rebuild it' % (self.case.yaml_path, path))
            self._obs = o
        return self._obs

    # ---- 进度 ------------------------------------------------------------
    def read_w(self, k):
        path = self.path(k, W_FILE)
        if not os.path.isfile(path):
            raise InversionError('%s not found' % path)
        w = read_matrix(path)
        ns = self.cfg['nsamples']
        if w.shape != (self.kl_modes().nmodes, ns):
            raise InversionError('%s is %s, expected (%d modes, %d samples)'
                                 % (path, w.shape, self.kl_modes().nmodes,
                                    ns))
        return w

    def _json(self, k, name):
        p = self.path(k, name)
        if not os.path.isfile(p):
            return None
        with open(p) as f:
            return json.load(f)

    def is_prepared(self, k):
        info = self._json(k, PREPARED)
        return (info is not None and os.path.isfile(self.path(k, W_FILE))
                and info['W_sha1'] == sha1(self.path(k, W_FILE)))

    def is_observed(self, k):
        info = self._json(k, OBSERVED)
        return (info is not None and os.path.isfile(self.path(k, W_FILE))
                and os.path.isfile(self.path(k, HX_FILE))
                and info['W_sha1'] == sha1(self.path(k, W_FILE)))

    def check_runs(self, k):
        """每个样本的 runner.check_run 结果（没准备的样本为 None）"""
        out = []
        for d in self.sample_dirs(k):
            if os.path.isfile(os.path.join(d, runner.SAMPLE_INFO)):
                out.append(runner.check_run(self.case, d))
            else:
                out.append(None)
        return out

    def status(self):
        """[(k, 文字说明), ...]，到第一轮还没开始的为止"""
        lines = []
        for k in range(self.last + 1):
            if not os.path.isfile(self.path(k, W_FILE)):
                lines.append((k, 'not started'))
                break
            if not self.is_prepared(k):
                lines.append((k, 'W.csv ready, samples not prepared'))
                break
            checks = self.check_runs(k)
            nok = sum(1 for c in checks if c is not None and c.ok)
            if not self.is_observed(k):
                lines.append((k, 'prepared; %d of %d runs OK; not observed'
                              % (nok, len(checks))))
                break
            j = self._json(k, OBSERVED)
            text = 'observed: mean-forecast J = %.4f' % j['J_mean']
            if j.get('not_converged'):
                text += ' (not converged: samples %s)' % j['not_converged']
            if k < self.last:
                text += ('; analyzed' if os.path.isfile(self.path(k + 1,
                                                                  W_FILE))
                         else '; not analyzed')
            else:
                text += ' (final, posterior)'
            lines.append((k, text))
        return lines

    # ---- 各步骤 ----------------------------------------------------------
    def init(self, force=False):
        """建 KL 模态和观测（没有的话），抽先验系数写 iter_0/W.csv"""
        if not os.path.isdir(self.work):
            os.makedirs(self.work)
        m = self.kl_modes(build=True)
        self.observations(build=True)
        path = self.path(0, W_FILE)
        if os.path.isfile(path) and not force:
            raise InversionError('%s exists: this work directory is already '
                                 'initialized (use --force to draw the prior '
                                 'samples again)' % path)
        if not os.path.isdir(self.iter_dir(0)):
            os.makedirs(self.iter_dir(0))
        rng = np.random.RandomState(self.cfg['seed'])
        w = rng.normal(size=(m.nmodes, self.cfg['nsamples']))
        write_matrix(path, w, 'mode', 'sample_')
        return w

    def prepare(self, k, force=False):
        """按 iter_k/W.csv 建样本目录 iter_k/sample_1 ... sample_N。

        每一轮的每个样本都是独立的新算例：按 run.restart 从模板里的基线
        重启文件续算，或冷启动；不用上一轮的结果。
        这一轮已经有跑完的样本或已经 observe 过时，不加 force 就报错，
        免得误删算好的结果；加 force 时先删掉这一轮的 HX.csv 等结果。"""
        case = self.case
        w = self.read_w(k)
        done = [s + 1 for s, c in enumerate(self.check_runs(k))
                if c is not None and c.ok]
        if (done or os.path.isfile(self.path(k, OBSERVED))) and not force:
            raise InversionError('iteration %d already has finished runs '
                                 '(samples %s) or results; use --force to '
                                 'prepare it again (this deletes them)'
                                 % (k, done or 'none'))
        for name in (OBSERVED, HX_FILE, ANALYSIS, PREPARED):
            if os.path.isfile(self.path(k, name)):
                os.remove(self.path(k, name))
        betas = self.kl_modes().beta(w)                  # (ncell, N)
        stats = []
        for s, d in enumerate(self.sample_dirs(k)):
            info = runner.prepare_sample(case, d, betas[:, s], case.ncyc)
            stats.append(info['beta'])
        start = ('restart from the template (IREST = 1)' if case.restart
                 else 'cold start (IREST = 0)')
        info = {'W_sha1': sha1(self.path(k, W_FILE)), 'ncyc': case.ncyc,
                'ncyc_total': case.inp.total_cycles(case.ncyc),
                'start': start, 'beta': stats}
        with open(self.path(k, PREPARED), 'w') as f:
            json.dump(info, f, indent=1)
        return info

    def run(self, k, force=False):
        """运行还没 OK 的样本（force=True 时全部重跑），返回检查结果"""
        if not self.is_prepared(k):
            raise InversionError('iteration %d is not prepared (or W.csv '
                                 'changed after prepare): run prepare first'
                                 % k)
        dirs = self.sample_dirs(k)
        if force:
            todo = dirs
        else:
            todo = [d for d, c in zip(dirs, self.check_runs(k))
                    if c is None or not c.ok]
        if todo:
            print('%d of %d samples to run' % (len(todo), len(dirs)))
            runner.run_samples(self.case, todo)
        else:
            print('all %d samples are already OK' % len(dirs))
        return self.check_runs(k)

    def observe(self, k):
        """读每个样本的结果，算 HX 和每个样本的 J，写 HX.csv"""
        checks = self.check_runs(k)
        bad = [s + 1 for s, c in enumerate(checks) if c is None or not c.ok]
        if bad:
            raise InversionError('runs of iteration %d not OK: samples %s '
                                 '(run them first)' % (k, bad))
        if not self.is_prepared(k):
            raise InversionError('W.csv of iteration %d changed after '
                                 'prepare' % k)
        o = self.observations()
        hx = np.column_stack([o.model_values(self.case, d)
                              for d in self.sample_dirs(k)])
        write_matrix(self.path(k, HX_FILE), hx, 'obs', 'sample_')
        j = o.misfit(hx)
        info = {'W_sha1': sha1(self.path(k, W_FILE)),
                'J': [float(v) for v in j],
                'J_mean': float(o.misfit(hx.mean(axis=1))[0]),
                # 收敛判断（runner.convergence）：没收敛的样本照样参加分析，
                # 这里只记下来
                'not_converged': [s + 1 for s, c in enumerate(checks)
                                  if c.converged is False],
                'convergence': [None if c.conv is None else
                                {key: c.conv[key] for key in
                                 ('window', 'cl', 'cd', 'logres')}
                                for c in checks]}
        with open(self.path(k, OBSERVED), 'w') as f:
            json.dump(info, f, indent=1)
        return hx, info

    def analyze(self, k, force=False):
        """EnKF-MDA 分析，写 iter_{k+1}/W.csv"""
        if k >= self.last:
            raise InversionError('iteration %d is the last one (inversion.'
                                 'iterations = %d): nothing to analyze'
                                 % (k, self.last))
        if not self.is_observed(k):
            raise InversionError('iteration %d is not observed (or W.csv '
                                 'changed after observe): run observe first'
                                 % k)
        out = self.path(k + 1, W_FILE)
        if os.path.isfile(out) and not force:
            raise InversionError('%s exists: iteration %d is already '
                                 'analyzed (use --force to redo it)'
                                 % (out, k))
        o = self.observations()
        w = self.read_w(k)
        hx = read_matrix(self.path(k, HX_FILE))
        # 观测扰动：每轮用不同的随机数流（种子 = [seed, 1, k]）
        rng = np.random.RandomState([self.cfg['seed'], 1, k])
        alpha = float(self.cfg['iterations'])
        wa, d = enkf_mda_analysis(w, hx, o.y, o.sigma, alpha, rng)
        np.savez(self.path(k, ANALYSIS), W=w, HX=hx, y=o.y, sigma=o.sigma,
                 alpha=alpha, W_a=wa, **d)
        if not os.path.isdir(self.iter_dir(k + 1)):
            os.makedirs(self.iter_dir(k + 1))
        write_matrix(out, wa, 'mode', 'sample_')
        return wa, d

    # ---- 集合平均 beta 的单独运行 ---------------------------------------
    def mean_dir(self, k):
        return os.path.join(self.work, 'mean_iter_%d' % k)

    def run_mean(self, k, force=False):
        """用第 k 轮系数的集合平均跑一个 CFL3D 算例，同时跑一个 beta = 1 的
        基线（工作目录里的 baseline/，各轮共用），算两者在观测点上的值和 J。

        系数的平均 mean(omega) 对应 log beta 的集合平均，即 beta 取几何平均：
        beta_mean = exp(modes @ mean(omega))。
        已经跑完并检查 OK 的算例不再重跑（force=True 时两个都重跑）；
        第 k 轮的 W.csv 变了时平均 beta 的算例会重新准备。
        返回 dict：dirs、checks（两个 CheckResult）、beta（平均 beta 的
        min/max）；两个都 OK 时还有 hx（obs x 2：基线、平均 beta）和 J。
        """
        case = self.case
        w = self.read_w(k)
        sig = sha1(self.path(k, W_FILE))
        mdir = self.mean_dir(k)
        run_dir = os.path.join(mdir, 'run')
        base_dir = os.path.join(self.work, BASELINE_DIR)
        info_path = os.path.join(mdir, MEAN_INFO)
        old = None
        if os.path.isfile(info_path):
            with open(info_path) as f:
                old = json.load(f)

        def usable(d):
            if not os.path.isfile(os.path.join(d, runner.SAMPLE_INFO)):
                return False
            return runner.check_run(case, d).ok

        beta = self.kl_modes().beta(w.mean(axis=1))
        todo = []
        if (force or old is None or old.get('W_sha1') != sig
                or not usable(run_dir)):
            if not os.path.isdir(mdir):
                os.makedirs(mdir)
            runner.prepare_sample(case, run_dir, beta, case.ncyc)
            with open(info_path, 'w') as f:
                json.dump({'iteration': k, 'W_sha1': sig}, f, indent=1)
            todo.append(run_dir)
        if force or not usable(base_dir):
            runner.prepare_sample(case, base_dir, np.ones(case.grid.ncell),
                                  case.ncyc)
            todo.append(base_dir)
        if todo:
            print('%d run(s) to do: %s'
                  % (len(todo), ', '.join(os.path.relpath(d, self.work)
                                          for d in todo)))
            runner.run_samples(case, todo)
        else:
            print('both runs are already OK')
        checks = [runner.check_run(case, base_dir),
                  runner.check_run(case, run_dir)]
        out = {'dirs': [base_dir, run_dir], 'checks': checks,
               'beta': (float(beta.min()), float(beta.max()))}
        if not all(c.ok for c in checks):
            return out
        o = self.observations()
        hx = np.column_stack([o.model_values(case, base_dir),
                              o.model_values(case, run_dir)])
        j = o.misfit(hx)
        out['hx'] = hx
        out['J'] = {'baseline': float(j[0]), 'mean': float(j[1])}
        ens = self._json(k, OBSERVED)
        if ens is not None and ens.get('W_sha1') == sig:
            out['J']['ensemble'] = ens['J_mean']
        with open(os.path.join(mdir, HX_FILE), 'w') as f:
            f.write('obs,baseline,mean\n')
            for n in range(hx.shape[0]):
                f.write('%d,%.17g,%.17g\n' % (n + 1, hx[n, 0], hx[n, 1]))
        info = {'iteration': k, 'W_sha1': sig, 'J': out['J'],
                'beta_min': out['beta'][0], 'beta_max': out['beta'][1],
                'converged': {'baseline': checks[0].converged,
                              'mean': checks[1].converged}}
        with open(info_path, 'w') as f:
            json.dump(info, f, indent=1)
        return out
