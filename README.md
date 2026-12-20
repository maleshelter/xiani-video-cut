# xiani-video-cut · AI 数字人与口播全自动精剪 Skill

把 **HeyGen 数字人（或真人口播） + HyperFrames 代码动画 + 专业剪辑视听逻辑（三元素主次 / 手势同步 / 暖中频人声口袋 EQ / 音频防呆门禁）** 打包成一套拿来就能跑的开源 Skill。

不用手搓剪映关键帧，不用学复杂特效软件：装进你的 AI 助手，把母片和字幕丢给它，一句指令就能自动规划分镜、生成代码动画、配准动作音效并跑完交片自检。

**开源协议：MIT · Python 3.9+（零第三方依赖）· 适配 Claude Code / Codex / Cursor / Antigravity**

---

## 一句话安装

把下面这段话发给具备本机终端能力的 **Claude Code、Codex、Cursor 或 Antigravity**：

> 请从 `https://github.com/maleshelter/xiani-video-cut` 安装 `v1.0.0` 到当前助手的个人 Skill 目录，保留 `SKILL.md`、`references/`、`scripts/` 的相对路径；安装前先检查脚本内容，已有同名目录先提示别覆盖。

也可以直接下载 Release 中的 `xiani-video-cut-v1.0.0.zip`，解压到你的 AI 助手 Skill 目录即可使用。

---

## 环境准备

1. **视频底层工具**：本机安装 `ffmpeg` 与 `ffprobe`（macOS 可执行 `brew install ffmpeg`）。
2. **动效渲染引擎**：安装 HeyGen 官方开源的 [heygen-com/hyperframes](https://github.com/heygen-com/hyperframes) Skill（负责把 HTML/GSAP 代码无损渲染成 1080p 透明浮卡与全屏动画）。
3. **母片来源**：任意真人口播原片，或通过 HeyGen 生成的数字人口播母片，外加对应的 `.srt` 字幕文件。

---

## 直接这样对 AI 说

- **生成分镜与三元素主次表**：
  > 用 `xiani-video-cut` 读取 `./demo.srt`，先帮我生成一份带「三元素主次、手势锚点、声音点」的分镜计划。
- **全自动精剪一条口播**：
  > 用 `xiani-video-cut` 帮我剪 `./avatar_raw.mp4` 和 `./demo.srt`：先给我出 25 秒 BGM 实混试听和关键动画静图确认，通过后再用 HyperFrames 渲染合片，最后跑音频门禁检查。
- **交片前单独做音频防呆检查**：
  > 用 `xiani-video-cut` 的音频门禁脚本检查 `./final.mp4`，看看有没有静音断档、短 BGM 卡碟循环或削波。

---

## 内置可运行脚本（零第三方依赖）

### 1. 分镜与三元素主次模板生成器（`scripts/init_edit_plan.py`）
读取任意 `.srt` 字幕，按句自动生成包含「时间戳、口播原文、当前秒主角（画面/文案/声音）、手势锚点、HyperFrames 动效建议、拟音点位」的 Markdown（或 JSON）分镜表：

```bash
python3 -IB scripts/init_edit_plan.py --srt ./demo.srt --out ./edit_plan.md
# 输出结构化 JSON 供下游脚本读取
python3 -IB scripts/init_edit_plan.py --srt ./demo.srt --format json --out ./edit_plan.json
```

### 2. 0-Token 交片音频防呆门禁（`scripts/check_audio_gate.py`）
纯本地只读检测成片音轨，专拦四类最容易肉眼漏掉的音频翻车：
1. **静音断档 / 演示段音量骤降**（低于全片中位响度 ≥10 dB 且持续 ≥2 秒）；
2. **短 BGM 机械卡碟循环**（提取 55–220Hz 低频包络做周期自相关检测，同时校验源 BGM 时长）；
3. **响度削波**（True Peak > `-0.3 dBFS`）；
4. **全片动态过平**（无情绪起伏的白噪音式配乐）。

```bash
python3 -IB scripts/check_audio_gate.py ./final.mp4
python3 -IB scripts/check_audio_gate.py ./final.mp4 --bgm ./bgm.mp3 --json
```

---

## 方法论亮点（沉淀自多轮实战精剪）

- **三元素主次法则**：每一秒只定 1 个主角（画面 / 文案 / 声音），彻底告别「特效、大字、贴纸挤同一秒」的廉价炫技感。
- **手势 × 动画同步**：围绕人物自然抬手、掌心托举、指向节奏落位浮卡，保留真人表现力且严格 0 遮脸。
- **剪前先锁样**：先出 25 秒 BGM 实混试听与关键静态确认图，点头再渲整片，避免盲渲返工。
- **无字极简矢量小插画**：抽象概念用干净无字动效直观演示，杜绝无关旧画面文字抢戏。
- **暖中频人声口袋 EQ**：电钢、吉他等暖调 BGM 强制 `highpass=120Hz` + `950Hz -4dB` 给口播让位，人声清亮靠前、配乐舒服托底。

详细参数与避坑清单请查阅 [references/editing-playbook.md](references/editing-playbook.md)。

---

## 隐私与安全说明

- 所有脚本均在本地只读/新建文件运行，**不联网、不上传任何音视频素材、不删除或覆盖原始文件**。
- 使用在线大模型或第三方视频工具时，请自行核对对应平台的数据与版权条款，并选用拥有合法商用授权的配乐与音效素材。

`v1.0.0`
