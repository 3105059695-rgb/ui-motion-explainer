---
name: ui-motion-fusion
description: 带声视频和口播稿自动剪辑、口播配图、原声对时、自动找素材、调用随包 UI 库做动效、录屏对齐、双片联动、黑曜 Onyx 时间线导入、工程续剪。单独润色、配音、网页开发、仅评审或明确不要剪辑时不自动剪片。
metadata:
  version: "2026.12.31.2"
---

# 按口播选材与剪辑

先确认本次交付范围。说「只看问题」「不要动原片」时只给诊断和可核对的时码。说「不要剪视频，只出图」时交图。剪辑时先看[当前审美](references/aesthetic-preferences.md)和本期素材。已有工程直接用 `resume`，读回当前版本再操作。由你运行脚本并判断素材，用户给口播和文件即可。文件路径先按来处转成绝对路径。

**只要图片时**，读懂原句和上下文，先定观众要辨认的主体、动作或关系。按这个细节取材和构图。需要标注时让标注落在原物上，缩到交付尺寸仍能看清。写实图打开原图看现场是否自然可信，事实性画面用可核对的来源。图与原句相符即可交图。[取材与写实生图](references/material-choice-and-photo-direction.md)

**剪视频时**，从整段口播里找一件观众需要亲眼看懂的事，沿用 Fred Talk 用材料讲述、用动作引导视线的剪法。先找能承载这件事的主画面，再按需调用 UI。人物、实拍、照片、录屏和关系图都可占满画面。相邻几句仍在讲同一对象时可以持续跟拍或留稳；出现新的对象、证据或观点时，再安排交接。用户指定的镜头、编号或本期风格优先。[当前审美](references/aesthetic-preferences.md)

## 一条带声视频与口播稿，默认从这里开始

用户只给这两份文件就可以开剪。先读[单片自动剪辑](references/solo-edit.md)。你负责看原画、听原声、通读稿件、查图、选组件和复核。用户无需准备字幕、分镜、素材关键词、时间码或第二条片。换电脑也从当前安装根目录运行，复用随包字体与组件。先做环境检查，缺项按[安装说明](docs/install.md)补齐。

    python -B -X utf8 scripts/ui.py direct -- solo --check
    python -B -X utf8 scripts/ui.py direct -- solo --video "原声.mp4" --script "口播.txt" --project "本期工程" --plan-only

1. 读完返回的 `brief.json` 和原话。逐句判断什么值得看、什么时候变、观众如何确认结果。规则生成的镜头是草案。把漏掉的事实、因果、对照和抽象关系补全，合并同一动作，否定和条件不能反演。由你直接生成本期 `--edit` 指令，用户无需填表。
2. 用公开事物名自动检索，逐张看图。搜不到或误命中就改词、换来源或找本地原件。禁止上传私有文件和整段原稿。真实操作必须有实际画面，示意操作明示性质。没有人物的底片加 `--no-presenter`，原片自带字幕加 `--captions source`。
3. 运行 `solo --project "本期工程" --edit "本期剪法.json" --online --collect-only` 核对素材，随后运行 `solo --project "本期工程"` 合成。这里的 `solo` 都放在 `scripts/ui.py direct --` 后。草案已经完整时可省略 `--edit`。检查 `mounts.json` 和实际导出的 MP4，打开 `review.html` 带声原速看完，按镜头返修。仅有 SRT、ASS、元数据、转场或一串标题时继续做。

单片在上述工程完成。后面的 `pair` 用于双片，`prepare` 用于从稿件设计、独立制作动效或接续旧工作流。不要给单片另外新建平行工程。

## 有原片和另一条演示时

如果要把产品录屏、实拍过程或已渲染的 UI 动作片剪进讲解，走[双片剪辑](references/paired-edit.md)。先通读整段，核对原声、动作发生前的状态、动作落点和结果。实操要看到真实操作。解释类镜头可用下面的组件和编号动作单独渲染，再作为演示片接入。讲解视频保留原声。缺字幕先从原声校时，缺演示字幕时在工作台按实片定入点。

    python -B -X utf8 scripts/ui.py direct -- pair --check
    python -B -X utf8 scripts/ui.py direct -- pair --source "主讲.mp4" --srt "主讲.srt" --demo "演示.mp4" --demo-srt "演示.srt" --project "双片工程"

打开返回的工作台，逐句查清楚谁变了、哪里变了、何时变的。字幕吻合仅供试剪。否定、改口、重复、只见等待或结果看不清时，修正入点、重选材料或留原片。跨句连续动作使用同一交接代号。手机上要读的数字和操作位置框选放大，避免整张桌面缩成小字。带声试剪后按下文的整片标准回看。只在实际核对后标记已确认。

## 只有稿件、独立动效与原有分镜工程

