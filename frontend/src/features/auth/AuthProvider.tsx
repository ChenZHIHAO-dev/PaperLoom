import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
} from "react";
import type { User } from "../../shared/types";
import { getSession, signIn, signOut } from "./api";
import { ApiError } from "../../shared/api";
import { Dialog } from "../../shared/Dialog";
import { Logo } from "../../shared/Logo";
import { usePreferences } from "../settings/preferences";
import { Eye, EyeOff, LockKeyhole } from "lucide-react";
interface Auth {
  user: User | null;
  openLogin: () => void;
  logout: () => Promise<void>;
}
const Context = createContext<Auth | null>(null);
export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [open, setOpen] = useState(false);
  const { tr } = usePreferences();
  const close = useCallback(() => setOpen(false), []);
  useEffect(() => {
    getSession()
      .then((v) => setUser(v.user))
      .catch(() => setUser(null));
  }, []);
  return (
    <Context.Provider
      value={{
        user,
        openLogin: () => setOpen(true),
        logout: async () => {
          await signOut();
          setUser(null);
        },
      }}
    >
      {children}
      {open && (
        <Dialog
          label={tr("登录 PaperLoom", "Sign in to PaperLoom")}
          onClose={close}
          className="auth-dialog"
        >
          <LoginForm
            onSignedIn={(value) => {
              setUser(value);
              close();
            }}
          />
        </Dialog>
      )}
    </Context.Provider>
  );
}
export function useAuth() {
  const value = useContext(Context);
  if (!value) throw new Error("AuthProvider required");
  return value;
}
function LoginForm({ onSignedIn }: { onSignedIn: (user: User) => void }) {
  const { tr } = usePreferences();
  const [tab, setTab] = useState<"login" | "register">("login");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (tab === "register") return;
    setError("");
    setBusy(true);
    try {
      const result = await signIn(username, password);
      onSignedIn(result.user);
    } catch (error) {
      setError(
        error instanceof ApiError && error.status === 401
          ? tr(
              "账号或密码不正确，请检查后重试。",
              "The account or password is incorrect. Please try again.",
            )
          : error instanceof ApiError && error.status === 429
            ? tr(
                "尝试次数较多，请稍后再登录。",
                "Too many attempts. Please try again later.",
              )
            : tr(
                "暂时无法连接登录服务，请稍后重试。",
                "The sign-in service is unavailable. Please retry.",
              ),
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <Logo />
      <h2>{tr("登录 PaperLoom", "Sign in to PaperLoom")}</h2>
      <p className="muted">
        {tr(
          "登录后保存文献与自己的阅读笔记。",
          "Sign in to save papers and your reading notes.",
        )}
      </p>
      <div className="auth-tabs" role="tablist">
        <button
          role="tab"
          aria-selected={tab === "login"}
          className={tab === "login" ? "active" : ""}
          onClick={() => {
            setTab("login");
            setError("");
          }}
        >
          {tr("登录", "Sign in")}
        </button>
        <button
          role="tab"
          aria-selected={tab === "register"}
          className={tab === "register" ? "active" : ""}
          onClick={() => {
            setTab("register");
            setError("");
          }}
        >
          {tr("注册", "Create account")}
        </button>
      </div>
      <form onSubmit={submit}>
        <label>
          {tr("账号", "Username")}
          <input
            autoComplete="username"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            placeholder={tr("输入管理员账号", "Enter your admin account")}
            required
          />
        </label>
        <label>
          {tr("密码", "Password")}
          <span className="password-field">
            <input
              type={show ? "text" : "password"}
              autoComplete={
                tab === "login" ? "current-password" : "new-password"
              }
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={tr("输入密码", "Enter your password")}
              required
            />
            <button
              type="button"
              className="icon-button"
              aria-label={
                show
                  ? tr("隐藏密码", "Hide password")
                  : tr("显示密码", "Show password")
              }
              onClick={() => setShow(!show)}
            >
              {show ? <EyeOff size={18} /> : <Eye size={18} />}
            </button>
          </span>
        </label>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        {tab === "register" && (
          <div className="inline-notice">
            <LockKeyhole size={18} />
            <span>
              {tr(
                "当前为邀请体验阶段，注册暂未开放。",
                "Registration is currently closed during the demo.",
              )}
            </span>
          </div>
        )}
        <button
          className="button primary full"
          disabled={busy || tab === "register"}
          type="submit"
        >
          {busy
            ? tr("正在登录…", "Signing in…")
            : tab === "register"
              ? tr("暂未开放注册", "Registration closed")
              : tr("登录", "Sign in")}
        </button>
      </form>
      <p className="auth-foot">
        {tr(
          "无需登录，也可以浏览公开论文。",
          "You can browse public papers without an account.",
        )}
      </p>
    </>
  );
}
