# FIML-CFL3D

**Field inversion of a SST-2003 correction field with CFL3D and EnKF-MDA**

用集合卡尔曼方法（EnKF-MDA）对 CFL3D 的 SST-2003 湍流模型做全场反演的 Python 工具包：
在 ω 方程的耗散项上乘一个空间场 β(x)，用高保真数据（LES）把 β(x) 反演出来，
为后续用符号回归建立 β 的显式模型提供训练数据。

版本 0.3.0 · Python ≥ 3.6 · 2D 算例 · 需要带 β 补丁的 CFL3D（见 [安装](#安装)）

---

## 目录

- [简介](#简介)
- [主要特点](#主要特点)
- [方法概览](#方法概览)
- [环境要求](#环境要求)
- [安装](#安装)
- [快速开始：CBFS 冷启动反演](#快速开始cbfs-冷启动反演)
- [配置文件 case.yaml](#配置文件-caseyaml)
- [命令参考](#命令参考)
- [工作目录与输出文件](#工作目录与输出文件)
- [运行监控与出错处理](#运行监控与出错处理)
- [验证](#验证)
- [已知限制](#已知限制)
- [仓库结构](#仓库结构)
- [参考文献](#参考文献)

---

## 简介

FIML（field inversion and machine learning）分两步：先用高保真数据反演出模型里
缺的那一项在每个网格单元上的值（field inversion），再用机器学习或符号回归
把它写成流场特征的函数。本仓库做的是第一步。

修正的位置是 SST-2003 的 ω 方程耗散项：

$$
D_\omega = \beta(\mathbf{x})\,\beta_\omega\,\rho\,\omega^2
$$

其中 β<sub>ω</sub> 是 SST 原有的系数（β<sub>1</sub>、β<sub>2</sub> 按 F1 混合），
β(x) 是要反演的场；β = 1 时就是原始的 SST-2003。β 由 CFL3D 在运行时从
`fiml_beta.dat` 读入（inp 的关键字段里写 `ifiml 1`）。

反演的未知量不是每个单元上的 β，而是 β 的先验随机场的 KL 系数 ω（几十个），
用 EnKF-MDA 根据 LES 的速度剖面更新这些系数。每一轮的每个样本都是一个独立的
CFL3D 算例，并行运行。

仓库里带了两个算例的配置：

| 算例 | 说明 | 状态 |
|---|---|---|
| CBFS | 曲面后台阶，Re<sub>h</sub> = 13700，网格 289 × 145（41472 个单元），LES 参考数据 | 完整配置（运行、先验、观测、反演） |
| HUMP | NASA 驼峰 | 只有运行部分；先验、观测、反演几段以后补 |

## 主要特点

**按配置驱动，与算例无关**
- 一个算例的全部信息（模板文件、运行命令、先验、观测、反演参数）都写在一个
  `case.yaml` 里。换算例时复制一份改配置即可，`fiml/` 里的代码不用动。
- 网格文件名、重启文件名、PLOT3D 输出文件名都从模板 inp 的文件列表里读，
  不在配置里重复写。

**两种启动方式，每轮都是独立算例**
- `run.restart: true` 续算：每个样本从基线收敛的 `restart.bin` 开始（IREST = 1）。
- `run.restart: false` 冷启动：每个样本从均匀来流从头算（IREST = 0），
  不需要重启文件；**支持网格序列**（MSEQ > 1），粗网格几级的 NCYC 按模板保留，
  `ncyc` 只设最细一级。
- 每一轮的每个样本都在自己的目录 `iter_k/sample_s` 里从同一个起点算，
  不接着上一轮的结果算，样本之间、轮次之间互不影响。
- 生成样本 inp 时只改两个数（最细一级的 NCYC、IREST），其它字符原样保留，
  包括 Windows 的 CRLF 换行，模板 inp 可以直接从 Windows 拷过来用。

**高效的先验（KL 模态）**
- log β 是高斯随机场，协方差是 x、z 方向长度不同的平方指数核，
  乘一个只在修正区域内不为零的平滑窗函数；区域外 β = 1。
- 用 Nyström 方法：先把相邻单元自动合并成小片（支撑点）求特征分解，
  再把模态延拓到每个单元。CBFS 只用 1938 个支撑点，约 1 秒算完；
  直接在全网格上求需要 41472 × 41472 的稠密矩阵（13.8 GB）。
- 自动检查模态的正交性和保留的方差比例，片太粗时给出警告。

**观测与观测算子**
- 观测点可以写成"站位 × 离壁面高度"，也可以直接给点文件。
- LES 散点用 Delaunay 三角化线性插值到观测点，可乘一个换算系数（`scale`）。
- 观测算子 H 是稀疏的重心插值矩阵，建在结构网格单元中心的三角形上；
  每行之和为 1，对线性场精确。
- 观测误差 σ 可以是绝对值加相对值：σ<sub>n</sub> = √(σ<sub>abs</sub>² + (σ<sub>rel</sub>·|y<sub>n</sub>|)²)。

**可中断、可恢复的反演流程**
- 每一步一条命令（`init`、`prepare`、`run`、`observe`、`analyze`），
  也可以用 `auto` 一条命令从当前进度做到最后。
- 进度全部记在工作目录的文件里。机器重启、进程被杀之后，再执行一次同样的
  命令就接着做：已经 OK 的样本跳过，没跑完的重算。
- 已有结果的步骤不会被覆盖，要重做必须加 `--force`；
  `W.csv` 的 SHA-1 记在结果里，防止样本系数和模型输出对不上。
- 最后一轮自动运行后验集合，直接得到后验样本的流场和失配。
- `mean` 命令用后验 log β 的集合平均单独跑一个算例，并和 β = 1 的基线对比，
  得到最终的修正结果。

**每次运行都检查**
- 不只看返回码（gfortran 的 `STOP` 返回码也是 0），而是逐项检查：
  CFL3D 是否正常结束、是否读到了 `fiml_beta.dat`（块数、单元数、β 的最大最小值
  是否与写入的一致）、cfl3d.res 的步数是否够、残差里有没有 NaN、
  PLOT3D 输出是否存在且是这次运行写的。
- 自动判断收敛：看最后若干步 cl、cd 的相对变化（可再加残差上限），
  没收敛的样本在 run、observe、status 的输出里列出来，剖面图里画成橙色虚线。
- 同时运行的 CFL3D 个数和单个样本的最长运行时间都可以设置。

**结果可复现，可与 DAFI 对照**
- 先验样本用 `RandomState(seed)`，第 k 轮的观测扰动用 `RandomState([seed, 1, k])`，
  同一个配置重跑得到同样的结果。
- KL 模态、对数正态先验、EnKF-MDA 分析公式都与 DAFI 逐项对照过，
  误差在 10<sup>-13</sup> 量级（见 [验证](#验证)）。

**能在老系统上运行**
- 兼容 Python 3.6；屏幕输出全部是英文 ASCII（`LANG=C` 时 Python 3.6 打印中文会报错），
  注释是中文。
- 只依赖 numpy、scipy、pyyaml、matplotlib，不需要安装 DAFI。

### 与 DAFI 自带驱动的区别

分析公式相同，下面是流程上的区别：

| | 本仓库 `tools/fiml_run.py` | DAFI `main.py` |
|---|---|---|
| 运行方式 | 每一步一条命令，或 `auto` 一条做完 | 一个进程从头运行到最后 |
| 中途出错 | 从文件读出进度，修好后接着做 | 从头再跑 |
| KL 模态 | Nyström 支撑点，CBFS 约 1 秒 | 全网格稠密协方差矩阵，CBFS 需要 13.8 GB |
| 后验集合 | 最后一轮自动运行 | 不运行 |
| 随机数 | 种子固定在配置里 | 用全局 `np.random`，观测扰动用 R 的 Cholesky 分解 |

两者的结果在统计上等价，但因为随机数的来源不同，不会逐位相同。

## 方法概览

```mermaid
flowchart TD
    A["case.yaml + 模板目录"] --> B["init：KL 模态、观测、先验系数 iter_0/W.csv"]
    B --> C["prepare：每个样本的 beta 场和算例目录"]
    C --> D["run：并行运行 CFL3D"]
    D --> E["observe：观测点上的模型值 HX 和失配 J"]
    E --> F{"k < 同化次数 ?"}
    F -- 是 --> G["analyze：EnKF-MDA 更新系数，得到 iter_k+1/W.csv"]
    G --> C
    F -- 否 --> H["结束：最后一轮就是后验样本"]
```

**先验。** 第 s 个样本的 β 场由 KL 系数 ω<sub>s</sub> 给出：

$$
\log\beta_s(\mathbf{x}) = \sum_{i=1}^{m} \omega_{s,i}\sqrt{\lambda_i}\,\phi_i(\mathbf{x}),
\qquad \omega_{s,i}\sim N(0,1)
$$

λ<sub>i</sub>、φ<sub>i</sub> 是下面这个协方差的特征值和特征函数：

$$
C(\mathbf{x},\mathbf{x}') = s(\mathbf{x})\,s(\mathbf{x}')
\exp\!\left(-\frac{(x-x')^2}{2L_x^2}-\frac{(z-z')^2}{2L_z^2}\right)
$$

s(x) 在修正区域内部等于 σ，在区域边界内侧的过渡带里平滑地降到 0。
这与 DAFI 的 `LogNormal(modes, median=1)` 是同一种参数化。

**分析。** 第 k 轮用观测值 y、误差协方差 R = diag(σ²) 和 N 个样本更新系数：

$$
\mathbf{K} = \mathbf{C}_{\omega h}\left(\mathbf{C}_{hh} + \alpha\mathbf{R}\right)^{-1},
\qquad
\boldsymbol{\omega}_s^{a} = \boldsymbol{\omega}_s + \mathbf{K}\left(\mathbf{y} + \sqrt{\alpha}\,\boldsymbol{\varepsilon}_s - \mathbf{H}\mathbf{x}_s\right)
$$

C<sub>ωh</sub> 是系数与模型输出的样本协方差，C<sub>hh</sub> 是模型输出的样本协方差，
ε<sub>s</sub> ~ N(0, R)，α 等于同化次数 N<sub>a</sub>（每轮都一样）。
做完 N<sub>a</sub> 次分析之后，第 N<sub>a</sub> 轮的样本就是后验样本。

## 环境要求

| 项目 | 要求 |
|---|---|
| 操作系统 | Linux（在 Ubuntu 虚拟机上测试） |
| Python | 3.6 及以上 |
| Python 包 | numpy、scipy、pyyaml、matplotlib |
| 求解器 | 打了 [`cfl3d_patch/fiml_beta_interface.diff`](cfl3d_patch/fiml_beta_interface.diff) 的 CFL3D，编译出 `cfl3d_seq` |
| 湍流模型 | SST-2003（`IVISC = 7`，关键字段 `isst2003 1`） |

DAFI 不是运行所需的依赖，只在开发时用来对照验证。

## 安装

### 1. 给 CFL3D 打 β 补丁

补丁只改两个文件：`readkey.F` 增加关键字 `ifiml`，`twoeqn.F` 增加读
`fiml_beta.dat` 的子程序 `rdfiml`，并把 β 乘到 SST 的 ω 耗散项上。
所有改动都有 `MODIFIED (FIML beta)` 注释。

```bash
cd /path/to/CFL3D                      # CFL3D 源码根目录（下面有 source/cfl3d/libs）
# 源文件是 Windows 换行（CRLF）时先转成 LF，否则补丁打不上
sed -i 's/\r$//' source/cfl3d/libs/readkey.F source/cfl3d/libs/twoeqn.F
patch -p1 < /path/to/FIML/cfl3d_patch/fiml_beta_interface.diff
```

然后按 CFL3D 自己的说明重新编译 `cfl3d_seq`（在 `build` 目录里运行 `./Install`，
再 `make cfl3d_seq`）。

补丁是在本课题组使用的 CFL3D 源码上做的。对 NASA 官方的原版 CFL3D，
上下文不完全一样，可能需要按补丁内容手工合并。

#### 单独编译仓库内的 CFL3D 6.7 基线

[`cfl3d_mzh_version/`](cfl3d_mzh_version/) 来自 `mycfl3d` 的 `windowsv0.1`
标签（`7b4f176`）。它保留了 Windows 编译支持、MPI 修复和 CFL3D 自带的壁面函数，
未引入后续新增的壁面模型。

**此版本尚未接入 FIML。** 上面的 β 补丁无法直接应用到这份源码。
运行反演前，需要先适配 `readkey.F` 和 `twoeqn.F` 中的 β 接口。

以下命令均从本仓库根目录执行。Windows 下先在 x64 开发者命令提示符中加载
Intel oneAPI 环境，确保已安装 Ninja、MS-MPI SDK 和运行库。

```bat
cmake -S cfl3d_mzh_version -B cfl3d_mzh_version/build-native -G Ninja -DCMAKE_Fortran_COMPILER=ifx -DCFL3D_MPI_PROVIDER=msmpi -DCFL3D_BUILD_SEQ=ON
cmake --build cfl3d_mzh_version/build-native --parallel --target cfl3d_seq cfl3d_mpi
```

Linux 或 WSL 下使用 GNU Fortran 和 Open MPI。

```bash
cmake -S cfl3d_mzh_version -B cfl3d_mzh_version/build-wsl -G Ninja -DCMAKE_Fortran_COMPILER=mpifort -DCFL3D_BUILD_SEQ=ON
cmake --build cfl3d_mzh_version/build-wsl --parallel --target cfl3d_seq cfl3d_mpi
```

串行和 MPI 可执行文件都在对应构建目录的 `bin/` 下。

### 2. 放置 FIML

把整个仓库放到任意目录，例如 `/opt/FIML_CFL3D/FIML`。在这个目录下运行脚本即可，
不需要设置 `PYTHONPATH`，也不需要 `pip install`。

```bash
git clone https://github.com/Hanyan10086/FIML_CFL3D.git FIML
cd FIML
python3 -c "import numpy, scipy, yaml, matplotlib; print('ok')"
```

## 快速开始：CBFS 冷启动反演

### 1. 准备模板目录

模板目录可以放在任意位置，在 `case.yaml` 的 `template.dir` 里写它的路径。
里面放：

| 文件 | 说明 |
|---|---|
| `cbfs_L2_medium.inp` | 基线 SST-2003 的 inp。关键字段（`>` 和 `<` 之间）要有一行 `ifiml 1`。续算时 `MSEQ` 必须是 1，冷启动可以用网格序列。最细一级的 `NCYC` 和 `IREST` 写多少都行，脚本会按 `case.yaml` 改 |
| `cbfs_L2_medium.x` | 网格 |
| `bc2008_L2_medium.data` | 入口边界 2008 的数据文件 |
| `restart.bin` | 基线收敛后的重启文件，只有续算（`run.restart: true`）才需要 |

不要把 `bayes.dat` 放进模板目录，放进去 CFL3D 就会改用里面的模型常数。

### 2. 修改 `cases/CBFS/case.yaml`

至少要改这几项，其余保持默认即可：

```yaml
template:
  dir: /path/to/template                                  # 上一步的模板目录
run:
  command: "/path/to/cfl3d_seq < {inp}"                   # 带 beta 补丁的 cfl3d_seq
  restart: false                                          # 冷启动
  ncyc: 20000                                             # 最细一级的步数（见下）
  max_parallel: 6                                         # 不要超过 CPU 核数（nproc）
observations:
  reference:
    x: /path/to/LES/CBFS_13700_x.txt                      # LES 数据，可以写绝对路径
    z: /path/to/LES/CBFS_13700_y.txt
    value: /path/to/LES/CBFS_13700_um.txt
inversion:
  nsamples: 50
  iterations: 4
```

`ncyc` 的含义：
- 续算时是重启之后再算的步数。
- 冷启动且 `MSEQ = 1` 时是从头算的总步数（CBFS 基线约 24000 步收敛）。
- 冷启动且 `MSEQ > 1` 时只是最细一级的步数，即 inp 里 NCYC 表的最后一行；
  粗网格那几行按模板保留。例如模板的 NCYC 是 2000 / 2000 / 20000，
  就写 `ncyc: 20000`，一共算 24000 步。

### 3. 运行

```bash
cd /path/to/FIML
W=/path/to/work/inv_cold          # 工作目录，放每一轮的样本和结果

nohup python3 tools/fiml_run.py auto cases/CBFS/case.yaml --work $W > $W.log 2>&1 &
tail -f $W.log                    # 看进度；Ctrl+C 只退出 tail，不会停掉计算
```

`auto` 依次做 init、每一轮的 prepare / run / observe / analyze，最后运行后验集合。
`iterations: N` 表示做 N 次分析，一共运行 N + 1 批 CFL3D（第 0 轮到第 N 轮）。

`W=...` 只在当前终端里有效，新开终端要重新设一次，或者在命令里直接写完整路径。

想一步一步看结果时，用分步命令（见 [命令参考](#命令参考)），例如：

```bash
python3 tools/fiml_run.py init    cases/CBFS/case.yaml --work $W
python3 tools/fiml_run.py prepare cases/CBFS/case.yaml --work $W --iter 0
python3 tools/fiml_run.py run     cases/CBFS/case.yaml --work $W --iter 0
python3 tools/fiml_run.py observe cases/CBFS/case.yaml --work $W --iter 0
python3 tools/fiml_run.py analyze cases/CBFS/case.yaml --work $W --iter 0
# 第 1 轮起把 --iter 换成 1、2、……
```

### 4. 看结果

日志里出现 `inversion finished: iter_N holds the posterior samples` 就是全部完成了。
再用后验平均的 β 单独跑一次，作为最终的修正结果（同时跑一个 β = 1 的基线对比，
两个算例并行，一个样本的时间）：

```bash
nohup python3 tools/fiml_run.py mean cases/CBFS/case.yaml --work $W > $W/mean.log 2>&1 &
```


- `iter_N/beta_mean.png`：后验 log β 的集合平均（即 β 的几何平均）和样本间的标准差；
- `mean_iter_N/profiles_mean.png`：基线、后验平均 β 的算例和 LES 的剖面对比，图例里有两者的 J；
- `iter_k/profiles.png`：每一轮各样本在观测站位上的速度剖面与 LES 对比；
- `python3 tools/fiml_run.py status cases/CBFS/case.yaml --work $W`：
  每一轮的集合平均失配 J。

CBFS 的先验模态和观测点（`build_kl.py`、`build_obs.py` 的输出图）：

![CBFS 的 KL 模态](docs/images/cbfs_kl_modes.png)

![CBFS 的观测点与基线剖面](docs/images/cbfs_obs.png)

## 配置文件 case.yaml

完整的例子和逐行注释见 [`cases/CBFS/case.yaml`](cases/CBFS/case.yaml)。
相对路径都相对于 `case.yaml` 所在的目录。

| 段 | 键 | 含义 |
|---|---|---|
| | `name` | 算例名，默认输出目录 `runs/<name>` 用它 |
| `template` | `dir` | 模板目录 |
| | `inp` | 模板 inp 的文件名 |
| | `extra_files` | 其它只读输入文件，链接到每个样本目录（如 CBFS 的 `bc2008_L2_medium.data`） |
| `run` | `command` | 在样本目录里执行的命令，`{inp}` 换成 inp 文件名 |
| | `restart` | `true` 续算（默认），`false` 冷启动 |
| | `ncyc` | 每个样本的迭代步数（最细一级），见上文 |
| | `max_parallel` | 同时运行的 CFL3D 个数（默认 1） |
| | `timeout_min` | 单个样本最长运行时间（分钟），超时就结束它；0 表示不限 |
| | `convergence` | 收敛判断：`window`（看最后多少步，默认 2000）、`tol`（cl、cd 的相对变化上限，默认 0.005）、`residual`（可选，最后一步 log10(res) 的上限）。没收敛只提示，样本照样参加分析 |
| `plot3d_function_vars` | `u`、`w`、`vist3d` | `plot3dq.bin`（`ifunct 31`）里各变量的编号 |
| `prior` | `sigma` | 区域内 log β 的标准差 |
| | `length` | 相关长度 [L<sub>x</sub>, L<sub>z</sub>] |
| | `region` | 修正区域 [xmin, xmax, zmin, zmax]，区域外 β = 1 |
| | `taper` | 区域边界内侧的过渡宽度 |
| | `nmodes` | 保留的 KL 模态数（反演的未知量个数） |
| | `piece` / `stride` | 支撑点的合并方式：自动合并（片的跨度约为相关长度的 `piece` 倍，默认 0.2），或固定隔点 `[sj, sk]` |
| `observations` | `variable` | 比较的变量（`plot3d_function_vars` 里的名字） |
| | `stations`、`heights` | 观测点 = 站位 x × 离下壁面的高度 |
| | `points_file` | 代替上面两项：两列 x z 的观测点文件 |
| | `reference` | 高保真数据：`x`、`z`、`value` 三个文件和换算系数 `scale` |
| | `sigma`、`sigma_rel` | 观测误差的绝对部分和相对部分 |
| `inversion` | `nsamples` | 样本数 |
| | `iterations` | 同化次数 N<sub>a</sub>（也是 MDA 的放大系数 α） |
| | `seed` | 随机种子 |

改了 `prior` 或 `observations` 之后，旧工作目录里的 KL 模态和观测就对不上了，
程序会报错，请换一个新的工作目录重新 `init`。

## 命令参考

### `tools/fiml_run.py`：反演

```
python3 tools/fiml_run.py <命令> <case.yaml> [--work 目录] [--iter k] [--force]
```

| 命令 | 作用 | 输出 |
|---|---|---|
| `init` | 建 KL 模态和观测，抽先验系数 | `kl_modes.npz`、`obs.npz`、`iter_0/W.csv` |
| `prepare` | 按 `W.csv` 生成每个样本的 β 场和算例目录 | `iter_k/sample_*`、`beta_samples.png` |
| `run` | 并行运行 CFL3D，逐个检查；已 OK 的样本跳过 | 样本目录里的 CFL3D 输出 |
| `observe` | 读每个样本的流场，算 HX 和失配 J | `HX.csv`、`observed.json`、`profiles.png` |
| `analyze` | EnKF-MDA 分析 | `analysis.npz`、`iter_k+1/W.csv` |
| `plot` | 画这一轮 log β 的集合平均和标准差 | `beta_mean.png` |
| `status` | 列出每一轮做到了哪一步 | 屏幕 |
| `auto` | 从当前进度一直做到最后 | 以上全部 |
| `mean` | 用第 k 轮（默认最后一轮）log β 的集合平均跑一个算例，同时跑 β = 1 的基线，比较两者的 J | `mean_iter_k/`、`baseline/` |

`--work` 默认是 `runs/<算例名>`；`--iter` 给 prepare、run、observe、analyze、plot 用
（`mean` 可以不给，默认最后一轮）；`--force` 重做已经有结果的步骤（会先删掉这一步的旧结果）。

### `tools/build_kl.py`、`tools/build_obs.py`：单独检查先验和观测

`init` 已经包含这两步。单独运行它们是为了在反演前看图、调参数：

```bash
python3 tools/build_kl.py  cases/CBFS/case.yaml                        # kl_modes.npz、kl_modes.png
python3 tools/build_obs.py cases/CBFS/case.yaml --check /path/to/run    # obs.npz、obs.png，并算该运行的 J
```

`build_kl.py` 屏幕上要看 `coverage`（保留的方差比例）、`orthonormality`
（应小于 0.02）和有没有 `WARNING`。`--check` 后面跟一个跑完的算例目录
（要有 `plot3dg.bin`、`plot3dq.bin`），CBFS 基线的 J 约为 3.49。

### 测试脚本

| 脚本 | 作用 |
|---|---|
| `tools/test_one_sample.py` | β = 1 对照加一个随机 β，确认补丁起作用、β 被正确读入 |
| `tools/test_restart_steps.py` | 只用于续算：同一个 β 分别迭代不同步数，确定续算需要的 `ncyc` |

加 `--prepare-only` 只生成目录不运行，可以先检查文件。

## 工作目录与输出文件

```
<work>/
├── kl_modes.npz          KL 模态（带网格指纹，换了网格会报错）
├── obs.npz               观测点、y、sigma、H
├── iter_0/
│   ├── W.csv             样本系数（模态数 × 样本数）
│   ├── prepared.json     prepare 的记录（W.csv 的 SHA-1、步数、β 范围）
│   ├── beta_samples.png
│   ├── sample_1/ ... sample_N/   每个样本一个完整的 CFL3D 算例目录
│   ├── HX.csv            观测点上的模型值（观测数 × 样本数）
│   ├── observed.json     每个样本的失配 J
│   ├── profiles.png
│   └── analysis.npz      分析的中间量（K、扰动后的观测等）
├── iter_1/ ...
├── iter_N/               后验样本：只有 prepare、run、observe，没有 analysis
├── mean_iter_N/          命令 mean 的结果
│   ├── run/              后验平均 β 的 CFL3D 算例
│   ├── HX.csv            观测点上的值（基线、平均 β 两列）
│   ├── mean.json         两者的 J、平均 β 的范围、是否收敛
│   └── profiles_mean.png
└── baseline/             β = 1 的算例（各轮的 mean 共用）
```

`observed.json` 里还记了每个样本的收敛判断（`not_converged`、`convergence`）。

每个样本目录里有模板 inp 的拷贝（只改了最细一级的 NCYC 和 IREST）、
`fiml_beta.dat`、`fiml_sample.json`（准备时的记录）、`run_info.json`（运行记录）、
`run.log`（CFL3D 的屏幕输出）和 CFL3D 的全部输出文件。

## 运行监控与出错处理

**看每个样本算到第几步。** CFL3D 运行期间 `cfl3d.res` 是空的，最后才写，
所以要看 `cfl3d.out` 的最后一行：

```bash
for d in $W/iter_0/sample_*; do echo -n "$(basename $d): "; tail -1 $d/cfl3d.out; done
```

形如 `3  1  5230  ...`：第 1 列是网格级（1 最粗），第 3 列是累计步数。

**收敛。** run 结束时会列出跑完但没收敛的样本和原因（例如
`cd changes by 38.1% over the last 2000 steps`），`status` 也会标出来。
这些样本照样参加分析；如果很多，可以加大 `ncyc`，或者调整先验。

**出错时。** 每个样本的检查结果都会打印出来，`ERROR` 行说明哪一项没通过，
`warning` 行给出返回码和 `run.log` 的最后几行。常见原因：

| 现象 | 原因 |
|---|---|
| 每个样本只用了几秒，`return code 127`，`not found` | `run.command` 里求解器的路径写错了 |
| `no "fiml_beta.dat read" line` | inp 的关键字段里没有 `ifiml 1`，或者求解器没打补丁 |
| `has only n iterations, expected at least m` | CFL3D 中途退出，看 `cfl3d.out` 末尾 |
| `the run was stopped because it took longer ...` | 超过了 `timeout_min` |
| `MSEQ = 3 in the template inp: mesh sequencing is only for cold starts` | 续算模式不能用网格序列 |

修好原因后，再执行一次同样的命令（`run` 或 `auto`），失败的样本会重新运行。

## 验证

| 内容 | 对照 | 结果 |
|---|---|---|
| KL 模态（不合并支撑点） | DAFI `calc_kl_modes` | 特征值相差 2 × 10<sup>-15</sup> |
| KL 模态（自动合并，`piece: 0.2`） | 不合并的结果（小区域） | 特征值误差 0.16%，子空间夹角余弦 ≥ 0.999 |
| 对数正态先验 β | DAFI `LogNormal` | 相差 2.2 × 10<sup>-15</sup> |
| EnKF-MDA 分析 | DAFI `EnKF_MDA.analysis` | 相差 6.7 × 10<sup>-14</sup> |
| 观测值 y（CBFS） | 手工试算 | 相差 5 × 10<sup>-7</sup> |
| 基线失配 J（CBFS） | 手工试算 3.4883 | 3.4886（三角剖分不同，差别 ≤ 2 × 10<sup>-4</sup>） |
| 观测算子 H | 线性场 | 精确插值，每行之和为 1 |
| inp 改写 | CBFS（LF）、驼峰（CRLF） | 只改目标数字，列位置和换行符不变 |
| 端到端（驼峰） | 续算 4 样本 × 2 轮、冷启动、MSEQ = 2 冷启动 | 全部通过检查 |
| 端到端（CBFS） | MSEQ = 3 冷启动，2 样本 | 通过检查；β 只在最细网格阶段起作用 |
| 收敛判断 | CBFS 12 样本反演第 0 轮的实际残差 | 收敛的样本 cl、cd 相对变化约 10<sup>-5</sup>，未收敛的 0.66% 以上，默认 `tol` 0.005 能分开 |
| 实际反演（CBFS） | 12 样本、2 次分析、冷启动 | 集合平均 J：4.05 → 0.41 → 0.36（基线约 3.49），后验样本全部收敛 |

## 已知限制

- KL 先验和观测算子只做了 2D（x-z 平面，`idim = 2`）。
- 续算模式要求 `MSEQ = 1`，因为重启文件里存的是最细网格的解。
- 冷启动用网格序列时，粗网格几级的 β 等于 1（补丁只给最细一级的块读 β），
  修正只在最细网格的迭代阶段起作用。只要最细网格算到收敛，最终的解就是完全按 β 修正过的。
- 用 `stations` + `heights` 给观测点时，"壁面"取第 1 个网格的 k = 1 节点线；
  其它几何请用 `points_file`。
- 只修正 SST（`IVISC = 7`），启动前的检查会确认这一点。
- 只测试过串行版 `cfl3d_seq`，样本之间的并行由本工具负责。

## 仓库结构

```
FIML/
├── fiml/                    通用库，与具体算例无关
│   ├── fortran_io.py        读 Fortran 无格式文件的记录
│   ├── cfl3d_inp.py         解析 CFL3D 的 inp，改最细一级的 NCYC 和 IREST 后另存
│   ├── grid.py              读输入网格，算单元中心和面积/体积
│   ├── beta_io.py           写/读 fiml_beta.dat
│   ├── solution.py          读 plot3dg.bin / plot3dq.bin
│   ├── case.py              读 case.yaml 并检查
│   ├── runner.py            准备样本目录、并行运行 CFL3D、检查运行
│   ├── kl.py                β 的先验：对数正态随机场的 KL 模态
│   ├── obs.py               观测：观测点、y、R、观测算子 H
│   ├── inversion.py         EnKF-MDA 反演：工作目录、每轮的步骤、分析公式
│   ├── testfields.py        测试用的随机 β 场
│   └── plotting.py          画 2D 场
├── tools/
│   ├── fiml_run.py          反演的命令行
│   ├── build_kl.py          单独计算、画出 KL 模态
│   ├── build_obs.py         单独建观测、画剖面
│   ├── test_one_sample.py   测试：β = 1 对照 + 一个随机 β
│   ├── test_restart_steps.py 测试：续算需要多少步
│   └── trial_*.py           早期手动试算的脚本，已被 fiml_run.py 取代，留作对照
├── cases/
│   ├── CBFS/case.yaml       CBFS 的全部配置（带逐行注释）
│   └── HUMP/case.yaml       驼峰的运行配置
├── cfl3d_mzh_version/       CFL3D 6.7 基线源码和 CMake 配置（未接入 β 接口）
├── cfl3d_patch/
│   └── fiml_beta_interface.diff   CFL3D 的 β 补丁（readkey.F、twoeqn.F）
├── docs/images/             README 用的图
└── local_test/              早期在驼峰上跑测试脚本的示例图
```

全库统一的单元顺序：先按网格顺序排块，块内 j 最快，然后 k，然后 i
（与 CFL3D 内部和 `fiml_beta.dat` 一致）。

## 参考文献

1. Parish, E. J., Duraisamy, K. A paradigm for data-driven predictive modeling using field inversion and machine learning. *Journal of Computational Physics*, 305:758–774, 2016.
2. Emerick, A. A., Reynolds, A. C. Ensemble smoother with multiple data assimilation. *Computers & Geosciences*, 55:3–15, 2013.
3. Strofer, C. M., Zhang, X.-L., Xiao, H. DAFI: An open-source framework for ensemble-based data assimilation and field inversion. *Communications in Computational Physics*, 29(5):1583–1622, 2021.
4. Menter, F. R., Kuntz, M., Langtry, R. Ten years of industrial experience with the SST turbulence model. *Turbulence, Heat and Mass Transfer 4*, 625–632, 2003.
5. Bentaleb, Y., Lardeau, S., Leschziner, M. A. Large-eddy simulation of turbulent boundary layer separation from a rounded step. *Journal of Turbulence*, 13:N4, 2012.
6. CFL3D: https://github.com/nasa/CFL3D
