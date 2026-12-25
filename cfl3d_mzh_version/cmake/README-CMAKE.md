# CFL3D 6.7 的 CMake 构建说明

本目录与仓库根目录的 `CMakeLists.txt` 是**新增文件**，用于把 CFL3D 的构建
纳入 CMake。

本工程**不依赖上游 `build/` 目录**：`cmake/CFL3DSources.cmake` 里的所有
源码路径都取自 `source/` 与 `header/`，所以 `build/` 存不存在都不影响
CMake 构建，也不影响构建目录的命名（`build-cmake` / `build` 均可）。

需要留意的是：上游 `build/`（`Install`、`Makefile.in`、13 组
`makefile` / `makefile_cpp`）是**源码而非编译产物**，删除后不影响 CFL3D
的 Fortran 代码，但会失去 `./Install` + `make` 这条路径；若要回退，
用 `git restore build/` 即可恢复。

> ?? 本工程由上游 makefile 逐条静态翻译而来，**尚未经过实机编译验证**。
> 第 8 节列出了必须由实机确认的几个点。

---

## 1. 快速开始

最低要求：**CMake 3.15**（更高版本同样可用）。

```bash
# 在仓库根目录执行（构建目录不要用上游的 build/）
cmake -S . -B build-cmake
cmake --build build-cmake -j

# 可执行文件位于
ls build-cmake/bin
```

### 1.1 Fortran 编译器自动检测

无需手工指定编译器。如果 PATH 里存在 MPI 包装器，CMake 会按下面的顺序
自动挑选（在 `project()` 之前完成检测）：

| 优先级 | 候选 | 说明 |
| --- | --- | --- |
| 1 | `-DCMAKE_Fortran_COMPILER=...` | 命令行显式指定，最高优先级 |
| 2 | 环境变量 `FC` | CMake 自身即会采用 |
| 3 | `mpif90` → `mpifort` → `mpiifx` → `mpiifort` → `mpiif90` → `mpigfortran` | MPI 包装器 |
| 4 | `gfortran` → `ifx` → `ifort` | 普通编译器 |

优先选 MPI 包装器的原因：上游 make 体系本来就用 `mpiifort` 编译**所有**目标
（串行目标也用它，只是不定义 `-DDIST_MPI`、不链 MPI 库）。所以串行/并行
目标共用一个编译器即可，`mpif90` / `mpifort` 会自动带上 `mpif.h` 的搜索路径，
**不需要**再手工设置 `mpichdir` 一类变量（即上游 `Install -mpichdir` 的用途）。

如果挑中的不是 MPI 包装器（比如只有 `gfortran`），而 `CFL3D_BUILD_MPI` 仍为 ON，
配置阶段会给出警告，提示 MPI 目标会因缺少 `mpif.h` 而失败。

想改用某个特定编译器（例如 Intel oneAPI 的 ifx 包装器）：

```bash
module purge
module load compiler/intel/2021.3.0
module load mpi/intelmpi/2021.3.0
module load compiler/cmake/3.23.3

cmake -S . -B build-cmake -DCMAKE_Fortran_COMPILER=mpiifx -DCFL3D_CGNS=OFF
cmake --build build-cmake -j
```

### 1.2 安装

安装到指定前缀（对应上游文档里手工建立的 `bin/` 目录）：

```bash
cmake --install build-cmake --prefix /work/home/mzhhhhhh/cfl3d/cfl3d
```

---

## 2. 文件构成

| 文件 | 作用 |
| --- | --- |
| `CMakeLists.txt` | 工程入口：选项、输出目录、汇总信息 |
| `cmake/CFL3DCompilerSupport.cmake` | 编译器族判定 + flag 映射（对应 `build/Install`） |
| `cmake/CFL3DSources.cmake` | 全部源文件清单（对应各 `makefile` 的 `FSRC_*` / `SOURCE*`） |
| `cmake/CFL3DTargets.cmake` | 13 组目标定义与链接关系（对应 `build/Makefile.in`） |

---

## 3. 上游三个机制 → CMake 的对应

