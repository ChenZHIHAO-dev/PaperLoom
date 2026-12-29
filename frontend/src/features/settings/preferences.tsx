import { createContext, useContext, useEffect, useState } from "react";
import type { Locale, Theme } from "../../shared/types";
import { expandTopicIds } from "../../shared/topics";
interface Prefs {
  locale: Locale;
  theme: Theme;
  interests: string[];
  setLocale: (v: Locale) => void;
  setTheme: (v: Theme) => void;
  setInterests: (v: string[]) => void;
  tr: (zh: string, en: string) => string;
}
const Context = createContext<Prefs | null>(null);
function stored<T>(key: string, fallback: T): T {
  try {
    return JSON.parse(localStorage.getItem(key) || "null") ?? fallback;
  } catch {
    return fallback;
  }
}
export function PreferencesProvider({
  children,
  owner,
}: {
  owner?: number | string;
  children: React.ReactNode;
}) {
  // The session boundary remounts this provider on account changes.
  const scope = owner == null ? "pl" : `pl.account.${owner}`;
  const [locale, setLocale] = useState<Locale>(() =>
    stored(`${scope}.locale`, stored("pl.locale", "zh")),
  );
  const [theme, setTheme] = useState<Theme>(() =>
    stored(`${scope}.theme`, stored("pl.theme", "system")),
  );
  const [interests, updateInterests] = useState<string[]>(() =>
    expandTopicIds(stored(`${scope}.interests`, [])),
  );
  useEffect(() => {
    // 热更新会保留组件状态，因此已打开页面中的旧选择也需要迁移。
    updateInterests((current) => {
      const next = expandTopicIds(current);
      return next.length === current.length &&
        next.every((id, index) => id === current[index])
        ? current
        : next;
    });
  }, []);
  useEffect(() => {
    localStorage.setItem(`${scope}.locale`, JSON.stringify(locale));
    document.documentElement.lang = locale === "zh" ? "zh-CN" : "en";
  }, [scope, locale]);
  useEffect(() => {
    localStorage.setItem(`${scope}.interests`, JSON.stringify(interests));
  }, [scope, interests]);
  useEffect(() => {
    localStorage.setItem(`${scope}.theme`, JSON.stringify(theme));
    const mq = matchMedia("(prefers-color-scheme: dark)");
    const apply = () =>
      (document.documentElement.dataset.theme =
        theme === "system" ? (mq.matches ? "dark" : "light") : theme);
    apply();
    mq.addEventListener("change", apply);
    return () => mq.removeEventListener("change", apply);
  }, [scope, theme]);
  return (
    <Context.Provider
      value={{
        locale,
        theme,
        interests,
        setLocale,
        setTheme,
        setInterests: (value) => updateInterests(expandTopicIds(value)),
        tr: (zh, en) => (locale === "zh" ? zh : en),
      }}
    >
      {children}
    </Context.Provider>
  );
}
export function usePreferences() {
  const value = useContext(Context);
  if (!value) throw new Error("PreferencesProvider required");
  return value;
}
