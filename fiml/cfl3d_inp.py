# -*- coding: utf-8 -*-
"""解析 CFL3D 输入文件（.inp），并能改 NCYC、IREST 后另存。

这里只取 FIML 用得到的量，不是完整的 CFL3D 输入解析器：
  - 第 2-14 行的 13 个文件名（CFL3D main.F 第 510-522 行按固定顺序读）
  - 关键字段（第一列为 '>' 的行与第一列为 '<' 的行之间）
  - 几张表里的数：XMACH 行、DT 行、NGRID 行、每个网格的 NCG 行和
    IDIM/JDIM/KDIM 行、MSEQ 行、NCYC 行
表的位置靠表头行的第一个词找（例如第一个词是 NCYC 的行），数据在表头
的下一行（每个网格一行的表就是下面几行），按列的位置取值。

修改只有两种：改最细一级的 NCYC（NCYC 表的最后一行；网格序列 MSEQ > 1
时前面几行是粗网格的步数，原样保留），改 IREST（DT 表数据行的第 2 个数）。
只替换这两个数，其它字符一律原样保留（包括 Windows 的 CRLF 换行），
所以模板 inp 可以直接从 Windows 拷过来用。
"""

import io
import re

# CFL3D main.F 第 510-522 行读这 13 个文件名的变量名（顺序固定）。
# CFL3D 用 '(a60)' 读，所以文件名不能超过 60 个字符。
IO_FILE_KEYS = ('grid', 'plt3dg', 'plt3dq', 'output', 'residual', 'turbres',
                'blomx', 'output2', 'printout', 'pplunge', 'ovrlap', 'patch',
                'restrt')


class InpError(Exception):
    """输入文件读不懂或不符合 FIML 的要求"""
    pass


def _num(text):
    """把 Fortran 写法的数（可能是 1.0d-3、000、02 这类）转成 float"""
    return float(text.replace('d', 'e').replace('D', 'e'))


def _int(text):
    return int(round(_num(text)))


