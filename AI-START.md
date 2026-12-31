# 接入 FredTalk

![实样](assets/fred/first.gif)

收到仓库地址，先核对 [VERSION](VERSION) 和本机安装。无安装时获取最新 Release 的完整 ZIP 或执行 `git clone --depth 1 https://github.com/3105059695-rgb/ui-motion-explainer.git ui-motion-fusion`。不要只下载 Markdown。直接进入项目读取 [SKILL.md](SKILL.md)，打开 [index.html](index.html)，不能打开浏览器就读[实帧与原词](references/aesthetic-preferences.md)。用 `python -B -X utf8 scripts/ui.py` 取得绝对路径。宿主 AI 负责查图和画面决策，脚本负责本地执行。

当前项目可直接用，长期调用按[安装说明](docs/install.md)注册 Codex、WorkBuddy 或双端。独立新工程放在 Skill 以外。
