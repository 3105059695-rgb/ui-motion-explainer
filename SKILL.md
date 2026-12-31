---
name: ui-motion-fusion
description: 用 FredTalk 动效剪口播视频、分析口播稿、配图、查素材、逐词对时、配录屏及续剪。接收视频和稿件后由 AI 自行选材并调用随包 UI。仅润色、配音、评审、网页开发或明确不要剪辑时不自动剪片。
metadata:
  version: "2026.12.31.3"
---

# FredTalk 口播剪辑

![同一输入产生三版网页，选择后沿用同一页面修改](assets/fred/first.gif)

**剪辑从看动效开始。** 打开[随包七镜](index.html)或[原样片](assets/fred/showcase.mp4)，先看 00:00–00:26 从输入、比较、选择到结果的完整过程，再看与本段相关的镜头。无法播放时打开[连续实帧](assets/fred/compare.jpg)和[分镜说明](references/aesthetic-preferences.md)。只读文本时读取 [guide.json](assets/fred/guide.json) 的各拍，说明能核对到什么程度。不要把文件名当成看过视频。首次运行 `python -B -X utf8 scripts/ui.py` 也会返回这套实样。

按用户的动词决定工作范围。仅评审就看原件并指出问题。只给照片就交图。只润色、配音或写脚本时不渲染视频。收到仓库地址按[接入步骤](AI-START.md)取得完整目录。脚本从 Skill 根目录运行，素材和工程放在外面，用实际绝对路径。对用户只需视频与原稿。

## 视频加口播稿

1. **先理解全稿。** 逐段看原片和手势，听原声，读[口播分析](references/script-visual-planning.md)。确定片子的核心问题和结论。每句话是展示对象、比较、操作、证明还是留给讲述者。保留原话、先后、数量、条件、否定和改口。相邻句讲同一操作时保留同一物体，一直演到结果。
2. **先试原声对齐。** 检查 `python -B -X utf8 scripts/ui.py solo --check`，仅缺工具时按[安装说明](docs/install.md)补齐。运行下方第一条，通读返回的 `brief.json`、本次 `timeline.json` 里的原词和差异。查原片中已有字幕与画面，已有字幕用 `--captions source`。脚本的建议需要你判断。
3. **做本期剪法。** 从[七镜](references/aesthetic-preferences.md)选合适的动作。用本期材料替换对象，按原词触发。确认、比较和后续操作要保留选择。对照原稿补齐自动流程没读懂的指代、反问和过程。你写 `--edit`，不向用户索要分镜表。具体格式见[单片操作](references/solo-edit.md)。照片、录屏与人物可做主画面。只用随包 FredTalk 镜头和用户 UI 原件，禁止调旧模板或把演示片拼进成片。
4. **自己取材。** 按[素材规则](references/material-choice-and-photo-direction.md)查原片和授权文件，再用公开事物名查图。看取回的每张原图，淘汰错图、检查出处。能拍到真实操作就保留实录。示意不能冒充真实操作。保密内容不联网。对缺失或受阻的步骤主动换词、换来源或换镜头。
5. **渲染并复核。** 在同一工程执行后两条命令。打开导出的 MP4，原速带声检查字幕、原词、动作落点、结果和连续性。查看手机尺寸。出现白底小字、对象跳变、图不对词、操作提前完成或需要暂停才看清，返回该段修改。技术解码仅验证文件。交付视频、来源和可编辑工程，说明实际审看范围。

```sh
python -B -X utf8 scripts/ui.py solo --video "原声.mp4" --script "口播.txt" --project "工程" --plan-only
python -B -X utf8 scripts/ui.py solo --project "工程" --edit "本期剪法.json" --online --collect-only
python -B -X utf8 scripts/ui.py solo --project "工程"
```

草案已正确时可省略 `--edit`。`--online` 只用于公开名词。禁止把视频、整稿、个人信息或密钥提交到图源。原录音没有被改写的授权。保留私人文件在工程本地。

## 其他入口

- 只有原稿需要分析时，用 `python -B -X utf8 scripts/ui.py prepare --script "口播.txt" --project "工程"`。保留原句，缺少音频时不编秒点。单独要图只做[取材与配图](references/material-choice-and-photo-direction.md)。
- 有另一路演示或 Onyx 双片时间线用 [pair](references/paired-edit.md)。用真实操作校对结果和入出点。
- 续修用 `python -B -X utf8 scripts/ui.py resume --project "工程" --at 00:08.50`。单片用 `solo` 接着做，双片用 `pair`。兼容 `scripts/ui.py direct -- solo` 等调用。已退役的独立动作工程保留在原版。
