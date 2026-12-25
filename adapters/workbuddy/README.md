# chatpack-export（WorkBuddy 技能）

把 WorkBuddy 本机对话导出成 ChatPack 对话文件夹（`conversation.md` + `manifest.json` + 会话产物），可让用户自己选保存位置；只生成文件夹，不额外生成同名 zip。

- 入口：对话输入框输入 `/` 找到 **chatpack-export**（或直接说「把当前对话导出成 md 给其他 Agent 看」）
- 保存位置：Windows 弹原生「选择文件夹」对话框；macOS / Linux 用 tkinter 选择框；取消或不可用时回退到 `<工作目录>/chatpack_exports`
- 只读本机数据：不联网、不修改 `~/.workbuddy/` 下的任何文件

## 安装

### 方式 A：复制到用户级技能目录（推荐）

把本目录（`adapters/workbuddy`）整个复制为 `chatpack-export`：

```text
Windows:  C:\Users\<你>\.workbuddy\skills\chatpack-export\
macOS:    ~/.workbuddy/skills/chatpack-export/
Linux:    ~/.workbuddy/skills/chatpack-export/
```

确保里面直接有 `SKILL.md`：

```text
chatpack-export/
├── SKILL.md
└── scripts/
    ├── chatpack_workbuddy.py
    ├── chatpack_pack.py        # 与 core/chatpack_pack.py 同源
    ├── pick_folder.ps1         # Windows 选文件夹弹窗
    └── pick_folder.py          # 跨平台 tkinter 选择框
```

重启 WorkBuddy（或在技能面板刷新）后，输入 `/` 即可看到 `chatpack-export`。

### 方式 B：在技能面板上传 zip

把 `adapters/workbuddy` 目录打包成 zip（**zip 根目录直接包含 `SKILL.md`**，不要多套一层文件夹；仓库的 `scripts/package_release.py` 已生成 `dist/chatpack-workbuddy.zip`），然后在 WorkBuddy 左侧「专家·技能·连接器」→ 上传技能 → 选择这个 zip。

## 数据来源与解析规则

WorkBuddy 2.x 的本机数据（`~/.workbuddy/`）：

| 文件 | 用途 |
| --- | --- |
| `workbuddy.db` → `sessions` 表 | 会话列表：`id`、`title`、`custom_title`、`cwd`、`created_at`、`updated_at` |
| `projects/<项目键>/<会话 ID>.jsonl` | 对话正文：`message` 行、`ai-title` 行 |
| `artifact-index/<会话 ID>.json` | 会话产物索引（`uri: file:///...` 指向原文件） |

解析规则：

- `message.role == "user"`：取 `input_text` / `text` 块，去掉 `<system-reminder>…</system-reminder>` 包装；有 `<user_query>…</user_query>` 时取其中内容；`<cb_summary>…</cb_summary>` 压缩摘要整条跳过；`image_blob_ref` 块记为 `[图片]` 并优先从 `blob_path` 复制原图到 `artifacts/第N轮_截图K.*`，正文改写为 `[图片: artifacts/…]`；只有 `<image_local_path>…</image_local_path>` 没有 image 块时按该路径找图，找不到就保留 `[图片]`。
- 用户截图属于对话附件，自动计入 `artifacts` 数量；如果文件超过产物大小/数量上限（单文件 50 MB、总计 100 MB、最多 30 个）会跳过并保留占位符。
- `message.role == "assistant"`：只取 `output_text` / `text` 块；`reasoning`、工具调用/结果不进正文。
- 每条用户消息开启新一轮；轮次状态默认 `completed`（孤儿助手消息标 `orphan`）。
- 时间：`timestamp`（毫秒）→ 默认按 `+08:00` 展示，可用 `CHATPACK_TZ_OFFSET=+09:00` 覆盖。
- 标题优先级：`custom_title` → `title` → `ai-title` 行 → `WorkBuddy 会话 <ID 前 8 位>`。
- 产物：读 `artifact-index/<会话 ID>.json` 中每条 `uri` 指向的本地文件，仍存在才打包；已移动/不存在的记入 `skipped_artifacts`，不阻塞导出。

## 命令行用法（调试 / 手动导出）

脚本只依赖 Python 3 标准库（Windows 没有 `python3` 时用 `python` 或 `py -3`）：

```bash
# 列出最近会话
python scripts/chatpack_workbuddy.py --list --limit 15

# 导出当前工作目录下最近的会话到指定目录
python scripts/chatpack_workbuddy.py --session latest --cwd "D:/work/project" --out "D:/exports" --json

# 按标题关键词找会话
python scripts/chatpack_workbuddy.py --match "文献阅读笔记" --out "D:/exports"

# 指定会话 ID + 额外产物
python scripts/chatpack_workbuddy.py --session 11111111-2222-3333-4444-555555555555 \
  --out "D:/exports" --artifact "D:/work/project/文献笔记.docx" --force --json
```

常用参数：

| 参数 | 说明 |
| --- | --- |
| `--list` | 列出最近会话（标题 / ID / 是否有本地记录 / 工作目录） |
| `--session <ID \| latest \| current>` | 要导出的会话，默认 `latest` |
| `--match <关键词>` | 按标题模糊匹配 |
| `--cwd <路径>` | 选该工作目录下最近更新的会话（技能里默认传入当前工作目录） |
| `--out <目录>` | 输出目录，默认 `<会话 cwd>/chatpack_exports` |
| `--artifact <路径>` | 额外产物，可重复 |
| `--no-artifacts` | 不自动收集产物 |
| `--force` | 覆盖同名对话包 |
| `--json` | 输出单行 JSON 结果（字段：`ok` / `title` / `turns` / `messages` / `artifacts` / `skipped_artifacts` / `dir`） |
| `--home <目录>` | 覆盖 `~/.workbuddy`（调试用） |

## 已知限制

- WorkBuddy 版本升级后若改变了本地数据布局（表名 / 目录名 / jsonl 字段），可能读不到记录；用 `--list` 可快速判断是数据库问题还是记录文件问题。
- 如果某个会话只存在云端、本机还没有落地 `projects/*/<会话 ID>.jsonl`，脚本会提示「先在 WorkBuddy 客户端打开一次该会话」——打开后客户端会把记录落到本地。
- 某些工具调用（agent 内部步骤）不会出现在 `conversation.md`，只保留用户与助手的可读文本。

## 测试

```bash
python3 -m unittest discover -s adapters/workbuddy/tests -v
```

测试会构造一个假的 `~/.workbuddy`（SQLite + jsonl + artifact-index），验证解析规则、产物缺失处理与 CLI 输出。