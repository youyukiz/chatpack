/**
 * 与 core/chatpack_pack.py 对齐的脱敏：
 * 密钥（[REDACTED]）、本地路径（[PATH]）、邮箱（[EMAIL]）、手机号（[PHONE]）。
 * 顺序：密钥 → 路径 → 邮箱 → 手机号；路径只匹配绝对路径/~ 路径，不碰普通 URL。
 */

const SECRET_ASSIGN_RE =
  /([A-Za-z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD)\s*[:=]\s*)(["']?)([^\s"']{8,})\2/gi;

const SECRET_PATTERNS = [
  [/-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----/g, "[REDACTED]"],
  [/\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b/g, "[REDACTED]"],
  [/\bsk-[A-Za-z0-9_-]{16,}\b/g, "[REDACTED]"],
  [/\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}\b/g, "[REDACTED]"],
  [/\bgh[pousr]_[A-Za-z0-9]{30,}\b/g, "[REDACTED]"],
  [/\bgithub_pat_[A-Za-z0-9_]{20,}\b/g, "[REDACTED]"],
  [/\bAKIA[0-9A-Z]{16}\b/g, "[REDACTED]"],
  [/\bAIza[0-9A-Za-z_-]{35}\b/g, "[REDACTED]"],
  [/\bxox[baprs]-[A-Za-z0-9-]{10,}\b/g, "[REDACTED]"],
  [/\bhf_[A-Za-z0-9]{20,}\b/g, "[REDACTED]"],
  [/\bBearer\s+[A-Za-z0-9._~+/=-]{16,}/gi, "Bearer [REDACTED]"],
];

const PATH_TRIM = new Set([".", ",", ";", ":", "!", "?", ")", "]", "}", "，", "。", "；", "：", "！", "？", "）", "】", "》", "”", "’"]);
const WIN_PATH_RE = /(?<![A-Za-z0-9_])[A-Za-z]:[\\/][^\s"'<>|]+/g;
const UNC_PATH_RE = /(?<![A-Za-z0-9_])\\\\[A-Za-z0-9._$-]+\\[^\s"'<>|]+/g;
const UNIX_PATH_RE =
  /(?<![A-Za-z0-9_.:/-])\/(?:home|Users|root|tmp|var|opt|mnt|private|etc|usr|srv|Volumes|workspace|data)(?:\/[^\s"'<>|]+)+/g;
const HOME_PATH_RE = /(?<![A-Za-z0-9_.:/-])~[\\/][^\s"'<>|]+/g;
const EMAIL_RE =
  /(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}/g;
const PHONE_CN_RE = /(?<![0-9])(?:\+?86[-\s]?)?1[3-9][0-9](?:[-\s]?[0-9]{4}){2}(?![0-9])/g;
const PHONE_INTL_RE = /(?<![0-9])\+[1-9][-\s]?[0-9](?:[-\s]?[0-9]){6,13}(?![0-9])/g;

export function emptyRedactionCounts() {
  return { secrets: 0, paths: 0, emails: 0, phones: 0 };
}

function mergeCounts(total, part) {
  for (const key of Object.keys(total)) total[key] += part[key] || 0;
}

/** 把文本里的密钥/路径/邮箱/手机号替换为占位符，返回 { text, counts }。 */
export function redactText(input) {
  let text = input === undefined || input === null ? "" : String(input);
  const counts = emptyRedactionCounts();
  if (!text) return { text, counts };

  text = text.replace(SECRET_ASSIGN_RE, (match, prefix, quote) => {
    counts.secrets += 1;
    return `${prefix}${quote}[REDACTED]${quote}`;
  });
  for (const [pattern, replacement] of SECRET_PATTERNS) {
    text = text.replace(pattern, () => {
      counts.secrets += 1;
      return replacement;
    });
  }

  const replacePath = (match) => {
    let end = match.length;
    while (end > 0 && PATH_TRIM.has(match[end - 1])) end -= 1;
    if (end === 0) return match;
    counts.paths += 1;
    return `[PATH]${match.slice(end)}`;
  };
  text = text.replace(WIN_PATH_RE, replacePath);
  text = text.replace(UNC_PATH_RE, replacePath);
  text = text.replace(UNIX_PATH_RE, replacePath);
  text = text.replace(HOME_PATH_RE, replacePath);

  text = text.replace(EMAIL_RE, () => {
    counts.emails += 1;
    return "[EMAIL]";
  });
  text = text.replace(PHONE_CN_RE, () => {
    counts.phones += 1;
    return "[PHONE]";
  });
  text = text.replace(PHONE_INTL_RE, () => {
    counts.phones += 1;
    return "[PHONE]";
  });
  return { text, counts };
}

/** 兼容旧接口：只返回密钥脱敏次数与处理后文本。 */
export function redactSecrets(input) {
  const result = redactText(input);
  return { text: result.text, count: result.counts.secrets };
}

function redactValue(value) {
  if (typeof value === "string") {
    const result = redactText(value);
    return { value: result.text, counts: result.counts };
  }
  if (Array.isArray(value)) {
    const total = emptyRedactionCounts();
    const out = value.map((seg) => {
      if (seg && typeof seg === "object" && typeof seg.text === "string") {
        const result = redactText(seg.text);
        mergeCounts(total, result.counts);
        return { ...seg, text: result.text };
      }
      return seg;
    });
    return { value: out, counts: total };
  }
  return { value, counts: emptyRedactionCounts() };
}

/** 返回脱敏后的文档副本与各类脱敏次数（不修改原 doc）。 */
export function redactDocument(doc) {
  const safe = JSON.parse(JSON.stringify(doc));
  const total = emptyRedactionCounts();
  for (const turn of safe.turns || []) {
    for (const message of turn.messages || []) {
      if (!message || typeof message !== "object") continue;
      const key = message.text !== undefined && message.text !== null ? "text" : "content";
      if (message[key] === undefined || message[key] === null) continue;
      const result = redactValue(message[key]);
      message[key] = result.value;
      mergeCounts(total, result.counts);
    }
  }
  return { doc: safe, counts: total };
}