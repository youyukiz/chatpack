# ChatPack 完整使用教程

本教程覆盖 **豆包 / WorkBuddy / DeepSeek Harness（DSH）** 三个宿主的安装、导出、产物打包和常见问题，也包含任意 Agent / 命令行的用法。

> 只想快速体验：先看 [5 分钟上手](#3-5-分钟上手)，再按你使用的宿主跳到对应章节。

## 目录

- [1. ChatPack 是什么](#1-chatpack-是什么)
- [2. 环境要求与获取项目](#2-环境要求与获取项目)
- [3. 5 分钟上手](#3-5-分钟上手)
- [4. 豆包（桌面 / 手机客户端）](#4-豆包桌面--手机客户端)
- [5. WorkBuddy](#5-workbuddy)
- [6. DeepSeek Harness（DSH）](#6-deepseek-harnessdsh)
- [7. 任意 Agent / 手动命令行](#7-任意-agent--手动命令行)
- [8. 导出包里有什么](#8-导出包里有什么)
- [9. 交给其他 Agent 使用](#9-交给其他-agent-使用)
- [10. 隐私、安全与脱敏](#10-隐私安全与脱敏)
- [11. 常见问题排查](#11-常见问题排查)
- [12. 更新、卸载与开发测试](#12-更新卸载与开发测试)

---

## 1. ChatPack 是什么

ChatPack 把一段 Agent 对话整理成**其他 Agent 能直接阅读的本地文件夹**，而不是只复制一段文字。

```text
<标题>_<日期>/
├── conversation.md   # 对话全文（YAML frontmatter + 按轮分节）
├── manifest.json     # 元数据、文件清单、大小与 sha256
└── artifacts/        # 可选：会话产物与用户上传的图片 / 截图
```

特点：

- **只生成文件夹**，不会额外生成同名 `.zip`，直接打开就能读
- 用户 / 助手消息分节，支持多轮对话；推理过程、工具调用等内部内容不会混进正文
- 会话交付过的文件、用户上传的截图尽量一起放进 `artifacts/`
- 默认对 `conversation.md` 里的密钥、本地路径、邮箱、手机号做脱敏
- 保存位置由你选择：豆包 / WorkBuddy 弹系统文件夹选择框，DSH 走原生目录选择器
- 三个宿主都支持，另外提供命令行内核给 Codex、Claude Code 或其他 Agent 使用

支持矩阵：

| 宿主 | 入口 | 保存位置 | 状态 |
| --- | --- | --- | --- |
| **豆包** 桌面 / 手机客户端 | 输入框 `/` → 「对话导出」 | 本地弹文件夹选择框；云端交付文件卡片 | 本地可用，暂未上传公开商店 |
| **WorkBuddy** 2.x | 输入框 `/` → `chatpack-export` 技能 | Windows 弹原生文件夹选择框；macOS / Linux 用 tkinter | 可用 |
| **DeepSeek Harness** 0.3.x | 侧边栏会话右键 / 「⋯」菜单 → 「导出对话包（Markdown）」 | DSH 原生文件夹选择框 | 可用 |
| 其他 Agent / 命令行 | `core/chatpack_pack.py` | 调用方指定 `--out` | 内核可用 |

---

## 2. 环境要求与获取项目

### 2.1 环境要求

- **Python 3.9+**：豆包 / WorkBuddy 适配器和命令行内核只依赖 Python 标准库，不需要 `pip install`
- **Node.js ≥ 20**：DSH 插件要求（DSH 0.3.x 桌面端一般已内置运行时）
- **Git**（可选）：从 GitHub 克隆项目时使用；也可以直接下载源码 ZIP
- 操作系统：Windows 为主要测试平台；WorkBuddy 的跨平台文件夹选择脚本支持 macOS / Linux

> Windows 上没有 `python3` 命令时，把教程里的 `python3` 换成 `python` 或 `py -3`。

### 2.2 获取项目

```bash
git clone https://github.com/<你的用户名>/chatpack.git
cd chatpack
```

也可以直接在 GitHub 页面点击 **Code → Download ZIP**，解压后进入 `chatpack/` 目录。

### 2.3 （可选）先生成三家发布包

发布包不提交到 Git 仓库，需要在本地生成：

```bash
python3 scripts/package_release.py
```

生成的文件：

```text
dist/chatpack-doubao.zip      # 豆包插件包（根目录直接是 plugin.json）
dist/chatpack-workbuddy.zip   # WorkBuddy 技能包（根目录直接是 SKILL.md）
dist/dsh-chatpack.zip         # DSH 插件包（解压后可用于 dsh plugin add）
```

> 不生成发布包也可以：豆包 / WorkBuddy / DSH 都可以直接从 `adapters/` 下对应目录安装或复制。

---

## 3. 5 分钟上手

选择你正在用的宿主：

- **豆包**：看 [第 4 节](#4-豆包桌面--手机客户端)，在对话输入框输入 `/`，选择「对话导出」
- **WorkBuddy**：看 [第 5 节](#5-workbuddy)，把 `adapters/workbuddy` 复制到技能目录，输入 `/` 选择 `chatpack-export`
- **DSH**：看 [第 6 节](#6-deepseek-harnessdsh)，安装插件并重启，右键会话 → 「导出对话包（Markdown）」
- **没有在用的宿主 / 想手动生成**：看 [第 7 节](#7-任意-agent--手动命令行)

导出完成后，把 `<标题>_<日期>/` 整个文件夹放进项目目录或直接告诉其他 Agent 读取 `manifest.json` 和 `conversation.md`。

---

## 4. 豆包（桌面 / 手机客户端）

`adapters/doubao` 是一个完整的豆包插件工程，包含插件清单、图标和 `chat-export` 业务技能。

### 4.1 安装

在项目根目录执行：

```bash
python3 scripts/package_release.py
cd adapters/doubao
dbx upload --source personal
```

- `dbx` 是豆包插件开发工具；如果本机没有 `dbx`，也可以使用你惯用的豆包插件上传方式，选择 `adapters/doubao` 目录或 `dist/chatpack-doubao.zip`
- 上传为个人试用后，在豆包客户端启用「对话打包 ChatPack」插件
- 该版本**暂未上传公开商店**，别人无法直接搜索安装

### 4.2 导出对话

1. 打开要导出的会话（支持当前会话、按标题查找的历史会话，也支持多选最近多个会话）
2. 在输入框输入 `/`，选择「对话导出」（ChatPack 插件），或者直接说：
   - 「把当前对话导出成 md」
   - 「把《文献阅读笔记》那个对话导出」
   - 「把最近 3 个对话导出」
3. 按提示确认要导出的会话
4. **在本地电脑上**：会弹出 Windows 文件夹选择框「选择对话包的保存位置」；选一个目录并确认
5. 在云端或没有桌面弹窗的环境：对话包会生成在临时 / 会话目录，通过文件卡片交付 `conversation.md`、`manifest.json` 及 `artifacts/` 文件，不会直接写入你的本地磁盘

### 4.3 能带走什么

- **对话正文**：用户和助手消息按轮分节
- **产物文件**：本会话里生成 / 交付过的文件、会话工作目录里的产物、用户明确指定的文件路径；打包时用 `--artifact` 传入
- **用户上传的截图**：本地豆包桌面端会尝试从会话轨迹里找回 `ClipboardTemp` 截图，放进 `artifacts/第N轮_截图K.*`，正文占位符会更新为 `[图片: artifacts/第N轮_截图K.png]`

> 如果截图临时文件或本地轨迹已被清理，会保留 `[图片]` 占位符并提示未导出的数量，不会编造图片。

### 4.4 更新与卸载

- 更新：重新运行 `dbx upload --source personal`，或在插件管理中替换为新版本
- 卸载：在豆包插件 / 技能管理中停用或移除「对话打包 ChatPack」

---

## 5. WorkBuddy

`adapters/workbuddy` 是 WorkBuddy 技能目录，读取本机 `~/.workbuddy/` 下的会话数据，不联网、不修改 WorkBuddy 数据库。

### 5.1 安装

#### 方式 A：复制到用户级技能目录（推荐）

把 `adapters/workbuddy` 整个目录复制并重命名为 `chatpack-export`：

```text
Windows:  C:\Users\<你>\.workbuddy\skills\chatpack-export\
macOS:    ~/.workbuddy/skills/chatpack-export/
Linux:    ~/.workbuddy/skills/chatpack-export/
```

复制后确认目录里直接有 `SKILL.md`：

```text
chatpack-export/
├── SKILL.md
└── scripts/
    ├── chatpack_workbuddy.py
    ├── chatpack_pack.py
    ├── pick_folder.ps1
    └── pick_folder.py
```

重启 WorkBuddy（或在技能面板刷新）后即可使用。

#### 方式 B：在技能面板上传 zip

```bash
python3 scripts/package_release.py
```

然后在 WorkBuddy 左侧「专家·技能·连接器」→ 上传技能 → 选择 `dist/chatpack-workbuddy.zip`。压缩包根目录直接包含 `SKILL.md`，不要再套一层文件夹。

### 5.2 导出对话

1. 在 WorkBuddy 输入框输入 `/`，选择 **chatpack-export**，或者直接说：
   - 「把当前对话导出成 md 给其他 Agent 看」
   - 「导出《文献阅读笔记》那个对话」
   - 「导出最近的会话」
2. 技能会先定位会话；如果当前工作目录下有多个会话，可通过标题关键词或会话 ID 明确指定
3. Windows 会弹出原生「选择文件夹」对话框；macOS / Linux 使用 tkinter 选择框
4. 选好路径后，生成 `<标题>_<日期>/` 文件夹

> 请先在 WorkBuddy 客户端打开过要导出的会话，让它把记录落到本机 `~/.workbuddy/projects/`；只存在云端的会话无法读取。

### 5.3 能带走什么

- `conversation.md` + `manifest.json`
- WorkBuddy `artifact-index/<会话 ID>.json` 里仍然存在的产物文件
- 用户上传的截图（从消息里的 `image_blob_ref.blob_path` 复制到 `artifacts/第N轮_截图K.*`，自动更新正文占位符）

找不到、已移动或超限的产物会跳过并在结果的 `skipped_artifacts` 里说明，不会阻断对话导出。

### 5.4 命令行手动导出

脚本只依赖 Python 3 标准库：

```bash
# 列出最近会话
python3 adapters/workbuddy/scripts/chatpack_workbuddy.py --list --limit 15

# 导出当前工作目录下最近的会话到指定目录（保存位置由你指定）
python3 adapters/workbuddy/scripts/chatpack_workbuddy.py \
  --session latest --cwd "D:/work/project" --out "D:/exports" --json

# 按标题关键词找会话
python3 adapters/workbuddy/scripts/chatpack_workbuddy.py \
  --match "文献阅读笔记" --out "D:/exports"

# 指定会话 ID + 额外产物
python3 adapters/workbuddy/scripts/chatpack_workbuddy.py \
  --session <会话ID> --out "D:/exports" \
  --artifact "D:/work/project/文献笔记.docx" --force --json
```

常用参数：

| 参数 | 说明 |
| --- | --- |
| `--list` | 列出最近会话 |
| `--session <ID \| latest \| current>` | 要导出的会话，默认 `latest` |
| `--match <关键词>` | 按标题模糊匹配 |
| `--cwd <路径>` | 优先选该工作目录下最近更新的会话 |
| `--out <目录>` | 输出根目录，默认 `<会话 cwd>/chatpack_exports` |
| `--artifact <路径>` | 额外产物，可重复 |
| `--no-artifacts` | 不自动收集会话产物 |
| `--force` | 覆盖同名对话文件夹 |
| `--json` | 输出单行 JSON 结果（含 `dir`，不含 `zip`） |
| `--home <目录>` | 覆盖 `~/.workbuddy`（调试用） |

### 5.5 更新与卸载

- 更新：用新版本覆盖 `~/.workbuddy/skills/chatpack-export/`
- 卸载：删除该技能目录，或在 WorkBuddy 技能面板中移除 `chatpack-export`

---

## 6. DeepSeek Harness（DSH）

`adapters/dsh` 是一个零依赖 Node 插件，在 DSH 侧边栏会话菜单里增加「导出对话包（Markdown）」。

### 6.1 安装

要求 DSH 0.3.x，Node.js ≥ 20。在项目根目录执行：

```bash
dsh plugin --profile desktop add ./adapters/dsh
```

- Web 版把 `desktop` 换成 `web`
- 不确定 profile 名时，先执行 `dsh plugin --profile desktop list`
- 也可以先 `npm pack`，再安装生成的 `.tgz`；或解压 `dist/dsh-chatpack.zip` 后对解压目录执行 `dsh plugin --profile desktop add <目录>`
- 安装后**请完全退出并重启 DSH 客户端**（只关窗口或隐藏到后台有时不会重新加载宿主端代码）

### 6.2 导出对话

1. 在 DSH 侧边栏找到要导出的会话
2. **右键该会话**（或打开会话的「⋯ / 操作」菜单）
3. 点击 **导出对话包（Markdown）**
4. DSH 会弹出原生文件夹选择框，选择保存位置并确认
5. 宿主端直接把 `<标题>_<日期>/` 写进该目录；同名时自动使用 `_2`、`_3` 后缀，不覆盖旧文件

导出成功后菜单项会提示 `已导出到：<路径>`。

### 6.3 能带走什么

- `conversation.md` + `manifest.json`
- 助手消息里 `present_files` / `deliver` / `artifact` 等工具调用入参中仍然存在的产物文件
- 用户图片消息里的本地附件（从 `$DSH_HOME/attachments/v1/objects/…` 复制到 `artifacts/第N轮_截图K.*`）
- 被压缩的替换消息、插件注入消息、思考过程不会进入正文

### 6.4 说明与限制

- 保存位置必须已存在且是绝对路径，并且不能位于 DSH 数据目录内部（插件会拒绝）
- 如果当前 profile 没有 `directoryPicker` 服务，界面会提示无法弹出文件夹选择框；导出不会退回 zip 下载
- 插件只通过本机回环路由工作，不联网、不写 DSH 数据目录
- 如果 `present_files` 等工具调用结构变化导致产物收集不到，对话本身仍会正常导出

### 6.5 更新与卸载

```bash
# 卸载
dsh plugin --profile desktop remove dsh-chatpack
```

更新时先用 `remove` 移除旧版，再 `add ./adapters/dsh` 并重启 DSH；或直接覆盖后确保完全重启客户端。

---

## 7. 任意 Agent / 手动命令行

如果你用的不是上面三个宿主（例如 Codex、Claude Code、Cursor），或者想自己控制导出流程，可以直接使用 Python 内核。

### 7.1 准备 `input.json`

把原始对话整理成 `chatpack.conversation.v1` JSON：

```json
{
  "schema": "chatpack.conversation.v1",
  "source": "custom",
  "source_name": "My Agent",
  "conversation_id": "conv-001",
  "title": "开题报告讨论",
  "created_at": "2026-12-25T16:04:53+08:00",
  "updated_at": "2026-12-25T16:14:49+08:00",
  "turns": [
    {
      "sequence": 1,
      "status": "completed",
      "started_at": "2026-12-25T16:04:52+08:00",
      "messages": [
        {"role": "user", "text": "帮我看一下这个方案"},
        {"role": "assistant", "text": "可以，建议先补充实验对照。"}
      ]
    }
  ]
}
```

最简只需要 `schema` 和 `turns`；字段说明和更多映射规则见 [`FORMAT.md`](FORMAT.md)。

### 7.2 运行内核

```bash
python3 core/chatpack_pack.py --input input.json --out ./exports \
  --artifact "./查新报告.docx" --artifact "./截图/"
```

输出：

```text
./exports/
└── 开题报告讨论_2026-12-25/
    ├── conversation.md
    ├── manifest.json
    └── artifacts/
        ├── 查新报告.docx
        └── a.png           # 目录里的文件会扁平复制到 artifacts/
```

常用参数：

| 参数 | 说明 |
| --- | --- |
| `--input <文件>` | 必填，`chatpack.conversation.v1` JSON |
| `--out <目录>` | 必填，输出根目录；在其下生成 `<标题>_<日期>/` |
| `--artifact <路径>` | 额外产物文件或目录，可重复传入 |
| `--force` | 同名对话文件夹已存在时覆盖 |
| `--no-redact` | 不脱敏，原样保留密钥 / 路径 / 邮箱 / 手机号等敏感信息 |

环境变量 `CHATPACK_TZ_OFFSET` 可覆盖展示时区，默认东八区 `+08:00`，例如 `CHATPACK_TZ_OFFSET=+09:00`。

### 7.3 作为 Python 库调用

```python
import sys
sys.path.insert(0, "core")
import chatpack_pack as cp

result = cp.pack_document(
    doc,
    "D:/exports",
    artifact_specs=["D:/work/文献笔记.docx"],
    force=False,
    redact_secrets=True,
)
print(result["dir"])
print(result["manifest"]["counts"])
```

返回值是 `{"dir": Path, "manifest": dict}`。内核只创建文件夹，不创建 zip。

### 7.4 写一个新适配器

新宿主只需要：

1. 把原始会话整理成 `chatpack.conversation.v1` 文档
2. 收集实际存在的产物路径，缺失的记入结果并提示用户
3. 调用 `pack_document(...)`（或像 DSH 那样按相同条目结构写入文件夹）
4. 在 `tests/` 里补充样例测试，参考 [`FORMAT.md`](FORMAT.md#6-扩展新适配器)

---

## 8. 导出包里有什么

### 8.1 `conversation.md`

- YAML frontmatter：标题、来源、来源显示名、会话 ID、创建 / 更新时间、导出时间、轮数、消息数
- 正文按 `## 第 1 轮`、`## 第 2 轮`……连续编号，不受原始 `sequence` 跳号影响
- 非 `completed` 轮次在标题后标注状态，例如 `## 第 2 轮（interrupted）`
- 被截断的消息会带 `> ⚠️ 该消息被服务端截断`
- 未闭合的代码围栏会自动补齐，避免吞掉后面的标题结构
- 图片占位符在找回原图后会变成 `[图片: artifacts/第N轮_截图K.png]`

### 8.2 `manifest.json`

- `schema`: `chatpack.manifest.v1`
- `conversation`: 来源、标题、会话 ID、时间范围
- `counts`: 轮数、消息数、产物数
- `redactions`: 是否脱敏以及四类敏感信息的替换次数
- `files`: 每个文件的路径、字节数、sha256，方便 Agent 校验完整性

### 8.3 `artifacts/`

- 会话产物与用户截图；同名产物自动追加 `-2`、`-3` 后缀
- 只收**本地确实存在**的文件；找不到 / 已移动 / 超过大小限制（单文件 50 MB、总计 100 MB、最多 30 个）会跳过并提示
- 目录也能作为 `--artifact` 传入（递归收集，跳过隐藏文件和 `__pycache__`，文件扁平复制到 `artifacts/`）

### 8.4 命名与冲突

- 文件夹名：清洗后的会话标题 + `_` + 导出日期（`YYYY-MM-DD`）
- 标题中的 `\ / : * ? " < > |` 和控制字符会替换为 `_`，最长 60 个字符
- 内核 / WorkBuddy：同名文件夹存在时默认报错，需要加 `--force` 覆盖
- DSH：同名文件夹自动追加 `_2`、`_3` 后缀，不覆盖已有结果

---

## 9. 交给其他 Agent 使用

把整个 `<标题>_<日期>/` 文件夹放到其他 Agent 能访问的目录，然后直接让它读。示例提示词：

```text
请先读取 D:/exports/开题报告讨论_2026-12-25/manifest.json，
再完整阅读同目录下的 conversation.md。
对话中的产物在 artifacts/ 里，路径以 manifest.json 的 files 清单为准。
请先总结上下文，再继续完成下面的任务：……
```

注意：

- `manifest.json` 用来确认文件是否齐全（可用 `sha256` 校验）
- `conversation.md` 是主要阅读内容；图片链接和产物路径相对该文件夹
- 如果正文经过脱敏，`artifacts/` 原文件**不会脱敏**，交给外部 Agent 或公开分享前请自行检查

---

## 10. 隐私、安全与脱敏

- **本地处理**：WorkBuddy / DSH 适配器只读本机数据，不联网上传；豆包适配器通过官方会话接口和本地轨迹读数据
- **默认脱敏**：`conversation.md` 中常见密钥 / Token / 私钥 → `[REDACTED]`，本地路径 → `[PATH]`，邮箱 → `[EMAIL]`，手机号 → `[PHONE]`
- **产物不脱敏**：`artifacts/` 中的原始文件按原样复制，包含敏感信息时请谨慎分享
- **关闭脱敏**：只有明确需要保留原文时才用 `--no-redact`（或调用接口时传 `redact_secrets=False` / `redact=False`）
- **DSH 路由防护**：本机回环路由校验 Host / Origin，拒绝跨站请求；导出目录不能位于 DSH 数据目录内部
- **只读原始数据**：适配器不会修改豆包 / WorkBuddy / DSH 的会话数据库或原始记录

---

## 11. 常见问题排查

### 豆包

| 现象 | 处理 |
| --- | --- |
| 输入 `/` 找不到「对话导出」 | 确认个人插件已上传并启用；检查 `adapters/doubao/plugin.json` 与 `skills/chat-export/SKILL.md` 是否完整 |
| 没有弹出保存文件夹框 | 确认是在本地桌面端运行；云端环境会改用文件卡片交付 |
| 提示有图片未导出 | 本地会话轨迹或 `ClipboardTemp` 已被清理，只能保留 `[图片]` 占位符；可按提示数量告知用户 |
| 导出后只有对话，没有产物 | 会话接口只返回文字；确认产物路径确实存在，或手动用 `--artifact` 指定 |

### WorkBuddy

| 现象 | 处理 |
| --- | --- |
| `/` 里看不到 `chatpack-export` | 检查技能目录名是否为 `chatpack-export`，且内部直接有 `SKILL.md`；重启 WorkBuddy 或刷新技能面板 |
| 提示找不到本地聊天记录 | 先在 WorkBuddy 客户端打开一次该会话，让 `projects/*/<会话 ID>.jsonl` 落盘 |
| 找不到工作目录下的会话 | 用 `--list` 查看全部会话，或用 `--match` / `--session` 明确指定 |
| Windows 提示找不到 `python3` | 改用 `python` 或 `py -3` 执行脚本 |
| 导出产物缺失 | 检查 `artifact-index/<会话>.json` 指向的源文件是否还存在 |

### DSH

| 现象 | 处理 |
| --- | --- |
| 会话菜单里没有「导出对话包（Markdown）」 | 确认 DSH ≥ 0.3.x、插件已安装并在 desktop profile 启用；**完全退出并重启 DSH** 后再试 |
| 提示没有目录选择服务（`picker-unavailable`） | 当前 profile 未挂载 `directoryPicker`，请使用 Desktop profile；本插件不会退回 zip 下载 |
| 提示不能导出到 DSH 数据目录 | 换一个普通目录，例如 `D:/exports` |
| 菜单/提示还是旧版本 | 完全退出 DSH 进程（不是只隐藏窗口）后重新启动，让宿主端重新加载插件 |
| 提示 `write-failed` / 权限错误 | 检查所选目录是否存在、是否有写权限 |

### 通用

| 现象 | 处理 |
| --- | --- |
| 目标文件夹已存在 | 内核 / WorkBuddy 加 `--force` 覆盖；DSH 会自动加 `_2` 后缀 |
| 中文标题出现奇怪字符 | 标题会清洗非法文件名字符；如仍有问题可先重命名会话 |
| 想让其他 Agent 接手 | 参考 [第 9 节](#9-交给其他-agent-使用)，让它先读 `manifest.json` |

---

## 12. 更新、卸载与开发测试

### 12.1 运行测试

```bash
# Python 内核 + 豆包 / WorkBuddy 适配器 + 仓库一致性
python3 -m unittest discover -s core/tests -v
python3 -m unittest discover -s adapters/doubao/tests -v
python3 -m unittest discover -s adapters/workbuddy/tests -v
python3 -m unittest discover -s tests -v

# DSH 插件（Node.js ≥ 20）
cd adapters/dsh
node --test tests/*.test.mjs
```

### 12.2 修改内核后的同步

`core/chatpack_pack.py` 会被同步到豆包和 WorkBuddy 的脚本目录；修改内核后运行：

```bash
python3 scripts/sync_core.py
```

### 12.3 重新生成发布包

```bash
python3 scripts/package_release.py
```

`dist/` 和 `*.zip` 已被 `.gitignore` 忽略，不会提交进仓库；发布时可以在 GitHub Releases 上传，或让使用者本地生成。

### 12.4 卸载各端

- 豆包：在插件 / 技能管理中停用或移除「对话打包 ChatPack」
- WorkBuddy：删除 `~/.workbuddy/skills/chatpack-export/`
- DSH：`dsh plugin --profile desktop remove dsh-chatpack`

更多格式字段与扩展说明见 [`FORMAT.md`](FORMAT.md)；项目结构与设计说明见仓库根目录 [`README.md`](../README.md)。