# 只交视频和稿子的剪法

主持本次会话的 AI 负责理解和决定剪法。程序负责识别、查图、挂载组件、按原声逐帧渲染和校验。用户只需给带声视频与原稿。不要向用户索取组件名、时间表、图源关键词、第二条样片或动作表。当前对话只要求评审、出图、配音、改稿或不要剪时，按其范围交付。

## 在任意安装目录开始

在包含 `SKILL.md` 的目录运行，素材和工程用绝对路径。第一次运行先检查。Windows 可用安装菜单，其他系统看[安装说明](../docs/install.md)。网络受限时使用已安装工具、缓存模型和本地授权素材。只有真实逐词 JSON 可以替代识别。最新版模型、付费生成和上传原稿均非必要。

```sh
python -B -X utf8 scripts/ui.py direct -- solo --check
python -B -X utf8 scripts/ui.py direct -- solo --video "原片.mp4" --script "口播.txt" --project "工程" --plan-only
```

初次试剪也可以把 `--plan-only` 改成 `--online` 直接跑完。只有公开主题适合这样做。程序单独运行时使用保守的动作规则，无法辨认的原意和语境由本次调用者处理。需要素材、审看、核对原声或重新选动作时，应继续工作。不要拿一个技术状态作为交付。

- 听原声，看完整画面，核实原片是否已有字幕、音乐、手势、真实操作或需保留人物的开头。默认保留人物和原声。已有硬字幕用 `--captions source`，只对插入画面加字幕。只需独立字幕用 `--captions off`。声音配纯底而无人物时用 `--no-presenter`，给空档连续安排内容并检查长时间停留。
- 读 `brief.json` 的全部原句、识别差异和已有提案。具体词的位置在 `solo-edit.json` 的 `alignment.cues[].words`。不要把下一句的结果抢到当前条件之前。原稿支持 TXT、MD、DOCX 和 SRT，句级 SRT 只取原文再听原声。`--words` 接收真实的词表，字段为 `text,start_ms,end_ms` 或 `word,start,end`，后一种单位为秒。
- 原声静音、严重错稿、否定词、关键数值或明确方向冲突时先查原声和母带。`alignment-blocked` 禁止渲染。单个同音字经听审确认后才可把对应的完整差异记录复制到 `heard`，它只恢复原识别区间。不能写新时间。重新校时用 `--refresh`，旧词表不会沿用。
- 真实操作必须看得到起点、动作和结果。真实步骤没有来源就从提供的视频里找实拍，或在授权内取得实录。需要第二条真实演示用 [pair](paired-edit.md)。一般图解、已明确的比喻、交互原理可用本库示意，不得冒充本人实操或事实发生的画面。

## 根据这期的话选镜头

优先用下面的连续镜头保留动作过程。单点内容才用控件。先为每段写一句只描述观众所见的判断。把画面换成别的主题仍能说通时，重新找本期特有的证据。保留能传达表情、转折和观点的讲述，不能让解释过程整段只剩人物与字幕。

| 口播在做什么 | 找何种材料 | 怎样发生变化 |
| --- | --- | --- |
| 认物、讲场景、引用史料 | 具体原物、当时的现场、带出处的原图 | `photo` 在要辨认的部位定位，`point` 用原图百分比，检查裁切和主体 |
| 工序、变化、去向 | 同一对象的前后状态，真实过程优先 | `transform` 或 `route`，分别给前后素材，动作词开始、结果词到达。双向关系才开 `bidirectional` |
| 数量、快慢、对照 | 原始读数、相同单位与条件 | `count` 单值出现，两个值仅用于连续增减。独立对照用 `compare` 搭配两件本期内容或选对应图表控件 |
| 输入、选择、开关、提交 | 说到的字段、条件与结果 | `input`、`toggle`、`press`、`steps` 或 `library`。私密字段掩码，开关必须明确 `on` |
| 抽象判断、证据、争论 | 具体例证及出处、原物对照、真实因果关系 | 用 `library` 逐项聚焦、取样、对比、展开证据。缺直接证据就保留讲述，不把推测画成事实 |

从[随包目录](../assets/approved-ui/catalog.json)按用途选择，查看[连续实样](../index.html)。常用动作会挂载对应的 VideoUI。`library` 可以直接指定组件，`before` 与 `after` 必须各自完整替换目录中 `example` 的字段，数据须有依据。图像用 `@asset` 与 `@after_asset`，禁止默认示例残留、外链脚本和自行写标签伪造使用记录。视频和音频播放器走双片。复杂组件需要在当前比例实测，挤压或裁切时重新构图。

## 连续镜头由 AI 选用

执行 `python -B -X utf8 scripts/ui.py options --text "原话"` 定位可借用的变化，`options --id quote` 核对数据字段和拍点。直接读取 [原包七镜 JSON](../assets/fred/showcase.json)、[换题对照](../assets/fred/exhibition.json) 与 [分镜索引](../assets/fred/guide.json)。代码只使用本期 `data`。禁止将演示数字、品牌、图形或文案当成本期材料。

**原生绘制。** `sequences` 的每项含 `family`、`title`、本期 `data`、`beats`。按同名示例替换完整字段。每个 beat 使用 `cue`、`anchor`、可选的 `occurrence`，以及从 0 数的 `phase`，按 [分镜索引](../assets/fred/guide.json) 的 `action_seconds` 选择原生绘制时刻。至少两个，顺序递增，起始和结束尽量覆盖动作全过程。原生七镜按对应动作时间分段映射到本期原声，省去一个锚点不会删除中间动画。只选其中整个动作过程都能解释原句的镜头。原生 `compare` 还可传 `items`，每项用 `name` 和 `query` 绑定三或四张本期网页。原生 `quote` 的 `date` 可直接写周一至周日。只有原文明确年月日才用 YYYY-MM-DD，`hour` 使用原话整点，卡片只标开始时间。带分钟、时长或跨天的日程另选操作画面，不补猜。竖片在概览下同步放大局部，仍要核对小屏取景。

