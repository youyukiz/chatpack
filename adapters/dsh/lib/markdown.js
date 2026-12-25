/** 把 chatpack.conversation.v1 文档渲染成 Agent 友好的 conversation.md（与 core/chatpack_pack.py 一致）。 */
import { closeFence, fmtTime, yq } from "./util.js";

/** 与 Python message_text 对齐：字符串或 [{type:'text',text}] 列表。 */
export function messageText(message) {
  let text = message?.text;
  if (text === undefined || text === null) text = message?.content;
  if (Array.isArray(text)) {
    const parts = [];
    for (const seg of text) {
      if (typeof seg === "string") parts.push(seg);
      else if (seg && typeof seg === "object" && seg.type === "text") parts.push(String(seg.text ?? ""));
      else if (seg && typeof seg === "object") parts.push(`[${seg.type || "内容"}]`);
    }
    text = parts.filter(Boolean).join("\n");
  }
  return closeFence(text === undefined || text === null ? "" : String(text));
}

export function renderMarkdown(doc, exportedAt, artifacts, offsetMinutes = 8 * 60) {
  const title = String(doc.title || "").trim() || "未命名对话";
  const source = String(doc.source || "unknown");
  const sourceName = String(doc.source_name || source);
  const turns = Array.isArray(doc.turns) ? doc.turns : [];
  const total = turns.reduce((sum, turn) => sum + ((turn.messages || []).length), 0);

  const lines = ["---"];
  lines.push(`title: ${yq(title)}`);
  lines.push(`source: ${yq(source)}`);
  lines.push(`source_name: ${yq(sourceName)}`);
  lines.push(`conversation_id: ${yq(doc.conversation_id || "")}`);
  lines.push(`created_at: ${yq(doc.created_at || "")}`);
  lines.push(`updated_at: ${yq(doc.updated_at || "")}`);
  lines.push(`exported_at: ${yq(exportedAt)}`);
  lines.push(`turns: ${turns.length}`);
  lines.push(`messages: ${total}`);
  lines.push("---");
  lines.push("");
  lines.push(`# ${title}`);
  lines.push("");
  lines.push(`- 来源：${sourceName}`);
  if (doc.conversation_id) lines.push(`- 会话 ID：\`${doc.conversation_id}\``);
  const start = fmtTime(doc.created_at, offsetMinutes);
  const end = fmtTime(doc.updated_at, offsetMinutes);
  if (start && end && start !== end) lines.push(`- 时间：${start} — ${end}`);
  else if (start) lines.push(`- 时间：${start}`);
  lines.push(`- 轮数：${turns.length} 轮 / ${total} 条消息`);
  lines.push("");

  turns.forEach((turn, index) => {
    const status = String(turn.status || "completed");
    const suffix = status === "completed" ? "" : `（${status}）`;
    lines.push("---");
    lines.push("");
    // 展示编号按导出顺序 1..N 连续排列；源数据的 sequence 可能跳号，不直接当标题。
    lines.push(`## 第 ${index + 1} 轮${suffix}`);
    const started = fmtTime(turn.started_at, offsetMinutes);
    if (started) {
      lines.push("");
      lines.push(`*${started}*`);
    }
    lines.push("");
    for (const message of turn.messages || []) {
      const role = String(message.role || "unknown");
      const roleLabel = role === "user" ? "用户" : role === "assistant" ? "助手" : role;
      const when = fmtTime(message.created_at, offsetMinutes);
      let head = `### ${roleLabel}`;
      if (when) head += ` · ${when}`;
      lines.push(head);
      lines.push("");
      const body = messageText(message);
      lines.push(body.trim() ? body : "（空）");
      lines.push("");
      if (message.truncated) {
        lines.push("> ⚠️ 该消息被服务端截断");
        lines.push("");
      }
    }
  });

  if (Array.isArray(artifacts) && artifacts.length > 0) {
    lines.push("---");
    lines.push("");
    lines.push("## 产物");
    lines.push("");
    for (const art of artifacts) lines.push(`- \`${art.path}\`（${art.size_h}）`);
    lines.push("");
  }

  return `${lines.join("\n").replace(/\n+$/, "")}\n`;
}