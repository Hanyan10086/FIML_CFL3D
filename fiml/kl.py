# -*- coding: utf-8 -*-
"""先验：beta 的对数正态随机场和它的 KL（Karhunen-Loeve）模态。

    log beta(x) = sum_i  omega_i * sqrt(lambda_i) * phi_i(x),   omega_i ~ N(0, 1)

这和 DAFI 的 random_field.LogNormal(modes, median=1) 是同一个形式：
本模块存的 modes 就是 sqrt(lambda_i) * phi_i（每个单元一行、每个模态一列），
beta = exp(modes @ omega)。反演（EnKF）的状态向量就是 omega。

log beta 的协方差（只做 2D，x-z 平面）：
    C(x, x') = s(x) s(x') exp(-(dx/Lx)^2/2 - (dz/Lz)^2/2)
    s(x)     = sigma * w(x)
w(x) 是修正区域的窗函数：区域内部为 1，在区域边界内侧 taper 宽度里
平滑地降到 0（smoothstep），区域外为 0，所以区域外 beta 严格等于 1。

为什么不直接用 DAFI 的 calc_kl_modes：它要建 单元数 x 单元数 的稠密矩阵
（CBFS 41472 个单元 -> 13.8 GB），放不下。这里的做法：
  1. 把每个块里相邻的单元合并成小片，每片当一个“支撑点”：
     位置 = 片内单元中心的面积加权平均，权重 = 片内单元面积之和
     （只算窗函数 > 0 的单元）。默认自动合并：沿 j、沿 k 一直合并到
     片的跨度达到相关长度的 piece 倍（默认 0.2）；也可以给固定的
     stride (sj, sk)；
  2. 在支撑点上解离散的 KL 特征值问题（Nystrom 方法）
         sum_m C(p_n, p_m) w_m phi(p_m) = lambda phi(p_n)
     对称化：A = W^1/2 C W^1/2，A v = lambda v，phi = W^-1/2 v；
  3. 用同一个积分方程把模态算回每个单元：
         phi_i(x) = (1 / lambda_i) sum_m C(x, p_m) w_m phi_i(p_m)
这样算出的模态与核函数一致；支撑点越密，越接近在全部单元上直接求解。
case.yaml 里 prior 一段的写法见 cases/CBFS/case.yaml。
"""

import json

import numpy as np

KL_FILE = 'kl_modes.npz'


class PriorError(Exception):
    """case.yaml 的 prior 一段有问题，或 KL 计算失败"""
    pass


# ----------------------------------------------------------------------
# 读 case.yaml 的 prior 一段
# ----------------------------------------------------------------------
def read_config(case):
    """从 case.cfg['prior'] 读出参数并检查，返回 dict。"""
    p = case.cfg.get('prior')
    if not p:
        raise PriorError('%s has no "prior" section' % case.yaml_path)

    def floats(key, n):
        v = p.get(key)
        if not isinstance(v, (list, tuple)) or len(v) != n:
            raise PriorError('prior.%s must be a list of %d numbers, got %r'
                             % (key, n, v))
        return [float(a) for a in v]

    try:
        cfg = {'sigma': float(p['sigma']),
               'length': floats('length', 2),
               'region': floats('region', 4),
               'taper': float(p.get('taper', 0.0)),
               'nmodes': int(p['nmodes']),
               'piece': float(p.get('piece', 0.2))}
        st = p.get('stride', 'auto')
        cfg['stride'] = 'auto' if st == 'auto' else \
            [int(a) for a in floats('stride', 2)]
    except KeyError as err:
        raise PriorError('%s: missing entry prior.%s'
                         % (case.yaml_path, err.args[0]))
    x0, x1, z0, z1 = cfg['region']
    bad = []
    if cfg['sigma'] <= 0:
        bad.append('prior.sigma must be > 0')
    if min(cfg['length']) <= 0:
        bad.append('prior.length: both length scales must be > 0')
    if not (x1 > x0 and z1 > z0):
        bad.append('prior.region must be [xmin, xmax, zmin, zmax] with '
                   'xmax > xmin and zmax > zmin')
    if cfg['taper'] < 0 or 2 * cfg['taper'] > min(x1 - x0, z1 - z0):
        bad.append('prior.taper must be >= 0 and at most half the region '
                   'size')
    if cfg['nmodes'] < 1:
        bad.append('prior.nmodes must be >= 1')
    if cfg['stride'] != 'auto' and min(cfg['stride']) < 1:
        bad.append('prior.stride: both entries must be >= 1')
    if not 0 < cfg['piece'] <= 1:
        bad.append('prior.piece must be in (0, 1]')
    if bad:
        raise PriorError('%s:\n  - %s' % (case.yaml_path, '\n  - '.join(bad)))
    return cfg


