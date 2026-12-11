# -*- coding: utf-8 -*-
"""准备样本目录、并行运行 CFL3D、检查每次运行是否正常。

一个样本目录里有：
  <inp>              模板 inp 的拷贝，只改了最细一级的 NCYC 和 IREST
  fiml_beta.dat      这个样本的 beta 场
  restart.bin        续算（run.restart: true）时是基线重启文件的拷贝
                     （CFL3D 结束时会覆盖它，所以每个样本一份，不能用链接）；
                     冷启动时准备阶段没有这个文件，由 CFL3D 运行结束时新建
  网格和 extra_files  指向模板目录的符号链接（CFL3D 只读它们）
  fiml_sample.json   准备时记下的信息（NCYC、beta 的 min/max 等），检查时用
  run.log            CFL3D 的屏幕输出（stdout 和 stderr）
  run_info.json      运行命令、开始/结束时间、返回码
其余文件（cfl3d.out、cfl3d.res、plot3dq.bin ...）是 CFL3D 写的。
"""

import io
import json
import os
import re
import shutil
import signal
import subprocess
import time

import numpy as np

from . import beta_io

SAMPLE_INFO = 'fiml_sample.json'
RUN_INFO = 'run_info.json'
RUN_LOG = 'run.log'


class RunnerError(Exception):
    pass


# ----------------------------------------------------------------------
# 准备样本目录
# ----------------------------------------------------------------------
def _link_or_copy(src, dst):
    """建符号链接；文件系统不支持链接时（例如某些共享文件夹）改为复制"""
    try:
        os.symlink(src, dst)
    except OSError:
        shutil.copyfile(src, dst)


def prepare_sample(case, sample_dir, beta, ncyc=None):
    """建立一个样本目录，返回写进 fiml_sample.json 的信息（dict）。

    case        case.Case 对象
    sample_dir  样本目录。已存在时：如果里面有 fiml_sample.json（说明是以前
                准备过的样本目录）就整个删掉重建；否则只要不是空目录就报错，
                以免误删别的东西
    beta        长度为 case.grid.ncell 的 beta 场（统一单元顺序）
    ncyc        最细一级的迭代步数，默认用 case.ncyc（MSEQ > 1 时粗网格
                几级的步数按模板原样保留）
    """
    ncyc = case.ncyc if ncyc is None else int(ncyc)
    sample_dir = os.path.abspath(sample_dir)
    if os.path.isdir(sample_dir) and os.listdir(sample_dir):
        if not os.path.isfile(os.path.join(sample_dir, SAMPLE_INFO)):
            raise RunnerError('%s exists and is not a sample directory '
                              '(no %s); refusing to overwrite it'
                              % (sample_dir, SAMPLE_INFO))
        shutil.rmtree(sample_dir)        # 旧的输出必须清掉，免得检查时读到
    if not os.path.isdir(sample_dir):
        os.makedirs(sample_dir)

    inp = case.inp
    tdir = case.template_dir
    # 1) inp：模板的拷贝，只改 NCYC 和 IREST（续算 1，冷启动 0）
    irest = 1 if case.restart else 0
    inp.write(os.path.join(sample_dir, case.inp_name), ncyc=ncyc, irest=irest)
    # 2) 只读的输入：链接到模板目录
    for name in [inp.files['grid']] + case.extra_files:
        _link_or_copy(os.path.join(tdir, name), os.path.join(sample_dir, name))
    # 3) 重启文件：只有续算时才复制（冷启动时 CFL3D 只往里写，不读）
    if case.restart:
        shutil.copyfile(os.path.join(tdir, inp.files['restrt']),
                        os.path.join(sample_dir, inp.files['restrt']))
    # 4) beta 场
    stats = beta_io.write_beta(os.path.join(sample_dir, beta_io.BETA_FILE),
                               case.grid, beta)
    # 5) 记下准备时的信息
    info = {'case': case.name, 'inp': case.inp_name, 'ncyc': ncyc,
            'ncyc_total': inp.total_cycles(ncyc),
            'irest': irest, 'beta': stats, 'prepared': time.time()}
    with open(os.path.join(sample_dir, SAMPLE_INFO), 'w') as f:
        json.dump(info, f, indent=1)
    return info


# ----------------------------------------------------------------------
# 并行运行
# ----------------------------------------------------------------------
def _kill(proc):
    """结束一个 CFL3D 进程（连同启动它的 shell）"""
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except OSError:
        return
    for _ in range(50):
        if proc.poll() is not None:
            return
        time.sleep(0.1)
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        pass
    proc.wait()