**对象不变的连续操作。** 多个选项对应两到四张本期实图时，用 `family: compare`，不传 `data`，每个对象给 `name` 和 `query`。`action` 从展开、聚焦、选中到操作依次用 `spread`、`focus`、`choose`、`toggle`、`press`。`index` 从 0 数，开关给明确 `on`。只列原话实际需要的动作。连续的「先看、再看、选中、开关、点击」能自动识别时只需审图和复核。省略 `sequences` 会尝试自动合并，显式传空数组则保留单独镜头。下面用另一种题材说明传参。

```json
{
  "sequences": [{
    "family":"compare", "title":"挑一种做封面",
    "items":[{"name":"海岸","query":"rocky coast"},{"name":"沙丘","query":"sand dunes"}],
    "beats":[
      {"cue":1,"anchor":"挑一种","action":"spread"},
      {"cue":2,"anchor":"海岸","action":"focus","index":0},
      {"cue":3,"anchor":"沙丘","action":"focus","index":1},
      {"cue":4,"anchor":"第二张","action":"choose","index":1},
      {"cue":5,"anchor":"确认","action":"press","label":"确认"}
    ]
  }]
}
```

**安全退回。** 不要在同一个句号里同时安排连续段和单点。问句、改口、多选或同名对象先读上下文，确保最终的决定确实发生。`heard` 只接受经听审确认、包含原有时间的整条识别差异。`--no-presenter` 适用于无主讲的配音底片，纯色底会自动识别。长段无对应画面要补镜，禁止用一句的按钮覆盖后续内容。

## 由 AI 编写单点剪法并执行

只改需要调整的句子。下面展示文件结构，具体内容都必须替换为当前稿件。`cue` 是本期的句子编号，`anchor`、`second` 精确引用该句词语，重复词指定 `occurrence`、`second_occurrence`。一条动作可用 `pre_ms` 和 `hold_ms` 调整准备与停留。多个连续动作可写同号多条。`keep` 保留原片。含条件或否定时先判断真实含义，需要显式演示时写明 `reason` 和正确方向。

```json
{
  "queries": {"原物名称": "public subject"},
  "shots": [
    {"cue": 1, "kind": "keep"},
    {"cue": 2, "kind": "photo", "anchor": "原物名称", "label": "原物名称", "query": "原物名称", "point": [48, 42]},
    {"cue": 3, "kind": "transform", "anchor": "变化动词", "second": "结果物", "label": "工序", "items": ["原物名称", "结果物"], "query": "原物名称", "after_query": "结果物"},
    {"cue": 4, "kind": "library", "anchor": "切到", "label": "周期", "component": "segmented",
     "before": {"label": "周期", "items": ["日","周"], "active": 0},
     "after": {"label": "周期", "items": ["日","周"], "active": 1}}
  ]
}
```

`count` 的 `items` 逐字摘出一个或两个数，`unit` 用原文单位，数值词放进相应的 `anchor` 和 `second`。`input` 的 `label` 是字段名，`value` 只能是明确说出的公开值。`route`、`steps`、`compare`、`transform` 需要两个有依据的 `items`。遇到更多对象、复杂图表或取样用 `library`。

```sh
python -B -X utf8 scripts/ui.py direct -- solo --project "工程" --edit "本期剪法.json" --online --collect-only
python -B -X utf8 scripts/ui.py direct -- solo --project "工程"
python -B -X utf8 scripts/ui.py direct -- resume --project "工程" --at 6.2
```

只用本地素材时移除 `--online`，加 `--materials "本期图片目录"`，可重复。启用联网时只发送审核过的公开事物短词，不发送整句、私有名称、声音、密钥或视频。优先本地素材和本工程缓存。自动检索使用 Openverse、Wikimedia Commons 等公开索引。具体来源与许可见 `sources.json`，保留作者、许可链接并说明裁切标注等改动。不得将检索命中当成授权或事实确认。

**逐张打开候选原图。** 检查主体、动作状态、地点年代、品牌型号、许可、字样和方向。误图用 `--exclude 图片SHA256` 排除，换同义词、上位词、英文专名或检索具名来源。`queries` 的值也可填对象，提供 `query`、直接图片 `url`、原始说明页 `source_url`、`credit`、`license_name`。找不到可信素材时，改为有依据的关系图或问题所在的实录，保留真实缺口。禁止无关库存图、编造截图、白屏配几行字。`needs-direction`、`needs-material` 由本次调用者继续处理。

## 验收与返回

每版保留 `timeline.json`、`captions.srt`、`sources.json`、`mounts.json`、`preview.mp4` 与 `review.html`。`--out` 可指定新的 MP4。`solo-edit.json` 关联输入指纹和最近版，续改用同一工程重新传完整 `--edit`，原有版本保留。审片页与默认 MP4 可同目录离线打开。

在手机尺寸逐句查看动词之前、发生时和结果停留。检查每条插镜进入最终视频，没有遮脸、丢失、双字幕、断字或数值提前。静音看是否能认出对象和变化，再用正常声音原速看完整段。检查声画、停顿、阅读时间和上下镜交接。修复后重新合成并复核。程序的 `rendered` 只表示技术检查通过，`review` 保持待审。向用户交付可打开的片子、出处和工程，说明实测环境、已有画面、图解或实录的区别及尚未验证的部分。
