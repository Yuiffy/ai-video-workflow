# 本地 MiniMax H3 · Tela

启动 `tools/start_minimax_h3.ps1`，然后用 `python -m src.cli doctor` 查看模型状态。
浏览器可直接打开 [本机创作台](http://127.0.0.1:8188/h3_easy/app)。模型、缓存和工作台输出位于
`F:\ai\video\tela-runtime`。安装与模型表见 [Studio 的 Tela 分支](https://github.com/Yuiffy/minimax-h3-comfyui-studio/tree/codex/tela-h3)。

```powershell
python -m src.cli video <project.json> --video-provider minimax_h3
python -m src.cli poll <project.json> --video-provider minimax_h3
python -m src.cli image <project.json> --scene opening
```

命令行通过本机 Studio 队列提交，生成完成后取回项目输出目录。用 `--dry-run` 查看参数。
已有成功的 ComfyUI 输出仍可参与合成。要用 Tela 重拍旧镜头，请指定新的场景或输出目录。
需要临时启动旧服务时，使用启动器的 `-LegacyComfyUI -Port 8189`，并在单独配置文件中
设置 `minimax_h3.backend = "comfyui"` 和对应地址。

在项目的场景中加入 `tela` 指定参数，素材路径相对于项目 JSON。以下两个例子分别指定首尾帧和多参考图。

```json
{"first_frame":"frames/open.png","last_frame":"frames/end.png","width":512,"height":288,"duration":3,"seed":42}
```

```json
{"references":[{"path":"refs/robot.png","size":"0.23mp"},{"path":"refs/cup.png","size":"0.16mp"}],"profile":"base","steps":25,"audio":"generate"}
```

时长取场景和 Tela 上限中较小的值，然后对齐帧数。多参考图在提示词中用 `<Picture 1>`、`<Picture 2>` 标记。
图片输出由 `tela_image` 设置默认尺寸及参考图，场景的尺寸、参考图和种子可覆盖它。
合成项目可继续使用 `voice`、`render` 或 `run`。

2026-12-05 在 Windows、RTX 5080 16GB、Tela 0.4.10 和 12GB 显存预算下完成 GPU 实测。
样片、实际请求和 FFprobe 记录位于 `F:\ai\video\tela-runtime\verification`。

| 实测 | 规格 | Tela 日志耗时 |
| --- | --- | ---: |
| 文生图 | 1024×1024，PNG | 15.44 秒 |
| 双参考图生图 | 1024×576，PNG | 16.12 秒 |
| 文生视频 | 512×288，56 帧，Turbo 8 步，生成音频 | 17.75 秒 |
| 首尾帧 | 512×288，56 帧，Turbo 8 步，生成音频 | 20.08 秒 |
| 仅首帧 | 512×288，73 帧，静音，CRF 20 | 18.54 秒 |
| 仅尾帧 | 576×320，56 帧，生成音频 | 19.64 秒 |
| 双参考图生视频 | 512×288，56 帧，基础 12 步，生成音频 | 21.48 秒 |
| 图加视频导引 | 512×288，56 帧，基础 8 步，沿用导引声音 | 25.18 秒 |
| 首尾帧长样例 | 640×352，124 帧，Turbo 8 步，生成音频 | 32.00 秒 |

旧 ComfyUI 机器人样片和 Tela 文生视频使用同一提示词、种子、分辨率和 8 步设置。
旧版记录为 232.24 秒，这次 Tela 为 17.75 秒。两次使用的权重量化和运行条件有差异。
首尾帧样片的首帧与尾帧对各自输入的 SSIM 为 0.952 和 0.951。
网页中文生图与项目 `image`、`run`、`poll` 均通过，完整样片为约 5.92 秒的 1080p
带字幕视频。项目的 53 项自动化测试全部通过。