| 上游机制 | 具体做法 | CMake 中的等价物 |
| --- | --- | --- |
| `build/Install` 生成 makefile | 把 `@FFLAG@`、`@PREC@`、`@LFLAG@`、`@CPPOPT_SP@` 等占位符替换成平台/编译器取值 | `CFL3DCompilerSupport.cmake` 里按 `CFL3D_FAMILY`（Intel / IntelLLVM / GNU）分支 |
| 构造目录 `ln -s` 源码后就地编译 | 每个 `build/*/*/` 里全是源码的软链接 | 直接用 `source/` 绝对路径构造 target，**不再需要软链接**，源码树不会被写脏 |
| `-module $(CFLLIBSD)` 统一放 `.mod` | 所有目标（含复数版）都把 `.mod` 写到 `build/cfl/libs` | 全局 `CMAKE_Fortran_MODULE_DIRECTORY = <build>/mod` |
| 顶层 makefile 逐级下发 `CPPOPT`/`FFLAG` | 同一批源码在不同目标里用不同宏重复编译 | 每个 target 单独 `target_compile_definitions()`；实数/复数、串行/并行各建独立静态库 |
| 手工建立 `bin/` 软链接 | 把各构造目录的可执行文件汇总 | `CMAKE_RUNTIME_OUTPUT_DIRECTORY = <build>/bin` + `install(RUNTIME DESTINATION bin)` |

---

## 4. 目标清单与上游构造目录的对应

| CMake 目标 | 输出 | 上游构造目录 / 目标名 |
| --- | --- | --- |
| `cfl3d_common` | `libcommon.a` | `build/cfl/libs`（`Zlibs` / `cfl3d_libs`） |
| `cfl3d_common_cmplx` | `libcommon_cmplx.a` | `build/cflcmplx/libs`（`Zcmplxlibs`） |
| `cfl3d_dist_seq` | `libdist_seq.a` | `build/cfl/seq`（`Zseq`） |
| `cfl3d_dist_mpi` | `libdist_mpi.a` | `build/cfl/mpi`（`Zmpi`） |
| `cfl3d_dist_cmplx_seq` | `libdist_cmplx_seq.a` | `build/cflcmplx/seq`（`Zcmplxseq`） |
| `cfl3d_dist_cmplx_mpi` | `libdist_cmplx_mpi.a` | `build/cflcmplx/mpi`（`Zcmplxmpi`） |
| `cfl3d_seq` | `cfl3d_seq` | `cfl3d_seq` |
| `cfl3d_mpi` | `cfl3d_mpi` | `cfl3d_mpi` |
| `cfl3dcmplx_seq` | `cfl3dcmplx_seq` | `cfl3dcmplx_seq` |
| `cfl3dcmplx_mpi` | `cfl3dcmplx_mpi` | `cfl3dcmplx_mpi` |
| `precfl3d` | `precfl3d` | `precfl3d` |
| `ronnie` / `preronnie` | 同名 | `ronnie` / `preronnie` |
| `maggie` | `maggie` | `maggie` |
| `splitter` / `splittercmplx` | 同名 | `splitter` / `splittercmplx` |
| `cfl3d_tools_support` + 22 个工具 | `libtools_support.a` + 22 个 exe | `cfl3d_tools` |

> 库文件名的差异只是命名：上游各构造目录相互隔离，实体库可以都叫
> `libcommon.a`；CMake 把它们放在同一个构建目录，故加后缀区分。行为不变。

### 4.1 为什么 `libcommon` 只要 2 份，`libdist` 要 4 份

依据 `build/Makefile.in` 的下发方式：

| 目标 | 实际传给子 make 的 `CPPOPT` | 推论 |
| --- | --- | --- |
| `Zlibs` | `CPPOPT_SP` | 实数 `libcommon` 不含 `-DDIST_MPI`，串行/并行**共享** |
| `Zmpi` | `CPPOPT + CPPOPT_SP` | 主程序与 `libdist` 含 `-DDIST_MPI`、可选 `-DFASTIO` |
| `Zcmplxlibs` | `CPPOPT_SP + -DCMPLX` | 复数 `libcommon` |
| `Zcmplxseq` / `Zcmplxmpi` | `CPPOPT_SP [+ CPPOPT] + -DCMPLX` | 复数主程序与 `libdist` |

---

## 5. 宏组合对照表

`CPPOPT_SP`（所有目标都有）：

| 宏 | 来源 | 本工程开关 |
| --- | --- | --- |
| `LINUX` | `CPPOPT_SP` 恒定 | 恒定 |
| `P3D_SINGLE` | `CPPOPT_SP` 恒定 | `CFL3D_PLOT3D_SINGLE`（默认 ON） |
| `INTEL` | `CPPOPT_SP`，仅 Linux Intel 分支 | Intel / IntelLLVM 自动加入 |
| `DBLE_PRECSN` | `PREC_MPI` | `CFL3D_DOUBLE_PRECISION`（默认 ON） |
| `CGNS` | `-cgnsdir` 时 | `CFL3D_CGNS`（默认 OFF） |

`CPPOPT`（仅 MPI 目标）：

