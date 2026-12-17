# 服务器端处理（仅远程数据）

远程数据先按 SKILL.md 的远程红线执行；SSH 会话与传输一律走 `ssh-remote-ops` 技能。本机 `Linux_ustc` 用 `keepalive_ssh.py Linux_ustc --askpass`，口令由用户在窗口输入。

## 纪律

- Python 环境一般用于科学数据分析，一般在登录节点或测试节点运行。
- 判断任务量过重时，征得用户同意后排队使用计算节点。
- 原始数据只读。
- 派生只写 `~/dsh-work/<task>/`。
- 不擅自 `sbatch`/`scancel`。
- 不把大 HDF5 拉回本地。

## 轻量提取

- 从 `Fields0.h5` 抽所需帧到 `~/dsh-work/<task>/fieldcache/*.npy`。
- 只算标量/剖面，导出 CSV/JSON/NPZ。
- 帧号、字段清单与口径写进交接文档。
- 只用于显示传输的块平均/降采样/有损图不得回用于定量；定量用完整原始数组。

## 完整后处理

- `rsync` 仓库 `utils/`、`scripts/`、`colormap/`、`requirements.txt` 到 `~/dsh-work/<task>/`。
- `uv venv` 建环境装依赖，以 `opencv-python-headless` 替代 `opencv-python`（`utils/utils.py` 顶层 `import cv2`，服务器无 GUI）。
- `MPLBACKEND=Agg`。
- 驱动显式传 `fileDir=`、`cacheDir=`（`cacheDir` 指到远端工作目录，不落 `D:/Data/cache/smilei`）。
- 带矩帧会读全部 `ParticleBinning*.h5`，首次较慢、给足超时；不需要矩时传 `moments=False`。

## 取回与预览

- 输出用 `rsync`（经 `ssh-remote-ops`）取回本地，最终 PDF 在本地 usetex 重出。
- 远端无 LaTeX 时，只在该次预览进程里设 `mpl.rcParams["text.usetex"]=False` 出 PNG，不改任何 rc 文件；此时 `\(...\)` 标签显示为字面、`\bm` 等 mathtext 也不支持。PNG 取回后由 agent 用 `read_image` 读图预览；**仅作预览，交付仍须本地 usetex 重出**。
