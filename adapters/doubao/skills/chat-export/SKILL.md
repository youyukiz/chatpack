---
name: chat-export
description: 用户要把豆包对话导出为 Markdown、打包对话产物，或把会话交给其他 Agent 阅读时使用；支持当前会话、按标题查找的历史会话、多选批量导出，并可选择保存位置。
metadata:
  display_name: 对话导出
  display_description: 把豆包对话导出为 Markdown 对话包文件夹（conversation.md + manifest.json + 产物），可选择保存位置。
---

# 对话导出（ChatPack）

把豆包会话整理成一个「对话包」，其他 Agent 可以直接读：

```text
<标题>_<日期>/
├── conversation.md   # Agent 友好的对话全文（YAML frontmatter + 按轮分节）
├── manifest.json     # 元数据、文件清单与 sha256
└── artifacts/        # 可选：对话产物与附件
```

## 什么时候用

- 「把当前对话导出成 md」「把《文献阅读笔记》那个对话导出」「导出最近 3 个对话」
- 「把对话和产物一起打包」「导出来给 DeepSeek Harness / WorkBuddy / Codex 看」
- 只有用户明确要导出时才做。

## 1. 确定会话

- 「这个对话 / 当前对话」：直接做，不用先反问确认。当前会话 ID 不确定时，调用 `im_list_conversations`（`count` 用 20），取 `latest_message_at` 最新的一条作为当前会话；交付时说清导出的会话标题，明显不是当前对话时再让用户选。
- 用户给了标题或关键词：调用 `im_list_conversations`（`cursor` 用上次返回的 `next_cursor` 翻页）按标题模糊匹配；候选不唯一或找不到时，用选项工具让用户选，不要猜。
- 用户要多选（如「最近 3 个」）：列出最近会话，用多选让用户勾。

## 2. 读会话

对每个会话调用 `im_get_conversation_messages`（`conversation_id`，`turn_limit` 用 20）；`page.has_more` 为 true 时，把 `page.next_cursor` 作为 `cursor` 继续，`turn_limit` 保持一致，直到 `has_more` 为 false。

转换规则：

- 只收 `item.type == "message"` 的项，跳过 `tool_call`。
- `content` 按顺序取 `type == "text"` 的 `text`；非文本内容用占位符（如 `[图片]`）。
- 若 `text` 本身是图片/文件实体的 JSON（含 `entities`、`image` 等字段），不要照抄 JSON：按 `entities` 的项数写成对应数量的 `[图片]`（两项就写 `[图片] ×2` 或两行 `[图片]`），保留附件数量；有 `image_ori.url` 时可写成 `[图片](url)`。接口只给 entity 标识、没有 URL 时先按占位符写，第 4 节会尝试从豆包本地会话轨迹里把用户截图找回来。
- `truncated == true` 的消息：正文末尾加 `\n\n> ⚠️ 该消息被服务端截断`。
- `turn.status` 不是 `completed` 时写进轮次标题，如 `## 第 3 轮（interrupted）`。
- 保持原始顺序（用户在前、助手在后），不要改写消息正文。

## 3. 写 input.json

