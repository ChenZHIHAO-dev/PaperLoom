import { useCallback, useEffect, useState } from "react";
import { SlidersHorizontal } from "lucide-react";
import { useAuth } from "../auth/AuthProvider";
import { usePreferences } from "../settings/preferences";
import { ManagementSession } from "./ManagementSession";
import "./analysis-management.css";

/** Owner-scoped controls; opening My never creates a model task. */
export function AnalysisManager({ openModelConfig, onModelConfigClose }: {
  openModelConfig?: boolean;
  onModelConfigClose?: () => void;
}) {
  const { user, openLogin } = useAuth();
  const { tr } = usePreferences();
  const [expired, setExpired] = useState(false);
  useEffect(() => { setExpired(false); }, [user]);
  const expire = useCallback(() => setExpired(true), []);
  return (
    <section className="settings-section analysis-management">
      {user && !expired ? <ManagementSession key={`${user.id}:${user.role}`} onExpired={expire} openModelConfig={openModelConfig} onModelConfigClose={onModelConfigClose} /> : <>
        <h2 className="analysis-overview-title"><SlidersHorizontal size={21} aria-hidden="true" />{tr("论文分析与任务", "Paper analysis and tasks")}</h2>
        <div className="analysis-sign-in"><p role={expired ? "status" : undefined}>{expired ? tr("登录状态已失效，请重新登录。", "Your session expired. Please sign in again.") : tr("登录后管理自己的模型配置和分析任务。", "Sign in to manage your model configuration and analysis tasks.")}</p><button className="button primary" type="button" onClick={openLogin}>{expired ? tr("重新登录", "Sign in again") : tr("登录", "Sign in")}</button></div>
      </>}
    </section>
  );
}
