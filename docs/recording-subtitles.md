# 本地录屏剪辑与字幕

适用于 OBS 录屏裁剪、拼接、加字幕，以及已有字幕的换样式压制。用户只改样式时，直接走下一节；不要重跑完整制作流程。

## 已有字幕：快速换样式

1. 找到已校对 SRT、原始录屏、已确定的剪切点和已有 FFmpeg 命令。它们是本次输入；文字、时间轴和剪切点没有新问题就复用。不要重跑 ASR、搜索多个模型环境或重新分析整段录屏。
2. 用户说“danmaku-ts 自动字幕样式”时，直接使用 `tools/apply_danmaku_subtitle_style.cjs`。它调用 `D:/workspace/myrepo/danmaku-to-summary-ts` 的现有样式函数与 ASS 写入函数，避免自己猜字体、字号或换行。
3. 从原素材抽两帧：一条普通短句、一条长字幕。检查实际字体、可读性和左右边界，再修改已有渲染命令中的 ASS 路径，完整压制一次。预览供代理自行检查，不额外等用户确认。
4. 检查输出时长和代表性成片帧；有新故障再扩大验证。交付 MP4 和 SRT，需保留外观时附 ASS。

在仓库根目录执行，参数依次为 SRT、输出 ASS、视频宽高，最后可选 danmaku-ts 仓库路径：

```powershell
node tools/apply_danmaku_subtitle_style.cjs 'D:/video/reviewed.srt' 'D:/video/work/subtitles.ass' 1920 1080
```

脚本另存 `subtitles.ass.style.json`，只包含字幕参数。它优先读取 `production.json` 的 `clipTopics` 字幕设置；无该配置文件时读 `default.json`。

已验证的本机横屏样式：汉仪有圆 85简，白字粗黑描边；PlayRes 1280×720 中字号 68、描边 6、底边距 24，每行最多 18 字。换算到 1080p 字号约 102，而不是 40。字体文件为 `C:/Windows/Fonts/HYYouYuan-85J.ttf`。后续以仓库当前参数和用户要求为准。

**字号随 ASS 的 PlayRes 缩放。** 不能把 720 坐标系的 68 号字直接放进 1080 坐标系。长句先合理换行，不能为迁就长句把全片字号缩小。检查 FFmpeg `fontselect` 是否选中 `HYYouYuan_85J`，不要只看 ASS 声明。

FFmpeg 的 Windows 字幕路径容易转义出错：把 ASS 放到工作目录，以相对路径 `ass=subtitles.ass` 使用。Python 用参数列表调用 `subprocess.run`，PowerShell 用参数数组。不要拼接多层 shell 字符串。

一次抽帧示例：素材时间 `source_time` 映射到成片时间 `edited_time`，给字幕滤镜传入成片时间：

```python
subprocess.run([
    'ffmpeg', '-v', 'error', '-y', '-ss', str(source_time), '-i', source,
    '-vf', f'setpts=PTS+{edited_time}/TB,ass=subtitles.ass',
    '-frames:v', '1', 'preview.png'
], cwd=work_dir, check=True)
```

已有烧录小字幕的 MP4 不能直接再烧大字幕。回到原素材与已确定的剪辑时间轴，或使用未烧字幕的剪辑母版，避免两套字幕重叠。从原素材一次完成裁剪、拼接与烧字；不需要先完整重编码一个中间版。

本机可用 `h264_nvenc`：`-preset p5 -tune hq -rc vbr -cq 19 -b:v 0`，音频可用 `-c:a aac -b:a 192k`，MP4 加 `-movflags +faststart`。保留源分辨率和帧率。只在编码器确实不可用时回退 `libx264 -preset veryfast -crf 18`，不为简单换样式进行编码器调研。

## 第一次给录屏加字幕

- 一次检查素材时长、流信息、顺序；只在待裁剪边界和衔接处抽帧。保留原素材，输出放在录屏旁的独立目录，工作文件放 `work/`。
- 没有字幕时才运行本地 ASR。先用已安装的中文模型；已有字幕只针对明确缺失或出错片段重识别。Whisper 可使用 `condition_on_previous_text=False` 和较短窗口，减少静音与背景声导致的重复幻觉。
- 只给主要讲解者加字幕；背景直播的语音不能混入教程字幕。结合画面校正 CSS、OBS、Laplace 等术语。ASR 与抽帧不等于实际试听，不据此宣称“听过”。
- 在完整句尾确定剪切点；删除失败等待段后，字幕时间按同一编辑时间轴平移。保存原路径、每段保留起止、拼接偏移、成片时长、校对 SRT、ASS 及 FFmpeg 参数 JSON，方便之后仅改外观。
- 第一次压制前就确认目标样式并抽帧。用户已指定 danmaku-ts 风格时直接复用，不先做一版小号通用字幕。

若任务是岁己录播候选选材或既有数字投稿 ID，使用对应 `sui-clip-queue` / `bilibili-clip-upload` 流程。普通 OBS 教程不进入投稿队列。
