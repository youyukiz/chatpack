/**
 * dsh-chatpack — 宿主端（Node / Cordis）。
 *
 * 注册两个本机回环 HTTP 路由：
 *   POST /dsh-chatpack/select-directory  通过 DSH 的 directoryPicker 弹原生目录选择框
 *   POST /dsh-chatpack/export            读取会话并把对话包文件夹写进用户选的目录
 *
 * 导出只生成 `<标题>_<日期>/` 文件夹（conversation.md + manifest.json + artifacts/），
 * 不再额外生成同名 zip。
 */
import { randomBytes } from "node:crypto";
import { mkdir, rename, rm, stat, writeFile } from "node:fs/promises";
import { isAbsolute, join, relative, resolve } from "node:path";
import { buildChatPack } from "./lib/chatpack.js";
import { dshHomeDir, resolveAttachmentPath } from "./lib/images.js";

export const name = "chatpack";
export const inject = ["webServer"];

const EXPORT_PATH = "/dsh-chatpack/export";
const SELECT_DIRECTORY_PATH = "/dsh-chatpack/select-directory";
const BODY_LIMIT = 64 * 1024;
const PICK_TIMEOUT_MS = 180_000;
const LOOPBACK_HOSTNAMES = new Set(["127.0.0.1", "localhost", "::1", "[::1]"]);

class RequestError extends Error {
  constructor(status, reason, message) {
    super(message || reason);
    this.status = status;
    this.reason = reason;
  }
}

function header(request, key) {
  const value = request.headers?.[key];
  return Array.isArray(value) ? value[0] : value;
}

/**
 * 防跨站滥用：只接受本机回环（或 webStartup.trustedHosts 中声明的宿主）的请求；
 * 带 Origin 时要求同源；浏览器标记 Sec-Fetch-Site: cross-site 一律拒绝。
 */
export function isTrustedRequest(request, trustedHosts = []) {
  // DSH 桌面端代理可能剥掉 Host / Origin；缺失本身不算跨站，但一旦出现就必须合法。
  const host = header(request, "host");
  if (typeof host === "string" && host.length > 0) {
    let hostUrl;
    try {
      hostUrl = new URL(`http://${host}`);
    } catch {
      return false;
    }
    const trusted = Array.isArray(trustedHosts) ? trustedHosts : [];
    const allowedHost = LOOPBACK_HOSTNAMES.has(hostUrl.hostname)
      || trusted.includes(hostUrl.host)
      || trusted.includes(hostUrl.hostname);
    if (!allowedHost) return false;
  }

  const site = header(request, "sec-fetch-site");
  if (typeof site === "string" && site.length > 0 && site === "cross-site") return false;

  const origin = header(request, "origin");
  if (typeof origin === "string" && origin.length > 0) {
    if (typeof host !== "string" || host.length === 0) return false;
    try {
      const hostUrl2 = new URL(`http://${host}`);
      if (new URL(origin).host !== hostUrl2.host) return false;
    } catch {
      return false;
    }
  }
  return true;
}

function readBody(request, limit = BODY_LIMIT) {
  return new Promise((resolveBody, reject) => {
    let size = 0;
    const chunks = [];
    request.on("data", (chunk) => {
      size += chunk.length;
      if (size > limit) {
        reject(new RequestError(413, "bad-request", "请求体过大"));
        request.destroy();
        return;
      }
      chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
    });
    request.on("end", () => resolveBody(Buffer.concat(chunks).toString("utf8")));
    request.on("error", reject);
  });
}

function sendJson(response, status, payload) {
  response.statusCode = status;
  response.setHeader("content-type", "application/json; charset=utf-8");
  response.setHeader("cache-control", "no-store");
  response.end(JSON.stringify(payload));
}

function safeGet(ctx, name) {
  try {
    if (typeof ctx.get === "function") {
      const value = ctx.get(name);
      if (value !== undefined) return value;
    }
  } catch {
    // Cordis 对未注入服务会抛错；这里按“服务不存在”处理。
  }
  try {
    return Object.prototype.hasOwnProperty.call(ctx, name) ? ctx[name] : undefined;
  } catch {
    return undefined;
  }
}

