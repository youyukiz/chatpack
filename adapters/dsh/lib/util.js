/** 公共小工具：时区 / 时间格式 / 文件名清洗 / 围栏补齐（与 core/chatpack_pack.py 保持一致）。 */
import { createHash } from "node:crypto";

export const IN_SCHEMA = "chatpack.conversation.v1";
export const MANIFEST_SCHEMA = "chatpack.manifest.v1";

const INVALID_FS = /[\\/:*?"<>|\u0000-\u001f]+/g;

/** 解析 CHATPACK_TZ_OFFSET（+HH:MM，默认 +08:00）为偏移分钟数。 */
export function tzOffsetMinutes(env = process.env) {
  const raw = String(env.CHATPACK_TZ_OFFSET || "").trim() || "+08:00";
  const match = /^([+-])(\d{2}):?(\d{2})$/.exec(raw);
  if (!match) return 8 * 60;
  const minutes = Number(match[2]) * 60 + Number(match[3]);
  return match[1] === "+" ? minutes : -minutes;
}

export function tzLabel(minutes) {
  const sign = minutes >= 0 ? "+" : "-";
  const abs = Math.abs(minutes);
  return `${sign}${String(Math.floor(abs / 60)).padStart(2, "0")}:${String(abs % 60).padStart(2, "0")}`;
}

function shifted(value, offsetMinutes) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  return new Date(date.getTime() + offsetMinutes * 60_000);
}

/** 当前本地时间（按偏移）的 ISO 字符串，精确到秒，如 2026-12-25T17:20:00+08:00。 */
export function isoNow(offsetMinutes, date = new Date()) {
  const d = shifted(date, offsetMinutes);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`
    + `T${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}:${pad(d.getUTCSeconds())}${tzLabel(offsetMinutes)}`;
}

/** 今天（按偏移）的 YYYY-MM-DD。 */
export function today(offsetMinutes, date = new Date()) {
  return isoNow(offsetMinutes, date).slice(0, 10);
}

/** 把任意时间值格式化为 YYYY-MM-DD HH:mm（按偏移）；无法解析时原样返回。 */
export function fmtTime(value, offsetMinutes) {
  if (value === undefined || value === null || value === "") return "";
  const text = String(value).trim();
  const d = shifted(text, offsetMinutes);
  if (!d || Number.isNaN(d.getTime())) return text;
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())} `
    + `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`;
}

/** 把毫秒/秒时间戳或 ISO 字符串统一成带偏移的 ISO；空值返回 ""。 */
export function toIso(value, offsetMinutes) {
  if (value === undefined || value === null || value === "") return "";
  if (typeof value === "number" && Number.isFinite(value)) {
    const ms = value > 1e11 ? value : value * 1000;
    return isoNow(offsetMinutes, new Date(ms));
  }
  const text = String(value).trim();
  if (/^\d+$/.test(text)) return toIso(Number(text), offsetMinutes);
  const d = new Date(text);
  if (Number.isNaN(d.getTime())) return text;
  return isoNow(offsetMinutes, d);
}

/** YAML 安全字符串：JSON 双引号字符串即合法 YAML 标量。 */
export function yq(value) {
  return JSON.stringify(value === undefined || value === null ? "" : String(value));
}

export function safeName(title) {
  let name = String(title || "").trim().replace(INVALID_FS, "_");
  name = name.replace(/\s+/g, " ").replace(/^[ ._]+|[ ._]+$/g, "");
  name = name.slice(0, 60).replace(/[ ._]+$/g, "");
  return name || "conversation";
}

/** 消息里有未闭合的代码围栏时在末尾补一个，避免吞掉后面的结构。 */
export function closeFence(text) {
  const fences = String(text).split(/\r?\n/).filter((line) => line.trimStart().startsWith("```")).length;
  if (fences % 2 === 1) return `${String(text).replace(/\n+$/, "")}\n\`\`\``;
  return text;
}

export function humanSize(n) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(1)} KB`;
  if (n < 1024 ** 3) return `${(n / 1024 ** 2).toFixed(1)} MB`;
  return `${(n / 1024 ** 3).toFixed(1)} GB`;
}

export function sha256(buffer) {
  return createHash("sha256").update(buffer).digest("hex");
}