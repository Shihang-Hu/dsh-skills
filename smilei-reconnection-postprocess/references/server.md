# 服务器端处理（仅远程数据）

远程数据按 `SKILL.md` §8 约束；SSH 会话与传输使用 `ssh-remote-ops`。本机 `Linux_ustc` 用 `keepalive_ssh.py Linux_ustc --askpass`，口令由用户在弹窗输入。

## 纪律

- Python 环境用于科学数据分析，通常在登录节点或测试节点运行；任务过重时先征得用户同意，再排队使用计算节点。
- 原始数据只读；派生数据仅写 `~/dsh-work/<task>/`。
- 不得擅自执行 `sbatch` / `scancel`。
- 不将大型 HDF5 文件下载到本地。

## 轻量提取

- 从 `Fields0.h5` 提取所需帧至 `~/dsh-work/<task>/fieldcache/*.npy`。
- 仅计算标量或剖面，导出 CSV/JSON/NPZ。
- 帧号、字段清单与口径写入交接文档。
- 仅用于显示传输的块平均/降采样/有损图不得回用于定量分析；定量分析须用完整原始数组。

## 完整后处理

- 用 `rsync` 将仓库 `utils/`、`scripts/`、`colormap/`、`requirements.txt` 同步到 `~/dsh-work/<task>/`。
- 用 `uv venv` 建环境并安装依赖，以 `opencv-python-headless` 替代 `opencv-python`（`utils/utils.py` 顶层 `import cv2`，服务器无图形界面）。
- 设 `MPLBACKEND=Agg`。
- 驱动显式传 `fileDir=`、`cacheDir=`；`cacheDir` 指向远端工作目录，不写 `D:/Data/cache/smilei`。
- 带矩帧读取全部 `ParticleBinning*.h5`，首次较慢，须预留充足超时；无需矩时传 `moments=False`。

## 取回与预览

- 用 `rsync` 经 `ssh-remote-ops` 取回输出；最终 PDF 在本地经 usetex 重新生成。
- 远端无 LaTeX 时，仅在该次预览进程内设 `mpl.rcParams["text.usetex"]=False` 生成 PNG，不修改任何 rc 文件；此时 `\(...\)` 标签显示为字面文本，也不支持 `\bm` 等 mathtext。PNG 取回后用 `read_image` 预览；该 PNG 仅用于预览，交付仍须在本地经 usetex 重新生成。
