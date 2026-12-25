# ChatPack · 对话打包

把一段 Agent 对话导出成**其他 Agent 能直接读的一整包**，而不是只复制一段文字：

```text
<标题>_<日期>/
├── conversation.md   # 对话全文：YAML frontmatter + 按轮分节，用户 / 助手分明
├── manifest.json     # 元数据、文件清单、大小与 sha256（给 Agent 校验用）
└── artifacts/        # 会话产物与附件（可选）
```

一句话：**让豆包、WorkBuddy、DeepSeek Harness（DSH）里的对话，变成可以丢给 Codex / Claude Code / 另一个 Agent 读的本地文件**；产物跟着对话一起走，保存位置由你选。

> **第一次使用？** 看 **[完整使用教程](docs/TUTORIAL.md)**（安装 → 导出 → 交给其他 Agent → 常见问题排查）。

## 支持矩阵

| 宿主 | 入口 | 保存位置 | 产物打包 | 状态 |
| --- | --- | --- | --- | --- |
| **豆包**（桌面 / 手机客户端） | 输入框 `/` → 「对话导出」（ChatPack 插件） | 本地电脑弹「选择文件夹」；云端用文件卡片交付对话文件 | 会话交付过的文件 / 会话工作目录 | v0.1 本地可用，**暂未上传公开商店** |
| **WorkBuddy** 2.x | 输入框 `/` → `chatpack-export` 技能 | Windows 弹原生文件夹选择框（macOS / Linux 用 tkinter） | 自动读 `artifact-index` 里仍存在的文件 | v0.1 可用 |
| **DeepSeek Harness** 0.3.x | 侧边栏会话「⋯」菜单 → **导出对话包（Markdown）** | 点导出先弹 DSH 原生文件夹选择框（`directoryPicker`），宿主端直接写入所选文件夹 | 扫描 `present_files` 等 tool-call 里的路径 + 用户截图附件 | v0.1 可用 |
| 其他 CLI（Codex 等） | 直接调用 `core/chatpack_pack.py` | 由调用方决定 | `--artifact` 传入 | 内核已就绪，适配器欢迎 PR |

三家共用同一份格式（[`docs/FORMAT.md`](docs/FORMAT.md)）和同一套字段语义；豆包 / WorkBuddy 用 Python 标准库内核，DSH 是零依赖 Node 插件自带同构实现。所有适配器导出时只生成 `<标题>_<日期>/` 对话文件夹，不再额外生成同名 `.zip`。

## 仓库结构

```text
chatpack/
├── core/
│   ├── chatpack_pack.py          # 规范内核：conversation.v1 → 对话文件夹（零依赖）
│   └── tests/                    # 内核单元测试
├── adapters/
│   ├── doubao/                   # 豆包插件包（plugin.json + 图标 + chat-export 技能）
│   │   ├── plugin.json
│   │   ├── com.doubao/assets/
│   │   └── skills/chat-export/
│   │       ├── SKILL.md
│   │       └── scripts/{chatpack_pack.py, pick_folder.ps1}
│   ├── workbuddy/                # WorkBuddy 技能包（可直接复制或上传 zip）
│   │   ├── SKILL.md
│   │   └── scripts/{chatpack_workbuddy.py, chatpack_pack.py, pick_folder.ps1, pick_folder.py}
│   └── dsh/                      # DSH 插件包（dsh plugin add 可装）
│       ├── package.json / cordis.patch.yml / host.js / client.js
│       └── lib/{extract,markdown,artifacts,chatpack,redact,util}.js
├── docs/
│   ├── FORMAT.md                 # 格式规范与各端字段映射
│   └── TUTORIAL.md               # 完整使用教程（安装 / 导出 / FAQ）
├── scripts/
│   ├── sync_core.py              # 把 core 同步到自带 Python 内核的适配器
│   └── package_release.py        # 生成 dist/ 下的三家发布包
├── tests/                        # 仓库级一致性检查
├── LICENSE                       # MIT
└── README.md
```

## 快速开始

### 1) DeepSeek Harness（DSH）

要求 DSH 0.3.x、Node.js ≥ 20。在本仓库根目录：

```bash
dsh plugin --profile desktop add ./adapters/dsh
```

（Web 版把 `desktop` 换成 `web`；也可以用 `dist/dsh-chatpack.zip` 解压后的目录，或 `npm pack` 出来的 `.tgz`。）

重启客户端 → 侧边栏任意会话「⋯」→「导出对话包（Markdown）」→ 在 DSH 弹出的原生文件夹选择框里选保存位置（宿主端直接把 `<标题>_<日期>/` 文件夹写进去；同名自动加 `_2` 后缀，不覆盖旧文件）。如果当前 profile 没有目录选择服务，界面会提示无法弹出选择框，不再走 zip 下载兜底。详见 [`adapters/dsh/README.md`](adapters/dsh/README.md)。

