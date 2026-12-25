/**
 * dsh-chatpack — 浏览器端（通过 exports["./client"] 由 DSH 客户端加载）。
 *
 * 在侧边栏会话「⋯」菜单注入「导出对话包（Markdown）」：
 *   1. 先请求宿主端 `POST /dsh-chatpack/select-directory`，用 DSH 自带的
 *      directoryPicker 弹原生文件夹选择框；
 *   2. 选好后 `POST /dsh-chatpack/export`（带 directory），由宿主端把
 *      `<标题>_<日期>/` 文件夹直接写进所选文件夹。
 *   导出只生成文件夹，不再额外生成同名 zip；当前环境没有目录选择服务时直接提示失败。
 */
window.__ModuleLoader__.load({
  id: "dsh-chatpack",
  factory: (require) => {
    const React = require("react");
    const { useCallback, useState } = React;

    const ZH = (navigator.language || "").toLowerCase().startsWith("zh");
    const COPY = ZH
      ? {
          idle: "导出对话包（Markdown）",
          picking: "正在选择保存文件夹…",
          working: "正在打包对话…",
          success: (where) => `已导出到：${where}`,
          failed: (detail) => `导出失败：${detail}`,
          forbidden: "请求被拒绝（跨站防护）",
          notFound: "找不到该会话，或会话记录尚未写入本地",
          empty: "该会话里没有可导出的文本消息",
        }
      : {
          idle: "Export chat pack (Markdown)",
          picking: "Choosing a folder…",
          working: "Packing conversation…",
          success: (where) => `Exported to: ${where}`,
          failed: (detail) => `Export failed: ${detail}`,
          forbidden: "Request refused (cross-site protection)",
          notFound: "Session not found, or its transcript is not on disk yet",
          empty: "This session has no exportable text messages",
        };

    const EXPORT_URL = "/dsh-chatpack/export";
    const SELECT_DIRECTORY_URL = "/dsh-chatpack/select-directory";

    function errorDetail(data, status) {
      if (data && typeof data === "object") {
        if (data.message) return String(data.message);
        if (data.reason === "forbidden") return COPY.forbidden;
        if (data.reason === "not-found") return COPY.notFound;
        if (data.reason === "empty") return COPY.empty;
        if (data.reason) return String(data.reason);
      }
      return `HTTP ${status}`;
    }

    async function postJson(url, payload, timeoutMs = 60000) {
      const response = await fetch(url, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(payload),
        signal: typeof AbortSignal !== "undefined" && typeof AbortSignal.timeout === "function"
          ? AbortSignal.timeout(timeoutMs)
          : undefined,
      });
      let data = null;
      try { data = await response.json(); } catch { /* non-JSON body */ }
      return { ok: response.ok, status: response.status, data };
    }

    /**
     * 请求原生目录选择框。返回：
     *   { kind: "picked", path } | { kind: "cancelled" } | { kind: "error", message }
     */
    async function chooseDirectory() {
      try {
        const res = await postJson(SELECT_DIRECTORY_URL, {}, 190000);
        if (res.ok && res.data && res.data.ok === true) {
          if (res.data.canceled === true) return { kind: "cancelled" };
          if (typeof res.data.path === "string" && res.data.path) {
            return { kind: "picked", path: res.data.path };
          }
          return { kind: "cancelled" };
        }
        if (res.data && res.data.message) {
          return { kind: "error", message: String(res.data.message) };
        }
        return { kind: "error", message: errorDetail(res.data, res.status) };
      } catch (error) {
        return { kind: "error", message: String(error?.message ?? error) };
      }
    }

    function ExportChatPackItem({ sessionId, onDone }) {
      const [phase, setPhase] = useState("idle"); // idle | picking | working | success | error
      const [notice, setNotice] = useState("");

      const onClick = useCallback(async () => {
        if (phase === "working" || phase === "picking") return;
        setNotice("");
        setPhase("picking");
        try {
          const choice = await chooseDirectory();
          if (choice.kind === "cancelled") {
            setPhase("idle");
            return;
          }
          if (choice.kind === "error") {
            setNotice(COPY.failed(choice.message));
            setPhase("error");
            return;
          }
          setPhase("working");
          const res = await postJson(EXPORT_URL, { sessionId, directory: choice.path }, 120000);
          if (!res.ok || !res.data || res.data.ok !== true) {
            throw new Error(errorDetail(res.data, res.status));
          }
          const where = res.data.dir || choice.path;
          setNotice(where);
          setPhase("success");
          if (typeof onDone === "function") onDone();
        } catch (error) {
          if (error && error.name === "AbortError") {
            setPhase("idle");
            return;
          }
          const detail = String(error?.message ?? error);
          setNotice(COPY.failed(detail));
          setPhase("error");
        }
      }, [phase, sessionId, onDone]);

      const label = phase === "picking"
        ? COPY.picking
        : phase === "working"
          ? COPY.working
          : phase === "success"
            ? COPY.success(notice)
            : phase === "error"
              ? notice
              : COPY.idle;
      const busy = phase === "working" || phase === "picking";
      const style = {
        border: "none",
        background: "none",
        padding: "4px 12px",
        width: "100%",
        cursor: busy ? "default" : "pointer",
        color: phase === "error"
          ? "var(--dsw-alias-state-error-primary, #e5484d)"
          : "var(--dsw-alias-label-primary, inherit)",
        borderRadius: "4px",
        fontSize: "13px",
        lineHeight: "1.5",
        textAlign: "left",
        whiteSpace: "normal",
        wordBreak: "break-all",
        boxSizing: "border-box",
      };

      return React.createElement(
        "button",
        {
          type: "button",
          role: "menuitem",
          style,
          disabled: busy,
          title: phase === "success" || phase === "error" ? notice : undefined,
          onClick,
        },
        label,
      );
    }

    return {
      name: "chatpack-ui",
      inject: ["slots"],
      apply(ctx) {
        ctx.slots.inject("sidebar.workspaces.session.menu.item", () => ctx.slots.register(
          {
            name: "sidebar.workspaces.session.menu.item",
            id: "chatpack-export",
            order: 480,
            label: "导出对话包",
          },
          ({ sessionId, useMenuOpenState }) => {
            const setMenuOpen = typeof useMenuOpenState === "function" ? useMenuOpenState()[1] : null;
            return React.createElement(ExportChatPackItem, {
              sessionId,
              onDone: () => {
                if (typeof setMenuOpen === "function") setMenuOpen(false);
              },
            });
          },
        ));
      },
    };
  },
});