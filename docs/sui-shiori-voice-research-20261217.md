# 《长冬》岁己与栞栞的连续对白怎么做

2026-12-17 · 公开资料调研与本地样片复核

建议先用 IndexTTS 2.5 逐角色制作独立干声，选定录音后再对画面、环境声和口型。先验证栞栞从轻声叫醒、干笑接梗到认真说长句时，听众能否一直认出她。关键句反复不对，再试先演后换声。以下没有把机器筛选当作听感验收。

## 先听接站这场戏

两版均取自[原试听目录](../outputs/sui-longwinter/voice-audition-20261216/listen-index-rerolls.html)的线性增益副本，按剧本顺序拼接，句间另加 220、320 毫秒静音。中间岁己完全相同。无背景音乐、变速或新推理。

| 版本 | 栞栞叫醒 | 岁己反问 | 栞栞接梗 |
|---|---|---|---|
| [A，按句挑选](../outputs/sui-longwinter/voice-research-20261217/station-A.wav) | 202 | 303 | 404 |
| [B，统一种子](../outputs/sui-longwinter/voice-research-20261217/station-B.wav) | 303 | 303 | 303 |

先不看文字听一遍，记录第一句听到了什么。再听第三句开头的“比”和句尾“两度”，判断两句栞栞是否像同一个人在先叫醒朋友、再尴尬找补。最后对照[栞栞日常原声](../outputs/shiori-male-voice-20261022/shiori-original-clean.wav)。如果两版都只像普通女声，可以两版都淘汰。A、B 同时更换两句，只供选片，无法由此推断某个种子更好。

## 已有样片说明了什么

[运行条件](../outputs/sui-longwinter/voice-audition-20261216/index_onset_followup/run_takes.py)固定日常参考、中文、无情绪向量、温度 0.8、top_p 0.8、top_k 30。下表只算 101、202、303、404，另三条 505 同时换了温度和种子，排除。数据来自[转写和边界](../outputs/sui-longwinter/voice-audition-20261216/index_onset_followup/takes_metrics.json)与[声纹对照](../outputs/sui-longwinter/voice-audition-20261216/index_onset_followup/identity_followup.json)。

| 原台词 | 大模型转写匹配，忽略标点 | 总时长 | 具体风险 |
|---|---|---|---|
| 醒醒，广东到了。 | 3/4 | 2.71–3.59 秒 | 101 被识别为“行行广斗啦”，声纹第一名仍是栞栞 |
| 你管这叫暖和？ | 4/4 | 2.23–2.47 秒 | 字对了还要听反问重音 |
| 比你那儿高两度。 | 2/4 | 2.19–3.47 秒 | 101、202 均有起音突兀标记且转写缺“儿”，需复听儿化 |

这 12 条里目标角色在七人声纹库都排第一，逐字匹配却只有 9 条。叫醒 202、接梗 404 在各自转写匹配的常温候选里，与另一段栞栞原声的相似度较高，因此选作 A。声纹第一名只说明在这组人中最接近。录音总时长也包含停顿。样本少，不能推算整集成功率。

## B 站与公开材料

- [带鱼《VR大楼决战》](https://www.bilibili.com/video/BV15gdWBFE5Q/)有岁己、栞栞，简介写明部分语音由 MiniMax TTS 制作，未写哪位角色、参考录音或参数。可作同题材成片对照。
- [電気療法《AI栞栞 · 偶像》](https://www.bilibili.com/video/BV1zh411M7Bw/)署名作者训练 SoVITS 4.0，属于歌声转换。[謬紗特的岁己模型卡](https://huggingface.co/Miuzarte/SUImodels)也把歌声转换与 VITS 分开。两项均缺少普通话多句对白验证。公开可索引的简介和模型卡里，未找到可复现的岁栞整集配音参数，评论区经验未核实。
- [参考音频选择研究，预印本](https://arxiv.org/abs/2610.40372)在四种 TTS 上发现，同一录音截哪一段会影响清晰度、自然度和相似度，不同模型对清晰度最好的片段意见尤其不一致。值得用剧本反测参考片段，不能据此直接指定栞栞的最佳片段。

## 下一轮怎样做最省试错

1. **挑参考。** 保留现有 11.95 秒护肤聊天作基准，另挑两段同一时期、同设备、无串音音乐、完整收尾的正常对话，分别偏平静与带笑。留出另一场直播作盲听对照。[素材审阅](../outputs/sui-longwinter/voice-library-audit/审阅报告.md)确认部分短样本来自同一长录音，避免把重复切片当独立对照。激动和大笑另存情绪库。
2. **用同一套戏选声音。** 每段参考都跑[剧本](../outputs/sui-longwinter/script.md)里的“醒醒，广东到了。”“比你那儿高两度。”“先囤能烧的，再囤能吃的。咱俩得熬好几年呢。”“那取暖呢？”，两颗固定种子 202、404，共 24 条。先不加情绪。每组随机隐藏来源、统一响度，分别记错字、像本人程度、跨句是否换人、表演是否合戏。优先保留两轮都稳的参考，再用未参与筛选的新台词复验。
3. **只调失效的部分。** [IndexTTS 2.5 官方示例](https://github.com/index-tts/index-tts)支持独立声线和情绪参考。锁住 spk_audio_prompt，在关键句只换同角色 emo_audio_prompt，试原版与 emo_alpha 0.3、0.5。两档是本项目试验值。用轻笑而非爆笑引导接梗，听见音色变薄或口音偏移就回退。发音问题另试 `<醒|XING3>醒，广东到了。` 或 `<栞|KAN1><栞|KAN1>`，已核对本机拼音表，实际读法待听。不要把“儿”强拆成单独一拍。
4. **保存通过的音频。** 本机 [infer_v2_5.py](D:/workspace/fun/IndexTTS-2.5/indextts/infer_v2_5.py) 第 627、682 行分别截取声线和情绪参考前 15 秒，第 667、728 行显示 use_random 与生成采样 do_sample 分开控制。即使关闭前者也应保存种子、模型版本、参考文件、文本、参数和最终 WAV。逐角色分轨，先听连戏，再混环境声。
5. **何时换路线。** 字准但笑点始终不对，先由配音者演出停顿和语气，或用已验证字准的 CosyVoice 3 作底稿，再用 [Seed-VC V2](https://github.com/Plachtaa/seed-vc) 的 convert-style=false 仅换音色，与原底稿、直接 TTS 同听。若原表演口音残留再比较 true，注意它也会改情绪。仓库已归档。若普通话长短句都持续不像，再用有授权的干净日常对白试 [GPT-SoVITS 少样本微调](https://github.com/RVC-Boss/GPT-SoVITS)，官网一分钟指可启动试验，不能保证还原。若已有专属 RVC，按[官方 FAQ](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI/wiki/FAQ-%28Frequently-Asked-Questions%29)权衡源音色残留与音质。先复核[旧样片](../outputs/sui-longwinter/voice-audition-20261216/audition_report.md)，避免整集无差别二次转声。

本次只整理公开材料与已有本地样片。对外发布前核对声音使用授权，注明 AI 二创。
