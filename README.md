# FredTalk · 给视频和口播稿配动效

[![输入分成三版，选中的页面放大，修改后接着操作](assets/fred/first.gif)](assets/fred/showcase.mp4)

[看 81 秒完整样片](assets/fred/showcase.mp4) · [逐镜看画面与原词](references/aesthetic-preferences.md) · [下载最新版](https://github.com/3105059695-rgb/ui-motion-explainer/releases/latest)

把视频、口播稿和下面这段话一起发给能读取仓库、运行本地工具的 AI。

> 用 https://github.com/3105059695-rgb/ui-motion-explainer 的 $ui-motion-fusion 剪这条视频。先看 FredTalk 连续样片，通读我发的口播稿，按原声对时。自己找素材、看原图、选动效，调用随包 UI，讲到哪个词就让对应的对象发生变化。保留原声，实际复核后给我 MP4、出处和可改工程。

**第一次打开**　解压后直接打开 [index.html](index.html)，可离线播放七段。GitHub 文件页显示 HTML 源码，动图和分镜图可直接在仓库查看。演示为 Onyx 16.6.0 自绘样片，含动作拟音。示例的品牌、数字与画面不会作为本期素材自动插入。

**给 AI**　先读 [SKILL.md](SKILL.md) 和[七段动作](references/aesthetic-preferences.md)。只有文本能力时，可读 [guide.json](assets/fred/guide.json) 的原句和秒点。运行 `python -B -X utf8 scripts/ui.py` 会返回这套参考的本地路径。剪辑由宿主 AI 负责理解、审图与修订，本地脚本负责对时、取材、逐帧绘制与合成。只读聊天窗口不能直接在本机导出视频。

**安装**　Windows 双击 `Install-Windows.cmd`。在其他系统或需要升级时，见[安装与工具检查](docs/install.md)。从 GitHub 解压后也可以直接使用。需 Python 3.10+，第一次剪片还要准备 FFmpeg、字体以外的绘图依赖、浏览器和本地语音识别模型。字体随包。准备就绪后在该目录运行。

```sh
python -B -X utf8 scripts/ui.py solo --check
python -B -X utf8 scripts/ui.py solo --video "原声.mp4" --script "口播.txt" --project "本期工程" --plan-only
```

后续查图、修订、渲染由 AI 在同一工程完成。[单片流程](references/solo-edit.md) · [带另一条录屏](references/paired-edit.md) · [来源及许可说明](CREDITS.md)

本版以用户提供的 FredTalk 七镜为唯一动效来源。保留原 UI 组件作为可换内容的控件、字幕和图层。旧版独立动效工程需用对应的[历史版本](https://github.com/3105059695-rgb/ui-motion-explainer/releases/tag/v2026.12.31.2)另存。