# ----------------------------------------------------------------------
# 窗函数和核函数
# ----------------------------------------------------------------------
def _smoothstep(t):
    """0 -> 0，1 -> 1，两端导数为 0（3t^2 - 2t^3）"""
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def window(x, z, region, taper):
    """修正区域的窗函数 w(x, z)：区域内部 1，边界内侧 taper 宽度里平滑
    降到 0，区域外 0。taper = 0 时就是硬边界。"""
    x0, x1, z0, z1 = region
    x = np.asarray(x, dtype=float)
    z = np.asarray(z, dtype=float)
    if taper <= 0:
        return ((x >= x0) & (x <= x1) & (z >= z0) & (z <= z1)).astype(float)
    return (_smoothstep((x - x0) / taper) * _smoothstep((x1 - x) / taper)
            * _smoothstep((z - z0) / taper) * _smoothstep((z1 - z) / taper))


def correlation(xa, za, xb, zb, length):
    """平方指数相关函数，返回 len(xa) x len(xb) 的矩阵"""
    lx, lz = length
    dx = (np.asarray(xa)[:, None] - np.asarray(xb)[None, :]) / lx
    dz = (np.asarray(za)[:, None] - np.asarray(zb)[None, :]) / lz
    return np.exp(-0.5 * (dx * dx + dz * dz))


# ----------------------------------------------------------------------
# 支撑点
# ----------------------------------------------------------------------
def _auto_cuts(c1, c2, limit):
    """沿第 2 维（数组的列）合并：从左往右，片的跨度（两个归一化坐标
    c1、c2 中较大的那个，各行一起看，NaN 不算）一超过 limit 就切一刀。
    返回切点列表 [0, ..., n]。"""
    n = c1.shape[1]
    cuts = [0]
    lo1 = hi1 = c1[:, 0]
    lo2 = hi2 = c2[:, 0]
    for j in range(1, n):
        n_lo1, n_hi1 = np.fmin(lo1, c1[:, j]), np.fmax(hi1, c1[:, j])
        n_lo2, n_hi2 = np.fmin(lo2, c2[:, j]), np.fmax(hi2, c2[:, j])
        ext = np.concatenate([n_hi1 - n_lo1, n_hi2 - n_lo2])
        ext = ext[np.isfinite(ext)]
        if ext.size and ext.max() > limit:
            cuts.append(j)
            lo1 = hi1 = c1[:, j]
            lo2 = hi2 = c2[:, j]
        else:
            lo1, hi1, lo2, hi2 = n_lo1, n_hi1, n_lo2, n_hi2
    cuts.append(n)
    return cuts


def support_points(grid, active, stride, length, piece=0.2):
    """把每个块里相邻的单元合并成小片，每片一个支撑点。

    active  (ncell,) bool，窗函数 > 0 的单元；只有它们参与合并
    stride  'auto'：沿 j、沿 k 分别合并到片在 x/Lx、z/Lz 上的跨度
            超过 piece 为止（网格密的地方合并得多，稀的地方合并得少）；
            或 (sj, sk)：每 sj 个 j、sk 个 k 合成一片
    返回 (px, pz, pw, ex, ez)：位置、权重（片内面积之和）、片在 x 和 z
    方向的跨度除以相关长度（用来检查片是否比相关长度小得多）。
    """
    lx, lz = length
    px, pz, pw, ex, ez = [], [], [], [], []
    for n, b in enumerate(grid.blocks):
        ic, kc, jc = b.cell_shape
        sl = grid.block_slice(n)
        A = active[sl].reshape(kc, jc)          # 2D：ic = 1，下标 [k, j]
        if not A.any():
            continue
        X = grid.x[sl].reshape(kc, jc)
        Z = grid.z[sl].reshape(kc, jc)
        W = grid.weights[sl].reshape(kc, jc)
        if stride == 'auto':
            xn = np.where(A, X / lx, np.nan)    # 归一化坐标，不活动的单元不算
            zn = np.where(A, Z / lz, np.nan)
            jcuts = _auto_cuts(xn, zn, piece)          # 沿 j
            kcuts = _auto_cuts(zn.T, xn.T, piece)      # 沿 k
        else:
            sj, sk = stride
            jcuts = list(range(0, jc, sj)) + [jc]
            kcuts = list(range(0, kc, sk)) + [kc]
        for k0, k1 in zip(kcuts[:-1], kcuts[1:]):
            for j0, j1 in zip(jcuts[:-1], jcuts[1:]):
                a = A[k0:k1, j0:j1]
                if not a.any():
                    continue
                xs = X[k0:k1, j0:j1][a]
                zs = Z[k0:k1, j0:j1][a]
                ws = W[k0:k1, j0:j1][a]
                wsum = ws.sum()
                px.append(np.dot(xs, ws) / wsum)
                pz.append(np.dot(zs, ws) / wsum)
                pw.append(wsum)
                ex.append((xs.max() - xs.min()) / lx)
                ez.append((zs.max() - zs.min()) / lz)
    return (np.array(px), np.array(pz), np.array(pw), np.array(ex),
            np.array(ez))