def run_samples(case, sample_dirs, max_parallel=None, timeout=None,
                poll=2.0, quiet=False):
    """在每个样本目录里运行 CFL3D，最多同时 max_parallel 个。

    timeout 单位秒，None 表示用 case.timeout。返回 dict：样本目录 ->
    run_info（命令、开始/结束时间、用时、返回码、是否超时）。
    按 Ctrl-C 中断时，正在运行的 CFL3D 会被全部结束。
    """
    max_parallel = max_parallel or case.max_parallel
    timeout = case.timeout if timeout is None else timeout
    cmd = case.command.replace('{inp}', case.inp_name)
    pending = [os.path.abspath(d) for d in sample_dirs]
    ntotal = len(pending)
    running = []
    results = {}

    def say(msg):
        if not quiet:
            print(time.strftime('%H:%M:%S ') + msg)

    def finish(job, rc, timed_out=False):
        t1 = time.time()
        job['log'].close()
        info = {'command': cmd, 'start': job['t0'], 'end': t1,
                'seconds': t1 - job['t0'], 'returncode': rc,
                'timed_out': timed_out}
        with open(os.path.join(job['dir'], RUN_INFO), 'w') as f:
            json.dump(info, f, indent=1)
        results[job['dir']] = info
        say('done  %s: %.0f s, return code %s%s (%d/%d finished)'
            % (os.path.basename(job['dir']), info['seconds'], rc,
               ', TIMED OUT' if timed_out else '', len(results), ntotal))

    try:
        while pending or running:
            # 有空位就启动新的
            while pending and len(running) < max_parallel:
                d = pending.pop(0)
                log = open(os.path.join(d, RUN_LOG), 'wb')
                # start_new_session：CFL3D 和 shell 在单独的进程组里，
                # 超时或 Ctrl-C 时可以一起结束
                proc = subprocess.Popen(cmd, shell=True, cwd=d, stdout=log,
                                        stderr=subprocess.STDOUT,
                                        start_new_session=True)
                running.append({'dir': d, 'proc': proc, 'log': log,
                                't0': time.time()})
                say('start %s (%d running, %d waiting)'
                    % (os.path.basename(d), len(running), len(pending)))
            time.sleep(poll)
            still = []
            for job in running:
                rc = job['proc'].poll()
                if rc is None and timeout and time.time() - job['t0'] > timeout:
                    _kill(job['proc'])
                    finish(job, job['proc'].returncode, timed_out=True)
                elif rc is None:
                    still.append(job)
                else:
                    finish(job, rc)
            running = still
    finally:
        for job in running:                    # 只有中断时才会走到这里
            _kill(job['proc'])
            finish(job, job['proc'].returncode, timed_out=False)
            say('killed %s' % os.path.basename(job['dir']))
    return results


# ----------------------------------------------------------------------
# 检查
# ----------------------------------------------------------------------
def _float(text):
    try:
        return float(text)
    except ValueError:
        return float('nan')             # 例如 Fortran 溢出时的 '*******'


def read_res(path):
    """读 cfl3d.res（定常计算）。返回 dict，值都是数组：
    it（迭代步号）、logres（log10 残差）、cl、cd。读不成数的值记为 NaN。
    重启计算时文件里包含基线的历史，新的迭代在最后。"""
    its, rows = [], []
    with io.open(path, 'r', encoding='latin-1') as f:
        for line in f:
            tok = line.split()
            if not tok or tok[0].startswith('#'):
                continue
            try:
                it = int(tok[0])
            except ValueError:
                continue
            vals = [_float(t) for t in tok[1:4]]
            vals += [float('nan')] * (3 - len(vals))
            its.append(it)
            rows.append(vals)
    a = np.array(rows, dtype=float).reshape(-1, 3)
    return {'it': np.array(its, dtype=int), 'logres': a[:, 0],
            'cl': a[:, 1], 'cd': a[:, 2]}


