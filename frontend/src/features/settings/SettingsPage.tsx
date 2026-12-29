import { useEffect, useState } from "react";
import {
  Check,
  Monitor,
  Moon,
  Sun,
  Globe2,
  LogOut,
  UserRound,
} from "lucide-react";
import { usePreferences } from "./preferences";
import { useAuth } from "../auth/AuthProvider";
import { api } from "../../shared/api";
import type { Topic, Theme } from "../../shared/types";
import { visibleTopics } from "../../shared/topics";
import { CardInterests } from "../cards/CardInterests";
import { AnalysisManager } from "../analysis/AnalysisManager";
export function SettingsPage({ openModelConfig, onModelConfigClose }: {
  openModelConfig?: boolean;
  onModelConfigClose?: () => void;
}) {
  const { locale, theme, setLocale, setTheme, interests, setInterests, tr } =
    usePreferences();
  const { user, openLogin, logout } = useAuth();
  const [topics, setTopics] = useState<Topic[]>([]);
  const [message, setMessage] = useState("");
  useEffect(() => {
    api<Topic[]>("/topics")
      .then((value) => setTopics(visibleTopics(value)))
      .catch(() => {});
  }, []);
  function toggle(id: string) {
    setInterests(
      interests.includes(id)
        ? interests.filter((v) => v !== id)
        : [...interests, id],
    );
  }
  return (
    <>
      <header className="page-heading">
        <div>
          <h1>{tr("账户设置", "Account settings")}</h1>
          <p>
            {tr(
              "管理账户、界面语言、阅读偏好与论文分析任务。",
              "Manage your account, language, reading preferences and analysis tasks.",
            )}
          </p>
        </div>
        <UserRound size={24} className="heading-icon" />
      </header>
      <div className="settings-layout">
        <section className="profile-summary">
          <span className="profile-avatar">
            {user ? user.username.slice(0, 1).toUpperCase() : "P"}
          </span>
          <div>
            <h2>{user ? user.username : tr("未登录", "Not signed in")}</h2>
            <p>
              {user
                ? user.role === "admin" ? tr("管理员账户", "Administrator account") : tr("个人账户", "Personal account")
                : tr(
                    "登录后同步收藏与笔记。",
                    "Sign in to save papers and notes.",
                  )}
            </p>
          </div>
          {!user && (
            <button className="button primary" onClick={openLogin}>
              {tr("登录", "Sign in")}
            </button>
          )}
        </section>
        <AnalysisManager openModelConfig={openModelConfig} onModelConfigClose={onModelConfigClose} />
        <h2 className="profile-settings-heading">{tr("设置", "Settings")}</h2>
        <section className="settings-section">
          <div className="settings-title">
            <h2>{tr("外观", "Appearance")}</h2>
            <p>
              {tr(
                "浅色、深色，或随设备自动切换。",
                "Light, dark, or in sync with your device.",
              )}
            </p>
          </div>
          <div className="theme-options">
            {(
              [
                ["light", Sun, tr("浅色", "Light")],
                ["dark", Moon, tr("深色", "Dark")],
                ["system", Monitor, tr("跟随系统", "System")],
              ] as const
            ).map(([key, Icon, label]) => (
              <button
                key={key}
                className={`theme-option ${theme === key ? "selected" : ""}`}
                onClick={() => setTheme(key as Theme)}
                aria-pressed={theme === key}
              >
                <span className={`theme-preview preview-${key}`}>
                  <i />
                  <i />
                  <i />
                </span>
                <span>
                  <Icon size={16} />
                  {label}
                  {theme === key && <Check size={15} />}
                </span>
              </button>
            ))}
          </div>
        </section>
        <section className="settings-section">
          <div className="settings-title">
            <h2>{tr("界面语言", "Interface language")}</h2>
            <p>
              {tr(
                "论文原题与原摘要始终保留。",
                "Original titles and abstracts are always available.",
              )}
            </p>
          </div>
          <div className="language-options">
            <Globe2 size={19} />
            <button
              className={locale === "zh" ? "selected" : ""}
              onClick={() => setLocale("zh")}
            >
              简体中文
            </button>
            <button
              className={locale === "en" ? "selected" : ""}
              onClick={() => setLocale("en")}
            >
              English
            </button>
          </div>
        </section>
        <section className="settings-section">
          <div className="settings-title">
            <h2>{tr("论文目录偏好", "Catalog interests")}</h2>
            <p>
              {tr(
                "在全部论文中开启“只看我的方向”后生效，保存在此设备。",
                "Used by “Only my interests” in the catalog. Saved on this device.",
              )}
            </p>
          </div>
          <div className="interest-options">
            {topics.map((topic) => (
              <button
                key={topic.id}
                className={interests.includes(topic.id) ? "selected" : ""}
                aria-pressed={interests.includes(topic.id)}
                onClick={() => toggle(topic.id)}
              >
                {interests.includes(topic.id) && <Check size={14} />}{" "}
                {locale === "zh" ? topic.label_zh : topic.label_en}
              </button>
            ))}
          </div>
        </section>
        {user && <CardInterests key={user.id}/>}
        <section className="settings-section account-section">
          <div className="settings-title">
            <h2>{tr("账户", "Account")}</h2>
            <p>
              {user
                ? tr(
                    `当前以 ${user.username} 登录。`,
                    `Signed in as ${user.username}.`,
                  )
                : tr(
                    "浏览公开论文无需登录。",
                    "Public papers are open to everyone.",
                  )}
            </p>
          </div>
          {user ? (
            <button
              className="button secondary"
              onClick={() => {
                logout().catch(() =>
                  setMessage(
                    tr(
                      "退出未完成，请重试。",
                      "Sign out failed. Please retry.",
                    ),
                  ),
                );
              }}
            >
              <LogOut size={16} />
              {tr("退出登录", "Sign out")}
            </button>
          ) : (
            <button className="button primary" onClick={openLogin}>
              {tr("登录", "Sign in")}
            </button>
          )}
          {message && (
            <p role="alert" className="form-error">
              {message}
            </p>
          )}
        </section>
        <div className="about-app">
          <strong>PaperLoom</strong>
          <span>{tr("论文发现与阅读", "Paper discovery and reading")}</span>
          <small>0.1</small>
        </div>
      </div>
    </>
  );
}
