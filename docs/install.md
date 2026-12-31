# 安装、升级与发布校验

## 选一个入口

把[仓库地址和任务](../AI-START.md)交给 Agent 即可在当前对话接入。希望下次能直接选择技能时，下载并解压最新 Release，到含 `install.py` 的目录安装。使用已有 Python 3.10+，保留原安装目录，避免直接覆盖。

**Windows** 双击 `Install-Windows.cmd`，按 `1` 装 Codex，`2` 装 WorkBuddy，`3` 两端共用，`Q` 取消。选择 Codex 时同时登记可选的 `/ui` 搜索入口。这三项只登记技能。需要在新电脑上剪片时再打开安装器，按下表选择。

**命令行** 只运行所需的一条。macOS 或 Linux 可把 `python` 换成 `python3`。Windows 脚本接受相同参数，带参数运行时跳过菜单。

| 需要的入口 | 安装或更新命令 |
| --- | --- |
| Codex 和斜杠搜索 | `python -B -X utf8 install.py --host codex --slash --update --brief` |
| WorkBuddy | `python -B -X utf8 install.py --host workbuddy --update --brief` |
| 两端共用 | `python -B -X utf8 install.py --host both --slash --update --brief` |

## 新电脑第一次剪片

单片 `solo` 要把动作对准说出关键词的时刻。普通 SRT 只标注整句时间，单片会读取字幕原文，重新按原声逐词对时。只有提供真实逐词时间戳 JSON 才能在新建单片时跳过语音识别。双片 `pair` 仍可直接使用校时 SRT，无需识别模型。以下菜单和命令只检查或准备单片工具，不重复安装技能。

| 已有材料 | 离线检查 | 确认后补缺项 |
| --- | --- | --- |
| 原声、原稿和真实逐词时间戳 JSON | 按 `4` 或运行 `python -B -X utf8 scripts/solo_runtime.py check --no-asr` | 按 `6` 或运行 `python -B -X utf8 scripts/solo_runtime.py install --no-asr` |
| 原声和 TXT 或句级 SRT | 按 `5` 或运行 `python -B -X utf8 scripts/solo_runtime.py check` | 按 `7` 或运行 `python -B -X utf8 scripts/solo_runtime.py install` |

支持在技能安装命令末尾追加 `--runtime check` 或 `--runtime install`。已有逐词 JSON 时，准备工具加 `--no-asr`，实际剪片给 `solo` 传 `--words "逐词.json"`。无交互终端默认只显示下载计划。仅在同意下载列出的缺项后，给安装命令加 `--yes`。退出码 `3` 表示仍缺工具，已经登记的技能保留。查看 `missing`、`plan.blocked` 或 `failed_step`，处理后重新检查。