def convergence(h, nfine, crit):
    """判断一次运行是否收敛：看 cfl3d.res 最后若干步 cl、cd 还变不变。

    h      read_res 的结果
    nfine  最细一级新算的步数；窗口不超过它，免得把重启前的历史或
           网格序列的粗网格阶段算进来
    crit   case.convergence：
             window    看最后多少步
             tol       cl、cd 在窗口里的相对变化 (max - min) / |最后一步的值|
                       的上限
             residual  最后一步 log10(res) 的上限，None 表示不查
    返回 dict：window（实际用的步数）、cl、cd（相对变化）、logres（最后一步
    的 log10(res)）、why（没收敛的原因，列表）、ok（why 为空）。
    相对变化用最后一步的值做分母，所以 cl 或 cd 本身接近 0 的算例会被
    误判为没收敛，这时把 tol 调大，或者只用 residual 判断。
    """
    n = len(h['it'])
    w = max(2, min(int(crit['window']), int(nfine), n))
    out = {'window': w, 'logres': float(h['logres'][-1]), 'why': []}
    for key in ('cl', 'cd'):
        seg = h[key][n - w:]
        span = float(seg.max() - seg.min())
        ref = abs(float(seg[-1]))
        if ref > 0:
            rel = span / ref
        else:
            rel = 0.0 if span == 0 else float('inf')
        out[key] = rel
        if not rel <= crit['tol']:                 # NaN 也算没收敛
            out['why'].append('%s changes by %.3g%% over the last %d steps'
                              % (key, 100.0 * rel, w))
    lim = crit.get('residual')
    if lim is not None and not out['logres'] <= lim:
        out['why'].append('log10(res) = %.2f at the end (limit %.2f)'
                          % (out['logres'], lim))
    out['ok'] = not out['why']
    return out


_BETA_LINE = re.compile(r'fiml_beta\.dat read \(ifiml=1\):\s*(\d+)\s+block\(s\),'
                        r'\s*(\d+)\s+values, beta min/max =\s*(\S+)\s+(\S+)')


class CheckResult(object):
    """一个样本的检查结果：ok 为 True 表示可以用它的输出。
    converged 是收敛判断的结果（True/False；没算到那一步时为 None），
    conv 是 convergence() 返回的详细数值。没收敛只是警告，不影响 ok。"""

    def __init__(self, sample_dir):
        self.sample_dir = sample_dir
        self.errors = []
        self.warnings = []
        self.info = {}
        self.converged = None
        self.conv = None

    @property
    def ok(self):
        return not self.errors

    def report(self):
        name = os.path.basename(self.sample_dir)
        out = ['%s: %s' % (name, 'OK' if self.ok else 'FAILED')]
        for key in sorted(self.info):
            out.append('    %-14s %s' % (key, self.info[key]))
        out += ['    ERROR   ' + m for m in self.errors]
        out += ['    warning ' + m for m in self.warnings]
        return '\n'.join(out)


def _read_text(path):
    with io.open(path, 'r', encoding='latin-1') as f:
        return f.read()


