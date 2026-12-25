/** 把会话里发现的候选路径过滤成真实可打包的产物文件。 */
import { existsSync, statSync } from "node:fs";
import { homedir } from "node:os";
import { basename, resolve } from "node:path";
import { fileURLToPath } from "node:url";

export const MAX_TOTAL_BYTES = 100 * 1024 * 1024;
export const MAX_FILE_BYTES = 50 * 1024 * 1024;

function resolveCandidate(raw) {
  if (typeof raw !== "string" || !raw.trim()) return null;
  let text = raw.trim();
  try {
    if (text.startsWith("file://")) return resolve(fileURLToPath(text));
    if (text === "~") return homedir();
    if (text.startsWith("~/") || text.startsWith("~\\")) return resolve(homedir(), text.slice(2));
    return resolve(text);
  } catch {
    return null;
  }
}

/**
 * @param {string[]} candidates
 * @returns {{files: Array<{path: string, name: string}>, skipped: Array<{name: string, reason: string}>}}
 */
export function collectArtifacts(candidates = []) {
  const files = [];
  const skipped = [];
  const seen = new Set();
  let total = 0;

  for (const raw of candidates) {
    if (typeof raw !== "string" || !raw.trim()) continue;
    const path = resolveCandidate(raw);
    if (!path) continue;
    if (seen.has(path)) continue;
    seen.add(path);
    const name = basename(path) || path;
    if (!existsSync(path)) {
      skipped.push({ name, reason: "文件已移动或不存在" });
      continue;
    }
    let stat;
    try {
      stat = statSync(path);
    } catch {
      skipped.push({ name, reason: "无法读取文件信息" });
      continue;
    }
    if (!stat.isFile()) {
      skipped.push({ name, reason: "不是普通文件" });
      continue;
    }
    if (stat.size > MAX_FILE_BYTES) {
      skipped.push({ name, reason: "单个文件超过 50 MB，未打包" });
      continue;
    }
    if (total + stat.size > MAX_TOTAL_BYTES) {
      skipped.push({ name, reason: "产物总大小超过 100 MB，未打包" });
      continue;
    }
    total += stat.size;
    files.push({ path, name });
    if (files.length >= 30) {
      for (const rest of candidates.slice(candidates.indexOf(raw) + 1)) {
        if (typeof rest === "string" && rest.trim()) skipped.push({ name: basename(rest) || rest, reason: "产物数量超过 30 个，其余未打包" });
      }
      break;
    }
  }
  return { files, skipped };
}