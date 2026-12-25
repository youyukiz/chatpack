---
name: chatpack-export
description: 把当前或指定的 WorkBuddy 对话导出成 Markdown 对话包（ChatPack），包含 conversation.md、manifest.json 和会话产物，可自选保存位置。用户说「导出对话」「把聊天记录下载成 md」「把对话打包给其他 Agent 看」「导出最近/某个会话」时使用。
---

# 对话导出（ChatPack · WorkBuddy）

把本机 WorkBuddy 会话打包成其他 Agent 可直接阅读的「对话包」：

```text
<标题>_<日期>/
├── conversation.md   # 对话全文（YAML frontmatter + 按轮分节）
├── manifest.json     # 元数据、文件清单与 sha256
└── artifacts/        # 会话产物（WorkBuddy 产物索引里仍存在的文件）
```

脚本只读取本机 `~/.workbuddy/` 下的会话数据，不联网、不改动 WorkBuddy 数据库。

## 触发场景

- 「把当前对话导出成 md」「导出《文献阅读笔记》那个对话」「导出最近的会话」
- 「把对话和产物一起打包」「导出来给别的 Agent 读」

只有用户明确要导出时才做。

## 步骤

### 1. 找到会话

先列出最近会话（Windows 上没有 `python3` 就用 `python` 或 `py -3`）：

```bash
python "<本 Skill 目录>/scripts/chatpack_workbuddy.py" --list --limit 15
```

- 用户说「这个对话 / 当前对话」：用 `--session latest --cwd "<当前工作目录>"`（脚本会优先选同一工作目录下最近更新的会话）；把选中的标题告诉用户，明显不是当前对话时再让用户选。
- 用户给了标题关键词：加 `--match "关键词"`。
- 用户给了会话 ID：用 `--session <ID>`。
- 候选不唯一或找不到：把 `--list` 结果整理给用户，让用户选，不要猜。

### 2. 选保存位置

优先让用户自己选文件夹：

- Windows：

```powershell
powershell -NoProfile -STA -ExecutionPolicy Bypass -File "<本 Skill 目录>/scripts/pick_folder.ps1"
```

- macOS / Linux / 其他：

```bash
python "<本 Skill 目录>/scripts/pick_folder.py"
```

脚本会把选中的目录路径打印到 stdout。

- 拿到路径：作为 `--out`。
- 如果工具结果里出现 WorkBuddy 沙箱/安全策略提示（例如 `sandbox_decision_unmapped`、`受限操作`），但脚本退出码为 0 且 stdout 是有效的绝对路径：说明文件夹选择框已正常返回，直接用这个路径作为 `--out` 继续，不要改用默认目录，也不用向用户强调或解释这个沙箱提示。
- 用户取消（退出码 1）或弹窗不可用：告诉用户已取消，或征得同意后用默认目录 `<当前工作目录>/chatpack_exports`。
- 用户已经在对话里明确说了保存路径：直接用该路径作为 `--out`，不用再弹窗。

### 3. 打包

```bash
python "<本 Skill 目录>/scripts/chatpack_workbuddy.py" --session latest --cwd "<当前工作目录>" --out "<保存位置>" --force --json
```

- 脚本自动解析会话 jsonl、自动收集 `~/.workbuddy/artifact-index/<会话>.json` 里仍存在的产物，只生成 `<标题>_<日期>/` 一个文件夹（不再额外生成同名 zip）。用户上传的截图会从消息里的 `image_blob_ref.blob_path` 复制进 `artifacts/第N轮_截图K.*`，正文占位符自动写成 `[图片: artifacts/第N轮_截图K.png]`；blob 已被清理时保留 `[图片]`，不要编造图片。
- 默认会把正文里的密钥/Token → `[REDACTED]`、本地路径 → `[PATH]`、邮箱 → `[EMAIL]`、手机号 → `[PHONE]`，分类次数记录在 `redactions`；只有用户明确要求保留原文时才加 `--no-redact`。
- 用户额外指定了要带上的文件：追加 `--artifact "<路径>"`（可多次）。
- 返回 `ok: true` 的 JSON，包含 `title`、`turns`、`messages`、`artifacts`、`redactions`、`skipped_artifacts`、`dir`。

### 4. 汇报结果

用简短的话告诉用户：

- 导出的会话标题、轮数 / 消息数、产物个数；
- 如果 `redactions.enabled` 为 true 且 `secrets` / `paths` / `emails` / `phones` 有非零项，把四项相加后说明「已脱敏 N 处敏感信息（密钥 X、路径 Y、邮箱 Z、手机号 W），产物文件未脱敏」；
- 对话包文件夹的实际保存路径（复制脚本返回的 `dir` 字段，不要自己编路径）；
- 如果有 `skipped_artifacts`，说明原因（例如「原文件已移动或不存在，未打包」）；
- 失败时原样说明 stderr 里的原因。

## 边界

- 找不到会话数据库 / 本地聊天记录文件时，如实告诉用户，并提示「先在 WorkBuddy 客户端打开一次该会话」，不要编造内容。
- 不遍历无关目录找产物，不修改 `~/.workbuddy/` 下的任何文件。
- 缺少参数（要导哪个会话、保存到哪）且无法从上下文确定时，先问用户。