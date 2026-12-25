/**
 * 从 DSH `sessionQuery.readSession()` 返回的快照里提取完整可读对话。
 *
 * 规则（对照 DSH 0.3.x 的 session 事件结构）：
 *  - 只收 surfaceOp 为空或 'append' 的 user/message、assistant/message；
 *    replacement（上下文压缩产生的影子消息）跳过。
 *  - user/message 只认 source.kind === 'user'（人类输入），插件注入跳过。
 *  - 只取 text 块；图片块给用户消息补 `[图片]` 占位，其余（reasoning / tool-call /
 *    tool-result）不进入可读正文。
 *  - 轮次状态取 turn/end 的 reason.kind；不是 completed 的轮次在标题里标注。
 *  - 顺带从 assistant 的 tool-call 块里收集可能的交付文件路径（供产物打包）。
 */
import { toIso } from "./util.js";

const TEXT_TYPES = new Set(["text"]);
const IMAGE_TYPES = new Set(["image", "image_url", "input_image"]);
const ARTIFACT_TOOL = /(^|[_-])(present|deliver|artifact|artifacts)([_-]?files?)?($|[_-])|present_files|交付|产物/i;

function isRecord(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function blocksOf(payload) {
  if (Array.isArray(payload)) return payload;
  if (isRecord(payload)) {
    if (Array.isArray(payload.content)) return payload.content;
    if (isRecord(payload.message) && Array.isArray(payload.message.content)) return payload.message.content;
  }
  return [];
}

/** 取消息的可读文本与用户图片附件引用；用户消息遇到图片块时补 `[图片]`。 */
function visibleContent(blocks, { user = false } = {}) {
  const parts = [];
  const images = [];
  for (const block of blocks) {
    if (typeof block === "string") {
      if (block.trim()) parts.push(block);
      continue;
    }
    if (!isRecord(block)) continue;
    if (TEXT_TYPES.has(block.type)) {
      const text = block.text ?? block.content;
      if (typeof text === "string" && text.trim()) parts.push(text);
    } else if (IMAGE_TYPES.has(block.type)) {
      if (user) {
        images.push(isRecord(block.attachment) ? block.attachment : null);
        parts.push("[图片]");
      }
    }
  }
  return { text: parts.join("\n\n"), images };
}

function looksLikePath(value) {
  if (typeof value !== "string") return false;
  const text = value.trim();
  if (text.length < 2 || text.length > 2048) return false;
  if (text.startsWith("file://")) return true;
  if (/^[A-Za-z]:[\\/]/.test(text)) return true;
  if (text.startsWith("~/")) return true;
  if (/^\/(?:home|Users|tmp|mnt|var|opt|root)\//.test(text)) return true;
  return false;
}

function walkStrings(value, out, depth = 0) {
  if (depth > 6 || out.length >= 40) return;
  if (typeof value === "string") {
    if (looksLikePath(value)) out.push(value.trim());
    return;
  }
  if (Array.isArray(value)) {
    for (const item of value) walkStrings(item, out, depth + 1);
    return;
  }
  if (isRecord(value)) {
    for (const item of Object.values(value)) walkStrings(item, out, depth + 1);
  }
}

function toolCallName(block) {
  return String(block.name ?? block.toolName ?? block.tool ?? block.call?.name ?? "");
}

function toolCallInput(block) {
  return block.input ?? block.arguments ?? block.args ?? block.call?.input ?? block.call?.arguments ?? null;
}

/**
 * @param {{session?: object, events?: object[]}} snapshot
 * @returns {{title: string, conversation_id: string, created_at: string, updated_at: string,
 *            turns: object[], artifactCandidates: string[],
 *            userImages: Array<{turnIndex: number, messageIndex: number, images: Array<object|null>}>}}
 */
export function extractConversation(snapshot, { offsetMinutes } = {}) {
  const offset = offsetMinutes ?? 8 * 60;
  const header = isRecord(snapshot?.session) ? snapshot.session : {};
  const events = Array.isArray(snapshot?.events) ? snapshot.events : [];
  const turns = [];
  const artifactCandidates = [];
  const userImages = [];
  let title = "";
  let current = null;
  let firstMs = null;
  let lastMs = null;

  const timeOf = (value) => {
    if (typeof value === "number" && Number.isFinite(value)) {
      if (firstMs === null || value < firstMs) firstMs = value;
      if (lastMs === null || value > lastMs) lastMs = value;
    }
    return toIso(value, offset);
  };

  const ensureTurn = (seq, startedAt) => {
    if (current !== null) return current;
    current = { sequence: seq ?? turns.length + 1, status: "completed", started_at: startedAt || "", messages: [] };
    turns.push(current);
    return current;
  };

  for (const event of events) {
    if (!isRecord(event)) continue;
    const type = event.type;
    const when = timeOf(event.time ?? event.timestamp);

    if (type === "session/title") {
      const candidate = event.data?.title;
      if (typeof candidate === "string" && candidate.trim()) title = candidate.trim();
      continue;
    }

    if (type === "turn/start") {
      if (current === null) {
        const seq = event.data?.turn ?? turns.length + 1;
        current = { sequence: seq, status: "completed", started_at: when, messages: [] };
        turns.push(current);
      }
      continue;
    }

    if (type === "turn/end") {
      if (current !== null) {
        const kind = event.data?.reason?.kind ?? event.data?.reason ?? "";
        const status = typeof kind === "string" && kind.trim() ? kind.trim() : "completed";
        current.status = status;
      }
      current = null;
      continue;
    }

    if (event.surfaceOp !== undefined && event.surfaceOp !== "append") continue;

    if (type === "user/message") {
      const sourceKind = event.data?.source?.kind;
      if (sourceKind !== "user") continue;
      const { text, images } = visibleContent(blocksOf(event.data), { user: true });
      if (!text.trim()) continue;
      if (current === null) {
        current = { sequence: turns.length + 1, status: "completed", started_at: when, messages: [] };
        turns.push(current);
      }
      const messageIndex = current.messages.length;
      current.messages.push({ role: "user", created_at: when, text, truncated: false });
      if (images.some(Boolean)) {
        userImages.push({ turnIndex: turns.length - 1, messageIndex, images });
      }
      continue;
    }

    if (type === "assistant/message") {
      const blocks = blocksOf(event.data?.message ?? event.data);
      const text = visibleContent(blocks, { user: false }).text;
      if (!text.trim()) continue;
      const turn = ensureTurn(event.data?.turn, when);
      turn.messages.push({ role: "assistant", created_at: when, text, truncated: false });
      for (const block of blocks) {
        if (!isRecord(block) || block.type !== "tool-call") continue;
        if (!ARTIFACT_TOOL.test(toolCallName(block))) continue;
        walkStrings(toolCallInput(block), artifactCandidates);
      }
    }
  }

  const created = toIso(header.createdAt ?? firstMs ?? "", offset);
  const updated = toIso(header.updatedAt ?? lastMs ?? "", offset);

  return {
    title: title || (typeof header.title === "string" ? header.title : ""),
    conversation_id: String(header.id ?? header.sessionId ?? ""),
    created_at: created,
    updated_at: updated,
    turns,
    artifactCandidates,
    userImages,
  };
}