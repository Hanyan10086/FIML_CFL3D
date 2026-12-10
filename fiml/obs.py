# -*- coding: utf-8 -*-
"""观测：观测点、观测值 y、观测误差 R、观测算子 H。

    y      高保真数据（LES、实验）插值到观测点，再乘 scale（归一化换算）
    R      对角阵，sigma_n = sqrt(sigma^2 + (sigma_rel * |y_n|)^2)
    H      (nobs, ncell) 稀疏矩阵：把一个单元场线性插值到观测点，
           H(x) = H @ u（u 是样本 plot3dq.bin 里的一个变量）

H 的插值用结构网格自己的三角形（每 4 个相邻单元中心连成 2 个三角形，
与 plotting.triangles 相同），不用 Delaunay：Delaunay 会把台阶这类凹进去
的壁面两侧的点连起来。所以观测点必须落在单元中心围成的区域里
（离壁面至少半个第一层网格）。
高保真数据是散点，用 Delaunay 三角化做线性插值（与 scipy 的
LinearNDInterpolator 相同）。只做 2D（x-z 平面）。
case.yaml 里 observations 一段的写法见 cases/CBFS/case.yaml。
"""

import io
import json
import os

import numpy as np

from . import plotting

OBS_FILE = 'obs.npz'


class ObsError(Exception):
    """case.yaml 的 observations 一段有问题，或观测点不合要求"""
    pass


# ----------------------------------------------------------------------
# 读 case.yaml 的 observations 一段
# ----------------------------------------------------------------------
def _file_spec(case, v, key):
    """reference.x 等：写一个文件名（取第 1 列），或 {file: ..., column: n}
    （列从 0 数）"""
    if isinstance(v, dict):
        if 'file' not in v:
            raise ObsError('observations.reference.%s needs "file"' % key)
        return {'file': case.path(v['file']), 'column': int(v.get('column',
                                                                   0))}
    if isinstance(v, str):
        return {'file': case.path(v), 'column': 0}
    raise ObsError('observations.reference.%s must be a file name or '
                   '{file: ..., column: n}, got %r' % (key, v))


def read_config(case):
    """从 case.cfg['observations'] 读出参数并检查，返回 dict。"""
    o = case.cfg.get('observations')
    if not o:
        raise ObsError('%s has no "observations" section' % case.yaml_path)
    try:
        ref = o['reference']
        cfg = {'variable': str(o['variable']),
               'sigma': float(o['sigma']),
               'sigma_rel': float(o.get('sigma_rel', 0.0)),
               'reference': {'x': _file_spec(case, ref['x'], 'x'),
                             'z': _file_spec(case, ref['z'], 'z'),
                             'value': _file_spec(case, ref['value'], 'value'),
                             'scale': float(ref.get('scale', 1.0))}}
    except KeyError as err:
        raise ObsError('%s: missing entry observations.%s'
                       % (case.yaml_path, err.args[0]))
    if 'points_file' in o:
        cfg['points_file'] = case.path(o['points_file'])
    elif 'stations' in o and 'heights' in o:
        cfg['stations'] = [float(a) for a in o['stations']]
        cfg['heights'] = [float(a) for a in o['heights']]
        if not cfg['stations'] or not cfg['heights']:
            raise ObsError('observations.stations and heights must not be '
                           'empty')
        if min(cfg['heights']) <= 0:
            raise ObsError('observations.heights must all be > 0')
    else:
        raise ObsError('%s: give observations.stations and '
                       'observations.heights, or observations.points_file'
                       % case.yaml_path)
    if cfg['sigma'] < 0 or cfg['sigma_rel'] < 0 or \
            cfg['sigma'] + cfg['sigma_rel'] <= 0:
        raise ObsError('observations.sigma (and sigma_rel) must be >= 0, and '
                       'not both 0')
    case.var_index(cfg['variable'])     # 变量名必须在 plot3d_function_vars 里
    return cfg


