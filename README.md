# FIML 工作目录（CFL3D + DAFI）

CFL3D 与 Python 之间的通用接口库 `fiml/`，两个测试脚本，建先验（KL 模态）和观测的
命令，以及 EnKF-MDA 反演的分步命令 `tools/fiml_run.py`。
第 2 步部分（库的读写、运行、检查）的代码说明见 Claude Doc《fiml 库代码导读（第 2 步）》；
之后新增的 kl、obs、inversion 还没有写进这份 Doc。

## 目录结构

```
FIML/
├── fiml/                    通用库，与具体算例无关
│   ├── fortran_io.py        读 Fortran 无格式文件的记录
│   ├── cfl3d_inp.py         解析 CFL3D 的 inp，能改 NCYC、IREST 后另存
│   ├── grid.py              读输入网格，算单元中心和面积/体积
│   ├── beta_io.py           写/读 fiml_beta.dat
│   ├── solution.py          读 plot3dg.bin / plot3dq.bin
│   ├── case.py              读 case.yaml
│   ├── runner.py            准备样本目录、并行运行 CFL3D、检查运行
│   ├── kl.py                beta 的先验：对数正态随机场的 KL 模态
│   ├── obs.py               观测：观测点、y、R、观测算子 H
│   ├── inversion.py         EnKF-MDA 反演：工作目录、每轮的步骤、分析公式
│   ├── testfields.py        测试用的随机 beta 场
│   └── plotting.py          画 2D 场
├── tools/
│   ├── test_one_sample.py   测试一：beta=1 对照 + 一个随机 beta
│   ├── test_restart_steps.py 测试二：重启后要迭代多少步
│   ├── build_kl.py          按 case.yaml 的 prior 算 KL 模态
│   ├── build_obs.py         按 case.yaml 的 observations 建观测
│   ├── fiml_run.py          反演的命令行：init / prepare / run / observe / analyze ...
│   └── trial_*.py           手动试算用过的三个脚本（已被 fiml_run.py 取代，留作对照）
├── cases/
│   ├── CBFS/
│   │   ├── case.yaml        CBFS 的全部配置（运行、先验、观测、反演）
│   │   └── template/        模板目录（自己把文件放进来，见下）
│   └── HUMP/                驼峰算例的配置（以后用，写法同 CBFS）
├── local_test/              我在本地用驼峰算例跑两个测试得到的图
└── runs/                    输出（脚本自动建立）
```

换算例（例如驼峰）时：复制一份 `cases/CBFS` 改名，改里面的 `case.yaml`，
换模板目录里的文件。不用改 `fiml/` 里的代码。

## 在虚拟机上的准备

1. 把整个 `FIML` 文件夹放到虚拟机的 `~/FIML`。

2. 在 `~/FIML/cases/CBFS/template/` 里放下面的文件（`restart.bin` 只有续算时需要）：

   | 文件 | 说明 |
   |---|---|
   | `cbfs_L2_medium.inp` | 跑基线用的 inp，确认两处：关键字段（`>` 和 `<` 之间）有一行 `ifiml 1`；续算时 `MSEQ` 必须是 1，冷启动可以用网格序列（`MSEQ` > 1）。最细一级的 `NCYC` 和 `IREST` 写多少都行，脚本会按 `case.yaml` 改 |
   | `cbfs_L2_medium.x` | 网格 |
   | `bc2008_L2_medium.data` | 入口边界 2008 的数据文件 |
   | `restart.bin` | 基线 SST-2003 收敛后的重启文件（`run.restart: true` 时才需要） |

   不要把 `bayes.dat` 放进模板目录（放进去 CFL3D 就会用里面的常数）。

3. 打开 `cases/CBFS/case.yaml`，把 `run.command` 里的路径改成虚拟机上
   带 beta 补丁的 `cfl3d_seq` 的实际位置，例如
   `"/home/xxx/CFL3D/build/cfl/seq/cfl3d_seq < {inp}"`。
   再选启动方式 `run.restart`：
   - `true`（默认）续算：每个样本从 `restart.bin` 开始，样本 inp 写 `IREST = 1`，
     `ncyc` 是重启之后再算的步数；
   - `false` 冷启动：每个样本从头算，样本 inp 写 `IREST = 0`，不需要 `restart.bin`，
     `ncyc` 是从头算的步数（CBFS 基线约 24000 步收敛）。冷启动可以用网格序列
     （inp 里 `MSEQ` > 1）：这时 `ncyc` 只是最细一级的步数（NCYC 表最后一行），
     粗网格那几行按模板保留。例如模板 NCYC 是 2000/2000/20000，就写 `ncyc: 20000`。
     粗网格阶段 beta 不起作用（等于 1），只在最细网格上修正。

4. Python 需要 numpy、pyyaml、matplotlib（虚拟机上都已装好）。
   在 `~/FIML` 下运行脚本，不需要设置 PYTHONPATH。

## 测试一：单样本

```bash
cd ~/FIML
python3 tools/test_one_sample.py cases/CBFS/case.yaml --prepare-only   # 先只建目录，看文件对不对
python3 tools/test_one_sample.py cases/CBFS/case.yaml                  # 正式运行（NCYC 用 case.yaml 里的 2000）
```

