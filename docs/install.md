# 安装和升级

下载 [GitHub Release](https://github.com/3105059695-rgb/ui-motion-explainer/releases/latest) 的技能 ZIP，解压后找到 `install.py` 所在的文件夹。需要已有的 Python 3.10 或更新版本。从下载目录安装，旧安装先保留。想先看动效，可以直接打开 [FredTalk 预览](../index.html)。

## 选择在哪个客户端使用

Windows 双击 `Install-Windows.cmd`，按下表中的数字，按 `Q` 取消。也可以在解压目录只运行所需的一条命令。macOS 和 Linux 可将 `python` 换成 `python3`。

| 在哪里使用 | Windows 菜单 | 首次安装或后续更新 |
| --- | --- | --- |
| Codex | 1 | `python -B -X utf8 install.py --host codex --slash --update --brief` |
| WorkBuddy | 2 | `python -B -X utf8 install.py --host workbuddy --update --brief` |
| 两端共用 | 3 | `python -B -X utf8 install.py --host both --slash --update --brief` |

这三项只登记本地技能。回执的 `target` 是主包目录，`entries` 列出本次各入口的路径和状态。之后可用主包内的脚本检查本机工具。

- Codex 新开对话后输入 `$ui-motion-fusion`。支持本地提示词的客户端还可搜 `/ui`，选择 `prompts:ui-motion-fusion`。菜单没有刷新时可重启客户端，或直接让 Agent 读取主包内的 [SKILL.md](../SKILL.md)。同名自定义提示词原样保留，回执会标记 `preserved-custom`。
- WorkBuddy 在技能列表中选择 `ui-motion-fusion`。如果使用非默认技能目录，请在安装前设置 `WORKBUDDY_HOME`。
- 两端共用时，默认将完整主包装在 Codex。已有一份带清单的安装时优先复用，另一个客户端只新增指向主包绝对路径的 `SKILL.md`，需要能够读取主包。由单端改装双端或以后更新共用安装，均选 3。换机请在新机重新安装。两端已有完整包或同名文件冲突时，安装器会停止，请核对并备份需要保留的原目录。

可以这样调用，附上本期的口播稿、原声视频和已有素材。

> 用 ui-motion-fusion 通读口播，按原声找出动作落点，用本期素材和 FredTalk 动效剪第一段。保留开头和原话，先给我带声试剪。

只要配图时写明「只出图，不剪片」。要续剪时给出已有工程目录。可浏览[单片操作](../references/solo-edit.md)和[双片操作](../references/paired-edit.md)。

## 第一次剪片

单片 `solo` 需要把动作对准关键词。普通 SRT 只标注整句时间，单片会读取字幕原文，按原声重新逐词对时。只有提供真实逐词时间戳 JSON 才能在新建单片时跳过语音识别。双片 `pair` 仍可直接使用校时 SRT，无需识别模型。

| 单片已有材料 | 离线检查 | 确认后补缺项 |
| --- | --- | --- |
| 原声、原稿和真实逐词时间戳 JSON | 按 4 或运行 `python -B -X utf8 scripts/solo_runtime.py check --no-asr` | 按 6 或运行 `python -B -X utf8 scripts/solo_runtime.py install --no-asr` |
| 原声和 TXT 或句级 SRT | 按 5 或运行 `python -B -X utf8 scripts/solo_runtime.py check` | 按 7 或运行 `python -B -X utf8 scripts/solo_runtime.py install` |

也可以给安装技能的命令追加 `--runtime check` 或 `--runtime install`。有真实逐词 JSON 时，准备工具加 `--no-asr`，剪片时给 `solo` 传 `--words "逐词.json"`。只检查双片工具时运行 `python -B -X utf8 scripts/ui.py direct -- pair --check`。

- 离线检查不联网。需要下载时，先列出缺项和预计总量，实际大小随平台和缓存变化。非交互终端默认不下载，只有确认同意所列项目后，才在安装命令中加入 `--yes`。工具安装不需要提交原稿、音频或视频。
- 单片复用 Pillow、NumPy、Playwright、现有 Chromium 或 Edge、Chrome，以及 FFmpeg 和 FFprobe。首次缺少媒体工具时，在受支持平台使用 [FFmpeg 平台包](https://pypi.org/project/ffmpeg-binaries-compat/)。也可设置 `UI_MOTION_BROWSER`、`UI_MOTION_FFMPEG`、`UI_MOTION_FFPROBE` 指向本机程序，建议保留标准程序文件名。
- 需要逐词识别时复用 [faster-whisper](https://github.com/SYSTRAN/faster-whisper)，优先找缓存中的 `small` 模型，然后找 `base`、`tiny`、`medium`。可加 `--model tiny` 或 `--model "D:/models/faster-whisper-small"`，也可以设置 `UI_MOTION_MODEL`。本地模型目录需含 `model.bin`、`config.json`、`tokenizer.json` 和 `vocabulary.txt` 或 `vocabulary.json`。路径无效时停止，不把本地路径发给模型站点。
- 新增 Python 包通过当前解释器的 pip 写入用户数据目录下的 `ui-motion-fusion/solo`，按 Python 版本和平台复用，无需管理员权限。可设 `UI_MOTION_RUNTIME_HOME` 指定目录。浏览器和语音模型沿用 Playwright、Hugging Face 缓存。请继续用同一个 Python 解释器剪片。
- 安装回执内 `production_readiness.ready` 为 `null` 表示尚未检查工具。检查为真只表明已找到所需文件，仍要实际打开浏览器、渲染、试听和核对动作。工具检查退出码为 3 时，查看结果中的 `missing`、`plan.blocked` 或 `failed_step`，已登记的技能保留。

## 从含旧动作库的版本升级

重新运行上表中对应的安装命令。新发行版只提供 FredTalk 动效，保留单片和双片的口播分析、找素材、剪辑和续作入口。依赖旧动作程序的历史工程请先保留原工程和原版本，以便回看。旧私有素材和旧个人配置不会被打进新版发行包。

安装器核对下载包的清单和文件摘要，然后读取旧安装的第 1 版清单。旧版受管文件只有在内容未被改动时才会随退役功能移出主包，并先备份。用户改过的退役文件原位保留，回执的 `preserved_modified_obsolete_files` 会列出位置。非受管文件和私人素材保留。主包已经一致时显示 `current`。

如果新文件和已修改的受管文件或本地文件同名，更新会在写入前停止并列出冲突。先保留自定义内容。只有明确决定用新版替换时，才给原命令添加 `--replace-modified`。将被替换的原件会先备份。该参数不会覆盖自定义斜杠提示词。

默认备份位置在主包所属客户端的 `skill-update-backups`，和 `skills` 平级。一次跨大版本升级所需备份空间可能接近整个旧包。可用 `--backup-root` 指定发布源和技能目录以外的位置。每次备份的 `backup-plan.json` 和 `files/` 记录受影响文件。更新失败会尝试自动恢复。如报告 `rollback_incomplete`，请保留备份，按计划中记录的原文件和摘要逐项核对再恢复。

## 自定义目录和验收

默认主目录分别为 `~/.codex` 和 `~/.workbuddy`，可用 `CODEX_HOME`、`WORKBUDDY_HOME` 指定 `skills` 的上一级。完整安装位于 `skills/ui-motion-fusion`。可选的 `--slash` 将提示词登记在 Codex 主目录的 `prompts/ui-motion-fusion.md`。无参数默认只安装 Codex，不创建提示词。省略 `--update` 会在已有安装时停止。

单独安装到测试目录可用 `python -B -X utf8 install.py --target "D:/my-agent/skills/ui-motion-fusion"`。该模式不可与 `--host`、`--slash` 或 `--runtime install` 混用。

在已安装主包目录运行 `python -B -X utf8 scripts/verify_package.py --installed`，核对所有受管文件、版本和七组 FredTalk 展示资料。此命令允许额外的本地文件。菜单是否可见要在客户端选择一次确认，成片质量以实际回看为准。

## 维护者打包

先同步 `VERSION`、`SKILL.md` 中的版本和 `scripts/release_manifest.py` 默认版本，检查公开素材范围和文档链接。所有发布文件定稿后执行下列命令，ZIP 输出必须位于仓库外并使用新文件名。

```sh
python -B -X utf8 -m unittest discover -s tests -p "test_install_release.py"
python -B -X utf8 -m unittest discover -s scripts -p "test_*.py"
python -B -X utf8 scripts/release_manifest.py --write
python -B -X utf8 scripts/verify_package.py
python -B -X utf8 scripts/package.py --out ../ui-motion-fusion-2026.12.31.3.zip
```

压缩包只有一个 `ui-motion-fusion/` 顶层目录。打包程序按清单逐项读取并回验压缩结果。路径和摘要检查不能替代对公开文档内容、版权范围和个人信息的人工检查。
