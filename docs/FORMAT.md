# ChatPack 格式说明

ChatPack 把一段 Agent 对话整理成「一个对话文件夹」，其他 Agent（DeepSeek Harness、WorkBuddy、Codex、Claude Code……）拿到就能读，不需要理解各家原始存储格式。

## 1. 对话包布局

```text
<标题>_<YYYY-MM-DD>/
├── conversation.md   # 对话全文，Agent 直接读这个
├── manifest.json     # 元数据 + 文件清单 + sha256
└── artifacts/        # 可选：会话产物（没有产物时不出现）
```

- 文件夹名：`<清洗后的标题>_<导出日期>`；导出只生成这一个文件夹，不再额外生成同名 `.zip`。
- 标题清洗：把 `\ / : * ? " < > |` 和控制字符替换为 `_`，连续空白合并，去首尾空格/`.`/`_`，最长 60 个字符；为空时用 `conversation`。
- 同名冲突：目标文件夹已存在时报错退出（CLI 加 `--force` 覆盖；DSH 自动加 `_2` 后缀）；`artifacts/` 下同名产物自动加 `-2`、`-3` 后缀。

## 2. `conversation.v1`（适配器 → 内核的中间文档）

各适配器把原始会话整理成下面这个 JSON，再交给内核渲染（DSH 端由 JS 直接组装，字段语义相同）：

```json
{
  "schema": "chatpack.conversation.v1",
  "source": "doubao",
  "source_name": "豆包",
  "conversation_id": "会话 ID",
  "title": "会话标题",
  "created_at": "2026-12-25T16:04:53+08:00",
  "updated_at": "2026-12-25T16:14:49+08:00",
  "turns": [
    {
      "sequence": 1,
      "status": "completed",
      "started_at": "2026-12-25T16:04:52+08:00",
      "messages": [
        {
          "role": "user",
          "created_at": "2026-12-25T16:04:52+08:00",
          "text": "……",
          "truncated": false
        },
        {
          "role": "assistant",
          "created_at": "2026-12-25T16:04:54+08:00",
          "text": "……",
          "truncated": false
        }
      ]
    }
  ]
}
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `schema` | 是 | 固定 `chatpack.conversation.v1` |
| `source` | 否 | 来源标识：`doubao` / `workbuddy` / `dsh` |
| `source_name` | 否 | 来源显示名：`豆包` / `WorkBuddy` / `DeepSeek Harness` |
| `conversation_id` | 否 | 原始会话 ID |
| `title` | 否 | 会话标题，空则用「未命名对话」 |
| `created_at` / `updated_at` | 否 | 会话起止时间（ISO 8601，带时区最佳） |
| `turns[].sequence` | 否 | 原始轮次序号（可能跳号），只作来源信息；`conversation.md` 里的「第 N 轮」按导出顺序 1..N 连续编号 |
| `turns[].status` | 否 | 轮次状态，默认 `completed`；非 `completed` 会写进轮次标题 |
| `turns[].started_at` | 否 | 轮次开始时间 |
| `turns[].messages[].role` | 是 | `user` / `assistant`（其他值原样作为角色名） |
| `turns[].messages[].text` | 是 | 可读正文；也接受 `content` 字符串或 `[{type:"text",text:"…"}]` 数组 |
| `turns[].messages[].created_at` | 否 | 消息时间 |
| `turns[].messages[].truncated` | 否 | `true` 时在正文后追加 `> ⚠️ 该消息被服务端截断` |

## 3. `conversation.md` 结构

````markdown
---
title: "会话标题"
source: "doubao"
source_name: "豆包"
conversation_id: "会话 ID"
created_at: "2026-12-25T16:04:53+08:00"
updated_at: "2026-12-25T16:14:49+08:00"
exported_at: "2026-12-25T17:00:00+08:00"
turns: 1
messages: 2
---

# 会话标题

- 来源：豆包
- 会话 ID：`会话 ID`
- 时间：2026-12-25 16:04 — 2026-12-25 16:14
- 轮数：1 轮 / 2 条消息

---

## 第 1 轮

*2026-12-25 16:04*

### 用户 · 2026-12-25 16:04

……

### 助手 · 2026-12-25 16:04

……

---

## 产物

- `artifacts/开题报告.docx`（12.3 KB）
````

约定：

- YAML 标量用 JSON 双引号字符串（合法 YAML，且转义安全）。
- 时间统一按导出端时区格式化为 `YYYY-MM-DD HH:mm`；默认 `+08:00`，可用环境变量 `CHATPACK_TZ_OFFSET=+09:00` 或 `+00:00` 覆盖。
- 轮次标题按导出顺序连续编号为 `第 1 轮`、`第 2 轮`……不直接使用可能跳号的 `turns[].sequence`。
- 消息正文默认做脱敏：常见密钥（`sk-...` API Key、Bearer token、私钥块等 → `[REDACTED]`）、本地绝对路径（→ `[PATH]`）、邮箱（→ `[EMAIL]`）、手机号（→ `[PHONE]`），避免把凭据或个人路径交给其他 Agent 或传到 GitHub；需要原文时 Python CLI 加 `--no-redact`、DSH 调用 `buildChatPack(..., { redact: false })`。各类脱敏次数记录在 `manifest.json` 的 `redactions`。
- 除脱敏外消息正文不改写；如果消息里代码围栏（```` ``` ````）数量为奇数，会在末尾自动补一个，避免吞掉后面的标题结构。
- 空消息渲染为 `（空）`。
- 非 `completed` 轮次标题示例：`## 第 3 轮（interrupted）`。
- 有产物时在文末追加 `## 产物` 列表（路径 + 可读大小）；产物文件按原样复制，**不做脱敏**，分享前需自行检查。