| 宏 | 本工程开关 |
| --- | --- |
| `DIST_MPI` | `cfl3d_mpi` / `cfl3dcmplx_mpi` 及其 `libdist` 自动加 |
| `FASTIO` | `CFL3D_FASTIO`（默认 OFF） |

`CPPOPT_CMPLX`：`-DCMPLX`，由 `CFL3D_BUILD_CFLCMPLX` 下的目标与复数 `libcommon` 自动加入。

**两类容易搞混的宏**（已核实源码用法）：

* `P3D_SINGLE` 与计算精度**无关**，只影响 `plot3d*.F` 写出的 PLOT3D 文件精度
  （上游 `CPPOPT_SP` 里恒定存在）。真正的精度开关是 `PREC=-r8` + `PREC_MPI=-DDBLE_PRECSN`。
* `INTEL` 只被 `source/cfl3d/libs/my_flush.F` 使用（Intel 下不做 flush）。
  gfortran 下不定义该宏，`my_flush` 退化为空例程，与上游 GNU 构建一致。
* `splittercmplx` **不带** `-DCMPLX`（上游即如此），复数性由
  `outgrd_cmplx.F` / `ingrd_cmplx.F` / `splitter_cmplx.F` / `main_cmplx.F`
  这四个变体文件实现。

---

## 6. 编译 flag 对照表

上游 `Install` 在 `FARCH=LINUX` + `linux_compiler_flags=Intel` 下给出：

```
FFLAG  = -O2 -w -ip -fno-alias -xHost -traceback -fpe0  -module $CURLIB/$(CFLLIBSD)
PREC   = -r8
LFLAG  = -z muldefs -xHost -traceback -fpe0
```

本工程的映射：

| 上游 | ifort | ifx / mpiifx | gfortran |
| --- | --- | --- | --- |
| `-O2` | `-O2` | `-O2` | `-O3`（上游注释：gfortran `-O3` ≈ ifort `-O2`） |
| `-w` | `-w` | `-w` | `-w` |
| `-ip` | `-ip` | 省略（ifx 默认行为） | 省略（含于 `-O3`） |
| `-fno-alias` | `-fno-alias` | 省略（ifx 已移除） | 省略（默认语义） |
| `-xHost` | `-xHost` | `-xHost` | `-march=native` |
| `-traceback` | `-traceback` | `-traceback` | `-fbacktrace` |
| `-fpe0` | `-fpe0` | `-fpe0` | 不加（上游对照表：gfortran 默认不 trap） |
| `-r8` | `-r8` | `-r8` | `-fdefault-real-8` |
| `-module DIR` | — | — | — （由 `CMAKE_Fortran_MODULE_DIRECTORY` 接管） |
| `-z muldefs` | `-Wl,-z,muldefs` | `-Wl,-z,muldefs` | `-Wl,--allow-multiple-definition` |

`-no_opt` 对应的 `-O0` 通过 `CFL3D_NO_OPT=ON` 控制。

---

## 7. 相对上游的 4 处修正（均不改变数值行为）

1. **`precfl3d` 补链 `libcommon`**
   上游 `build/precfl/seq/makefile` 的链接行只有 `$(LLIBS)`（CGNS 库），
   而 `dist/pointers.F` 使用 `module_kwstm` 的 `kws_get_nummem`，必然
   `undefined reference`。上游一直靠"手工再敲一条链接命令"绕过
   （见 CFL3D 编译笔记）。本工程直接让 `precfl3d` 链接 `cfl3d_common`。

2. **复数版主程序补链实数 `libcommon`**
   上游 `build/cflcmplx/libs/makefile` 的 `FSRC_LIBS` 不含 4 个
   `module_*.F90`（复数版复用实数版产出的 `.mod`），但**没有任何目标把
   实数版 `libcommon.a` 链进来**，因此 `libdist` 里 `qout/pointers/mgbl/setup`
   需要的 `kws_*` 实现缺失。本工程把 `cfl3d_common` 放在
   `cfl3dcmplx_*` 链接行的**最后**：前面的 `cfl3d_common_cmplx` 先满足符号，
   `cfl3d_common` 只被拉入 `module_*.o` 这几个成员。

3. **GNU 下补 `--allow-multiple-definition`**
   主程序对象含 `ccomplex.F`，`libcommon` 里也有同名成员；`-DCMPLX` 构建时
   两者都定义 `ccabs/ccmax/...`，一旦库成员被拉入就会重复定义。Intel 分支
   上游用 `-z muldefs` 兜住，GNU 分支上游留空，这里补齐等价选项。