- 需要识别时，优先复用缓存中的 `small`，其次为 `base`、`tiny`、`medium`。也可加 `--model tiny` 或 `--model "D:/models/faster-whisper-small"`，或设置 `UI_MOTION_MODEL`。本地目录需含 `model.bin`、`config.json`、`tokenizer.json` 和 `vocabulary.txt` 或 `vocabulary.json`。本地路径无效时停止，不会把路径发送到模型站点。未装模型且无法联网时，可提供真实逐词时间戳 JSON。
- 只检查本机文件时不会联网。补齐工具前显示下载项和估算总量，实际大小随平台和缓存变化。首次按需获取 [Pillow](https://pypi.org/project/pillow/)、[Playwright](https://playwright.dev/python/docs/browsers)、[FFmpeg 与 FFprobe](https://pypi.org/project/ffmpeg-binaries-compat/)。需要识别时还需 [faster-whisper](https://github.com/SYSTRAN/faster-whisper) 与 [本地语音模型](https://huggingface.co/Systran/faster-whisper-small)。下载命令只接收工具名称、安装位置或预设模型名，无需上传稿件、音频和视频。
- 优先复用 PATH、当前 Python 包、Playwright 的 Chromium 或已有 Edge、Chrome。也能用 `UI_MOTION_FFMPEG`、`UI_MOTION_FFPROBE`、`UI_MOTION_BROWSER` 指向本机可执行文件。平台没有可用的 FFmpeg wheel 时，请提供本机程序。检查结果的 `ready` 只表示文件已找到，导入、浏览器启动和实际渲染需在剪片时验证。
- 新增 Python 包通过已有 pip 安装到用户数据目录的 `ui-motion-fusion/solo` 下，按 Python 版本和平台复用。可设置 `UI_MOTION_RUNTIME_HOME` 改位置。浏览器和模型使用 Playwright、Hugging Face 的缓存。请继续用同一个 Python 解释器运行。无需管理员权限，不改系统 PATH。

## 装好后怎么调用

新开对话，在 Codex 输入 `$ui-motion-fusion`。支持本地提示词的版本还可输入 `/ui`，选中 `prompts:ui-motion-fusion`。如果菜单没有刷新，重新打开客户端，或先用 `$ui-motion-fusion`。在 WorkBuddy 的技能列表选 `ui-motion-fusion`，附上本期材料。两端都可使用下面这句。

> 用 ui-motion-fusion 处理附件里的口播和素材。先让我看第一段，逐句对齐动作和原声，没说到的内容别提前出现。

只要配图就说明「只出图，不剪片」。续剪时给已有工程目录。当前窗口看不到新技能时，让 Agent 直接读取安装结果 `target` 下的 [SKILL.md](../SKILL.md)。

安装结果中的 `entries` 列出每个入口的路径和文件状态。出现 `preserved-custom` 表示保留了原来的自定义提示词，其行为仍由原文件决定。文件登记成功后还需在客户端实际选择一次才能确认菜单可用。

## 目录、依赖和迁移

- 默认分别使用 `~/.codex/skills/ui-motion-fusion` 和 `~/.workbuddy/skills/ui-motion-fusion`。如有自定义目录，先设好 `CODEX_HOME`、`WORKBUDDY_HOME`，均指向 `skills` 的上一级。`--slash` 在 Codex 主目录的 `prompts/ui-motion-fusion.md` 写入提示词，已有同名文件原样保留。
- 从单端改为两端或更新共用安装时，选「两端共用」。安装器只装一份完整主包，默认放在 Codex。已有一份带清单的安装时优先复用。另一个客户端仅写入指向主包绝对路径的 `SKILL.md`，需能访问该路径。换机时在新机重新运行安装器，避免直接复制旧入口。两端已有完整包或轻入口冲突时，先核对并备份原目录到 `skills` 外，再按需合并。
- 无参数运行只安装 Codex，不注册提示词。省略 `--update` 会在目标已存在时停止。隔离安装用 `python -B -X utf8 install.py --target "D:/my-agent/skills/ui-motion-fusion"`，最后一级必须为 `ui-motion-fusion`，此模式不可与 `--host`、`--slash` 混用。
- 安装回执的 `missing_render_tools` 供旧版 Node.js 导出流程参考。单片入口以 `runtime` 或上面的离线检查结果为准。
- 若私用包内有 `references/resources.pack.json`，安装器会校验并导入 `references/private-media/`。公开包可独立用于日常制作。省略 `--brief` 时可在 `reference_readiness` 查看历史原片的可用范围，后续公开版更新会保留已导入的原片。

## 更新已有安装

在新版本的解压目录重新运行上表中对应的命令。清单相同且已安装文件校验通过时，`current` 表示复用了原包。

安装器先核对发布清单中的每个文件哈希，再对照旧版受管清单。原有自加文件、本机凭证和未同名的本机覆盖文件保留；旧版已移除但被用户修改过的文件也保留并列在结果中。只有未修改的旧受管文件会随升级退役。

遇到被修改的受管文件，或新版文件与自加文件同名，整个更新在写入前停止，列出冲突路径。将个性设置迁移到独立的本机覆盖文件后重试。如果确实决定采用新版文件，在原更新命令末尾显式追加 `--replace-modified`。

这个参数明确授权替换列出的冲突。原内容会先完整复制到备份，结果会列出 `replaced_local_modifications`，不会无声覆盖。没有旧版发布清单的历史安装也按这一规则处理，不能自动推断哪些内容是你修改的。

备份默认存于安装目录上两级的 `skill-update-backups/ui-motion-fusion-<UTC时间>-<唯一编号>`，位于 `skills` 菜单目录之外。可用 `--backup-root` 指定其他目录，但不能放在发布源、已安装 Skill 或 `skills` 菜单内部。

每个备份包含 `backup-plan.json` 和 `files/` 中的原文件。更新过程中发生异常会自动恢复本次已触及的原文件，并移除本次新增的文件；结果标明 `rolled_back` 或 `rollback_incomplete` 及准确备份位置。若异常同时阻止恢复，保留备份，依据 `originals` 将 `files/<相对路径>` 恢复到报告中的 `target`，依据 `created_paths` 检查本次新增项；不要删除整个 Skill 或 `skills` 目录。停电/强制结束进程时也用这份备份计划恢复，不能假称这类中断已自动回滚。

更新完成后，在新窗口调用 `$ui-motion-fusion`。旧窗口应重新读取安装后的 `SKILL.md` 和 `references/aesthetic-preferences.md`，按主入口接入当前制作模块，不继续沿用缓存中的旧规则。已有工程可能内含旧版代码副本；续作时核对其真实引用，按工程需要迁移，安装更新不会直接改写用户工程。

## 本机账号覆盖

已有私人账号可在安装目录的 `references/profiles/registry.local.json` 维护本机映射，用 `references/profiles/local/` 保存私人档案。覆盖文件格式为 `{"schema_version":1,"profiles":[...]}`；每项使用公开注册表中已有的 `id`，只允许覆盖 `profile_path`、`project_roots`、`sources` 和 `required_reading`。未填写字段沿用公开版，数组整体替换；路径相对 Skill 根目录或指向本机绝对路径。

此覆盖用于恢复本机已有账号资料，不更改公开默认账号，不把未知或冲突账号静默换成通用风格。格式错误、未知字段或重复 ID 会明确报错。更新保留这些非受管文件；发布清单、ZIP 和新安装载荷始终排除 `references/profiles/registry.local.json` 与 `references/profiles/local/` 的全部内容。公开 Skill 不携带作者本机的私人账号路径、档案或覆盖文件。

## 验证

本机原片与历史参考库使用 `references/resources.local.json` 的显式映射。该文件不进入发布清单或安装载荷，更新保留；安装器不会替别人猜作者盘符。格式和资源状态查询见[公开与本机资源范围](../references/distribution-scope.md)。Agent 在同一入口读取映射，用户无需再单独调用旧参考 Skill。

在已安装目录运行：

```powershell
python -B -X utf8 scripts/verify_package.py --installed
python -B -X utf8 scripts/ui.py modules check
python -B -X utf8 scripts/ui.py capabilities check --require
```

第一条验证受管文件哈希与公开必需资源；第二条检查模块入口；第三条检查实际生产能力与必需源码。需审计历史档案时另运行 `ui.py references check --require`，列出图集、原片和演示素材的实际缺失；该档案检查不作为日常制作门槛。文件检查不等于已观看、会运用或审美满意。

已有安装只补参考时，也可运行 `python -B -X utf8 scripts/reference_bundle.py import --source <完整包解压根> --target <已安装Skill根>`。它仅合并允许的参考资源，不改变本机账号覆盖或把示例产品固定为新稿内容。

## 维护者生成发布包

所有代码、文档、脱敏配置和媒体定稿后，再生成本次清单：

```powershell
$skillVersion = (Get-Content -LiteralPath VERSION -Raw).Trim()
python -B -X utf8 scripts/release_manifest.py --write --version $skillVersion
python -B -X utf8 scripts/verify_package.py
python -B -X utf8 scripts/package.py --out "../ui-motion-fusion-$skillVersion.zip"
python -B -X utf8 -m unittest discover -s tests -p "test_install_release.py" -v
```

发布校验以新的 `release-manifest.json` 为准；历史 base/adu 快照清单保留溯源价值，不再要求公共脱敏版与本机旧快照逐字一致。清单记录每个受管文件的 SHA-256，后续改动必须重新生成清单。

包中排除 Git 元数据、依赖目录、缓存、虚拟环境、运行环境、安装状态及上述本机账号覆盖；发现其他路径中的 `.env`、密钥、凭证文件或纳入发布的符号链接/目录联接时拒绝构建。ZIP 固定只有 `ui-motion-fusion/` 顶层，输出已存在时拒绝覆盖。此检查是确定性文件规则，不是对任意文档正文泄密的自动保证；发布者仍须检查公开内容。

经授权在自己的电脑间转移完整参考时，使用 `python -B -X utf8 scripts/reference_bundle.py export --root <参考齐全的Skill根> --out <Skill目录外的私用ZIP路径>`。它直接从现有文件生成一份包含代码的完整安装 ZIP，按内容去重，不临时复制原片或依赖。私人包和参考清单均被公开发布流程排除，不上传到公开 Release。