function imageResolver(ctx) {
  const store = safeGet(ctx, "attachments");
  return (ref) => {
    try {
      const hostPath = store?.imageHostPath?.(ref);
      if (typeof hostPath === "string" && hostPath) return hostPath;
    } catch {
      // 附件引用不合法/对象缺失时退回默认路径解析，找不到就保留 [图片] 占位符
    }
    return resolveAttachmentPath(ref);
  };
}

function trustedHostsOf(ctx) {
  const startup = safeGet(ctx, "webStartup");
  const runtime = safeGet(ctx, "webRuntime");
  const value = startup?.trustedHosts ?? runtime?.trustedHosts ?? [];
  return Array.isArray(value) ? value : [];
}

function isInside(parent, child) {
  const rel = relative(parent, child);
  return rel === "" || (!rel.startsWith("..") && !isAbsolute(rel));
}

/** 校验用户选定的导出目录：必须是已存在的绝对目录，且不能是 DSH 数据目录本身/其内部。 */
async function validateTargetDirectory(directory) {
  if (typeof directory !== "string" || directory.trim() === "") {
    throw new RequestError(400, "invalid-directory", "请先选择保存文件夹。");
  }
  const raw = directory.trim();
  if (raw.includes("\0") || !isAbsolute(raw)) {
    throw new RequestError(400, "invalid-directory", "保存位置必须是绝对路径。");
  }
  const resolved = resolve(raw);
  const dshHome = resolve(dshHomeDir());
  if (isInside(dshHome, resolved)) {
    throw new RequestError(400, "directory-not-allowed", "不能导出到 DSH 数据目录内部，请换一个文件夹。");
  }
  let info;
  try {
    info = await stat(resolved);
  } catch {
    throw new RequestError(400, "invalid-directory", "所选文件夹不存在或无法访问。");
  }
  if (!info.isDirectory()) {
    throw new RequestError(400, "invalid-directory", "所选路径不是文件夹。");
  }
  return resolved;
}

async function pathExists(target) {
  try {
    await stat(target);
    return true;
  } catch (error) {
    if (error?.code === "ENOENT") return false;
    throw error;
  }
}

function entryRelative(entryName, prefix) {
  if (typeof entryName !== "string" || !entryName.startsWith(prefix)) {
    throw new Error(`unexpected chatpack entry: ${entryName}`);
  }
  const rel = entryName.slice(prefix.length);
  if (!rel || rel.split("/").some((part) => part === ".." || part === "")) {
    throw new Error(`unsafe chatpack entry: ${entryName}`);
  }
  return rel;
}

/**
 * 把已生成的 ChatPack 写入用户选择的目录：只创建 <标题>_<日期>/ 文件夹。
 * 同名文件夹已存在时自动用 _2、_3 后缀，不覆盖用户已有文件；先写临时文件夹再原子改名。
 */
export async function writeChatPackToDirectory(result, directory) {
  const outDir = await validateTargetDirectory(directory);
  const prefix = `${result.dirName}/`;
  let targetName = result.dirName;
  let suffix = 2;
  while (await pathExists(join(outDir, targetName))) {
    targetName = `${result.dirName}_${suffix}`;
    suffix += 1;
    if (suffix > 10_000) throw new RequestError(409, "name-conflict", "同名目录过多，请换一个文件夹。");
  }
  const finalDir = join(outDir, targetName);
  const token = `${process.pid}-${randomBytes(6).toString("hex")}`;
  const stageDir = join(outDir, `.chatpack-tmp-${token}`);

  const entries = Array.isArray(result.entries) ? result.entries : [];
  if (entries.length === 0) throw new Error("ChatPack 结果缺少可写入的条目");

  try {
    await mkdir(stageDir, { recursive: false });
    for (const entry of entries) {
      const rel = entryRelative(entry.name, prefix);
      const target = join(stageDir, ...rel.split("/"));
      await mkdir(join(target, ".."), { recursive: true });
      await writeFile(target, entry.data);
    }
    await rename(stageDir, finalDir);
  } catch (error) {
    await rm(stageDir, { recursive: true, force: true }).catch(() => {});
    throw error;
  }
  return { dir: finalDir, dirName: targetName };
}

