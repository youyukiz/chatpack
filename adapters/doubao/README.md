# 豆包适配器（对话打包 ChatPack）

- 这是一个完整的豆包插件工程：`plugin.json` + `com.doubao/assets/icon.png` + `skills/chat-export/`。
- 入口：对话输入框输入 `/` 选择「对话导出」（或在「插件 / 更多技能」中找到「对话打包 ChatPack」）。
- 能力：导出当前会话 / 按标题找历史会话 / 多选批量导出；对话产物通过 `--artifact` 打包；本地会话的用户截图会尝试从会话轨迹里找回并放进 `artifacts/`；本地电脑会弹出 Windows 文件夹选择框让用户选保存位置，云端用文件卡片交付对话文件；导出只生成 `<标题>_<日期>/` 文件夹，不额外生成 zip。
- 上传：在 `adapters/doubao` 目录执行 `dbx upload --source personal`（本仓库作者暂未上传公开商店）。

业务技能说明见 [`skills/chat-export/SKILL.md`](skills/chat-export/SKILL.md)，格式规范见仓库根目录 [`docs/FORMAT.md`](../../docs/FORMAT.md)。

> 发布包由 `python3 scripts/package_release.py` 生成：`dist/chatpack-doubao.zip`（zip 根目录直接是 `plugin.json`）。
> 本目录里的 `skills/chat-export/scripts/chatpack_pack.py` 是 `core/chatpack_pack.py` 的同步副本，改内核后运行 `python3 scripts/sync_core.py`。