输出在 `runs/CBFS_test_one/`：两个样本目录 `beta_one`、`beta_rand`，
`test_one_sample.png`（beta 场、u 场、u 的差、残差历史），`u_fields.npz`。
需要看的：

- 两个样本都显示 `OK`，`beta (CFL3D)` 一行的 min/max 与准备时打印的一致；
- `beta = 1 control` 一行：续算时残差应停在基线收敛的水平（不应升高一个量级以上）；
  冷启动时只打印最后的残差，应接近基线收敛的水平；
- `u(beta_rand) - u(beta_one)` 的最大差值不为零，图里差值集中在 beta 偏离 1 的地方。

## 测试二：重启步数

```bash
python3 tools/test_restart_steps.py cases/CBFS/case.yaml
python3 tools/test_restart_steps.py cases/CBFS/case.yaml --metric-box 0 6 0 2   # 只在分离区附近算误差
```

这个测试只用于续算（`run.restart: true`），冷启动时脚本直接退出。
同一个随机 beta 分别迭代 500、1000、2000、4000、6000、8000 步，外加一个
beta=1 的对照（200 步），最多 6 个同时运行。输出在 `runs/CBFS_restart_steps/`：
屏幕上的 `e(n)` 表和 `restart_steps.png`。`e(n)` 是 beta 引起的速度变化里
还没走完的比例，用它来定反演时每个样本的 `ncyc`。

## 先验（KL 模态）和观测

这两样每个算例只需建一次，之后每一轮反演都读它们。参数写在 `case.yaml`
的 `prior` 和 `observations` 两段里（见 `cases/CBFS/case.yaml` 的注释）。
LES 文件的路径相对于 `case.yaml` 所在目录，放在别处时写绝对路径。

```bash
python3 tools/build_kl.py cases/CBFS/case.yaml
python3 tools/build_obs.py cases/CBFS/case.yaml --check /path/to/baseline   # --check 可省
```

输出都在 `runs/CBFS/`：
- `kl_modes.npz`、`kl_modes.png`：模态、特征值、方差占比；图里有先验标准差 s(x)、
  前几个模态、方差占比曲线和两个先验样本。屏幕上要看的：`coverage`（保留的方差比例）、
  `orthonormality`（应小于 0.02），以及有没有 `WARNING`。
- `obs.npz`、`obs_points.csv`、`obs.png`：观测点、y、sigma、H 和剖面图。
  给了 `--check` 时打印该运行的失配 J = mean(((y - Hx)/sigma)^2)，并画进剖面图
  （CBFS 基线应为 3.49 左右，与手动试算一致）。

改了 `prior` 或 `observations` 的参数之后，要重新运行对应的命令。

## 反演（命令行）

`case.yaml` 里要有 `prior`、`observations`、`inversion` 三段。工作目录默认是
`runs/<算例名>/`，用 `--work` 可以放到别处。每一步一条命令：

```bash
python3 tools/fiml_run.py init    cases/CBFS/case.yaml            # 建 KL 模态和观测，抽先验样本 -> iter_0/W.csv
python3 tools/fiml_run.py prepare cases/CBFS/case.yaml --iter 0   # 建 iter_0/sample_1 ... sample_N
python3 tools/fiml_run.py run     cases/CBFS/case.yaml --iter 0   # 运行（已 OK 的样本跳过，断了可以再运行一次）
python3 tools/fiml_run.py observe cases/CBFS/case.yaml --iter 0   # HX、每个样本的 J、剖面图
python3 tools/fiml_run.py analyze cases/CBFS/case.yaml --iter 0   # EnKF-MDA 分析 -> iter_1/W.csv
python3 tools/fiml_run.py plot    cases/CBFS/case.yaml --iter 1   # beta 的集合平均和标准差
python3 tools/fiml_run.py status  cases/CBFS/case.yaml            # 每一轮做到了哪一步
python3 tools/fiml_run.py auto    cases/CBFS/case.yaml            # 从当前进度一直做到最后
```

第 1 轮起把 `--iter` 换成 1、2、……；最后一轮（`--iter` 等于 `inversion.iterations`）
是后验样本，只 prepare、run、observe，不再 analyze。每一轮的每个样本都是独立的
新算例（自己的目录 `iter_k/sample_s`），按 `run.restart` 从模板里的基线续算或冷启动，
不用上一轮的结果。

每一轮目录里的文件：`W.csv`（样本系数）、`beta_samples.png`、`sample_*`（CFL3D 运行
目录）、`HX.csv`、`observed.json`（每个样本的 J）、`profiles.png`、`analysis.npz`
（分析的中间量）。已经有结果的步骤不会被覆盖，要重做就加 `--force`。

## 出错时

脚本把每个样本的检查结果打印出来，`ERROR` 行说明哪一项没通过。
样本目录里 `run.log` 是 CFL3D 的屏幕输出，`cfl3d.out` 是主输出。
注意 gfortran 的 `STOP '...'` 返回码也是 0，所以不能只看返回码。