# ----------------------------------------------------------------------
# 计算 KL 模态
# ----------------------------------------------------------------------
MAX_SUPPORT = 8000      # 支撑点上限：8000^2 * 8 字节 = 512 MB，eigh 还要几份


class KLModes(object):
    """KL 模态。属性：

      modes      (ncell, nmodes)  sqrt(lambda_i) * phi_i，log beta = modes @ omega
      eigvals    (nmodes,)        lambda_i（降序）
      coverage   (nmodes,)        前 i 个模态占总方差（面积加权）的比例
      sigma      (ncell,)         s(x) = sigma * w(x)，log beta 的先验标准差
      config     dict             prior 的参数（read_config 的结果）
      info       dict             支撑点个数、正交误差等检查量
    """

    def __init__(self, modes, eigvals, coverage, sigma, config, info):
        self.modes = modes
        self.eigvals = eigvals
        self.coverage = coverage
        self.sigma = sigma
        self.config = config
        self.info = info

    @property
    def nmodes(self):
        return self.modes.shape[1]

    def log_beta(self, omega):
        """omega: (nmodes,) 或 (nmodes, nsamples) -> log beta"""
        return np.dot(self.modes, omega)

    def beta(self, omega):
        return np.exp(self.log_beta(omega))

    def summary(self):
        c = self.config
        i = self.info
        lines = ['prior    : log beta ~ GP, sigma = %g, length (Lx, Lz) = '
                 '(%g, %g)' % (c['sigma'], c['length'][0], c['length'][1]),
                 'region   : x in [%g, %g], z in [%g, %g], taper %g; '
                 '%d cells with beta free (sigma > 0)'
                 % (tuple(c['region']) + (c['taper'], i['active_cells'])),
                 'support  : %s -> %d points; largest piece / length '
                 '= %.2f (x), %.2f (z)'
                 % ('automatic, piece %g' % c['piece'] if c['stride'] == 'auto'
                    else 'stride %s' % c['stride'], i['support_points'],
                    i['piece_x'], i['piece_z']),
                 'modes    : %d, coverage %.4f (of the variance on the '
                 'support points)' % (self.nmodes, self.coverage[-1]),
                 '           variance kept on the full grid: %.4f '
                 '(area weighted)' % i['variance_kept'],
                 '           orthonormality on the full grid: max |G - I| '
                 '= %.2e' % i['ortho_error']]
        lines += ['  WARNING: ' + m for m in i.get('warnings', [])]
        cov = self.coverage
        marks = [n for n in (5, 10, 20, 30, 50, 100) if n < self.nmodes]
        if marks:
            lines.append('           coverage by modes: ' + ', '.join(
                '%d: %.3f' % (n, cov[n - 1]) for n in marks))
        return '\n'.join(lines)