从稿件规划或制作单独的 UI 动作用 `prepare`，已有工程用 `resume`。只有视频时先从原声取得并校正口播稿，再走 `solo`。只有稿件时，以原句定位，取得原声后再定时间码。

```sh
python -B -X utf8 scripts/ui.py direct -- prepare --script "口播.txt" --project "本期工程"
python -B -X utf8 scripts/ui.py direct -- resume --project "本期工程"
```

先看完整原片、通读全稿。能听原声时核对语气和停顿，听审受限时沿用母带和已对齐字幕，记录实际检查范围。长稿按返回的 `next_offset` 和 `next_quote_offset` 读完。用 `decide` 记下整稿的问题和答案，以及每个语义段要让小白认出什么、看见什么变化、理解什么关系。保留原话、顺序、否定、条件和范围。[口播理解标准](references/script-visual-planning.md)

## 按同一句话，并行查动作和找素材

每个解释段在 `decide` 的 `visual` 里记录本期主体、能直接看见的细节，以及需要按哪些原词发生什么变化。讲事实与操作时打开本期素材，找出承载这句话的部位或动作区间；讲比较时保持同一参照；讲因果、流向或抽象关系时可自绘能显示这种关系的图。观点和情绪可留在人物的表情、手势或一幅恰当的静画上。把“列出要点”“卡片依次出现”落实到看见谁、在做什么、怎样得出这句结论。确实需要看清文字时，把关键原文放大并留出阅读时间。[分镜与试剪字段](references/edit-an-episode.md)

| 要用什么 | 去哪里找 | 怎样选 |
| --- | --- | --- |
| 定稿 UI | [组件目录](assets/approved-ui/catalog.json) · [可用图层](assets/approved-ui/index.html) · [字体、配色、边框与字幕规格](assets/approved-ui/style.json) | 根据本句要呈现的内容选择组件和状态。字体、颜色、数字和字幕沿用定稿，实拍、照片和产品界面保留原色。 |
| 编号动作 | `prepare` 或 `resume` 返回的 `confirmed_workflow.motion_library` · [随包动作目录](assets/motion-prompt/动作目录.md) | 按要看见的变化找动作，用 `options` 查候选，打开连续预览，核对起态、触发和结果。借 Fred 镜头时按参考片与原片时码定位，保留完整编号。 |
| 本期内容素材 | 原片与工程 · `confirmed_workflow.material_library.indexes` · [查找、实录、生成与入库](references/material-choice-and-photo-direction.md) | 打开文件看它能说明哪句话。产品、人物或事件用 Ego 查原始出处。操作取同任务的真实演示，缺关键步骤就实录。生活情境可以生成。 |

模型从候选中取舍时，把**整句话的意思、素材里看得见的细节、动作前后会发生的变化**放在一起核对。例如口播说“压缩后文件变小，像素尺寸没变”，就沿用同一张图，对照前后文件大小，让相同的像素尺寸留在原处。手上只有缩略图时，先补查文件属性。相邻几句可以共用一个镜头，人物或素材已经讲清楚时也可以留稳。

## 剪进镜头，再连起来看

本机和新电脑都可直接打开[随包交互组件库](assets/approved-ui/live.html)，选择组件、调整状态或换成本期图文。组件也可用 `VideoUI.mount(host, id, props)` 挂入镜头。图库展示的是可取用的组件，成片按本期主体重新定景别、裁切和位置。[离线使用](references/edit-an-episode.md)

选中的动作通过 `choose` 保留原编号，`trial` 调用库内实现，把本期素材 ID 绑到实际槽位。素材视频记源内入出点，镜头变化对到原声触发词，给结果留出看清的时间。动作只覆盖一部分时，换检索说法、查相邻分类，或组合已有动作。确有缺口再补相应变化，可复用的新动作随剪辑入库。[逐镜操作与续修](references/edit-an-episode.md)

在同一工程先连看开头和最难的交接，再按授权范围完成。演示段静音看一次，能否认出主体和变化；手机尺寸原速带声连看，听到原词时目光是否已到对应位置，结果能否看清，下一镜是否接得上。发现需要停下来读一屏字、控件抢过主体或动作暗示了错误关系时，回到该镜重选材料、景别或动作。整片用 `deliver` 导出，外部路线用 `register` 登记实际成片。返修用 `resume --at` 找回原句和镜头。记录实际看过、听过的范围。[制作主流程](references/workflow.md) · [成片理解验收](references/script-visual-planning.md#理解验收在成片里检查不停在计划里)

收到仓库地址用[接入说明](AI-START.md)。旧工程按[原有工程验收](references/shot-acceptance.md)接续。指定原片复刻或研究时用[原片复刻流程](references/reference-replication.md)。各参考片与源码入口见[素材用法](references/video-use-guide.md)和[模块目录](references/module-map.md)。
