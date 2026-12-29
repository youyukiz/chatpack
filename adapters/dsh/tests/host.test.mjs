import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { Readable } from "node:stream";
import test from "node:test";

import { buildChatPack } from "../lib/chatpack.js";
import { extractConversation } from "../lib/extract.js";
import { renderMarkdown } from "../lib/markdown.js";
import { today } from "../lib/util.js";
import { apply, isTrustedRequest } from "../host.js";

const OFFSET = 8 * 60;

function entriesOf(result) {
  return new Map(result.entries.map((entry) => [entry.name, { data: entry.data }]));
}

function makeResponse() {
  const chunks = [];
  return {
    statusCode: 0,
    headers: {},
    body: Buffer.alloc(0),
    text: "",
    setHeader(key, value) { this.headers[key.toLowerCase()] = value; },
    end(data) {
      if (data !== undefined && data !== null) {
        chunks.push(Buffer.isBuffer(data) ? data : Buffer.from(String(data)));
      }
      this.body = Buffer.concat(chunks);
      this.text = this.body.toString("utf8");
    },
  };
}

function makeRequest(payload, headers = {}) {
  const request = Readable.from([Buffer.from(JSON.stringify(payload ?? {}))]);
  request.method = "POST";
  request.headers = { host: "127.0.0.1:39099", "content-type": "application/json", ...headers };
  return request;
}

async function invoke(handler, payload, headers) {
  const response = makeResponse();
  await handler(makeRequest(payload, headers), response);
  return response;
}

function createHost({ snapshot = null, picker = undefined } = {}) {
  const handlers = new Map();
  const ctx = {
    logger: { warn() {}, info() {} },
    get(name) {
      if (name === "directoryPicker") return picker;
      return undefined;
    },
    sessionQuery: {
      readSession: async (sessionId) => {
        if (!snapshot) throw new Error(`no session ${sessionId}`);
        return snapshot;
      },
    },
    webServer: {
      register({ path, handler }) {
        handlers.set(path, handler);
        return () => {};
      },
    },
    effect(fn) { return fn(); },
  };
  apply(ctx);
  return handlers;
}

function sampleSnapshot(artifactPath) {
  return {
    session: { id: "sess-001", createdAt: 1796107770000 },
    events: [
      { type: "session/title", seq: 1, time: 1796107770000, data: { title: "开题/报告 讨论" } },
      { type: "turn/start", seq: 2, time: 1796107771000, data: { turn: 1 } },
      {
        type: "user/message", seq: 3, time: 1796107772000, surfaceOp: "append",
        data: { source: { kind: "user" }, content: [{ type: "text", text: "帮我查一下这个方向" }, { type: "image", source: "x" }] },
      },
      {
        type: "user/message", seq: 4, time: 1796107772500, surfaceOp: "append",
        data: { source: { kind: "plugin" }, content: [{ type: "text", text: "插件注入的提示词" }] },
      },
      {
        type: "assistant/message", seq: 5, time: 1796107773000, surfaceOp: "append",
        data: {
          message: {
            content: [
              { type: "reasoning", text: "内部思考" },
              { type: "text", text: "好的，这是报告初稿。" },
              { type: "tool-call", name: "present_files", input: { paths: [artifactPath] } },
            ],
          },
        },
      },
      {
        type: "assistant/message", seq: 6, time: 1796107773500, surfaceOp: "replacement",
        data: { message: { content: [{ type: "text", text: "压缩后的影子回复" }] } },
      },
      { type: "turn/end", seq: 7, time: 1796107774000, data: { reason: { kind: "completed" } } },
      { type: "turn/start", seq: 8, time: 1796107780000, data: { turn: 2 } },
      {
        type: "user/message", seq: 9, time: 1796107781000, surfaceOp: "append",
        data: { source: { kind: "user" }, content: [{ type: "image", source: "y" }] },
      },
      {
        type: "assistant/message", seq: 10, time: 1796107782000, surfaceOp: "append",
        data: { message: { content: [{ type: "reasoning", text: "only-thinking" }] } },
      },
      { type: "turn/end", seq: 11, time: 1796107783000, data: { reason: { kind: "interrupted" } } },
    ],
  };
}