/**
 * 通过 DSH 自带的 directoryPicker 服务弹原生目录选择框。
 * 与其它 DSH 插件一致：优先 capability.pick(signal)，退回 capability.native.pick(signal)。
 */
export async function pickDirectory(ctx) {
  const picker = safeGet(ctx, "directoryPicker");
  if (!picker || typeof picker.capability !== "function") {
    throw new RequestError(503, "picker-unavailable", "当前环境没有提供目录选择服务，无法弹出文件夹选择框。");
  }
  let capability;
  try {
    capability = picker.capability();
  } catch (error) {
    throw new RequestError(502, "picker-failed", String(error?.message ?? error));
  }
  const pick = typeof capability?.pick === "function"
    ? capability.pick.bind(capability)
    : typeof capability?.native?.pick === "function"
      ? capability.native.pick.bind(capability.native)
      : typeof picker.pick === "function"
        ? picker.pick.bind(picker)
        : null;
  if (!pick) {
    throw new RequestError(503, "picker-unavailable", "当前目录选择服务不支持弹窗，将改用浏览器另存为/下载。");
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), PICK_TIMEOUT_MS);
  timer.unref?.();
  let picked;
  try {
    picked = await pick(controller.signal);
  } catch (error) {
    if (controller.signal.aborted) {
      throw new RequestError(504, "picker-timeout", "选择文件夹超时，已取消。");
    }
    throw new RequestError(502, "picker-failed", String(error?.message ?? error));
  } finally {
    clearTimeout(timer);
  }
  if (picked === null || picked === undefined || picked === "") {
    return { canceled: true, path: null };
  }
  const selected = typeof picked === "object" && picked !== null ? (picked.path ?? picked.directory ?? "") : picked;
  if (!selected) return { canceled: true, path: null };
  const validated = await validateTargetDirectory(String(selected));
  return { canceled: false, path: validated };
}

function requirePost(request, response) {
  if (request.method !== "POST") {
    response.setHeader("allow", "POST");
    sendJson(response, 405, { ok: false, reason: "method-not-allowed" });
    return false;
  }
  // 不强制校验 content-type：DSH 桌面端代理转发时可能改写请求头。
  return true;
}

async function parseJsonBody(request, response) {
  let body;
  try {
    body = await readBody(request);
  } catch (error) {
    if (error instanceof RequestError) {
      sendJson(response, error.status, { ok: false, reason: error.reason, message: error.message });
    } else {
      sendJson(response, 400, { ok: false, reason: "bad-request", message: String(error?.message ?? error) });
    }
    return null;
  }
  try {
    const parsed = JSON.parse(body || "{}");
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error("not an object");
    return parsed;
  } catch {
    sendJson(response, 400, { ok: false, reason: "bad-request" });
    return null;
  }
}