# ----------------------------------------------------------------------
# 读数据文件
# ----------------------------------------------------------------------
def read_column(path, column=0):
    """读文本文件的一列（空白或逗号分隔；不是数字的行，如表头，跳过），
    或 .npy 文件（1 维数组，或 2 维数组的一列）。"""
    if not os.path.isfile(path):
        raise ObsError('data file not found: %s' % path)
    if path.endswith('.npy'):
        a = np.load(path)
        return np.asarray(a if a.ndim == 1 else a[:, column], dtype=float)
    vals = []
    skipped = 0
    with io.open(path, 'r', encoding='latin-1') as f:
        for line in f:
            tok = line.replace(',', ' ').split()
            if not tok:
                continue
            try:
                vals.append(float(tok[column]))
            except (ValueError, IndexError):
                skipped += 1
                if vals:            # 数据中间出现读不了的行：文件有问题
                    raise ObsError('%s: cannot read column %d of line %r'
                                   % (path, column, line.strip()))
    if not vals:
        raise ObsError('%s: no numbers in column %d' % (path, column))
    return np.array(vals)


def read_points_file(path):
    """观测点文件：两列 x z（空白或逗号分隔，可以有表头）"""
    return np.column_stack([read_column(path, 0), read_column(path, 1)])


# ----------------------------------------------------------------------
# 观测点
# ----------------------------------------------------------------------
def wall_line(grid):
    """下壁面：第 1 个网格最下面一条节点线（k = 1），返回 (x, z)"""
    b = grid.blocks[0]
    xw, zw = b.x[0, 0, :], b.z[0, 0, :]
    if not np.all(np.diff(xw) > 0):
        raise ObsError('the k = 1 node line of grid 1 is not ordered by x, '
                       'so stations/heights cannot be used; give '
                       'observations.points_file instead')
    return xw, zw


def station_points(grid, stations, heights):
    """站位 x 列表 x 离壁高度列表 -> (npts, 2) 的 (x, z)，站位在外层循环"""
    xw, zw = wall_line(grid)
    pts = []
    for xs in stations:
        if not xw[0] <= xs <= xw[-1]:
            raise ObsError('station x = %g is outside the wall line '
                           '[%g, %g]' % (xs, xw[0], xw[-1]))
        z0 = np.interp(xs, xw, zw)
        for h in heights:
            pts.append([xs, z0 + h])
    return np.array(pts)


# ----------------------------------------------------------------------
# 观测算子 H
# ----------------------------------------------------------------------
def _locate(cx, cz, tris, px, pz, tol=1e-10, nnear=32):
    """找每个点所在的三角形和重心坐标。返回 (tri_index, lam)，
    lam 形状 (npts, 3)；不在任何三角形里的点 tri_index = -1。"""
    from scipy.spatial import cKDTree
    ax, az = cx[tris[:, 0]], cz[tris[:, 0]]
    bx, bz = cx[tris[:, 1]] - ax, cz[tris[:, 1]] - az
    qx, qz = cx[tris[:, 2]] - ax, cz[tris[:, 2]] - az
    det = bx * qz - bz * qx
    tree = cKDTree(np.column_stack([(cx[tris].sum(1)) / 3.0,
                                    (cz[tris].sum(1)) / 3.0]))
    found = -np.ones(len(px), dtype=int)
    lam = np.zeros((len(px), 3))

    def bary(t, x, z):
        rx, rz = x - ax[t], z - az[t]
        l1 = (rx * qz[t] - rz * qx[t]) / det[t]
        l2 = (bx[t] * rz - bz[t] * rx) / det[t]
        return 1.0 - l1 - l2, l1, l2

    for n in range(len(px)):
        # 先查离得最近的 nnear 个三角形，找不到再查全部
        for cand in (tree.query([px[n], pz[n]], k=min(nnear, len(tris)))[1],
                     np.arange(len(tris))):
            cand = np.atleast_1d(cand)
            l0, l1, l2 = bary(cand, px[n], pz[n])
            inside = (l0 >= -tol) & (l1 >= -tol) & (l2 >= -tol)
            if inside.any():
                k = int(np.argmax(inside))
                found[n] = cand[k]
                lam[n] = (l0[k], l1[k], l2[k])
                break
    return found, lam