### 2) WorkBuddy

把 `adapters/workbuddy` 整个目录复制到用户级技能目录并命名为 `chatpack-export`：

```text
Windows:  C:\Users\<你>\.workbuddy\skills\chatpack-export\
macOS:    ~/.workbuddy/skills/chatpack-export/
```

或在 WorkBuddy「专家·技能·连接器」上传 `dist/chatpack-workbuddy.zip`。之后在输入框输入 `/` 选 `chatpack-export`，或直接说「把当前对话导出成 md 给别的 Agent 读」。详见 [`adapters/workbuddy/README.md`](adapters/workbuddy/README.md)。

### 3) 豆包

`adapters/doubao` 就是完整的豆包插件工程（含 `plugin.json`、图标、`chat-export` 业务技能）。用豆包插件开发工具（`dbx`）在 `adapters/doubao` 目录上传个人试用：

```bash
cd adapters/doubao
dbx upload --source personal
```

> 作者本地的豆包版本已完成并通过自测，但**尚未上传公开商店**；上传后任何人可在豆包「插件 / 更多技能」里搜索「对话打包 ChatPack」，或在对话输入框用 `/` 选「对话导出」。在本地电脑执行并选保存位置时，会弹出 Windows 文件夹选择框。

### 4) 任意 Agent / 手动 CLI

把原始对话整理成 `chatpack.conversation.v1` JSON（格式见 [`docs/FORMAT.md`](docs/FORMAT.md)），然后：

```bash
python3 core/chatpack_pack.py --input input.json --out ./exports \
  --artifact "./查新报告.docx" --artifact "./截图/"
# 输出：./exports/<标题>_<日期>/ 文件夹（不再生成同名 zip）
```

- 时区默认东八区，跨时区用 `CHATPACK_TZ_OFFSET=+09:00`（或 `+00:00` 等）覆盖。
- 默认脱敏四类信息：密钥/Token/私钥 → `[REDACTED]`、本地绝对路径 → `[PATH]`、邮箱 → `[EMAIL]`、手机号 → `[PHONE]`；各类次数写入 `manifest.json` 的 `redactions`，需要原文时加 `--no-redact`。
- 轮次标题按导出顺序 1..N 连续编号，不会因来源数据的 `sequence` 跳号而出现「第 11 轮」这类空号。
- 同名包已存在时加 `--force` 覆盖；产物同名自动加 `-2`、`-3` 后缀。
- 产物也可以传目录（递归收集，跳过隐藏文件与 `__pycache__`）。
- Python 端可编程调用：`chatpack_pack.pack_document(doc, out_dir, artifact_specs=[...], force=False)`，返回 `{"dir", "manifest"}`。

## 对话包里有什么

`conversation.md` 示例（节选）：

````markdown
---
title: "文献阅读笔记"
source: "workbuddy"
source_name: "WorkBuddy"
conversation_id: "demo-conversation-0001"
created_at: "2026-01-15T10:00:00+08:00"
updated_at: "2026-01-15T10:05:00+08:00"
exported_at: "2026-01-15T10:10:00+08:00"
turns: 1
messages: 2
---

# 文献阅读笔记

- 来源：WorkBuddy
- 会话 ID：`demo-conversation-0001`
- 轮数：1 轮 / 2 条消息

---

## 第 1 轮

### 用户 · 2026-01-15 10:00

帮我总结这篇论文的研究方法和主要结论

### 助手 · 2026-01-15 10:01

论文采用了对照实验，主要结论是……

---

## 产物

- `artifacts/文献阅读笔记.docx`（12.3 KB）
````

规则要点：

- 只保留**可读正文**（用户 + 助手文本），推理过程、工具调用、内部注入不进正文；用户上传的截图/图片会尽量原样放进 `artifacts/`（命名 `第N轮_截图K.png`）并在正文写成 `[图片: artifacts/…]`，找不到原图时才保留 `[图片]` 占位符。
- 轮次标题按导出顺序连续编号 `第 1 轮`、`第 2 轮`……；来源 `sequence` 跳号也不影响阅读。
- 轮次状态不是 `completed` 时写进标题，如 `## 第 2 轮（interrupted）`；被服务端截断的消息带 `> ⚠️ 该消息被服务端截断`。
- 默认自动脱敏对话里的敏感信息：常见密钥（`sk-...` API Key、Bearer token、私钥块等 → `[REDACTED]`）、本地绝对路径（→ `[PATH]`）、邮箱（→ `[EMAIL]`）、手机号（→ `[PHONE]`）；可用 `--no-redact` / `redact: false` 关闭。产物文件按原样打包，不做脱敏。
- 未闭合的代码围栏自动补齐，避免吞掉后面的标题结构。
- `manifest.json` 记录每个文件的字节数和 `sha256`，Agent 可以校验包是否完整。
- 产物只收**本地确实存在**的文件；找不到 / 已移动 / 超限的会跳过并在结果里说明，不会编造路径。

