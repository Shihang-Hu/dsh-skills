# 服务器端处理（仅远程数据）

远程数据先按 SKILL.md 的远程红线执行；SSH 会话与传输一律走 `ssh-remote-ops` 技能。本机 `Linux_ustc` 用 `keepalive_ssh.py Linux_ustc --askpass`，口令由用户在窗口输入。

## 纪律

- 原始数据只读；派生只写 `~/dsh-work/<task>/`。
- 登录节点只跑 `nice -n 10` 单进程轻量只读 Python。
- 不擅自 `sbatch`/`scancel`；要用计算节点先征得用户同意。
- 不把大 HDF5 拉回本地。

## 轻量提取（可在登录节点）

- 从 `Fields0.h5` 抽所需帧到 `~/dsh-work/<task>/fieldcache/*.npy`。
- 只算标量/剖面，导出 CSV/JSON/NPZ。
- 帧号、字段清单与口径写进交接文档。
- 只用于显示传输的块平均/降采样/有损图不得回用于定量；定量用完整原始数组。

## 完整后处理（较重）

- `rsync` 仓库 `utils/`、`scripts/`、`colormap/`、`requirements.txt` 到 `~/dsh-work/<task>/`。
- `uv venv` 建环境装依赖，以 `opencv-python-headless` 替代 `opencv-python`（`utils/utils.py` 顶层 `import cv2`，服务器无 GUI）。
- `MPLBACKEND=Agg`。
- 驱动显式传 `fileDir=`、`cacheDir=`（`cacheDir` 指到远端工作目录，不落 `D:/Data/cache/smilei`）。

## 带矩帧不在登录节点跑

读全部 `ParticleBinning*.h5` 的带矩帧相对登录节点限制属重活，不在登录节点跑；需要时先征得用户同意走计算节点，或只用 `moments=False` 的场量。

## 取回与预览

- 输出用 `rsync`（经 `ssh-remote-ops`）取回本地，最终 PDF 在本地 usetex 重出。
- 远端无 LaTeX 时，只在该次预览进程里设 `mpl.rcParams["text.usetex"]=False` 出 PNG，不改任何 rc 文件；此时 `\(...\)` 标签显示为字面、`\bm` 等 mathtext 也不支持。PNG 取回后由 agent 用 `read_image` 读图预览；**仅作预览，交付仍须本地 usetex 重出**。