def check_run(case, sample_dir):
    """检查一个样本的 CFL3D 运行，返回 CheckResult。检查的项目：

    1. cfl3d.error（或 fort.99）里有 "execution terminated normally"
       （CFL3D 正常结束时 main.F 调 termn8(myid,0,...) 写这一句；
       rdfiml 里的 stop 或程序崩溃都不会写）
    2. cfl3d.out 里有 rdfiml 写的 "fiml_beta.dat read" 行，块数、值的个数、
       beta 的 min/max 都与准备时写进文件的一致（min/max 比到 f10.5 的精度）
    3. cfl3d.res 里新算的 NCYC 步残差全是有限数
    4. plot3dg.bin、plot3dq.bin 存在，并且是这次运行写的（比开始时间新；
       留 2 秒余量，因为有的文件系统只记到整秒）
    另外按 case.convergence 判断是否收敛（见 convergence()），没收敛时
    只记一条警告，r.ok 不变。
    """
    r = CheckResult(os.path.abspath(sample_dir))
    d = r.sample_dir
    files = case.inp.files

    try:
        with open(os.path.join(d, SAMPLE_INFO)) as f:
            sample = json.load(f)
    except (IOError, OSError, ValueError):
        r.errors.append('no readable %s: not a prepared sample directory'
                        % SAMPLE_INFO)
        return r
    # 这次运行一共迭代的步数（各级 NCYC 之和）；旧版准备的目录没有这一项
    ncyc = int(sample.get('ncyc_total', sample['ncyc']))
    irest = int(sample.get('irest', 1))   # 旧版准备的目录没有这一项，都是续算
    expect = sample['beta']

    t0 = None
    if os.path.isfile(os.path.join(d, RUN_INFO)):
        with open(os.path.join(d, RUN_INFO)) as f:
            run = json.load(f)
        t0 = run['start']
        r.info['seconds'] = '%.0f' % run['seconds']
        if run.get('timed_out'):
            r.errors.append('the run was stopped because it took longer '
                            'than the timeout')
        if run.get('returncode') not in (0, None):
            r.warnings.append('return code %s' % run['returncode'])
    else:
        r.warnings.append('no %s (was the run started by run_samples?)'
                          % RUN_INFO)

    # 1) 是否正常结束。CFL3D 把结束信息写到 unit 99，正常情况下 unit 99 连着
    #    cfl3d.error；但 twoeqn.F 读 bayes.dat 时也用了 unit 99，会把
    #    cfl3d.error 关掉，结束信息就落到 gfortran 默认的 fort.99 里，
    #    所以两个文件都看
    err_text = ''
    for name in ('cfl3d.error', 'fort.99'):
        p = os.path.join(d, name)
        if os.path.isfile(p):
            err_text += _read_text(p)
    if 'execution terminated normally' not in err_text:
        r.errors.append('CFL3D did not terminate normally (cfl3d.error / '
                        'fort.99: %s)' % (' '.join(err_text.split())[:200]
                                          or 'missing or empty'))

    # 2) beta 是否读对
    out_path = os.path.join(d, files['output'])
    if not os.path.isfile(out_path):
        r.errors.append('%s is missing' % files['output'])
    else:
        out_text = _read_text(out_path)
        hits = _BETA_LINE.findall(out_text)
        if not hits:
            r.errors.append('%s has no "fiml_beta.dat read" line: CFL3D did '
                            'not read the beta file' % files['output'])
        for nblk, ntot, bmin, bmax in hits:
            bmin, bmax = _float(bmin), _float(bmax)
            r.info['beta (CFL3D)'] = 'min %.5f, max %.5f' % (bmin, bmax)
            if int(nblk) != expect['nblk'] or int(ntot) != expect['ntot']:
                r.errors.append('CFL3D read %s block(s) / %s values, the file '
                                'has %d / %d' % (nblk, ntot, expect['nblk'],
                                                 expect['ntot']))
            # f10.5 的舍入误差最多 0.5e-5，留一点余量
            tol = 1.1e-5
            if not (abs(bmin - expect['bmin']) <= tol and
                    abs(bmax - expect['bmax']) <= tol):
                r.errors.append('beta min/max printed by CFL3D (%.5f, %.5f) '
                                'differ from the file (%.5f, %.5f)'
                                % (bmin, bmax, expect['bmin'], expect['bmax']))
        for line in out_text.splitlines():
            if 'ERROR' in line:
                r.errors.append('%s: %s' % (files['output'], line.strip()))
                if len(r.errors) > 12:
                    break

    # 3) 残差
    res_path = os.path.join(d, files['residual'])
    if not os.path.isfile(res_path):
        r.errors.append('%s is missing' % files['residual'])
    else:
        h = read_res(res_path)
        n = len(h['it'])
        r.info['iterations'] = '%d in %s (last %d are new)' % (
            n, files['residual'], ncyc)
        if n < ncyc:
            r.errors.append('%s has only %d iterations, expected at least '
                            '%d' % (files['residual'], n, ncyc))
        elif ncyc > 0:
            new = h['logres'][n - ncyc:]
            bad = np.sum(~np.isfinite(new))
            if bad:
                r.errors.append('%d of the %d new residuals are NaN/Inf'
                                % (bad, ncyc))
            else:
                start = h['logres'][n - ncyc - 1] if n > ncyc else new[0]
                r.info['log10(res)'] = ('%.3f at %s -> %.3f at the end '
                                        '(max %.3f)' % (
                                            start,
                                            'restart' if irest else 'step 1',
                                            new[-1], new.max()))
                c = convergence(h, int(sample['ncyc']), case.convergence)
                r.conv = c
                r.converged = c['ok']
                r.info['convergence'] = (
                    'cl %.2g, cd %.2g (relative change over the last %d '
                    'steps)%s' % (c['cl'], c['cd'], c['window'],
                                  '' if c['ok'] else ': NOT CONVERGED'))
                if not c['ok']:
                    r.warnings.append('not converged: ' + '; '.join(c['why']))
        if t0 is not None and os.path.getmtime(res_path) < t0 - 2.0:
            r.errors.append('%s is older than the run' % files['residual'])

    # 4) PLOT3D 输出
    for key in ('plt3dg', 'plt3dq'):
        p = os.path.join(d, files[key])
        if not os.path.isfile(p) or os.path.getsize(p) == 0:
            r.errors.append('%s is missing or empty' % files[key])
        elif t0 is not None and os.path.getmtime(p) < t0 - 2.0:
            r.errors.append('%s is older than the run' % files[key])

    # 屏幕输出里的异常信息（只作提示）
    log_path = os.path.join(d, RUN_LOG)
    if os.path.isfile(log_path):
        for line in _read_text(log_path).splitlines():
            s = line.strip()
            if (s.startswith('STOP') or 'signal' in s or 'Segmentation' in s
                    or 'Error' in s or 'No such file' in s
                    or 'not found' in s):
                r.warnings.append('%s: %s' % (RUN_LOG, s[:200]))
                if len(r.warnings) > 12:
                    break
    return r