4. **补 `NOREDIRECT` 开关**
   上游 `Install` 的帮助文本列出了 `-noredirect`，但脚本里没有实现该分支
   （`grep NOREDIRECT build/Install` 无命中）。这里按 `main.F` 中
   `#if defined NOREDIRECT` 的语义补成开关，默认 OFF，只作用于 4 个
   cfl3d 主程序。

---

## 8. 已知需要实机确认的点（按风险从高到低）

1. **`.F` 的预处理链**
   上游有两条路径：编译器内置 cpp（`MAKEFILE=makefile`）与外部 `cpp -P`
   （`makefile_cpp`）。源码里大量使用 `#   ifdef`、`#     include "mpif.h"`
   这类 `#` 后带空格的写法，标准 cpp 接受，Intel/GNU 的 `-fpp` 也应接受，
   但需实机确认 `#include "mpif.h"` 与 `#include "cgnslib_f.h"` 能正确展开。
   若失败，可回退为"外部 cpp 预处理 + 编译 `.f`"，或改用 `makefile_cpp`
   路径（需另加规则）。

2. **模块依赖顺序**
   `module_kwstm` ← `module_profileout`；`bc2005{i,j,k}_d` ← `module_stm_2005`；
   `qout/pointers/mgbl/setup` ← `module_kwstm`。同一 target 内 CMake 会自动排序，
   跨 target 已用 `add_dependencies` 覆盖。若 `-j` 下偶发"找不到 .mod"，
   优先检查 `CMAKE_Fortran_MODULE_DIRECTORY` 是否被外部覆盖。

3. **`-fpe0`**
   上游把它同时放在编译与链接 flag 里。它会让浮点异常直接中止进程，
   对老代码有时偏激进；如遇运行期 `SIGFPE`，可先去掉此项定位。

4. **`ifx` 与 CMake 版本**
   CMake 3.20 起把 ifx/mpiifx 识别为独立的 `IntelLLVM` 族；在 3.15~3.19 下
   CMake 会把它报成 `Intel` 甚至 `unknown`。本工程用编译器**可执行文件名**
   做兜底纠正（见 `CFL3DCompilerSupport.cmake` 第 1 节），所以 3.15 下也能
   走对分支；若仍判错，可用 `-DCFL3D_COMPILER_FAMILY=IntelLLVM` 强制指定。
   ifx 对 `-xHost`、`-fpe0`、`-Wl,-z,muldefs` 的接受度需确认；个别选项
   不被接受时可直接去掉（它们基本是性能/诊断选项，不影响数值正确性）。

5. **CGNS 关闭时被跳过的 3 个工具**
   `plot3dg_to_cgns`、`cgns_to_cfl3dinput`、`cgns_readhist` 在
   `CFL3D_CGNS=OFF` 时不构建（其主程序体整体位于 `#if defined CGNS` 内）。

---

## 9. GNU(gfortran) 的额外适配

### 9.1 隐式接口实参类型不一致（已自动处理）

CFL3D 是 Fortran 77 代码，同一个外部过程会在不同调用点传入不同类型的实参。
例如 `-DCMPLX` 时 `source/cfl3d/libs/twoeqn.F` 里：

```fortran
temp = ccmaxcr(temp, 0.)                  ! 第一个实参 COMPLEX(8)
temp = ccmaxcr(damp1(j,k,i)*re, small)    ! 第一个实参 REAL(8)
```

`ccmaxcr` 是隐式接口外部函数，ifort 完全不检查，而 gfortran ≥ 10 默认报
`Type mismatch between actual argument`。

`cmake/CFL3DCompilerSupport.cmake` 在 GNU 分支下**按编译器版本**自动追加：

| 选项 | 作用 | 引入版本 |
| --- | --- | --- |
| `-fallow-argument-mismatch` | 恢复实参类型不一致的传统行为 | GCC 10 |
| `-fallow-invalid-boz` | 放宽 BOZ 字面量检查 | GCC 10 |

判断依据是 `CMAKE_Fortran_COMPILER_VERSION VERSION_GREATER_EQUAL 10`。
用 `>= 10` 而不是 `> 10`：两个选项都是 **GCC 10 引入**的，卡到 11 会让
GCC 10 用户漏掉它们而继续报同样的错。版本号低于 10 时不会传这两个选项
（否则会因 "unrecognized command line option" 而失败）。
配置阶段会打印实际采取的分支。

### 9.2 `cputim.F` 的 ETIME 接口（已按编译器分派修复）

这是全工程**唯一改动上游源码**的地方（与数值逻辑无关）。两个 `cputim.F`
都要调用 ETIME，而两个编译器族的接口完全不同：

