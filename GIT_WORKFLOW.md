# maziheng 分支协作手册

在 [Hanyan10086/FIML_CFL3D](https://github.com/Hanyan10086/FIML_CFL3D) 里，同门维护 `main`，自己的代码提交到 [`maziheng`](https://github.com/Hanyan10086/FIML_CFL3D/tree/maziheng)。以下命令均由你本人在仓库根目录执行。

| 名称 | 含义 |
| --- | --- |
| `maziheng` | 你本地开发的分支 |
| `origin/maziheng` | 本地记录的 GitHub 个人分支状态，也是当前配置的上游 |
| `origin/main` | 本地记录的同门主分支状态，执行 `git fetch origin` 后更新 |

**记住合并的方向。** 先确认当前分支是 `maziheng`，再执行 `git merge origin/main`。这会把同门的更新带到你的分支，远端 `main` 保持原样。整个流程无需切换到本地 `main`。

## 1. 开始工作前

```bash
git status -sb
git branch -vv
```

如果首行是 `## maziheng...origin/maziheng`，就可以继续。如果在其他分支，先处理好该分支未提交的改动，工作区干净后再执行 `git switch maziheng`。

## 2. 保存自己的改动

首次导入 CFL3D 时，先检查源码目录里是否混入编译产物、网格、算例结果或本机路径。确认后暂存本次要提交的文件。

```bash
git status --short --untracked-files=all
git add -- cfl3d_mzh_version .vscode/settings.json README.md GIT_WORKFLOW.md
git diff --cached --stat
git diff --cached --name-only
git commit -m "导入支持 Windows 和 CMake 的 CFL3D 6.7，并适配 FIML β 接口"
```

以后的提交只选当次改动的路径。若同一文件里有多项修改，可以用 `git add -p` 分段选择。误暂存时用 `git restore --staged -- 文件路径` 取消暂存，本地文件内容会保留。

## 3. 把同门的更新合进来

在 `maziheng` 上，先用 `git status -sb` 确认没有待提交的文件，再执行以下命令。

```bash
git fetch origin
git status -sb
git log --oneline HEAD..origin/main
git diff --stat HEAD...origin/main
```

`fetch` 更新本地的远端记录，工作区文件保持不变。后两条命令分别列出待合入的提交和同门从共同祖先以来的文件变化。

如果状态显示相对 `origin/maziheng` 有 `behind`，说明个人分支在别处也有提交。先执行 `git merge origin/maziheng` 并处理可能的冲突。然后再合入同门的主分支。

```bash
git merge origin/main
```

若提示 `Already up to date.`，说明同门的提交已经包含在当前分支里。单独执行 `git pull` 默认跟踪 `origin/maziheng`，不会自动把 `origin/main` 合进来。

## 4. 有冲突时

1. 执行 `git status` 查看冲突文件。合并 `origin/main` 时，VS Code 的 Current 是当前 `maziheng` 的内容，Incoming 是同门的改动。
2. 逐段编辑，保留需要的两边修改，去掉 `<<<<<<<`、`=======`、`>>>>>>>` 标记。尤其留意 README 的安装说明、β 文件格式和求解器输出格式。
3. 对每个已解决的文件执行 `git add -- 文件路径`，再执行 `git diff --cached --check` 和 `git status`。
4. 全部解决后执行 `git merge --continue`。如果希望取消本次尚未完成的合并，执行 `git merge --abort`。

## 5. 验证并推送个人分支

按 [README 的编译说明](README.md#安装) 重新构建受影响的目标，运行对应算例。若同门更新了 `cfl3d_patch/`，需对照你目录里的实现检查接口变化。合并分支不会自动把补丁应用到 `cfl3d_mzh_version/`。

```bash
git status -sb
git log --oneline origin/maziheng..HEAD
git push origin maziheng
git status -sb
```

如果推送被拒并提示 `non-fast-forward`，执行 `git fetch origin` 和 `git merge origin/maziheng`，验证后再推送。避免强制推送覆盖别处的提交。

推送到 `maziheng` 后，同门可以在 GitHub 上查看你的分支。需要把成果交回主分支时，再创建 Pull Request，选择 `base: main` 和 `compare: maziheng`。
