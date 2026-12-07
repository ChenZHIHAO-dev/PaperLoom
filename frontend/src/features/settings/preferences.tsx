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
}: {
  children: React.ReactNode;
}) {
  const [locale, setLocale] = useState<Locale>(() => stored("pl.locale", "zh"));
  const [theme, setTheme] = useState<Theme>(() => stored("pl.theme", "system"));
  const [interests, updateInterests] = useState<string[]>(() =>
    expandTopicIds(stored("pl.interests", [])),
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
    localStorage.setItem("pl.locale", JSON.stringify(locale));
    document.documentElement.lang = locale === "zh" ? "zh-CN" : "en";
  }, [locale]);
  useEffect(() => {
    localStorage.setItem("pl.interests", JSON.stringify(interests));
  }, [interests]);
  useEffect(() => {
    localStorage.setItem("pl.theme", JSON.stringify(theme));
    const mq = matchMedia("(prefers-color-scheme: dark)");
    const apply = () =>
      (document.documentElement.dataset.theme =
        theme === "system" ? (mq.matches ? "dark" : "light") : theme);
    apply();
    mq.addEventListener("change", apply);
    return () => mq.removeEventListener("change", apply);
  }, [theme]);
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