def compute(grid, cfg, chunk=2000):
    """按 cfg（read_config 的结果）算 KL 模态，返回 KLModes。"""
    from scipy.linalg import eigh

    if not grid.i2d:
        raise PriorError('KL modes are implemented for 2D (x-z) grids only')
    length = cfg['length']
    sig = cfg['sigma'] * window(grid.x, grid.z, cfg['region'], cfg['taper'])
    active = np.where(sig > 0)[0]
    if active.size == 0:
        raise PriorError('no cell lies inside prior.region %s'
                         % cfg['region'])

    # 1) 支撑点（只用窗函数 > 0 的单元）
    px, pz, pw, ex, ez = support_points(grid, sig > 0, cfg['stride'], length,
                                        cfg['piece'])
    ps = cfg['sigma'] * window(px, pz, cfg['region'], cfg['taper'])
    keep = ps > 0               # 片的重心正好落在区域外的极少数情况
    px, pz, pw, ps, ex, ez = (a[keep] for a in (px, pz, pw, ps, ex, ez))
    npt = px.size
    if npt > MAX_SUPPORT:
        raise PriorError('%d support points (limit %d): use a larger '
                         'prior.piece (or prior.stride), or a smaller region'
                         % (npt, MAX_SUPPORT))
    nmodes = cfg['nmodes']
    if nmodes >= npt:
        raise PriorError('prior.nmodes = %d but there are only %d support '
                         'points: use a smaller prior.stride or fewer modes'
                         % (nmodes, npt))

    # 2) 支撑点上的对称特征值问题 A v = lambda v
    sw = np.sqrt(pw)
    A = (sw * ps)[:, None] * correlation(px, pz, px, pz, length) \
        * (sw * ps)[None, :]
    lam_all, V = eigh(A)
    lam_all = lam_all[::-1]
    V = V[:, ::-1]
    total = np.sum(pw * ps ** 2)            # = trace(A) = 面积加权的总方差
    lam = lam_all[:nmodes]
    if lam[-1] <= 0:
        raise PriorError('eigenvalue %d is not positive (%.3e): use fewer '
                         'modes' % (nmodes, lam[-1]))
    coverage = np.cumsum(lam) / total
    phi_p = V[:, :nmodes] / sw[:, None]     # 支撑点上的 phi，sum w phi^2 = 1
    # 定符号：绝对值最大的那个值取正（不同机器上 LAPACK 给的符号可能不同）
    imax = np.argmax(np.abs(phi_p), axis=0)
    phi_p *= np.sign(phi_p[imax, np.arange(nmodes)])[None, :]

    # 3) Nystrom：算回每个单元（分块做，省内存）
    phi = np.zeros((grid.ncell, nmodes))
    rhs = (pw * ps)[:, None] * phi_p / lam[None, :]
    for c0 in range(0, active.size, chunk):
        ii = active[c0:c0 + chunk]
        kx = correlation(grid.x[ii], grid.z[ii], px, pz, length)
        phi[ii] = sig[ii][:, None] * np.dot(kx, rhs)

    # 检查：全网格上的正交性、保留的方差
    w = grid.weights
    G = np.dot((phi * w[:, None]).T, phi)
    ortho = float(np.abs(G - np.eye(nmodes)).max())
    modes = phi * np.sqrt(lam)[None, :]
    var_kept = float(np.sum(w * np.sum(modes ** 2, axis=1))
                     / np.sum(w * sig ** 2))
    info = {'active_cells': int(active.size), 'support_points': int(npt),
            'piece_x': float(ex.max()), 'piece_z': float(ez.max()),
            'ortho_error': ortho, 'variance_kept': var_kept}
    # 片的跨度超过相关长度的一半、或正交误差超过 2% 时，支撑点太稀，
    # 模态已经不准（在 CBFS 网格上与逐单元直接求解比较得出的经验界限）
    warn = []
    if max(info['piece_x'], info['piece_z']) > 0.5:
        warn.append('support pieces are larger than half a length scale: '
                    'use a smaller prior.piece / prior.stride (if single '
                    'cells are that large, the grid is too coarse for these '
                    'length scales)')
    if ortho > 0.02:
        warn.append('modes are not orthonormal on the full grid (%.2e): use '
                    'a smaller prior.piece / prior.stride' % ortho)
    info['warnings'] = warn
    return KLModes(modes, lam, coverage, sig, dict(cfg), info)


# ----------------------------------------------------------------------
# 存取
# ----------------------------------------------------------------------
def _grid_check(grid):
    """网格的指纹：单元数和单元中心坐标之和，读回时核对是不是同一套网格"""
    return np.array([grid.ncell, grid.x.sum(), grid.z.sum(),
                     grid.weights.sum()])


def save(path, kl, grid):
    np.savez(path, modes=kl.modes, eigvals=kl.eigvals, coverage=kl.coverage,
             sigma=kl.sigma, config=json.dumps(kl.config),
             info=json.dumps(kl.info), grid_check=_grid_check(grid))


def load(path, grid=None):
    """读 save 存的文件；给了 grid 就核对网格是否一致"""
    d = np.load(path)
    if grid is not None:
        ref = d['grid_check']
        now = _grid_check(grid)
        if ref[0] != now[0] or not np.allclose(ref[1:], now[1:], rtol=1e-10):
            raise PriorError('%s was computed on a different grid' % path)
    return KLModes(d['modes'], d['eigvals'], d['coverage'], d['sigma'],
                   json.loads(str(d['config'])), json.loads(str(d['info'])))