## 4. `manifest.json`（`chatpack.manifest.v1`）

```json
{
  "schema": "chatpack.manifest.v1",
  "generated_at": "2026-12-25T17:00:00+08:00",
  "conversation": {
    "source": "doubao",
    "source_name": "豆包",
    "conversation_id": "会话 ID",
    "title": "会话标题",
    "created_at": "2026-12-25T16:04:53+08:00",
    "updated_at": "2026-12-25T16:14:49+08:00"
  },
  "counts": {
    "turns": 1,
    "messages": 2,
    "artifacts": 1
  },
  "redactions": {
    "enabled": true,
    "secrets": 0,
    "paths": 0,
    "emails": 0,
    "phones": 0
  },
  "files": [
    { "path": "conversation.md", "size": 1024, "sha256": "…" },
    { "path": "artifacts/开题报告.docx", "size": 12345, "sha256": "…" }
  ]
}
```

- `files` 列出包内除 `manifest.json` 自身以外的所有文件（`conversation.md` 在前，其后按加入顺序列产物）。
- `redactions.enabled` 表示是否启用脱敏；`secrets` / `paths` / `emails` / `phones` 分别是 `conversation.md` 中替换的密钥、本地路径、邮箱、手机号处数（不含产物文件）。关闭脱敏时各项均为 0。
- 路径只匹配 Windows 盘符路径、UNC/常见 Unix 绝对路径（`/home`、`/Users`、`/tmp`、`/var`、`/opt`、`/mnt` 等）与 `~/...`，不碰普通 `https://` URL；手机号匹配中国大陆手机号（可带 `+86`）和以 `+` 开头的国际号码。
- 大小单位为字节，`sha256` 为小写十六进制。

## 5. 各端字段映射

| 字段 | 豆包 | WorkBuddy | DSH |
| --- | --- | --- | --- |
| `source` | `doubao` | `workbuddy` | `dsh` |
| `conversation_id` | `im_list_conversations` 的会话 ID | `workbuddy.db` 的 `sessions.id` | `session.id` |
| `title` | 会话标题 | `custom_title` → `title` → `ai-title` 行 | 最后一个 `session/title` |
| `turns` | 接口返回的 `turn`（`sequence` / `status` / `started_at`） | 每条真人用户消息开启一轮 | `turn/start` … `turn/end` |
| 用户消息 | `item.type == "message"` 的 `user` 消息 | `role == "user"` 的 `input_text`（去掉 system-reminder，取 `<user_query>`） | `source.kind === "user"` 的 `append` 消息 |
| 助手消息 | `assistant` 消息的 `text` 块 | `output_text` / `text` 块 | `assistant/message` 的 `text` 块 |
| 图片 | `[图片]` 占位；豆包可从本地轨迹找回原图，回到「图片/截图」 | `image_blob_ref` / `<image_local_path>` 尽量复制原图到 `artifacts/`，否则 `[图片]` | `image` 块从本地附件库复制到 `artifacts/`，否则 `[图片]` |
| 产物来源 | 本会话交付过的文件 / 会话工作目录 / 用户指定路径 | `artifact-index/<会话>.json` 里仍存在的文件 | `present_files` 等 tool-call 入参里仍存在的路径 |

## 6. 扩展新适配器

1. 把原始会话整理成 `chatpack.conversation.v1` 文档。
2. 找齐产物文件路径（只打包确实存在的文件；缺失的记入 `skipped` 并在 UI/结果里提示）。
3. Python 端：
   ```python
   import chatpack_pack as cp
   result = cp.pack_document(doc, out_dir, artifact_specs=[...], force=False)
   ```
   DSH 这种 Node 宿主端按同样的条目结构直接写入对话文件夹（见 `adapters/dsh/lib/chatpack.js` 与 `host.js`），或调用子进程 `python3 core/chatpack_pack.py --input input.json --out <目录>`。
4. 在 `tests/` 里加一个构造样例的单元测试，覆盖：多轮、图片占位、非 completed 状态、截断标记、产物存在/缺失。