## 隐私与安全

- **全本地处理**：三家适配器都只读本机已有会话数据或会话接口返回的内容，不联网上传、不写第三方服务。
- **默认脱敏敏感信息**：`conversation.md` 中的密钥、本地路径、邮箱、手机号默认替换为 `[REDACTED]` / `[PATH]` / `[EMAIL]` / `[PHONE]`，并在 `manifest.json` 分类记录次数；产物文件不脱敏，分享前需自行检查。
- **只读原始数据**：WorkBuddy 适配器只读 `~/.workbuddy/` 下的 sqlite / jsonl / artifact-index（以及图片块 `blob_path` 指向的本地截图）；DSH 插件只调用 `sessionQuery.readSession()` 并读取本地附件对象，不写 DSH 数据目录。
- **DSH 回环接口有防护**：`POST /dsh-chatpack/export` 与 `POST /dsh-chatpack/select-directory` 只接受本机回环 Host（或 `webStartup.trustedHosts` 声明的宿主）、同源 Origin，拒绝 `Sec-Fetch-Site: cross-site`；导出目标必须是已存在的绝对目录，且不能落在 DSH 数据目录内部。
- **豆包插件**通过官方插件接口读写，业务技能遵守最小必要路径原则，不扫描 `~/Downloads`、`~/Desktop` 等无关目录。

## 开发与测试

```bash
# 1. 内核 + 豆包/WorkBuddy 适配器 + 仓库一致性（Python 3.9+，零第三方依赖）
python3 -m unittest discover -s core/tests -v
python3 -m unittest discover -s adapters/doubao/tests -v
python3 -m unittest discover -s adapters/workbuddy/tests -v
python3 -m unittest discover -s tests -v

# 2. DSH 插件（Node.js ≥ 20）
cd adapters/dsh && node --test tests/*.test.mjs
```

改内核后记得同步副本：

```bash
python3 scripts/sync_core.py
```

生成三家发布包（`dist/`，已被 `.gitignore` 忽略）：

```bash
python3 scripts/package_release.py
# dist/chatpack-doubao.zip      # 豆包插件包（根目录直接有 plugin.json）
# dist/chatpack-workbuddy.zip   # WorkBuddy 技能包（根目录直接有 SKILL.md）
# dist/dsh-chatpack.zip         # DSH 插件包（解压后 dsh plugin add <目录>）
```

## 已知限制

- 各宿主升级后本地存储 / 事件 schema 可能变化；三家适配器都按 2026-12 的客户端版本（豆包插件框架、WorkBuddy 2.x、DSH 0.3.x）实现并测试，遇到读不到数据时先跑各自的 `--list` / 检查日志里的 `[chatpack]`。
- WorkBuddy 会话必须已经在本机落地（打开过一次）；只存在云端的会话会提示先打开一次。
- DSH 的产物自动收集依赖 `present_files` 等 tool-call 的入参结构；收集不到时对话照常导出。导出只生成对话文件夹，必须通过 DSH 原生目录选择框选择保存位置；当前 profile 没有 `directoryPicker` 时会直接提示失败，不会退回 zip 下载。
- 豆包客户端的长按 / 「⋯」会话菜单没有开放插件扩展点，所以豆包端入口放在输入框 `/` 唤起的技能里；WorkBuddy 同理用 `/` 技能入口。
- 豆包会话里用户上传的图片，接口通常只返回 entity 标识、没有下载 URL；豆包适配器会尝试从本地会话轨迹里找回当时 `Read` 过的 `ClipboardTemp` 截图并放进 `artifacts/`（按「第N轮_截图K」命名）。本地轨迹或临时文件已被清理时，只能保留 `[图片]` 占位符并提示未导出的数量；其他设备/云端会话也无法找回。
- WorkBuddy 用户截图直接从会话 jsonl 的 `image_blob_ref.blob_path` 读取并打包；如果 blob 或剪贴板原文件已被清理，则只保留 `[图片]` 占位符。DSH 用户图片直接从 `content` 里的 `attachment` 引用读取本地附件对象（`$DSH_HOME/attachments/v1/objects/…`）；附件对象缺失或引用不合法时只保留 `[图片]` 占位符。

## License

[MIT](LICENSE) © ChatPack contributors

欢迎 Issue / PR 增加新的宿主适配器（Cursor、Codex、Claude Code……）；新适配器只需产出 `chatpack.conversation.v1` 文档并调用内核，参见 [`docs/FORMAT.md`](docs/FORMAT.md#6-扩展新适配器)。