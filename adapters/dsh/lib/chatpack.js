/** ChatPack 组装：提取对话 → conversation.md → manifest.json → artifacts。 */
import { readFile } from "node:fs/promises";
import { parse as parsePath } from "node:path";
import { collectArtifacts, MAX_FILE_BYTES, MAX_TOTAL_BYTES } from "./artifacts.js";
import { extractConversation } from "./extract.js";
import { imageExtension, replaceImagePlaceholders, resolveAttachmentPath } from "./images.js";
import { renderMarkdown } from "./markdown.js";
import { redactDocument } from "./redact.js";
import {
  IN_SCHEMA,
  MANIFEST_SCHEMA,
  humanSize,
  isoNow,
  safeName,
  sha256,
  today,
  tzOffsetMinutes,
} from "./util.js";

export const SOURCE = "dsh";
export const SOURCE_NAME = "DeepSeek Harness";

function uniqueName(used, original) {
  if (!used.has(original)) {
    used.add(original);
    return original;
  }
  const { name, ext } = parsePath(original);
  let idx = 2;
  let candidate = `${name}-${idx}${ext}`;
  while (used.has(candidate)) {
    idx += 1;
    candidate = `${name}-${idx}${ext}`;
  }
  used.add(candidate);
  return candidate;
}

/** 根据 readSession 快照生成 chatpack.conversation.v1 文档与待打包产物路径。 */
export function buildConversationDoc(snapshot, { offsetMinutes = tzOffsetMinutes(), sessionId = "" } = {}) {
  const extracted = extractConversation(snapshot, { offsetMinutes });
  const doc = {
    schema: IN_SCHEMA,
    source: SOURCE,
    source_name: SOURCE_NAME,
    conversation_id: extracted.conversation_id || sessionId,
    title: extracted.title || "未命名对话",
    created_at: extracted.created_at || "",
    updated_at: extracted.updated_at || "",
    turns: extracted.turns,
  };
  return { doc, artifactCandidates: extracted.artifactCandidates, userImages: extracted.userImages || [] };
}

/**
 * @param {{session?: object, events?: object[]}} snapshot
 * @param {{now?: Date, offsetMinutes?: number, extraArtifacts?: string[], sessionId?: string}} [options]
 */
export async function buildChatPack(snapshot, options = {}) {
  const offsetMinutes = options.offsetMinutes ?? tzOffsetMinutes();
  const now = options.now instanceof Date ? options.now : new Date();
  const sessionId = options.sessionId || String(snapshot?.session?.id ?? "");
  const { doc, artifactCandidates, userImages } = buildConversationDoc(snapshot, { offsetMinutes, sessionId });

  const { files, skipped } = collectArtifacts([...artifactCandidates, ...(options.extraArtifacts || [])]);
  const usedNames = new Set();
  const artifacts = [];
  let totalBytes = 0;
  for (const file of files) {
    let data;
    try {
      data = await readFile(file.path);
    } catch {
      skipped.push({ name: file.name, reason: "读取失败，未打包" });
      continue;
    }
    const name = uniqueName(usedNames, file.name);
    artifacts.push({
      path: `artifacts/${name}`,
      name,
      source: file.path,
      data,
      size: data.length,
      size_h: humanSize(data.length),
      sha256: sha256(data),
    });
    totalBytes += data.length;
  }

  // 用户上传的截图：DSH 在 content block 里保存 attachment 引用，从本地附件库读出来后放进 artifacts/
  for (const group of userImages) {
    const message = doc.turns?.[group.turnIndex]?.messages?.[group.messageIndex];
    if (!message) continue;
    const names = [];
    for (let k = 0; k < group.images.length; k += 1) {
      const ref = group.images[k];
      if (!ref) {
        names.push(null);
        continue;
      }
      let imagePath = null;
      try {
        imagePath = typeof options.resolveImage === "function"
          ? options.resolveImage(ref)
          : resolveAttachmentPath(ref, { dshHome: options.dshHome });
      } catch {
        imagePath = null;
      }
      if (!imagePath) {
        names.push(null);
        continue;
      }
      let data;
      try {
        data = await readFile(imagePath);
      } catch {
        names.push(null);
        continue;
      }
      const ext = imageExtension(ref, imagePath);
      const name = uniqueName(usedNames, `第${group.turnIndex + 1}轮_截图${k + 1}${ext}`);
      if (data.length > MAX_FILE_BYTES) {
        skipped.push({ name, reason: "单个文件超过 50 MB，未打包" });
        names.push(null);
        continue;
      }
      if (totalBytes + data.length > MAX_TOTAL_BYTES) {
        skipped.push({ name, reason: "产物总大小超过 100 MB，未打包" });
        names.push(null);
        continue;
      }
      if (artifacts.length >= 30) {
        skipped.push({ name, reason: "产物数量超过 30 个，其余未打包" });
        names.push(null);
        continue;
      }
      artifacts.push({
        path: `artifacts/${name}`,
        name,
        source: imagePath,
        data,
        size: data.length,
        size_h: humanSize(data.length),
        sha256: sha256(data),
      });
      totalBytes += data.length;
      names.push(name);
    }
    if (names.some(Boolean)) {
      message.text = replaceImagePlaceholders(message.text, names);
    }
  }

  const exportedAt = isoNow(offsetMinutes, now);
  const pkgName = `${safeName(doc.title)}_${today(offsetMinutes, now)}`;
  const redactEnabled = options.redact !== false;
  let renderDoc = doc;
  let redactionCounts = { secrets: 0, paths: 0, emails: 0, phones: 0 };
  if (redactEnabled) {
    const redacted = redactDocument(doc);
    renderDoc = redacted.doc;
    redactionCounts = redacted.counts;
  }
  const md = renderMarkdown(renderDoc, exportedAt, artifacts, offsetMinutes);
  const mdBuf = Buffer.from(md, "utf8");

  const filesMeta = [{ path: "conversation.md", size: mdBuf.length, sha256: sha256(mdBuf) }];
  for (const art of artifacts) filesMeta.push({ path: art.path, size: art.size, sha256: art.sha256 });

  const turns = doc.turns || [];
  const manifest = {
    schema: MANIFEST_SCHEMA,
    generated_at: exportedAt,
    conversation: {
      source: doc.source,
      source_name: doc.source_name,
      conversation_id: doc.conversation_id || "",
      title: doc.title || "",
      created_at: doc.created_at || "",
      updated_at: doc.updated_at || "",
    },
    counts: {
      turns: turns.length,
      messages: turns.reduce((sum, t) => sum + ((t.messages || []).length), 0),
      artifacts: artifacts.length,
    },
    redactions: {
      enabled: redactEnabled,
      ...redactionCounts,
    },
    files: filesMeta,
  };
  const manifestBuf = Buffer.from(`${JSON.stringify(manifest, null, 2)}\n`, "utf8");

  const entries = [
    { name: `${pkgName}/conversation.md`, data: mdBuf, mtime: now },
    { name: `${pkgName}/manifest.json`, data: manifestBuf, mtime: now },
    ...artifacts.map((art) => ({ name: `${pkgName}/${art.path}`, data: art.data, mtime: now })),
  ];

  return {
    entries,
    dirName: pkgName,
    title: doc.title,
    manifest,
    counts: manifest.counts,
    skippedArtifacts: skipped,
  };
}