def build_h(grid, points):
    """(nobs, ncell) 的稀疏插值矩阵 H，每行 3 个非零（重心坐标）"""
    from scipy.sparse import csr_matrix
    if not grid.i2d:
        raise ObsError('the observation operator is implemented for 2D '
                       '(x-z) grids only')
    tris = plotting.triangles(grid)
    t, lam = _locate(grid.x, grid.z, tris, points[:, 0], points[:, 1])
    out = np.where(t < 0)[0]
    if out.size:
        raise ObsError('%d observation point(s) are not inside the region '
                       'covered by the cell centers (too close to a wall, '
                       'or outside the domain), e.g. (x, z) = %s'
                       % (out.size, ', '.join('(%.4f, %.4f)' % tuple(points[i])
                                              for i in out[:5])))
    nobs = len(points)
    rows = np.repeat(np.arange(nobs), 3)
    cols = tris[t].ravel()
    return csr_matrix((lam.ravel(), (rows, cols)), shape=(nobs, grid.ncell))


def interpolate_scattered(x, z, v, points):
    """散点数据 (x, z, v) 线性插值到 points（Delaunay），区域外为 NaN"""
    from scipy.interpolate import LinearNDInterpolator
    return LinearNDInterpolator(np.column_stack([x, z]), v)(points)


# ----------------------------------------------------------------------
# 组装
# ----------------------------------------------------------------------
class Observations(object):
    """属性：points (nobs, 2)，y (nobs,)，sigma (nobs,)，H（稀疏），
    variable（变量名），config（read_config 的结果），labels（每个点的
    说明，如 'x=3 h=0.15'）"""

    def __init__(self, points, y, sigma, H, variable, config, labels):
        self.points = points
        self.y = y
        self.sigma = sigma
        self.H = H
        self.variable = variable
        self.config = config
        self.labels = labels

    @property
    def nobs(self):
        return len(self.y)

    @property
    def R(self):
        """观测误差协方差（对角阵，稠密）"""
        return np.diag(self.sigma ** 2)

    def apply(self, field):
        """H @ field；field 可以是 (ncell,) 或 (ncell, nsamples)"""
        return self.H.dot(field)

    def model_values(self, case, sample_dir):
        """读一个样本目录里的 plot3dq.bin，返回观测点上的模型值 H(x)"""
        from .solution import Solution
        for name in (case.inp.files['plt3dg'], case.inp.files['plt3dq']):
            if not os.path.isfile(os.path.join(sample_dir, name)):
                raise ObsError('%s not found in %s (is this a finished CFL3D '
                               'run directory?)' % (name, sample_dir))
        sol = Solution(sample_dir, case.inp.files['plt3dg'],
                       case.inp.files['plt3dq'], two_d=case.grid.i2d)
        sol.check_grid(case.grid)
        return self.apply(sol.var(case.var_index(self.variable)))

    def misfit(self, hx):
        """J = mean(((y - Hx) / sigma)^2)；hx 为 (nobs,) 或 (nobs, n)"""
        hx = np.asarray(hx, dtype=float)
        if hx.ndim == 1:
            hx = hx[:, None]
        r = (self.y[:, None] - hx) / self.sigma[:, None]
        return np.mean(r ** 2, axis=0)

    def summary(self):
        c = self.config
        if 'points_file' in c:
            where = 'from %s' % c['points_file']
        else:
            where = '%d stations x %d heights' % (len(c['stations']),
                                                  len(c['heights']))
        ref = c['reference']
        return '\n'.join([
            'obs      : %d points (%s), variable %s'
            % (self.nobs, where, self.variable),
            'reference: %s (x), %s (z), %s (value), scale %g'
            % (ref['x']['file'], ref['z']['file'], ref['value']['file'],
               ref['scale']),
            'y        : min %.4f, max %.4f' % (self.y.min(), self.y.max()),
            'sigma    : %g absolute + %g relative -> %.4f to %.4f'
            % (c['sigma'], c['sigma_rel'], self.sigma.min(),
               self.sigma.max())])


