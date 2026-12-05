# 本地 MiniMax H3

当前项目支持 `dreamina` 和 `minimax_h3` 两种视频供应商。H3 通过本机 ComfyUI
原生 HTTP API 生成带音频的视频，无需 Dreamina 点数或 Prompt 润色 API。
[H3 Studio](https://github.com/Yuiffy/minimax-h3-comfyui-studio) 提供独立的网页创作台；
这里的 Python 适配器使用 ComfyUI 原生节点，支持文生视频、首帧和可选尾帧。
多图、视频和音频参考请使用 Studio。

## 本机目录和启动

RTX 5080 16GB、i5-13600K、64GB RAM 的安装位于 F 盘：

| 内容 | 路径 |
| --- | --- |
| ComfyUI 和模型 | `F:\ai\video\ComfyUI`、其下 `models/` |
| 独立 Python/CUDA 环境 | `F:\ai\video\venv` |
| Studio 源码 | `F:\fworkspace\minimax-h3-comfyui-studio` |
| 模型下载日志 | `F:\ai\video\logs\model-download.log` |
| 服务日志 | `F:\ai\video\logs\comfy-*.stderr.log` |
| 账号与初始密码 | `F:\ai\video\private` |
| ComfyUI 输入和输出 | `F:\ai\video\ComfyUI\input`、`output` |
| 下载和运行缓存 | `F:\ai\cache`、`F:\ai\video\cache` |

```powershell
./tools/start_minimax_h3.ps1
python -m src.cli doctor
```

浏览器打开 <http://127.0.0.1:8188/h3_easy/app>。启动器在后台运行服务，默认只监听本机。
服务启用磁盘动态卸载、不锁页、单卸载流、关闭节点缓存、预留 2GiB 显存。
没有配置 Prompt 服务时，在网页高级输入选择跳过 AI 润色并填写最终 Prompt。

模型使用 Studio README 指定的 INT8 FL2VA / REF2VA、Qwen3-VL NVFP4 AWQ 文本编码器、
FP16 视频 VAE 和 FP32 音频 VAE，合计约 59GiB。权重无法整体装入 16GB 显存，
需要 CPU/磁盘卸载；速度会受到其他程序的内存占用和 SSD 速度影响。

## 在工作流中选择

```powershell
python -m src.cli plan projects/minimax-h3-local/project.json --dry-run
python -m src.cli video projects/minimax-h3-local/project.json
python -m src.cli poll projects/minimax-h3-local/project.json

# 临时切换其他项目；voice/render/run 也需要使用相同供应商
python -m src.cli video <project.json> --video-provider minimax_h3
python -m src.cli render <project.json> --video-provider minimax_h3
python -m src.cli video <project.json> --video-provider dreamina
```

选择优先级：`--video-provider` > 项目 `video_provider` > 配置 `video_provider` > Dreamina。
`jimeng` 命令固定使用 Dreamina，`minimax` 命令固定使用本地 H3。
建议在项目中保存供应商，避免生成与合成选择不同。

`config.json` 的 `minimax_h3` 可设置 `base_url`、`width`、`height`、`duration`、`steps`、
`seed`、`timeout_seconds`、`poll_seconds`，以及 `first_frame` / `last_frame` 图片路径。
参考图片路径相对于配置文件解析；这些图片只通过本机 HTTP 上传。
默认 512×288、8 步、时长上限 2 秒，H3 自动向上对齐为 56 帧 / 2.333 秒。
实际镜头时长取场景 duration 与本地 duration 上限的较小值，不截断旁白。
增大尺寸/时长需要更多资源，应先单镜头测试。尺寸必须是 32 的倍数。

项目输出目录包含 `minimax_h3/<scene>/job.json`、`workflow.json`、`history.json` 和视频。
与 `jimeng/` 下的远端任务分开保存。任务提交前写入 UUID；网络中断只查询原 ID，
不会自动重新生成。超时返回退出码 2 后使用 `poll`；若状态为 unknown，先检查队列、
历史和服务日志。失败或修改 Prompt 后要重拍，请使用新 scene ID 或新输出目录。

用 `output_dir` 的绝对路径将项目的语音、渲染中间文件和视频也放到 F 盘；
示例项目包含 F 盘输出目录；若配置中有 `output_dir`，它优先于项目 `output`，
请将它也改到 F 盘，或移除该项以使用每个项目自己的目录。模型和生成素材不进入 Git。

## 安装或修复

独立环境使用 Python 3.12、支持 Blackwell 的 CUDA PyTorch 和最新 ComfyUI requirements。
设置 `UV_CACHE_DIR=F:\ai\cache\uv` 后安装依赖，避免大下载缓存落在系统盘。
Studio 的安装与模型下载脚本需要以下环境变量（按实际目录调整）：

```powershell
$env:H3_COMFYUI_ROOT = 'F:\ai\video\ComfyUI'
$env:H3_PYTHON_SITE_PACKAGES = 'F:\ai\video\venv\Lib\site-packages'
$env:H3_AUTH_DIRECTORY = 'F:\ai\video\private'
$py = 'F:\ai\video\venv\Scripts\python.exe'
& $py F:\fworkspace\minimax-h3-comfyui-studio\tools\download_minimax_h3.py
# ComfyUI 已启动时运行；随后重启
& $py F:\fworkspace\minimax-h3-comfyui-studio\tools\install_h3_easy.py
```

下载器支持断点续传并验证所有模型的大小和 SHA-256。高清化模型是可选项，
基础视频生成不依赖它们。Studio、ComfyUI 与模型各自遵循上游许可。

本机 ComfyUI 0.41.0 / workflow-templates 0.11.86 上，上游安装器生成连线时出现
`IndexError`。已复制 `custom_nodes/ComfyUI-H3-Easy`，改为导入并收藏 Studio 仓库
自带的工作流。修复导入脚本保存在 `F:\ai\video\install_bundled_workflow.py`；
它需要 ComfyUI 已启动。Studio 网页直接构建生成图，不依赖这个示例模板的导入器。

## 2026-10-17 模型核对

直接检查 [Comfy 官方模型库](https://huggingface.co/Comfy-Org/MiniMax-H3)、
[LightX2V Turbo 配置](https://github.com/ModelTC/Minimax-H3-Turbo#1-model-specs) 和
[官方当前模板](https://github.com/Comfy-Org/workflow_templates/blob/main/templates/video_minimax_h3_t2v.json)，
原 Studio README 并未包含所有新版本。当前 CUDA 13 平台上，官方仍优先推荐
INT8 ConvRot 主模型而非 FP8。NVFP4 AWQ 文本编码器仍是所选格式。

新增的 `minimax_h3_video_vae_int8_convrot.safetensors` 约 2.62GiB，比 FP16 VAE
约 4.85GiB 更小；上游实验仓库报告较快解码，需要新版 ComfyUI，具体收益以本机实测为准。
`minimax_h3.video_vae` 可以切换到它；默认值仍保留原始 FP16，便于普通安装使用。

本地适配器还支持 `turbo_lora`。所装
`minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors` 对应 544p 训练版，
按上游设置 `steps: 8`、`shift_video: 12`、`shift_audio: 3`，采样器自动选择 Euler。
768p 版本的视频 shift 是 6，不能混用。LoRA、尺寸和模型设置纳入任务指纹，
切换配置后用新场景或输出目录测试。

本机 `config.json` 已选择 INT8 视频 VAE 和这个 Turbo 8 步版本；公开的
`config.example.json` 保持只需原 README 五个模型的基础配置。

W6A8 主模型约 14.89GiB，原作者仍标为 work in progress；更小并不自动代表更高质量。
[Unsloth H3 GGUF](https://huggingface.co/unsloth/MiniMax-H3-GGUF) 可进一步降低权重内存，
但其说明以 stable-diffusion.cpp / Unsloth 运行时为主，不能直接替换当前 UNETLoader。
因此先验证官方原生 INT8 路径。LTX-2.5 是另一模型家族，需要独立的 Gemma 编码器、
VAE 和工作流；发布更晚不能证明在这台机器上效果更好，本次保留 H3 作为用户指定的本地供应商。

## 本机实测

2026-10-17 已从本项目 `video` 命令真实提交并完成生成，任务 ID
`ccc916ed-5cca-4b94-829f-a76225d63778`。使用 INT8 FL2VA、NVFP4 文本编码器、
INT8 视频 VAE、Turbo 8-step v1.0（544p 训练版）、Euler 和 shift 12/3。

| 验证项 | 结果 |
| --- | --- |
| ComfyUI / Torch | 0.41.0 / 2.14.1+cu130，RTX 5080 CUDA 计算通过 |
| 模型文件 | README 五个模型及新增 VAE、LoRA，全部 SHA-256 通过 |
| 实际视频 | 512×288，24fps，56 帧，2.333 秒，H.264 MP4 |
| 原生音轨 | AAC，32kHz，双声道；可解码，峰值 -11.0dB，非静音 |
| 首次生成耗时 | 232.24 秒，含模型加载、文本编码、采样、音视频解码 |
| 画面审查 | 首、中、末帧均正常；黄铜机器人坐在工作台上并举手 |
| 项目测试 | 37 项通过，含 HTTP 恢复和浏览器 → FFmpeg 合成 |
| 完整 `run` | 复用 H3 镜头 → 现有 CosyVoice 配音 → HTML / 字幕合成成功，输出约 5.92 秒的 1080p MP4 |

原生测试视频位于
`F:\ai\video\workflow-outputs\minimax-h3-local\minimax_h3\robot\video.mp4`；
任务图和执行历史在同目录。音轨验证基于解码和信号检测，未据此评价听感。
完整合成示例为 `F:\ai\video\workflow-outputs\minimax-h3-local\minimax-h3-local.mp4`；
1080p 是合成画布尺寸，H3 原生镜头仍为 512×288。
安装清单、上游提交、验证日志和输出校验值记录在 `F:\ai\video\installation-report.json`。
其他尺寸、长视频和多参考工作负载尚未由此测试证明；首次加载和并行软件占用会影响耗时。