function apply(ctx) {
  const selectDirectoryHandler = async (request, response) => {
    if (!isTrustedRequest(request, trustedHostsOf(ctx))) {
      sendJson(response, 403, { ok: false, reason: "forbidden" });
      return;
    }
    if (!requirePost(request, response)) return;
    // 该路由不需要请求参数；忽略请求体，避免桌面端代理改写/剥离 body 时误报 400。
    request.resume?.();
    try {
      const picked = await pickDirectory(ctx);
      sendJson(response, 200, { ok: true, canceled: picked.canceled, path: picked.path });
    } catch (error) {
      if (error instanceof RequestError) {
        ctx.logger?.warn?.(`[chatpack] select-directory: ${error.reason}: ${error.message}`);
        sendJson(response, error.status, { ok: false, reason: error.reason, message: error.message });
      } else {
        ctx.logger?.warn?.(`[chatpack] select-directory failed: ${String(error?.stack ?? error)}`);
        sendJson(response, 500, { ok: false, reason: "picker-failed", message: String(error?.message ?? error) });
      }
    }
  };

  const exportHandler = async (request, response) => {
    if (!isTrustedRequest(request, trustedHostsOf(ctx))) {
      sendJson(response, 403, { ok: false, reason: "forbidden" });
      return;
    }
    if (!requirePost(request, response)) return;
    const body = await parseJsonBody(request, response);
    if (body === null) return;

    const sessionId = body.sessionId;
    if (typeof sessionId !== "string" || sessionId.length === 0 || sessionId.length > 200) {
      sendJson(response, 400, { ok: false, reason: "invalid-session-id" });
      return;
    }
    const rawDirectory = body.directory;
    if (typeof rawDirectory !== "string" || rawDirectory.trim() === "") {
      sendJson(response, 400, { ok: false, reason: "invalid-directory", message: "请先选择保存文件夹。" });
      return;
    }

    const query = safeGet(ctx, "sessionQuery");
    if (!query || typeof query.readSession !== "function") {
      sendJson(response, 503, { ok: false, reason: "query-unavailable", message: "sessionQuery 服务尚未就绪，请稍后重试。" });
      return;
    }
    let snapshot;
    try {
      snapshot = await query.readSession(sessionId);
    } catch (error) {
      ctx.logger?.warn?.(`[chatpack] readSession "${sessionId}" failed: ${String(error?.message ?? error)}`);
      sendJson(response, 404, { ok: false, reason: "not-found", message: "找不到该会话，或会话记录尚未写入本地。" });
      return;
    }
    if (!snapshot || !Array.isArray(snapshot.events)) {
      sendJson(response, 404, { ok: false, reason: "not-found" });
      return;
    }

    try {
      const result = await buildChatPack(snapshot, { sessionId, resolveImage: imageResolver(ctx) });
      if (result.counts.messages === 0) {
        sendJson(response, 422, { ok: false, reason: "empty", message: "该会话里没有可导出的用户/助手文本消息。" });
        return;
      }
      const written = await writeChatPackToDirectory(result, rawDirectory);
      sendJson(response, 200, {
        ok: true,
        title: result.title,
        dir: written.dir,
        counts: result.counts,
        skipped_artifacts: result.skippedArtifacts,
      });
    } catch (error) {
      if (error instanceof RequestError) {
        sendJson(response, error.status, { ok: false, reason: error.reason, message: error.message });
        return;
      }
      ctx.logger?.warn?.(`[chatpack] export to "${rawDirectory}" failed: ${String(error?.stack ?? error)}`);
      sendJson(response, 500, { ok: false, reason: "write-failed", message: String(error?.message ?? error) });
    }
  };

  const guarded = (label, handler) => (request, response) => {
    let pending;
    try {
      pending = handler(request, response);
    } catch (error) {
      pending = Promise.reject(error);
    }
    return Promise.resolve(pending).catch((error) => {
      try {
        ctx.logger?.warn?.(`[chatpack] ${label} failed: ${String(error?.stack ?? error)}`);
      } catch { /* logger 不可用时忽略 */ }
      if (!response.headersSent && !response.writableEnded) {
        sendJson(response, 500, { ok: false, reason: "internal-error", message: String(error?.message ?? error) });
      } else {
        try { response.end(); } catch { /* response already closed */ }
      }
    });
  };

  ctx.effect(
    () => ctx.webServer.register({ kind: "exact", path: SELECT_DIRECTORY_PATH, handler: guarded("select-directory", selectDirectoryHandler) }),
    "dsh-chatpack: chatpack select-directory route",
  );
  ctx.effect(
    () => ctx.webServer.register({ kind: "exact", path: EXPORT_PATH, handler: guarded("export", exportHandler) }),
    "dsh-chatpack: chatpack export route",
  );
}

export { apply };