test("extractConversation 只收人类消息、保留状态与图片占位", () => {
  const snapshot = sampleSnapshot("/tmp/does-not-matter.docx");
  const result = extractConversation(snapshot, { offsetMinutes: OFFSET });
  assert.equal(result.title, "开题/报告 讨论");
  assert.equal(result.turns.length, 2);
  assert.equal(result.turns[0].status, "completed");
  assert.equal(result.turns[1].status, "interrupted");
  assert.deepEqual(result.turns[0].messages.map((m) => m.role), ["user", "assistant"]);
  assert.match(result.turns[0].messages[0].text, /帮我查一下这个方向/);
  assert.match(result.turns[0].messages[0].text, /\[图片\]/);
  assert.equal(result.turns[0].messages[1].text, "好的，这是报告初稿。");
  assert.match(result.turns[1].messages[0].text, /\[图片\]/);
  assert.equal(result.turns[1].messages.length, 1);
  assert.ok(result.artifactCandidates.includes("/tmp/does-not-matter.docx"));
  assert.ok(!JSON.stringify(result).includes("插件注入的提示词"));
  assert.ok(!JSON.stringify(result).includes("压缩后的影子回复"));
});

test("buildChatPack 生成对话包条目（Markdown + manifest + 产物）", async () => {
  const dir = mkdtempSync(join(tmpdir(), "chatpack-dsh-"));
  try {
    const artifact = join(dir, "查新报告.docx");
    writeFileSync(artifact, "docx-demo");
    const snapshot = sampleSnapshot(artifact);
    const result = await buildChatPack(snapshot, {
      sessionId: "sess-001",
      offsetMinutes: OFFSET,
      now: new Date("2026-12-25T09:00:00Z"),
    });
    assert.equal(result.dirName, "开题_报告 讨论_2026-12-25");
    assert.equal("buffer" in result, false);
    assert.equal("filename" in result, false);
    assert.deepEqual(result.counts, { turns: 2, messages: 3, artifacts: 1 });
    assert.equal(result.skippedArtifacts.length, 0);

    const entries = entriesOf(result);
    const names = [...entries.keys()].sort();
    assert.deepEqual(names, [
      "开题_报告 讨论_2026-12-25/artifacts/查新报告.docx",
      "开题_报告 讨论_2026-12-25/conversation.md",
      "开题_报告 讨论_2026-12-25/manifest.json",
    ]);
    const md = entries.get("开题_报告 讨论_2026-12-25/conversation.md").data.toString("utf8");
    assert.match(md, /^---\ntitle: "开题\/报告 讨论"/);
    assert.match(md, /source: "dsh"/);
    assert.match(md, /## 第 1 轮\n/);
    assert.match(md, /## 第 2 轮（interrupted）/);
    assert.match(md, /### 用户 · \d{4}-\d{2}-\d{2} \d{2}:\d{2}/);
    assert.match(md, /## 产物\n\n- `artifacts\/查新报告.docx`（9 B）/);
    assert.ok(!md.includes("内部思考"));

    const manifest = JSON.parse(entries.get("开题_报告 讨论_2026-12-25/manifest.json").data.toString("utf8"));
    assert.equal(manifest.schema, "chatpack.manifest.v1");
    assert.equal(manifest.conversation.source_name, "DeepSeek Harness");
    assert.equal(manifest.counts.artifacts, 1);
    assert.deepEqual(manifest.redactions, { enabled: true, secrets: 0, paths: 0, emails: 0, phones: 0 });
    assert.equal(manifest.files.length, 2);
    const rawMd = readFileSync(artifact, "utf8");
    assert.equal(rawMd, "docx-demo");
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("buildChatPack 把用户上传的图片附件放进 artifacts 并回填正文链接", async () => {
  const dir = mkdtempSync(join(tmpdir(), "chatpack-dsh-img-"));
  try {
    const imageBytes = Buffer.from("fakepng-bytes-for-chatpack");
    const sha = createHash("sha256").update(imageBytes).digest("hex");
    const objectDir = join(dir, "attachments", "v1", "objects", sha.slice(0, 2));
    mkdirSync(objectDir, { recursive: true });
    writeFileSync(join(objectDir, sha), imageBytes);

    const snapshot = {
      session: { id: "sess-img", createdAt: 1796107770000 },
      events: [
        { type: "turn/start", seq: 1, time: 1796107771000, data: { turn: 1 } },
        {
          type: "user/message", seq: 2, time: 1796107772000, surfaceOp: "append",
          data: {
            source: { kind: "user" },
            content: [
              { type: "text", text: "看这张截图" },
              {
                type: "image",
                attachment: {
                  attachmentId: `sha256:${sha}`,
                  mediaType: "image/png",
                  bytes: imageBytes.length,
                  width: 1,
                  height: 1,
                },
              },
            ],
          },
        },
        {
          type: "assistant/message", seq: 3, time: 1796107773000, surfaceOp: "append",
          data: { message: { content: [{ type: "text", text: "看到了。" }] } },
        },
        { type: "turn/end", seq: 4, time: 1796107774000, data: { reason: { kind: "completed" } } },
      ],
    };
    const result = await buildChatPack(snapshot, {
      sessionId: "sess-img",
      offsetMinutes: OFFSET,
      now: new Date("2026-12-25T09:00:00Z"),
      dshHome: dir,
    });
    assert.equal(result.counts.artifacts, 1);
    const entries = entriesOf(result);
    const mdEntry = [...entries.entries()].find(([name]) => name.endsWith("/conversation.md"));
    assert.ok(mdEntry);
    const md = mdEntry[1].data.toString("utf8");
    assert.match(md, /\[图片: artifacts\/第1轮_截图1\.png\]/);
    assert.match(md, /## 产物\n\n- `artifacts\/第1轮_截图1\.png`/);
    const imageEntry = [...entries.entries()].find(([name]) => name.endsWith("artifacts/第1轮_截图1.png"));
    assert.ok(imageEntry);
    assert.deepEqual(imageEntry[1].data, imageBytes);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("buildChatPack 跳过不存在的产物并记录原因", async () => {
  const result = await buildChatPack(sampleSnapshot("/tmp/definitely-missing-chatpack-file.pdf"), {
    sessionId: "sess-002",
    offsetMinutes: OFFSET,
    now: new Date("2026-12-25T09:00:00Z"),
  });
  assert.equal(result.counts.artifacts, 0);
  assert.equal(result.skippedArtifacts.length, 1);
  assert.equal(result.skippedArtifacts[0].reason, "文件已移动或不存在");
  const entries = entriesOf(result);
  const manifest = JSON.parse([...entries.entries()].find(([k]) => k.endsWith("manifest.json"))[1].data.toString("utf8"));
  assert.equal(manifest.counts.artifacts, 0);
});

test("renderMarkdown 展示编号按顺序连续排列（不跟随跳号的 sequence）", () => {
  const doc = {
    title: "跳号测试",
    turns: [
      { sequence: 1, status: "completed", messages: [{ role: "user", text: "一" }] },
      { sequence: 11, status: "completed", messages: [{ role: "user", text: "二" }] },
    ],
  };
  const md = renderMarkdown(doc, "2026-12-25T18:00:00+08:00", [], OFFSET);
  assert.match(md, /## 第 1 轮\n/);
  assert.match(md, /## 第 2 轮\n/);
  assert.ok(!md.includes("第 11 轮"));
});

test("buildChatPack 默认脱敏密钥并记录 manifest，可用 redact:false 关闭", async () => {
  const fakeKey = "sk-test1234567890abcdefghijklmnop";
  const snapshot = {
    session: { id: "sess-secret", createdAt: 1796107770000 },
    events: [
      { type: "turn/start", seq: 1, time: 1796107771000, data: { turn: 1 } },
      {
        type: "user/message", seq: 2, time: 1796107772000, surfaceOp: "append",
        data: { source: { kind: "user" }, content: [{ type: "text", text: `请帮我配置 ${fakeKey}` }] },
      },
      {
        type: "assistant/message", seq: 3, time: 1796107773000, surfaceOp: "append",
        data: { message: { content: [{ type: "text", text: `已写入 OPENAI_API_KEY = "${fakeKey}"` }] } },
      },
      { type: "turn/end", seq: 4, time: 1796107774000, data: { reason: { kind: "completed" } } },
    ],
  };
  const options = { sessionId: "sess-secret", offsetMinutes: OFFSET, now: new Date("2026-12-25T09:00:00Z") };

  const safe = await buildChatPack(snapshot, options);
  let entries = entriesOf(safe);
  let mdEntry = [...entries.entries()].find(([name]) => name.endsWith("/conversation.md"))[1];
  let md = mdEntry.data.toString("utf8");
  assert.ok(!md.includes(fakeKey));
  assert.match(md, /\[REDACTED\]/);
  let manifest = JSON.parse([...entries.entries()].find(([name]) => name.endsWith("/manifest.json"))[1].data.toString("utf8"));
  assert.deepEqual(manifest.redactions, { enabled: true, secrets: 2, paths: 0, emails: 0, phones: 0 });

  const raw = await buildChatPack(snapshot, { ...options, redact: false });
  entries = entriesOf(raw);
  mdEntry = [...entries.entries()].find(([name]) => name.endsWith("/conversation.md"))[1];
  md = mdEntry.data.toString("utf8");
  assert.ok(md.includes(fakeKey));
  manifest = JSON.parse([...entries.entries()].find(([name]) => name.endsWith("/manifest.json"))[1].data.toString("utf8"));
  assert.deepEqual(manifest.redactions, { enabled: false, secrets: 0, paths: 0, emails: 0, phones: 0 });
});

test("buildChatPack 默认脱敏本地路径、邮箱和手机号并分类计数", async () => {
  const snapshot = {
    session: { id: "sess-pii", createdAt: 1796107770000 },
    events: [
      { type: "turn/start", seq: 1, time: 1796107771000, data: { turn: 1 } },
      {
        type: "user/message", seq: 2, time: 1796107772000, surfaceOp: "append",
        data: {
          source: { kind: "user" },
          content: [{
            type: "text",
            text: "文件在 D:/work/project/报告.docx，共享 \\\\server\\share\\report.docx，联系 alice@example.com 或 13812345678，网址 https://example.com/home/page 保留",
          }],
        },
      },
      {
        type: "assistant/message", seq: 3, time: 1796107773000, surfaceOp: "append",
        data: { message: { content: [{ type: "text", text: "好的。" }] } },
      },
      { type: "turn/end", seq: 4, time: 1796107774000, data: { reason: { kind: "completed" } } },
    ],
  };
  const result = await buildChatPack(snapshot, {
    sessionId: "sess-pii",
    offsetMinutes: OFFSET,
    now: new Date("2026-12-25T09:00:00Z"),
  });
  const entries = entriesOf(result);
  const md = [...entries.entries()].find(([name]) => name.endsWith("/conversation.md"))[1].data.toString("utf8");
  assert.ok(!md.includes("D:/work/project/报告.docx"));
  assert.ok(!md.includes("server\\share\\report.docx"));
  assert.ok(!md.includes("alice@example.com"));
  assert.ok(!md.includes("13812345678"));
  assert.match(md, /\[PATH\]/);
  assert.match(md, /\[EMAIL\]/);
  assert.match(md, /\[PHONE\]/);
  assert.match(md, /https:\/\/example\.com\/home\/page/);
  assert.deepEqual(result.manifest.redactions, { enabled: true, secrets: 0, paths: 2, emails: 1, phones: 1 });
});

test("select-directory 调用 directoryPicker 原生选择框并处理取消/不可用", async () => {
  const dir = mkdtempSync(join(tmpdir(), "chatpack-dsh-pick-"));
  const prevHome = process.env.DSH_HOME;
  process.env.DSH_HOME = join(dir, "dsh-home");
  mkdirSync(process.env.DSH_HOME, { recursive: true });
  try {
    let picked = dir;
    const picker = { capability: () => ({ pick: async () => picked }) };
    const handlers = createHost({ picker });
    const path = "/dsh-chatpack/select-directory";

    let res = await invoke(handlers.get(path), {});
    assert.equal(res.statusCode, 200);
    assert.deepEqual(JSON.parse(res.text), { ok: true, canceled: false, path: dir });

    picked = null;
    res = await invoke(handlers.get(path), {});
    assert.equal(res.statusCode, 200);
    assert.deepEqual(JSON.parse(res.text), { ok: true, canceled: true, path: null });

    picked = join(process.env.DSH_HOME, "exports");
    mkdirSync(picked, { recursive: true });
    res = await invoke(handlers.get(path), {});
    assert.equal(res.statusCode, 400);
    assert.equal(JSON.parse(res.text).reason, "directory-not-allowed");

    const noPicker = createHost({});
    res = await invoke(noPicker.get(path), {});
    assert.equal(res.statusCode, 503);
    assert.equal(JSON.parse(res.text).reason, "picker-unavailable");
  } finally {
    if (prevHome === undefined) delete process.env.DSH_HOME;
    else process.env.DSH_HOME = prevHome;
    rmSync(dir, { recursive: true, force: true });
  }
});

test("export 带 directory 时只把文件夹写进所选目录，重名自动加后缀", async () => {
  const dir = mkdtempSync(join(tmpdir(), "chatpack-dsh-dir-"));
  try {
    const artifact = join(dir, "查新报告.docx");
    writeFileSync(artifact, "docx-demo");
    const out = join(dir, "exports");
    mkdirSync(out);
    const handlers = createHost({ snapshot: sampleSnapshot(artifact) });
    const path = "/dsh-chatpack/export";
    const dirName = `开题_报告 讨论_${today(OFFSET)}`;

    let res = await invoke(handlers.get(path), { sessionId: "sess-001", directory: out });
    assert.equal(res.statusCode, 200);
    const data = JSON.parse(res.text);
    assert.equal(data.ok, true);
    assert.equal(data.dir, join(out, dirName));
    assert.equal("zip" in data, false);
    assert.equal("filename" in data, false);
    assert.deepEqual(readdirSync(out), [dirName]);
    assert.equal(existsSync(join(data.dir, "conversation.md")), true);
    assert.equal(existsSync(join(data.dir, "manifest.json")), true);
    assert.equal(existsSync(join(data.dir, "artifacts", "查新报告.docx")), true);
    assert.equal(readFileSync(join(data.dir, "artifacts", "查新报告.docx"), "utf8"), "docx-demo");

    res = await invoke(handlers.get(path), { sessionId: "sess-001", directory: out });
    assert.equal(res.statusCode, 200);
    const second = JSON.parse(res.text);
    assert.equal(second.dir, join(out, `${dirName}_2`));
    assert.deepEqual(readdirSync(out).sort(), [dirName, `${dirName}_2`].sort());

    // 不带 directory 时不再走 zip 下载兜底，直接要求先选文件夹
    res = await invoke(handlers.get(path), { sessionId: "sess-001" });
    assert.equal(res.statusCode, 400);
    assert.equal(JSON.parse(res.text).reason, "invalid-directory");
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("export 拒绝相对路径或 DSH 数据目录内的导出位置", async () => {
  const dir = mkdtempSync(join(tmpdir(), "chatpack-dsh-deny-"));
  const prevHome = process.env.DSH_HOME;
  process.env.DSH_HOME = join(dir, "dsh-home");
  const inside = join(process.env.DSH_HOME, "exports");
  mkdirSync(inside, { recursive: true });
  try {
    const artifact = join(dir, "a.docx");
    writeFileSync(artifact, "x");
    const handlers = createHost({ snapshot: sampleSnapshot(artifact) });
    const path = "/dsh-chatpack/export";

    let res = await invoke(handlers.get(path), { sessionId: "sess-001", directory: "relative/exports" });
    assert.equal(res.statusCode, 400);
    assert.equal(JSON.parse(res.text).reason, "invalid-directory");

    res = await invoke(handlers.get(path), { sessionId: "sess-001", directory: inside });
    assert.equal(res.statusCode, 400);
    assert.equal(JSON.parse(res.text).reason, "directory-not-allowed");
  } finally {
    if (prevHome === undefined) delete process.env.DSH_HOME;
    else process.env.DSH_HOME = prevHome;
    rmSync(dir, { recursive: true, force: true });
  }
});

test("isTrustedRequest 防护跨站与非法 Host", () => {
  const req = (headers) => ({ headers });
  assert.equal(isTrustedRequest(req({ host: "127.0.0.1:39099" })), true);
  assert.equal(isTrustedRequest(req({ host: "127.0.0.1:39099", origin: "http://127.0.0.1:39099" })), true);
  assert.equal(isTrustedRequest(req({ host: "127.0.0.1:39099", origin: "https://evil.example" })), false);
  assert.equal(isTrustedRequest(req({ host: "127.0.0.1:39099", "sec-fetch-site": "cross-site" })), false);
  assert.equal(isTrustedRequest(req({ host: "evil.example" })), false);
  assert.equal(isTrustedRequest(req({ host: "myhost.local:8080" }), ["myhost.local"]), true);
  assert.equal(isTrustedRequest(req({})), true); // DSH 桌面端代理可能剥离 Host / Origin
  assert.equal(isTrustedRequest(req({ "sec-fetch-site": "cross-site" })), false);
});

test("client.js 通过 __ModuleLoader__ 注入会话菜单项", () => {
  const source = readFileSync(new URL("../client.js", import.meta.url), "utf8");
  assert.match(source, /\/dsh-chatpack\/select-directory/);
  assert.match(source, /directory: choice\.path/);
  let loaded = null;
  const fakeWindow = { __ModuleLoader__: { load: (definition) => { loaded = definition; } } };
  new Function("window", "navigator", source)(fakeWindow, { language: "zh-CN" });
  assert.ok(loaded, "应调用 window.__ModuleLoader__.load");
  assert.equal(loaded.id, "dsh-chatpack");
  const React = {
    createElement: (type, props, ...children) => ({ type, props, children }),
    useState: (value) => [value, () => {}],
    useCallback: (fn) => fn,
  };
  const plugin = loaded.factory((id) => {
    assert.equal(id, "react");
    return React;
  });
  assert.deepEqual(plugin.inject, ["slots"]);
  let injectedName = "";
  let registration = null;
  const ctx = {
    slots: {
      inject: (name, cb) => { injectedName = name; cb(); },
      register: (spec, component) => { registration = { spec, component }; return () => {}; },
    },
  };
  plugin.apply(ctx);
  assert.equal(injectedName, "sidebar.workspaces.session.menu.item");
  assert.equal(registration.spec.id, "chatpack-export");
  assert.equal(typeof registration.component, "function");
  const element = registration.component({ sessionId: "s1", useMenuOpenState: () => [false, () => {}] });
  assert.equal(typeof element.type, "function");
  assert.equal(element.props.sessionId, "s1");
});