| 编译器 | ETIME 形式 | 说明 |
| --- | --- | --- |
| Intel (ifort/ifx) | `totaltime = etime(tm)` / `call etime(tm)` | 单参数，函数与子程序两种写法都支持，返回值同时填充 `tm(1:2)` |
| gfortran | `call etime(TARRAY, RESULT)` | 双参数子程序，没有单参数形式；`TARRAY`/`RESULT` 为 `REAL(4)` |

用 gfortran 预定义宏 `__GFORTRAN__` 分派，**Intel 路径一行未动**。

`source/cfl3d/dist/cputim.F`（`totaltime`、`tm` 均为显式 `real*4`，`ia` 为隐式
`INTEGER`，类型正好匹配 gfortran 要求的 `REAL(4)` / `INTEGER(4)`）：

```fortran
#if defined IBM
      totaltime = etime_(tm)
      call itime_(ia)
#elif defined __GFORTRAN__
      call etime(tm(1:2),totaltime)
      call itime(ia)
#else
      totaltime = etime(tm)
      call itime(ia)
#endif
```

`source/maggie/cputim.F` 原本已有 `#if defined ETFLAG` 分支，同样加一层：

```fortran
#if defined ETFLAG
      call etime_(tm)
      call itime_(ia)
#elif defined __GFORTRAN__
      call etime(tm(1:2),tm(3))
      call itime(ia)
#else
      call etime(tm)
      call itime(ia)
#endif
```

三点说明：

* `maggie/cputim.F` 里 `tm` 是显式 `real*4`，且 `tm(3)` 在紧随其后的语句中
  就被 `itime` 的结果覆盖（`tm(3) = ia(3) + 60*(ia(2) + 60*ia(1))`），所以直接
  用它当 `RESULT` 实参是安全的；`dist/cputim.F` 则复用已有的 `totaltime`。
* gfortran 的 `ITIME(IA)` 要求 `INTEGER(4)`，而 `ia` 以字母 `i` 开头、按隐式
  规则就是 `INTEGER(4)`，因此两个文件里的 `call itime(ia)` 都无需改动。
* 新增的注释行都以第 1 列的 `c` 开头（fixed-form 要求），不要用空格缩进。

要回退这处改动：

```bash
git restore source/cfl3d/dist/cputim.F source/maggie/cputim.F
```

但 GNU 构建会因此重新报 `Missing actual argument 'time' in call to 'etime'`；
Intel 构建不受这处改动影响。

---

## 10. 常用选项速查

| 选项 | 默认 | 说明 |
| --- | --- | --- |
| `CFL3D_BUILD_SEQ` / `_MPI` / `_CFLCMPLX` | ON | 控制主程序 |
| `CFL3D_BUILD_PRECFL3D` / `_RONNIE` / `_MAGGIE` / `_SPLITTER` / `_TOOLS` | ON | 控制其余工具 |
| `CFL3D_DOUBLE_PRECISION` | ON | 关掉即单精度（等价 `Install -single`） |
| `CFL3D_FASTIO` | OFF | 等价 `Install -fastio` |
| `CFL3D_NOREDIRECT` | OFF | 等价 `Install -noredirect`（上游未实现） |
| `CFL3D_PLOT3D_SINGLE` | ON | 上游 `CPPOPT_SP` 恒定定义 |
| `CFL3D_NO_OPT` | OFF | 等价 `Install -no_opt`（`-O0`） |
| `CFL3D_CGNS` / `CFL3D_CGNS_ROOT` | OFF / 空 | 等价 `Install -cgnsdir=DIR` |
| `CFL3D_COMPILER_FAMILY` | `auto` | 编译器族，可强制 `GNU` / `Intel` / `IntelLLVM` |
| `CMAKE_Fortran_COMPILER` | 自动探测 | 覆盖编译器，如 `-DCMAKE_Fortran_COMPILER=mpiifx` |

---

## 11. 故障排查

| 现象 | 排查方向 |
| --- | --- |
| 编译 `*.F` 报预处理错误 | 见第 8 节第 1 条 |
| `Cannot find module 'module_kwstm'` | 检查 `CMAKE_Fortran_MODULE_DIRECTORY`；确认 `cfl3d_common` 已先构建 |
| 链接期重复符号 | 确认全局链接选项生效（`-Wl,-z,muldefs` / `--allow-multiple-definition`） |
| `undefined reference to kws_get_nummem` | `precfl3d` 应链接 `cfl3d_common`（本工程已修正） |
| `undefined reference to etime` | GNU 分支，见第 9 节 |
| 运行期 `SIGFPE` | 暂时去掉 `-fpe0` 定位问题 |
