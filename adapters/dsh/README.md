# dsh-chatpack（DeepSeek Harness 适配器）

在 DSH 侧边栏会话「⋯」菜单里加一项 **「导出对话包（Markdown）」**：点击后先通过 DSH 自带的 `directoryPicker` 弹原生文件夹选择框，选好后宿主端直接在该文件夹写入 `<标题>_<日期>/` 文件夹（`conversation.md` + `manifest.json` + `artifacts/`）；同名自动加 `_2`、`_3` 后缀，不覆盖旧文件。导出只保留文件夹，不再额外生成同名 zip。

- 入口位置：侧边栏 → 会话行「⋯」菜单 → 导出对话包（Markdown）
- 保存方式：原生目录选择框（`POST /dsh-chatpack/select-directory` → `POST /dsh-chatpack/export` 带 `directory`，宿主端落盘）；当前 profile 没有目录选择服务时提示失败，不走 zip 下载兜底
- 数据只走本机回环：浏览器 → 宿主端路由 → `sessionQuery.readSession()`，不联网、不写 DSH 数据目录
- 后台日志：如遇失败看 DSH 日志里的 `[chatpack]` 前缀

## 安装

要求 DSH 0.3.x（`dsh` CLI 可用），Node.js ≥ 20。在本仓库根目录执行：

```bash
dsh plugin --profile desktop add ./adapters/dsh
```

- Web 版把 `desktop` 换成 `web`；不确定 profile 名就先 `dsh plugin --profile desktop list` 看已有插件。
- 也可以先 `npm pack` 得到 `dsh-chatpack-0.1.2.tgz`，再 `dsh plugin --profile desktop add ./dsh-chatpack-0.1.2.tgz`。
- 安装后重启 DSH 客户端，打开任意会话的「⋯」菜单即可看到入口。
- 卸载：`dsh plugin --profile desktop remove dsh-chatpack`。

> 本仓库发布包 `scripts/package_release.py` 会把 `adapters/dsh/` 打成 `dist/dsh-chatpack.zip`；解压后对解压目录执行 `dsh plugin --profile desktop add <目录>` 也可以。

## 导出规则

| 内容 | 规则 |
| --- | --- |
| 标题 | 最后一个 `session/title` 事件的 `data.title` |
| 时间 | `session.createdAt` / 事件时间（毫秒）→ 默认按 `+08:00` 展示，可用 `CHATPACK_TZ_OFFSET=+09:00` 覆盖 |
| 轮次 | `turn/start` 开轮，`turn/end` 的 `reason.kind` 写进轮次标题（非 `completed` 时括号标注，如 `## 第 2 轮（interrupted）`）；标题按导出顺序 1..N 连续编号 |
| 用户消息 | 只收 `source.kind === "user"` 且 `surfaceOp` 为 `append`（或空）的 `user/message`，插件注入跳过 |
| 助手消息 | `assistant/message` 的 `message.content` 中 `type === "text"` 的块；`reasoning` / `tool-call` / `tool-result` 跳过 |
| 图片 | 用户消息里的 `image` 块若带 `attachment` 引用，会从本地附件库（`$DSH_HOME/attachments/v1/objects/…`）复制到 `artifacts/第N轮_截图K.*`，正文改写为 `[图片: artifacts/…]`；附件缺失或没有引用时只保留 `[图片]` 占位 |
| 压缩影子消息 | `surfaceOp === "replacement"` 的事件跳过 |
| 产物 | 扫描助手消息里 `present_files` / `deliver` / `artifact` 类 tool-call 的入参路径，存在的文件打进 `artifacts/`（单文件 ≤ 50 MB，总计 ≤ 100 MB，最多 30 个）；不存在或超限的跳过，不阻塞对话导出 |
| 脱敏 | 默认把正文里的密钥/Token/私钥 → `[REDACTED]`、本地绝对路径 → `[PATH]`、邮箱 → `[EMAIL]`、手机号 → `[PHONE]`，分类次数记入 `manifest.redactions`；调用 `buildChatPack(..., { redact: false })` 可关闭；产物文件不脱敏 |

不同 DSH 版本的 `assistant/message` 结构可能有细微差异（`data.message.content` 或 `data.content` 两种都兼容）。如果产物没被自动收集，对话本身仍会正常导出。

## 包结构

```text
adapters/dsh/
├── package.json         # dsh.bundle.patch / dsh.client.inject / exports
├── cordis.patch.yml     # 把 dsh-chatpack 插入 profile 层栈
├── host.js              # 宿主端：注册 select-directory / export 两个回环路由（校验 Host/Origin）
├── client.js            # 浏览器端：__ModuleLoader__ 模块，注入会话菜单项与保存流程
├── lib/
│   ├── extract.js       # readSession 快照 → chatpack.conversation.v1
│   ├── markdown.js      # conversation.md 渲染（与 core/chatpack_pack.py 一致）
│   ├── redact.js        # 密钥/路径/邮箱/手机号脱敏（与 core/chatpack_pack.py 一致）
│   ├── images.js        # 用户截图附件解析与占位符回填
│   ├── artifacts.js     # 候选路径 → 可打包文件
│   ├── chatpack.js      # 组装对话包条目与 manifest
│   └── util.js          # 时间 / 文件名清洗 / sha256
└── tests/host.test.mjs  # node:test 单元测试
```

## 宿主端接口

| 路由 | 方法 | 用途 |
| --- | --- | --- |
| `/dsh-chatpack/select-directory` | POST | 调用 `ctx.get("directoryPicker").capability().pick(signal)` 弹原生目录选择框；返回 `{ ok, canceled, path }`。没有 picker 时 503 `picker-unavailable`，超时 504，取消返回 `canceled: true` |
| `/dsh-chatpack/export` | POST | `{ sessionId, directory }` 由宿主端把 `<标题>_<日期>/` 文件夹写进 `directory` 并返回 `{ ok, dir, counts }`。目标必须是已存在的绝对目录，且不能在 `DSH_HOME` 内部；同名自动加 `_2` 后缀；缺少 `directory` 返回 400 |

## 开发与测试

```bash
cd adapters/dsh
node --test tests/*.test.mjs
```

测试覆盖：事件提取规则（人类消息/注入/影子消息/图片占位/轮次状态）、ChatPack 条目结构与 Markdown 内容、缺失产物与用户截图、脱敏分类计数、目录选择与直接落盘（重名后缀/拒绝相对路径与 DSH 数据目录）、Host/Origin 防护、`client.js` 的菜单插槽注册。

## 已知限制

- 未在旧版 DSH（没有 `sidebar.workspaces.session.menu.item` 插槽或 `sessionQuery` 服务）上验证；若菜单项不出现，先确认 DSH 版本 ≥ 0.3.x。
- 产物自动收集依赖 tool-call 块结构；若你的 DSH 版本把工具入参放在别处，可能收集不到产物，但对话包仍可导出。
- 用户截图依赖 `image` 块里的 `attachment` 引用和本地附件对象仍存在；附件已被清理时正文只保留 `[图片]` 占位符，不阻断导出。
- 目录选择依赖 DSH 的 `directoryPicker` 服务（Desktop profile 自带）；没挂载该服务时会提示无法弹出文件夹选择框，不会卡住或改走 zip 下载。
- 宿主端直接落盘要求 `directory` 是已存在的绝对目录，且拒绝写入 `DSH_HOME` 内部；如果所选位置没有写权限，界面会显示错误，不会退回下载。