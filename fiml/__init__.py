# -*- coding: utf-8 -*-
"""fiml：CFL3D 与 DAFI 之间的通用接口库（与具体算例无关）。

各模块的分工：
  fortran_io  读 Fortran 顺序无格式文件（网格、PLOT3D 输出都是这种文件）
  cfl3d_inp   解析 CFL3D 输入文件 (.inp)，并能改 NCYC、IREST 后另存
  grid        读 CFL3D 的输入网格，算单元中心和单元面积/体积
  beta_io     写/读 fiml_beta.dat（格式与 twoeqn.F 里的 rdfiml 一致）
  solution    读 CFL3D 写出的 plot3dg.bin / plot3dq.bin
  case        读 case.yaml，把一个算例的信息集中到一个对象里
  runner      准备样本目录、并行运行 CFL3D、检查每次运行是否正常
  kl          beta 的先验：对数正态随机场的 KL 模态
  obs         观测：观测点、观测值 y、误差 R、观测算子 H
  inversion   EnKF-MDA 反演：工作目录、每一轮的步骤、分析公式
  testfields  只用于测试的光滑随机 beta 场

全库统一的单元顺序（state 向量、fiml_beta.dat、读出的流场都用它）：
  先按网格顺序排块；块内 j 最快，然后 k，然后 i（CFL3D 内部的顺序）。

注意：本库要在虚拟机的 Python 3.6 上运行，所以不用 3.7 以后的语法；
屏幕输出只用英文（LANG=C 时 Python 3.6 打印中文会报错），注释可以用中文。
"""

__version__ = '0.2.0'