def build(case, cfg=None):
    """按 case.yaml 的 observations 一段建好 Observations"""
    if cfg is None:
        cfg = read_config(case)
    grid = case.grid
    if 'points_file' in cfg:
        points = read_points_file(cfg['points_file'])
        labels = ['x=%g z=%g' % tuple(p) for p in points]
        xw, zw = wall_line(grid)
        inside = (points[:, 0] >= xw[0]) & (points[:, 0] <= xw[-1])
        below = inside & (points[:, 1] <= np.interp(points[:, 0], xw, zw))
        if below.any():
            raise ObsError('%d point(s) in %s are below the lower wall'
                           % (below.sum(), cfg['points_file']))
    else:
        points = station_points(grid, cfg['stations'], cfg['heights'])
        labels = ['x=%g h=%g' % (s, h) for s in cfg['stations']
                  for h in cfg['heights']]
    H = build_h(grid, points)

    ref = cfg['reference']
    rx = read_column(ref['x']['file'], ref['x']['column'])
    rz = read_column(ref['z']['file'], ref['z']['column'])
    rv = read_column(ref['value']['file'], ref['value']['column'])
    if not (rx.size == rz.size == rv.size):
        raise ObsError('reference files have different lengths: x %d, z %d, '
                       'value %d' % (rx.size, rz.size, rv.size))
    y = interpolate_scattered(rx, rz, rv, points) * ref['scale']
    bad = np.where(~np.isfinite(y))[0]
    if bad.size:
        raise ObsError('%d observation point(s) are outside the reference '
                       'data, e.g. (x, z) = %s'
                       % (bad.size, ', '.join('(%.4f, %.4f)'
                                              % tuple(points[i])
                                              for i in bad[:5])))
    sigma = np.sqrt(cfg['sigma'] ** 2 + (cfg['sigma_rel'] * np.abs(y)) ** 2)
    return Observations(points, y, sigma, H, cfg['variable'], cfg, labels)


# ----------------------------------------------------------------------
# 存取
# ----------------------------------------------------------------------
def save(path, ob):
    H = ob.H.tocsr()
    np.savez(path, points=ob.points, y=ob.y, sigma=ob.sigma,
             H_data=H.data, H_indices=H.indices, H_indptr=H.indptr,
             H_shape=np.array(H.shape), variable=ob.variable,
             config=json.dumps(ob.config), labels=np.array(ob.labels))


def load(path, grid=None):
    from scipy.sparse import csr_matrix
    d = np.load(path)
    H = csr_matrix((d['H_data'], d['H_indices'], d['H_indptr']),
                   shape=tuple(d['H_shape']))
    if grid is not None and H.shape[1] != grid.ncell:
        raise ObsError('%s: H has %d columns, the grid has %d cells'
                       % (path, H.shape[1], grid.ncell))
    return Observations(d['points'], d['y'], d['sigma'], H,
                        str(d['variable']), json.loads(str(d['config'])),
                        [str(s) for s in d['labels']])


def write_csv(path, ob):
    """观测点表：x、z、y、sigma、编号、说明。
    前两列是 x、z，所以这个文件改过之后可以直接当 points_file 用。"""
    with open(path, 'w') as f:
        f.write('x,z,y,sigma,n,label\n')
        for n in range(ob.nobs):
            f.write('%.6f,%.6f,%.6f,%.6f,%d,%s\n'
                    % (ob.points[n, 0], ob.points[n, 1], ob.y[n], ob.sigma[n],
                       n + 1, ob.labels[n].replace(' ', '/')))
