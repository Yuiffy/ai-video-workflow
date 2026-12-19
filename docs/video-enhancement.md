# NVIDIA 视频超分

## 公开流程摘要

AI Video Workflow 已有同一 NVIDIA SDK 的逐帧超分命令，接在生成/剪辑后、烧字幕前。2026-10-24 本机 RTX5080、CUDA13 已验收机器人动画：6秒576p到4K处理约13秒（不含Python启动），24fps、144帧和音轨保留。默认 ULTRA、不额外去噪；去噪0.65加去模糊0.35会减弱低清样片的眼睛纹理。仅验收动画，真人另测。运行需要 RTX、CUDA13 PyTorch 和 nvidia-vfx；超分不补帧、不转HDR，补帧先分镜。

## 环境与命令

复用 Comfy-Org 的 [ComfyUI Nvidia VFX Nodes](https://github.com/Comfy-Org/ComfyUI_Nvidia_VFX_Nodes)
所调用的 NVIDIA `nvidia-vfx` SDK；不启动 ComfyUI、不向常驻队列提交任务。
代码入口为 `src/video_enhance.py`。该功能独立于核心依赖，普通渲染与单测无需 GPU 包。
在专用环境安装 `nvidia-vfx==0.2.0.0`、numpy 和支持 CUDA 13 的 PyTorch。
不要为超分升级正在运行的生成服务环境；环境不满足时另建环境。
SDK 自带库和模型遵循 NVIDIA 的许可，不能随项目 MIT 许可重新分发。

从仓库根目录，用满足条件的 Python 执行：

```powershell
python -m src.video_enhance input.mp4 outputs/enhanced.mp4 --width 1920 --height 1080
# 先预览短样片；原帧率不变，音轨裁到相同时间范围
python -m src.video_enhance input.mp4 outputs/preview.mp4 --max-frames 48
# 只在对照确认需要时开启视频中的清理链
python -m src.video_enhance input.mp4 outputs/cleaned.mp4 --denoise 0.65 --deblur 0.35
```

本机还提供 `tools/enhance_video.ps1 -InputVideo ... -OutputVideo ...`：默认复用
`F:/ai/video/venv/Scripts/python.exe` 的 CUDA 13 PyTorch，SDK 独立安装在
`F:/ai/video/vfx-deps`，不修改常驻生成服务的包。其他机器用 `-PythonPath`、
`-DependencyPath` 显式指定；SDK 已安装进所选环境时传 `-DependencyPath ''`。
首次准备独立 SDK 目录可用 `uv pip install --python <CUDA13-Python> --target <SDK目录>
--no-deps nvidia-vfx==0.2.0.0`。脚本只为本次调用设置模块搜索路径，结束后恢复。

FFmpeg/FFprobe 不在 PATH 时可用 `--ffmpeg`、`--ffprobe` 指定。输出宽高为 8 的倍数、
64–8192，保持输入比例，倍率 1–4。先把 VFR、旋转元数据与 HDR 输入规范到合适的 SDR
中间件；该命令拒绝直接处理这些情况，避免默默改变时间轴或色彩。
输出 H.264/yuv420p MP4 和 `.vfx.json` 参数、帧数及计时报告；音轨直接复用，
容器不兼容时会失败，需另行明确转码，不会静默丢音轨。
逐帧推理、临时视频编码及音轨复用完成后才发布新文件；失败不覆盖原件。

## 选型与审核

优先对单镜头比较 Lanczos、直接 ULTRA、可选清理链。干净源可试 `HIGHBITRATE_ULTRA`，
直播源可试 `STREAMING_ULTRA`，均需取相同帧、相同区域审核，不因模式名称承诺更好。
检查轮廓、眼睛、头发、皮肤或材质、字幕及相邻帧的闪烁。细字和字幕尽量在超分后加入。
更清楚的轮廓不等于恢复真实细节；分辨率达到 4K 也不能据此宣称原生 4K。

2026-10-24 在本机 RTX 5080、PyTorch 2.14.1+cu130、nvidia-vfx 0.2.0.0 做了本地
机器人动画样片对照：512×288 → 1920×1080，直接 ULTRA 改善了轮廓；
DENOISE_MEDIUM 0.65 → DEBLUR_LOW 0.35 → ULTRA 会减弱眼睛纹理，故清理链不作为默认。
这是一组动画样片验收，不能代替真人、头发或皮肤素材的另行审核。
另用该 512×288 动画放大为 1024×576、循环至 6 秒并添加测试音轨，验证 4K 输出的
144 帧、24 fps 和音轨复用；这项验收检查吞吐与容器，不证明原生 576p 细节恢复。

补帧属于独立实验，不包含在此命令中。跨硬切的两帧不要直接插值；先分镜，镜头内处理后
再拼接，复查切点和最终时长。自动切镜检测不等于每个边界都正确。
HDR 也走独立色彩管理流程，不与 SDR 超分默认合并。
