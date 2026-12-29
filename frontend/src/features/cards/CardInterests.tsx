import { useEffect, useState } from "react";
import { tagSettings } from "./api";
import { usePreferences } from "../settings/preferences";

export function CardInterests() {
  const { tr } = usePreferences();
  const [value, setValue] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [state, setState] = useState<"error" | "saved" | null>(null);
  useEffect(() => {
    let live = true;
    tagSettings()
      .then((v) => {
        if (live) setValue(v.tags.join("，"));
      })
      .catch(() => {
        if (live) setState("error");
      });
    return () => {
      live = false;
    };
  }, []);
  const tags = [
    ...new Set(
      (value || "")
        .split(/[,，\n]/)
        .map((s) => s.trim())
        .filter(Boolean),
    ),
  ];
  const valid =
    tags.length > 0 && tags.length <= 20 && tags.every((t) => t.length <= 32);
  return (
    <section className="settings-section pl-interests">
      <div className="settings-title">
        <h2>
          <label htmlFor="pl-tags">{tr("首页重点方向", "Home topics")}</label>
        </h2>
        <p>
          {tr(
            "用逗号分隔 1–20 个标签，顺序与首页一致。",
            "Enter 1–20 comma-separated tags in display order.",
          )}
        </p>
      </div>
      <div>
        <textarea
          id="pl-tags"
          rows={3}
          maxLength={680}
          disabled={busy || value === null}
          value={value ?? ""}
          onChange={(e) => {
            setValue(e.target.value);
            setState(null);
          }}
        />
        <button
          type="button"
          className="button secondary"
          disabled={!valid || busy}
          onClick={async () => {
            setBusy(true);
            try {
              const r = await tagSettings(tags);
              setValue(r.tags.join("，"));
              setState("saved");
            } catch {
              setState("error");
            } finally {
              setBusy(false);
            }
          }}
        >
          {tr("保存方向", "Save topics")}
        </button>
        <span role="status">
          {state === "saved"
            ? tr("已保存", "Saved")
            : state === "error"
              ? tr("无法同步，请重试。", "Sync failed. Please retry.")
              : value !== null && !valid
                ? tr(
                    "每项最多 32 个字符，请检查数量和长度。",
                    "Check the count and 32-character limit per tag.",
                  )
                : ""}
        </span>
      </div>
    </section>
  );
}