每个会话一份，schema 固定为 `chatpack.conversation.v1`：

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
        {"role": "user", "created_at": "2026-12-25T16:04:52+08:00", "text": "……", "truncated": false},
        {"role": "assistant", "created_at": "2026-12-25T16:04:54+08:00", "text": "……", "truncated": false}
      ]
    }
  ]
}
```

字段对应：`sequence` ← `turn.sequence`，`status` ← `turn.status`，`started_at` ← `turn.started_at`；消息的 `role` / `created_at` / `truncated` 原样取。

## 4. 打包

### 4.1 找回用户上传的截图（豆包本地会话）

`input.json` 里出现了 `[图片]` / `[图片] ×2` 占位符时，先尝试找回原图（只读，不改豆包数据）：

```bash
python3 "<本 Skill 目录>/scripts/collect_doubao_images.py" --input input.json
```

（Windows 本地用 `python` 或 `py -3`。）

- 脚本会查本地会话目录 `%LOCALAPPDATA%\Doubao\User Data\Default\.doubao\agent_mode\workspace\.sessions\<conversation_id>\agents\*\system\trajectory.jsonl` 里 Agent 当时 `Read` 过的 `ClipboardTemp` 图片，按顺序复制到 `input.json` 同级的 `chatpack_images/`，把 `input.json` 的占位符改写为 `[图片: artifacts/第N轮_截图K.png]`，并在最后一行输出 JSON 摘要（含 `mapped`、`missing`、`artifacts`）。
- 记下摘要里的 `artifacts` 路径列表；下一步打包时每个路径分别加一个 `--artifact`。
- 摘要 `mapped` 为 0（找不到本地会话目录、轨迹里没有截图记录、或被清理）时保持占位符不动；交付时按 `missing` 数量提醒用户「有 N 张图片未导出」。不要为了找图去遍历无关目录，也不要把 `ClipboardTemp` 的原始路径写进正文。
- 这只对本地豆包桌面端有效；其他设备/云端会话没有本地轨迹时自然跳过。

### 4.2 打包

先按第 5 节确定保存位置 `<保存位置>`，再执行：

```bash
python3 "<本 Skill 目录>/scripts/chatpack_pack.py" --input input.json --out <保存位置>
```

（Windows 本地没有 `python3` 时改用 `py -3` 或 `python`。）

- 只生成 `<输出目录>/<标题>_<日期>/` 文件夹（`conversation.md`、`manifest.json`、`artifacts/`），不生成同名压缩包；脚本最后一行打印文件夹的绝对路径。
- 默认会把正文里的密钥/Token → `[REDACTED]`、本地路径 → `[PATH]`、邮箱 → `[EMAIL]`、手机号 → `[PHONE]`，分类次数记在 `manifest.json` 的 `redactions`；只有用户明确要求保留原文时才加 `--no-redact`。交付时如果有脱敏，把 `secrets` / `paths` / `emails` / `phones` 相加后提醒用户「已脱敏 N 处敏感信息，产物文件未脱敏」。
- 用户上传的图片若 4.1 已找回（`mapped` > 0），把摘要里的 `artifacts` 逐个用 `--artifact` 传入；仍没找回的（`missing` > 0）交付时提醒「有 N 张图片未导出」。
- 多选多个会话：每个会话各写一份 input.json、各跑一次。
- 用户要带产物：把对话产物（docx / xlsx / pptx / pdf / 图片 / zip 等交付物）用 `--artifact <路径>` 逐个传入（也接受目录）：

```bash
python3 "<本 Skill 目录>/scripts/chatpack_pack.py" --input input.json --out <输出目录> \
  --artifact "./查新报告.docx" --artifact "./查新截图/"
```

  - 产物只从这三处找（会话记录接口只返回文字，没有产物清单）：① 本会话里已生成/交付过的文件路径；② 会话工作目录 `/home/user/Doubao/chats/<conversation_id>/`（确实存在时）；③ 用户明确指定的路径。不要为了找产物去遍历无关目录。
  - 传入前跳过 `.tmp-tool-results/`、隐藏文件、脚本和 xml 等中间文件。
  - 找不到产物就如实告诉用户「未找到产物，已只导出对话」，不要编。
- 同名文件已存在时加 `--force` 覆盖。

## 5. 选择保存位置与交付

**打包前先确定 `--out`，按下面顺序判断，禁止跳过：**

1. **用户已经明确给出目录或路径**（如「保存到 `D:\导出`」）：直接用它，不用弹窗。
2. **在本地电脑（Windows 桌面客户端 / 本机环境）**：必须先弹「选择对话包的保存位置」对话框，等用户选完再打包：

```powershell
powershell -NoProfile -STA -ExecutionPolicy Bypass -File "<本 Skill 目录>/scripts/pick_folder.ps1"
```

   - 退出码 0 且打印了文件夹路径 → 把该路径作为 `--out`，然后才执行第 4 节打包，文件夹写在那里，最后告诉用户实际保存路径。
   - 退出码 1（用户点了取消）→ **停止打包**，告诉用户「已取消，未生成文件」，可询问要不要重新选位置；不要改到别的目录继续写。
   - 弹窗报错或打不开（非交互、无桌面会话等）→ 按第 3 种情况用文件卡片交付，并如实说明弹窗不可用。
3. **不在本地电脑，或弹窗不可用**：把对话文件夹生成到临时/会话目录，再用文件交付工具（`present_files`）交付其中的 `conversation.md`、`manifest.json` 与 `artifacts/` 文件，并如实说明无法直接写入用户本地目录。不要为了云端交付再额外生成 zip。

**禁止**：用户没给路径、也没弹窗选择时，自行把 `--out` 设成当前工作目录 / 项目目录（如 `D:\work\project`）就直接写文件并声称「已保存到本地」。这种情况必须走第 2 种情况先弹窗，或走第 3 种情况只交付文件卡片、不声称已保存到用户本地路径。

## 执行边界

- 缺少必需文件或路径不存在时，告知用户并请其补充。不扫描 `~/Downloads`、`~/Desktop` 等目录，不跨设备查找。
- 缺少必需参数（如要导哪个会话）时先问用户，不按定位或历史信息猜测。
- 连接器或 MCP 未授权、缺凭据时，引导用户授权或配置。不改用本机命令行，不误报“工具未上线”。