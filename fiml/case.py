# -*- coding: utf-8 -*-
"""读一个算例的 case.yaml，把算例的全部信息集中到一个 Case 对象里。

库里的其它代码只通过 Case 拿算例信息，所以换算例只需要换 case.yaml
和模板目录，不用改代码。case.yaml 里的相对路径都相对于 case.yaml
所在的目录。case.yaml 的写法见 cases/CBFS/case.yaml 里的注释。
"""

import io
import os

import yaml

from . import grid as gridmod
from .cfl3d_inp import Cfl3dInput


class CaseError(Exception):
    """case.yaml 或模板目录不符合要求"""
    pass


class Case(object):
    """一个算例。主要属性：

      name           算例名
      case_dir       case.yaml 所在目录
      template_dir   模板目录（基线 restart.bin、网格、模板 inp 等）
      inp_name       模板 inp 的文件名
      inp            Cfl3dInput 对象（模板 inp 解析后的内容）
      extra_files    其它只读输入文件（如 bc2008 的数据文件）
      command        运行 CFL3D 的命令（{inp} 会换成 inp 文件名）
      restart        True：样本从基线重启文件续算；False：冷启动
      ncyc           每个样本的迭代步数（续算时是重启后的步数，冷启动时是总步数）
      warm_start     True：反演第 1 轮起从上一轮同一样本的结果接着算
      ncyc_warm      warm_start 时第 1 轮起每个样本的迭代步数
      max_parallel   同时运行的 CFL3D 个数
      timeout        单个样本的最长运行时间（秒），None 表示不限
      function_vars  plot3dq.bin 里变量名 -> 编号，如 {'u': 17}
      grid           grid.Grid 对象（第一次用到时才读网格）
      cfg            case.yaml 的全部内容（dict）；prior、observations 两段
                     由 fiml/kl.py、fiml/obs.py 自己读
    """

    def __init__(self, yaml_path):
        self.yaml_path = os.path.abspath(yaml_path)
        self.case_dir = os.path.dirname(self.yaml_path)
        # case.yaml 里有中文注释，必须按 utf-8 读（LANG=C 时默认编码是 ASCII）
        with io.open(self.yaml_path, 'r', encoding='utf-8') as f:
            cfg = yaml.safe_load(f)
        self.cfg = cfg
        try:
            self.name = str(cfg['name'])
            tpl = cfg['template']
            self.template_dir = self.path(tpl['dir'])
            self.inp_name = str(tpl['inp'])
            self.extra_files = [str(s) for s in (tpl.get('extra_files') or [])]
            run = cfg['run']
            self.command = str(run['command'])
            # restart: true  每个样本从模板里的基线重启文件续算（IREST = 1）
            #          false 每个样本冷启动（IREST = 0），不需要重启文件
            self.restart = run.get('restart', True)
            if not isinstance(self.restart, bool):
                raise CaseError('%s: run.restart must be true or false, got %r'
                                % (self.yaml_path, self.restart))
            self.ncyc = int(run['ncyc'])
            # warm_start: true  反演第 1 轮起，每个样本从上一轮同一个样本的
            #                   结果接着算（IREST = 1），迭代 ncyc_warm 步
            self.warm_start = run.get('warm_start', False)
            if not isinstance(self.warm_start, bool):
                raise CaseError('%s: run.warm_start must be true or false, '
                                'got %r' % (self.yaml_path, self.warm_start))
            self.ncyc_warm = int(run.get('ncyc_warm', self.ncyc))
            self.max_parallel = int(run.get('max_parallel', 1))
            tmin = float(run.get('timeout_min', 0) or 0)
            self.timeout = tmin * 60.0 if tmin > 0 else None
        except KeyError as err:
            raise CaseError('%s: missing entry %s' % (self.yaml_path, err))
        self.function_vars = dict(cfg.get('plot3d_function_vars') or {})

        inp_path = os.path.join(self.template_dir, self.inp_name)
        if not os.path.isfile(inp_path):
            raise CaseError('template inp file not found: %s' % inp_path)
        self.inp = Cfl3dInput(inp_path)
        self._grid = None
        self.check()

    def path(self, p):
        """case.yaml 里的路径 -> 绝对路径（相对路径相对于 case.yaml 目录）"""
        p = os.path.expanduser(str(p))
        if not os.path.isabs(p):
            p = os.path.join(self.case_dir, p)
        return os.path.normpath(p)

    def check(self):
        """检查模板是否满足 FIML 重启计算的要求，不满足就报出全部问题"""
        inp = self.inp
        bad = []
        if inp.keywords.get('ifiml') != '1':
            bad.append('the template inp has no keyword line "ifiml 1"')
        # 模板里的 IREST 写多少都行：写样本的 inp 时按 run.restart 改成 1 或 0
        if inp.mseq != 1:
            bad.append('MSEQ = %d in the template inp; it must be 1'
                       % inp.mseq)
        for g, iv in enumerate(inp.ivisc):
            if iv[1] != 7 or iv[2] != 7:
                bad.append('grid %d has IVISC(J,K) = %s; ifiml works only '
                           'with SST (IVISC = 7)' % (g + 1, iv[1:]))
        if any(iem != 0 for iem in inp.iem):
            bad.append('embedded grids (IEM > 0) are not supported')
        if inp.ngrid < 0 and inp.ialph != 0:
            bad.append('IALPH = %d is not supported (use IALPH = 0)'
                       % inp.ialph)
        if inp.files['plt3dq'] == '' or inp.nplot3d == 0:
            bad.append('the template inp writes no PLOT3D output '
                       '(NPLOT3D = 0)')
        names = [inp.files['grid']] + self.extra_files
        if self.restart:                 # 冷启动时不需要重启文件
            names.append(inp.files['restrt'])
        for name in names:
            if os.path.basename(name) != name:
                bad.append('"%s": file names in the template must be plain '
                           'names (no directories)' % name)
            elif not os.path.isfile(os.path.join(self.template_dir, name)):
                bad.append('"%s" is not in the template directory %s'
                           % (name, self.template_dir))
        if '{inp}' not in self.command:
            bad.append('run.command must contain {inp}, e.g. '
                       '"/path/to/cfl3d_seq < {inp}"')
        if self.max_parallel < 1:
            bad.append('run.max_parallel must be >= 1')
        if self.ncyc < 1 or self.ncyc_warm < 1:
            bad.append('run.ncyc and run.ncyc_warm must be >= 1')
        if bad:
            raise CaseError('case %s (%s):\n  - %s'
                            % (self.name, self.yaml_path, '\n  - '.join(bad)))

    @property
    def grid(self):
        """grid.Grid 对象（第一次用到时读网格文件）"""
        if self._grid is None:
            inp = self.inp
            self._grid = gridmod.load_grid(
                os.path.join(self.template_dir, inp.files['grid']),
                'plot3d' if inp.ngrid < 0 else 'cfl3d',
                inp.block_numbers(), inp.dims, inp.i2d == 1)
        return self._grid

    def var_index(self, name):
        """plot3dq.bin 里变量 name 的编号（从 1 数）"""
        if name not in self.function_vars:
            raise CaseError('variable "%s" is not listed under '
                            'plot3d_function_vars in %s'
                            % (name, self.yaml_path))
        return int(self.function_vars[name])

    def summary(self):
        return '\n'.join(['case     : %s (%s)' % (self.name, self.yaml_path),
                          'template : %s' % self.template_dir,
                          'command  : %s' % self.command,
                          'start    : %s' % (
                              'restart from %s (sample inp gets IREST = 1)'
                              % self.inp.files['restrt'] if self.restart
                              else 'cold start (sample inp gets IREST = 0)'),
                          'warm     : %s' % (
                              'from iteration 1 on, each sample restarts '
                              'from its own result of the previous '
                              'iteration, ncyc_warm = %d' % self.ncyc_warm
                              if self.warm_start else 'no'),
                          'ncyc = %d, max_parallel = %d, timeout = %s'
                          % (self.ncyc, self.max_parallel,
                             'none' if self.timeout is None
                             else '%.0f s' % self.timeout),
                          self.inp.summary()])
