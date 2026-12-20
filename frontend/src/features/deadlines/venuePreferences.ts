import { useState } from "react";
import type { DisplayMode } from "./planningLocation";

const FOLLOW_KEY = "paperloom:followed-venues";
const VIEW_KEY = "paperloom:venue-display";
export const researchTags = [
  ["arch", "体系结构", "Architecture"],
  ["systems", "系统与调度", "Systems & scheduling"],
  ["ai_infra", "AI Infra", "AI Infra"],
  ["ai", "AI 顶会", "AI conferences"],
  ["network", "网络与通信", "Networking"],
  ["eda_fpga", "EDA / FPGA", "EDA / FPGA"],
  ["hpc_storage", "HPC / 存储", "HPC / storage"],
] as const;

function readIds() {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(FOLLOW_KEY) || "[]");
    return Array.isArray(value)
      ? [
          ...new Set(
            value.filter(
              (id): id is string =>
                typeof id === "string" &&
                /^[a-z0-9][a-z0-9_-]{0,100}$/i.test(id),
            ),
          ),
        ].slice(0, 1000)
      : [];
  } catch {
    return [];
  }
}
function write(key: string, value: unknown) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* Session state still works when storage is disabled. */
  }
}
export function useVenuePreferences(initialMode?: DisplayMode) {
  const [followed, setFollowed] = useState<string[]>(readIds);
  const [displayMode, setMode] = useState<DisplayMode>(() => {
    if (initialMode) return initialMode;
    try {
      const stored: unknown = JSON.parse(
        localStorage.getItem(VIEW_KEY) || '"cards"',
      );
      return stored === "table" || stored === "timeline" ? stored : "cards";
    } catch {
      return "cards";
    }
  });
  function toggleFollow(id: string) {
    setFollowed((current) => {
      const next = current.includes(id)
        ? current.filter((v) => v !== id)
        : [...current, id];
      write(FOLLOW_KEY, next);
      return next;
    });
  }
  function setDisplayMode(mode: DisplayMode) {
    setMode(mode);
    write(VIEW_KEY, mode);
  }
  return { followed, toggleFollow, displayMode, setDisplayMode };
}
