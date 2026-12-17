# 服务器端处理（仅远程数据）

远程数据先按 SKILL.md 的远程约束执行；SSH 会话与传输一律使用 `ssh-remote-ops` 技能。本机 `Linux_ustc` 使用 `keepalive_ssh.py Linux_ustc --askpass`，口令由用户在弹窗中输入。

## 纪律

- Python 环境一般用于科学数据分析，通常在登录节点或测试节点运行。
- 判断任务负载过重时，应征得用户同意后再排队使用计算节点。
- 原始数据只读。
- 派生数据仅写入 `~/dsh-work/<task>/`。
- 不得擅自执行 `sbatch` / `scancel`。
- 不将大型 HDF5 文件下载到本地。

## 轻量提取

- 从 `Fields0.h5` 提取所需帧至 `~/dsh-work/<task>/fieldcache/*.npy`。
- 仅计算标量或剖面，并导出为 CSV/JSON/NPZ。
- 帧号、字段清单与口径写入交接文档。
- 仅用于显示传输的块平均 / 降采样 / 有损图不得回用于定量分析；定量分析必须使用完整原始数组。

## 完整后处理

- 使用 `rsync` 将仓库中的 `utils/`、`scripts/`、`colormap/`、`requirements.txt` 同步到 `~/dsh-work/<task>/`。
- 使用 `uv venv` 创建环境并安装依赖，以 `opencv-python-headless` 替代 `opencv-python`（`utils/utils.py` 顶层 `import cv2`，服务器无图形界面）。
- 设置 `MPLBACKEND=Agg`。
- 驱动须显式传入 `fileDir=`、`cacheDir=`；`cacheDir` 指向远端工作目录，不写入 `D:/Data/cache/smilei`。
- 带矩帧会读取全部 `ParticleBinning*.h5`，首次较慢，需预留充足超时；无需矩时传入 `moments=False`。

## 取回与预览

- 使用 `rsync` 经 `ssh-remote-ops` 将输出取回本地，最终 PDF 在本地通过 usetex 重新生成。
- 远端无 LaTeX 时，仅在该次预览进程内设置 `mpl.rcParams["text.usetex"]=False` 生成 PNG，不修改任何 rc 文件；此时 `\(...\)` 标签会显示为字面文本，也不支持 `\bm` 等 mathtext。PNG 取回后，由 agent 使用 `read_image` 读图预览；**该 PNG 仅用于预览，交付仍须在本地通过 usetex 重新生成**。
