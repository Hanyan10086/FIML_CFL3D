# -*- coding: utf-8 -*-
"""读 Fortran 顺序无格式（sequential, unformatted）文件。

gfortran 写出的每个记录（一条 write 语句）在磁盘上是：
    [4 字节整数 n] [n 字节数据] [4 字节整数 n]
n 是这个记录的数据字节数。这里把整个文件读进内存，再按记录切开。
字节序（little/big endian）由第一个记录的长度标记自动判断。
"""

import numpy as np


def read_records(path):
    """读出文件里的全部记录。

    返回 (records, endian)：
      records  列表，每个元素是一个记录的数据（memoryview，不含两端的长度标记）
      endian   '<'（little endian，x86 Linux 的默认）或 '>'
    """
    with open(path, 'rb') as f:
        buf = f.read()
    size = len(buf)
    if size < 8:
        raise ValueError('%s: file is too small (%d bytes) to be a Fortran '
                         'unformatted file' % (path, size))

    def marker(pos, endian):
        return int(np.frombuffer(buf, dtype=endian + 'i4', count=1,
                                 offset=pos)[0])

    # 第一个记录：前后两个长度标记必须相等，用它判断字节序
    endian = None
    for e in ('<', '>'):
        n0 = marker(0, e)
        if 0 <= n0 <= size - 8 and marker(4 + n0, e) == n0:
            endian = e
            break
    if endian is None:
        raise ValueError('%s: the first record marker is not valid; this is '
                         'not a Fortran sequential unformatted file' % path)

    view = memoryview(buf)
    records = []
    pos = 0
    while pos < size:
        if pos + 8 > size:
            raise ValueError('%s: %d stray bytes at the end of the file'
                             % (path, size - pos))
        n = marker(pos, endian)
        end = pos + 4 + n
        if n < 0 or end + 4 > size or marker(end, endian) != n:
            raise ValueError('%s: broken record (number %d) at byte %d'
                             % (path, len(records) + 1, pos))
        records.append(view[pos + 4:end])
        pos = end + 4
    return records, endian


def ints(record, endian):
    """把一个记录当作 4 字节整数数组读出"""
    return np.frombuffer(record, dtype=endian + 'i4')


def reals(record, count, prec, endian):
    """把记录的前 count 个数当作实数读出（prec = 4 单精度 / 8 双精度），
    返回 float64 数组。"""
    dtype = endian + ('f8' if prec == 8 else 'f4')
    return np.frombuffer(record, dtype=dtype, count=count).astype(np.float64)


def real_size(nbytes, ncoord, npts, allow_iblank=True):
    """判断一个坐标/变量记录里实数的字节数，以及后面有没有 iblank。

    记录里是 ncoord 个长度为 npts 的实数数组；网格文件后面可能再跟一个
    4 字节整数的 iblank 数组（allow_iblank=True 时才考虑这种情况）。
    返回 (每个实数的字节数 4 或 8, 有没有 iblank)；长度对不上时返回
    (None, None)。
    """
    for prec in (8, 4):
        if nbytes == ncoord * npts * prec:
            return prec, False
        if allow_iblank and nbytes == ncoord * npts * prec + 4 * npts:
            return prec, True
    return None, None
