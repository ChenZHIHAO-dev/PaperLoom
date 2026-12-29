import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";
import type { User } from "../../shared/types";
import { ApiError } from "../../shared/api";
import { Dialog } from "../../shared/Dialog";
import { PreferencesProvider, usePreferences } from "../settings/preferences";
import { AuthForm, type AuthMode, type RegistrationStatus } from "./AuthForm";
import { getSession, register, signIn, signOut } from "./api";

interface Auth {
  user: User | null;
  openLogin: () => void;
  openRegistration?: () => void;
  logout: () => Promise<void>;
}

const Context = createContext<Auth | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [entry, setEntry] = useState<AuthMode | null>(null);
  const [registration, setRegistration] =
    useState<RegistrationStatus>("checking");
  const [workingMode, setWorkingMode] = useState<AuthMode | null>(null);
  const requestInFlight = useRef(false);
  const sessionRevision = useRef(0);
  const close = useCallback(() => setEntry(null), []);

  const refreshSession = useCallback(async () => {
    const revision = ++sessionRevision.current;
    setRegistration("checking");
    try {
      const session = await getSession();
      if (revision !== sessionRevision.current) return;
      setUser(session.user);
      setRegistration(session.registration_open ? "open" : "closed");
    } catch {
      if (revision === sessionRevision.current) setRegistration("unavailable");
    }
  }, []);

  useEffect(() => {
    void refreshSession();
    return () => {
      sessionRevision.current++;
    };
  }, [refreshSession]);

  async function authenticate(
    mode: AuthMode,
    username: string,
    password: string,
  ) {
    if (requestInFlight.current) return;
    requestInFlight.current = true;
    setWorkingMode(mode);
    try {
      const session = await (mode === "register"
        ? register(username, password)
        : signIn(username, password));
      sessionRevision.current++;
      setUser(session.user);
      setRegistration(session.registration_open ? "open" : "closed");
      close();
    } catch (error) {
      if (
        mode === "register" &&
        error instanceof ApiError &&
        error.code === "registration_closed"
      ) {
        sessionRevision.current++;
        setRegistration("closed");
      }
      throw error;
    } finally {
      requestInFlight.current = false;
      setWorkingMode(null);
    }
  }

  return (
    <Context.Provider
      value={{
        user,
        openLogin: () => setEntry("login"),
        openRegistration:
          registration === "open" ? () => setEntry("register") : undefined,
        logout: async () => {
          await signOut();
          sessionRevision.current++;
          setUser(null);
        },
      }}
    >
      <PreferencesProvider key={user?.id ?? "guest"} owner={user?.id}>
        {children}
        {entry && (
          <LoginDialog onClose={close}>
            <AuthForm
              initialMode={entry}
              registration={registration}
              workingMode={workingMode}
              onSubmit={authenticate}
              onCheckRegistration={refreshSession}
            />
          </LoginDialog>
        )}
      </PreferencesProvider>
    </Context.Provider>
  );
}

function LoginDialog({
  children,
  onClose,
}: {
  children: React.ReactNode;
  onClose: () => void;
}) {
  const { tr } = usePreferences();
  return (
    <Dialog
      label={tr("登录或注册", "Sign in or create an account")}
      onClose={onClose}
      className="auth-dialog"
    >
      {children}
    </Dialog>
  );
}

export function useAuth() {
  const value = useContext(Context);
  if (!value) throw new Error("AuthProvider required");
  return value;
}
