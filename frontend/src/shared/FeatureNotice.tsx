import { createContext, useCallback, useContext, useState } from "react";
import { Construction } from "lucide-react";
import { Dialog } from "./Dialog";
import { usePreferences } from "../features/settings/preferences";

const Context = createContext<() => void>(() => {});

/** Shared feedback for planned actions. It never simulates a successful API call. */
export function FeatureNoticeProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  const { tr } = usePreferences();
  const [open, setOpen] = useState(false);
  const notify = useCallback(() => setOpen(true), []);
  const close = useCallback(() => setOpen(false), []);
  return (
    <Context.Provider value={notify}>
      {children}
      {open && (
        <Dialog
          label={tr("功能待完善", "Coming soon")}
          onClose={close}
          className="feature-notice"
        >
          <Construction size={26} aria-hidden="true" />
          <h2>{tr("功能待完善", "Coming soon")}</h2>
          <p>
            {tr(
              "此功能尚未接入，当前设置未改变。",
              "This feature is not connected yet. Your current settings have not changed.",
            )}
          </p>
          <button className="button primary" onClick={close}>
            {tr("知道了", "Got it")}
          </button>
        </Dialog>
      )}
    </Context.Provider>
  );
}

export const useFeatureNotice = () => useContext(Context);
