/** DSH 图片附件：从 content block 的 attachment 引用解析本机对象文件，并改写正文占位符。 */
import { existsSync } from "node:fs";
import { homedir } from "node:os";
import { join, extname } from "node:path";

const MEDIA_TYPE_EXTENSIONS = {
  "image/png": ".png",
  "image/jpeg": ".jpg",
  "image/webp": ".webp",
  "image/gif": ".gif",
};
const SHA256_ID = /^sha256:([a-f0-9]{64})$/u;

/** 默认 DSH_HOME（`DSH_HOME` 环境变量或 ~/.dsh）。 */
export function dshHomeDir() {
  const raw = String(process.env.DSH_HOME || "").trim();
  return raw || join(homedir(), ".dsh");
}

/** 图片文件名后缀：优先参考 ref.mediaType，其次实际路径后缀。 */
export function imageExtension(ref, filePath = "") {
  const mediaType = String(ref?.mediaType || "").toLowerCase();
  if (MEDIA_TYPE_EXTENSIONS[mediaType]) return MEDIA_TYPE_EXTENSIONS[mediaType];
  const ext = extname(String(filePath || "")).toLowerCase();
  if ([".png", ".jpg", ".jpeg", ".webp", ".gif"].includes(ext)) return ext;
  return ".png";
}

/**
 * DSH 本地附件存储是内容寻址：`<DSH_HOME>/attachments/v1/objects/<sha[:2]>/<sha>`。
 * 找不到对象或引用不合法时返回 null（不抛错，导出不应因此中断）。
 */
export function resolveAttachmentPath(ref, { dshHome } = {}) {
  const rawId = String(ref?.attachmentId || "");
  const match = SHA256_ID.exec(rawId);
  if (!match) return null;
  const sha = match[1];
  const path = join(dshHome || dshHomeDir(), "attachments", "v1", "objects", sha.slice(0, 2), sha);
  return existsSync(path) ? path : null;
}

/**
 * 按顺序把 `[图片]` 占位符改为 `[图片: artifacts/xxx]`；没有解析成功的保持 `[图片]`。
 * @param {string} text
 * @param {Array<string | null>} names
 */
export function replaceImagePlaceholders(text, names) {
  let index = 0;
  return String(text || "").replace(/\[图片\]/gu, () => {
    const name = names[index];
    index += 1;
    return name ? `[图片: artifacts/${name}]` : "[图片]";
  });
}