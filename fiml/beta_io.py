# -*- coding: utf-8 -*-
"""写/读 fiml_beta.dat。格式与 twoeqn.F 里 rdfiml 的读法一致：

  nblk                       文件里的块数
  然后每个块：
    nb  jc  kc  ic           CFL3D 块号（最细层）和单元数 jdim-1, kdim-1, idim-1
    jc*kc*ic 个 beta 值       j 最快，然后 k，然后 i；这里每行写一个

要点（都是 rdfiml 的要求）：
  - 每个块头另起一行，每块正好 jc*kc*ic 个值，最后一块之后不能再有数
  - beta 必须 > 0 且有限
  - CFL3D 粗网格层的块不写，rdfiml 会让它们取 beta = 1
"""

import os

import numpy as np

BETA_FILE = 'fiml_beta.dat'


def write_beta(path, grid, beta, fmt='%.10e'):
    """把 beta（长度 grid.ncell，统一单元顺序）写成 rdfiml 能读的文件。

    先写到临时文件再改名，写到一半出错也不会留下半个文件。
    返回一个 dict：nblk, ntot, bmin, bmax（检查 CFL3D 输出时用）。
    """
    beta = np.asarray(beta, dtype=np.float64).ravel()
    if beta.size != grid.ncell:
        raise ValueError('beta has %d values, the grid has %d cells'
                         % (beta.size, grid.ncell))
    if not np.all(np.isfinite(beta)):
        raise ValueError('beta has %d NaN/Inf values'
                         % np.sum(~np.isfinite(beta)))
    if np.any(beta <= 0.0):
        raise ValueError('beta has %d values <= 0 (min %g)'
                         % (np.sum(beta <= 0.0), beta.min()))

    tmp = path + '.tmp'
    with open(tmp, 'w') as f:
        f.write('%d\n' % len(grid.blocks))
        for n, b in enumerate(grid.blocks):
            ic, kc, jc = b.cell_shape
            f.write('%d %d %d %d\n' % (b.nbl, jc, kc, ic))
            np.savetxt(f, beta[grid.block_slice(n)], fmt=fmt)
    os.replace(tmp, path)
    return {'nblk': len(grid.blocks), 'ntot': int(beta.size),
            'bmin': float(beta.min()), 'bmax': float(beta.max())}


def read_beta(path):
    """读 fiml_beta.dat（测试和事后查看用）。

    返回 (headers, values)：headers 是 [(nb, jc, kc, ic), ...]，
    values 是按文件顺序拼起来的全部 beta（与 write_beta 的输入同序）。
    检查的项目与 rdfiml 相同：块头完整、值的个数正好、没有多余的数、
    beta > 0 且有限。
    """
    with open(path, 'r') as f:
        tokens = f.read().split()
    pos = 0

    def take(n, what):
        if pos + n > len(tokens):
            raise ValueError('%s: file ends inside %s' % (path, what))
        return tokens[pos:pos + n]

    nblk = int(take(1, 'the block count')[0])
    pos += 1
    if nblk < 1:
        raise ValueError('%s: bad block count %d' % (path, nblk))
    headers = []
    chunks = []
    for n in range(nblk):
        nb, jc, kc, ic = [int(t) for t in take(4, 'block header %d' % (n + 1))]
        pos += 4
        nc = jc * kc * ic
        chunks.append(np.array(take(nc, 'block %d' % (n + 1)), dtype=float))
        pos += nc
        headers.append((nb, jc, kc, ic))
    if pos != len(tokens):
        raise ValueError('%s: %d values more than the block headers say'
                         % (path, len(tokens) - pos))
    values = np.concatenate(chunks)
    if not np.all(np.isfinite(values)) or np.any(values <= 0.0):
        raise ValueError('%s: beta must be > 0 and finite' % path)
    return headers, values
