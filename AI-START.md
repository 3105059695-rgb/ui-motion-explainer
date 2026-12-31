# 从 GitHub 仓库地址开始

仓库根目录就是 `ui-motion-fusion`。收到地址和本期任务的 Agent 在当前对话完成接入。已有匹配的安装就复用；已有本期工程先从 [SKILL.md](SKILL.md) 的 `resume` 接续。

新电脑用 Git 获取默认分支，或下载仓库的源码 ZIP 并解压。仓库内有公开参考、字体、动作实现和安装器。有 Python 3.10+ 即可准备镜头，成片工具要求见[安装说明](docs/install.md)。

一条视频与口播稿按[单片剪辑](references/solo-edit.md)运行 `direct -- solo`。由你找素材、打开候选图、调用[随包组件](assets/approved-ui/live.html)并看成片。口播和另一条演示按[双片剪辑](references/paired-edit.md)运行 `direct -- pair`。单独规划用 `direct -- prepare`。已有工程用 `resume`。只要配图或只评审时按请求交付，不自动导出视频。

```sh
git clone --depth 1 https://github.com/3105059695-rgb/ui-motion-explainer.git ui-motion-fusion
cd ui-motion-fusion
python -B -X utf8 scripts/ui.py direct -- solo --check
```

当前任务可以直接在仓库中运行。需要长期安装时，按当前客户端选[安装命令](docs/install.md)，需要两端共用则运行 `python -B -X utf8 install.py --host both --slash --update --brief`。检查回执的 `entries` 和 `missing_render_tools`，再按[主入口](SKILL.md)操作。下次给同一工程目录即可接续。