class Cfl3dInput(object):
    """一个 CFL3D 输入文件。读入后可用的属性：

      path, text           文件路径和全文（原样）
      files                13 个文件名，例如 files['grid'], files['restrt']
      keywords             关键字段，名字小写 -> 值（字符串），如 {'ifiml': '1'}
      title                标题行
      xmach, alpha, reue, ialph
      dt, irest
      ngrid                带符号：< 0 表示网格文件是 PLOT3D 格式
      nplot3d, nprint, nwrest, i2d
      ncg, iem             每个网格一个值的列表
      ivisc                每个网格一个 (ivisc_i, ivisc_j, ivisc_k)
      dims                 每个网格一个 (idim, jdim, kdim)（节点数）
      mseq
      ncyc                 列表，MSEQ 个数（每个网格序列层一个）
    """

    def __init__(self, path):
        self.path = path
        # latin-1 把每个字节一一对应成一个字符，读进来再写回去字节完全不变；
        # newline='' 让 Python 不改动换行符（保留 CRLF）
        with io.open(path, 'r', encoding='latin-1', newline='') as f:
            self.text = f.read()
        self._lines = self.text.splitlines(True)          # 每行带换行符
        self._L = [ln.rstrip('\r\n') for ln in self._lines]
        self._parse()

    # ------------------------------------------------------------------
    # 解析
    # ------------------------------------------------------------------
    def _parse(self):
        L = self._L
        if len(L) < 16:
            raise InpError('%s: too short for a CFL3D input file' % self.path)

        # 1) 第 1 行是任意标题（如 "I/O FILES"），第 2-14 行是 13 个文件名
        self.files = {}
        for n, key in enumerate(IO_FILE_KEYS):
            self.files[key] = L[1 + n][:60].strip()

        # 2) 关键字段：第 15 行第一列是 '>' 时，到第一列是 '<' 的行为止
        self.keywords = {}
        pos = 14
        if L[pos].startswith('>'):
            pos += 1
            while pos < len(L) and not L[pos].startswith('<'):
                tok = L[pos].split()
                if tok:
                    self.keywords[tok[0].lower()] = (tok[1] if len(tok) > 1
                                                     else '')
                pos += 1
            if pos >= len(L):
                raise InpError('%s: keyword section has no "<" line'
                               % self.path)
            pos += 1
        self.title = L[pos].strip()
        self._body = pos + 1        # 表格从这一行开始

        # 3) 各张表
        row = self._rows('XMACH')[0]
        self.xmach = _num(row[0])
        self.alpha = _num(row[1])
        self.reue = _num(row[3])
        self.ialph = _int(row[5])

        row = self._rows('DT')[0]
        self.dt = _num(row[0])
        self.irest = _int(row[1])

        row = self._rows('NGRID')[0]
        self.ngrid = _int(row[0])
        self.nplot3d = _int(row[1])
        self.nprint = _int(row[2])
        self.nwrest = _int(row[3])
        self.i2d = _int(row[5])
        ng = abs(self.ngrid)
        if ng < 1:
            raise InpError('%s: NGRID = 0' % self.path)

        rows = self._rows('NCG', ng)
        self.ncg = [_int(r[0]) for r in rows]
        self.iem = [_int(r[1]) for r in rows]
        self.ivisc = [(_int(r[4]), _int(r[5]), _int(r[6])) for r in rows]

        rows = self._rows('IDIM', ng)
        self.dims = [(_int(r[0]), _int(r[1]), _int(r[2])) for r in rows]

        row = self._rows('MSEQ')[0]
        self.mseq = _int(row[0])

        rows = self._rows('NCYC', self.mseq)
        self.ncyc = [_int(r[0]) for r in rows]

    def _find(self, first_word):
        """找第一个词（不分大小写）等于 first_word 的表头行，返回行号"""
        for i in range(self._body, len(self._L)):
            tok = self._L[i].split()
            if tok and tok[0].upper() == first_word:
                return i
        raise InpError('%s: no header line starting with "%s"'
                       % (self.path, first_word))

    def _rows(self, first_word, nrows=1):
        """表头行下面 nrows 行的数据（每行切成词的列表）"""
        i = self._find(first_word)
        rows = []
        for n in range(nrows):
            if i + 1 + n >= len(self._L):
                raise InpError('%s: table "%s" is cut off'
                               % (self.path, first_word))
            tok = self._L[i + 1 + n].split()
            if not tok:
                raise InpError('%s: empty data line in table "%s"'
                               % (self.path, first_word))
            rows.append(tok)
        return rows

    # ------------------------------------------------------------------
    # 由输入推出的量
    # ------------------------------------------------------------------
    def block_numbers(self):
        """每个网格最细层的 CFL3D 块号（写 fiml_beta.dat 的块头要用）。

        CFL3D 的编号规则（global.F 第 1227-1242 行）：每个网格先给最细层
        编一个号，紧接着给它的 NCG 个粗层编号，然后才轮到下一个网格。
        例如 CBFS（1 个网格，NCG=2）：块 1 是最细层，块 2、3 是粗层。
        """
        numbers = []
        nbl = 0
        for g in range(abs(self.ngrid)):
            nbl += 1
            numbers.append(nbl)
            nbl += self.ncg[g]
        return numbers

    # ------------------------------------------------------------------
    # 修改 NCYC、IREST 并另存
    # ------------------------------------------------------------------
    @staticmethod
    def _set_token(line, k, value):
        """把一行数据里第 k 个数（从 0 数）换成 value，其余字符不动。

        新数字右对齐到原来那个数的末尾，所以后面各列的位置不变；
        原来的换行符（LF 或 CRLF）也保留。
        """
        body = line.rstrip('\r\n')
        eol = line[len(body):]
        spans = [m.span() for m in re.finditer(r'\S+', body)]
        if k >= len(spans):
            raise InpError('data line has only %d values: %r'
                           % (len(spans), body))
        end = spans[k][1]
        prev_end = spans[k - 1][1] if k > 0 else 0
        text = '%d' % value
        width = end - prev_end                   # 前一个数之后到本数末尾
        if k > 0 and len(text) >= width:         # 太长时至少留一个空格
            field = ' ' + text
        else:
            field = text.rjust(width)
        return body[:prev_end] + field + body[end:] + eol

    def text_with(self, ncyc=None, irest=None):
        """返回改了 NCYC 和/或 IREST 之后的全文（都不给就是原文）。

        ncyc   最细一级的 NCYC：NCYC 表最后一行（第 MSEQ 行）的第 1 个数。
               CFL3D 按从粗到细的顺序读这几行（global.F 第 3495 行），
               MSEQ = 1 时就是唯一的一行；粗网格的几行不改
        irest  DT 表数据行第 2 个数：0 = 冷启动，1 = 从重启文件续算
        """
        lines = list(self._lines)
        if ncyc is not None:
            ncyc = int(ncyc)
            if ncyc < 1:
                raise InpError('NCYC must be >= 1, got %d' % ncyc)
            i = self._find('NCYC') + self.mseq      # 最后一行 = 最细一级
            lines[i] = self._set_token(lines[i], 0, ncyc)
        if irest is not None:
            irest = int(irest)
            if irest not in (0, 1):
                raise InpError('IREST must be 0 or 1, got %d' % irest)
            i = self._find('DT') + 1                # DT IREST ... 数据行
            lines[i] = self._set_token(lines[i], 1, irest)
        return ''.join(lines)

    def total_cycles(self, ncyc_fine):
        """最细一级改成 ncyc_fine 后，各级 NCYC 之和（CFL3D 一共迭代的步数，
        也是 cfl3d.res 里新增的行数）"""
        return sum(self.ncyc[:-1]) + int(ncyc_fine)

    def text_with_ncyc(self, ncyc):
        """只改 NCYC（旧名字，保留给已有代码用）"""
        return self.text_with(ncyc=ncyc)

    def write(self, path, ncyc=None, irest=None):
        """另存为 path；给了 ncyc / irest 就同时改 NCYC / IREST"""
        text = self.text_with(ncyc=ncyc, irest=irest)
        with io.open(path, 'w', encoding='latin-1', newline='') as f:
            f.write(text)

    def summary(self):
        """几行英文摘要（打印用）"""
        out = ['inp file : %s' % self.path,
               'title    : %s' % self.title,
               'grid file: %s (NGRID = %d, %s format)'
               % (self.files['grid'], self.ngrid,
                  'PLOT3D' if self.ngrid < 0 else 'CFL3D'),
               'restart  : %s (IREST = %d)' % (self.files['restrt'],
                                               self.irest),
               'keywords : %s' % ', '.join('%s %s' % kv for kv in
                                           sorted(self.keywords.items())),
               'XMACH = %g, ALPHA = %g, REUE = %g, IALPH = %d, I2D = %d'
               % (self.xmach, self.alpha, self.reue, self.ialph, self.i2d),
               'MSEQ = %d, NCYC = %s' % (self.mseq, self.ncyc)]
        for g in range(abs(self.ngrid)):
            out.append('grid %d: dims (I/J/K) = %s, NCG = %d, IVISC = %s, '
                       'CFL3D block number = %d'
                       % (g + 1, self.dims[g], self.ncg[g], self.ivisc[g],
                          self.block_numbers()[g]))
        return '\n'.join(out)
