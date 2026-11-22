import { useCallback, useEffect, useState } from "react";
import "./styles/app.css";
import { api, ApiError } from "./lib/api";
import type { AppConfig, ProjectState, ProjectSummary } from "./lib/types";
import { Library } from "./components/Library";
import { NewProjectDialog } from "./components/NewProjectDialog";
import { Workspace } from "./components/Workspace";
import { Seal, Toast } from "./components/ui";

type ToastState = { message: string; tone: "info" | "error" | "success" } | null;

export default function App() {
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [sessions, setSessions] = useState<ProjectSummary[]>([]);
  const [current, setCurrent] = useState<ProjectState | null>(null);
  const [loading, setLoading] = useState(true);
  const [fatal, setFatal] = useState("");
  const [newOpen, setNewOpen] = useState(false);
  const [toast, setToast] = useState<ToastState>(null);

  const notify = useCallback(
    (message: string, tone: "info" | "error" | "success" = "info") => {
      setToast({ message, tone });
      window.setTimeout(() => setToast(null), tone === "error" ? 6000 : 3600);
    },
    [],
  );

  const refreshSessions = useCallback(async () => {
    try {
      setSessions(await api.listSessions());
    } catch (error) {
      notify(error instanceof Error ? error.message : "无法读取书架。", "error");
    }
  }, [notify]);

  useEffect(() => {
    let cancelled = false;
    async function boot() {
      try {
        const [cfg, list] = await Promise.all([api.getConfig(), api.listSessions()]);
        if (cancelled) return;
        setConfig(cfg);
        setSessions(list);
        const last = window.localStorage.getItem("novel-writer:last-session");
        if (last) {
          try {
            const session = await api.getSession(last);
            if (!cancelled) setCurrent(session);
          } catch {
            window.localStorage.removeItem("novel-writer:last-session");
          }
        }
      } catch (error) {
        if (!cancelled) {
          setFatal(error instanceof Error ? error.message : "无法启动本地服务。");
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    void boot();
    return () => {
      cancelled = true;
    };
  }, []);

  const openSession = useCallback(async (id: string) => {
    try {
      const session = await api.getSession(id);
      setCurrent(session);
      window.localStorage.setItem("novel-writer:last-session", id);
    } catch (error) {
      notify(
        error instanceof ApiError ? `${error.message}${error.detail ? `（${error.detail}）` : ""}` : "打开项目失败。",
        "error",
      );
    }
  }, [notify]);

  const handleCreated = useCallback(
    (session: ProjectState) => {
      setCurrent(session);
      setNewOpen(false);
      window.localStorage.setItem("novel-writer:last-session", session.id);
      void refreshSessions();
    },
    [refreshSessions],
  );

  const goHome = useCallback(() => {
    setCurrent(null);
    window.localStorage.removeItem("novel-writer:last-session");
    void refreshSessions();
  }, [refreshSessions]);

  if (loading) {
    return (
      <div className="boot-screen">
        <Seal char="砚" size="lg" />
        <p>正在铺开稿纸</p>
        <div className="boot-screen__line" />
      </div>
    );
  }

  if (fatal) {
    return (
      <div className="boot-screen boot-screen--error">
        <Seal char="断" size="lg" muted />
        <h1>本地创作服务没有响应</h1>
        <p>{fatal}</p>
        <p className="muted">
          请从终端启动应用，或检查 .temp/logs/backend.log。应用不会把作品上传到任何地方。
        </p>
      </div>
    );
  }

  return (
    <>
      {current ? (
        <Workspace
          session={current}
          config={config}
          onSession={setCurrent}
          onHome={goHome}
          notify={notify}
        />
      ) : (
        <Library
          config={config}
          sessions={sessions}
          onOpen={openSession}
          onNew={() => setNewOpen(true)}
          onRefresh={refreshSessions}
          notify={notify}
        />
      )}
      <NewProjectDialog
        open={newOpen}
        onClose={() => setNewOpen(false)}
        onCreated={handleCreated}
        notify={notify}
      />
      {toast && (
        <Toast
          message={toast.message}
          tone={toast.tone}
          onClose={() => setToast(null)}
        />
      )}
    </>
  );
}
