import { useId, useState } from "react";
import { Eye, EyeOff, LockKeyhole } from "lucide-react";
import { ApiError } from "../../shared/api";
import { Logo } from "../../shared/Logo";
import { usePreferences } from "../settings/preferences";

export type AuthMode = "login" | "register";
export type RegistrationStatus = "checking" | "open" | "closed" | "unavailable";
type ErrorCode =
  | "invalid_credentials"
  | "invalid_username"
  | "weak_password"
  | "password_mismatch"
  | "username_taken"
  | "rate_limited"
  | "invalid_registration_request"
  | "login_unavailable"
  | "registration_unavailable";

const modes = ["login", "register"] as const;
const usernamePattern = /^[A-Za-z0-9][A-Za-z0-9_-]{2,31}$/;

function failure(mode: AuthMode, error: unknown): ErrorCode | null {
  if (!(error instanceof ApiError)) {
    return mode === "register" ? "registration_unavailable" : "login_unavailable";
  }
  if (error.status === 429) return "rate_limited";
  if (mode === "login") {
    return error.status === 401 ? "invalid_credentials" : "login_unavailable";
  }
  switch (error.code) {
    case "registration_closed":
      return null;
    case "invalid_username":
    case "weak_password":
    case "username_taken":
    case "invalid_registration_request":
      return error.code;
    default:
      return error.status === 409 ? "username_taken" : "registration_unavailable";
  }
}

export function AuthForm({
  initialMode,
  registration,
  workingMode,
  onSubmit,
  onCheckRegistration,
}: {
  initialMode: AuthMode;
  registration: RegistrationStatus;
  workingMode: AuthMode | null;
  onSubmit: (mode: AuthMode, username: string, password: string) => Promise<void>;
  onCheckRegistration: () => Promise<void>;
}) {
  const { tr } = usePreferences();
  const id = useId();
  const [mode, setMode] = useState<AuthMode>(workingMode ?? initialMode);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [show, setShow] = useState(false);
  const [error, setError] = useState<ErrorCode | null>(null);
  const busy = workingMode !== null;
  const signingUp = mode === "register";
  const inactiveRegistration = signingUp && registration !== "open";
  const usernameHelp = tr(
    "3–32 个字符，可用字母、数字、下划线和连字符，首位须为字母或数字。",
    "Use 3–32 letters, numbers, underscores or hyphens. Start with a letter or number.",
  );
  const passwordHelp = tr(
    "使用 8–128 个字符，至少含一个非空白字符，且不含控制字符。",
    "Use 8–128 characters with at least one non-whitespace character and no control characters.",
  );
  const messages: Record<ErrorCode, string> = {
    invalid_credentials: tr("账号或密码不正确，请检查后重试。", "The username or password is incorrect."),
    invalid_username: usernameHelp,
    weak_password: passwordHelp,
    password_mismatch: tr("两次输入的密码不一致。", "The passwords do not match."),
    username_taken: tr("该账号已被使用，请换一个。", "This username is already taken."),
    rate_limited: signingUp
      ? tr("注册尝试过多，请稍后重试。", "Too many registration attempts. Try again later.")
      : tr("登录尝试过多，请稍后重试。", "Too many sign-in attempts. Try again later."),
    invalid_registration_request: tr("请检查账号和密码后重新提交。", "Check your username and password and try again."),
    login_unavailable: tr("暂时无法连接登录服务，请稍后重试。", "The sign-in service is unavailable. Try again later."),
    registration_unavailable: tr("暂时无法连接注册服务，请稍后重试。", "The registration service is unavailable. Try again later."),
  };
  const fieldErrors = {
    username: error === "invalid_username" || error === "username_taken",
    password: error === "weak_password",
    confirmation: error === "password_mismatch",
  };
  const errorId = id + "-error";

  function select(next: AuthMode) {
    if (busy || next === mode) return;
    setMode(next);
    setPassword("");
    setConfirmation("");
    setShow(false);
    setError(null);
  }

  function handleTabKeys(event: React.KeyboardEvent<HTMLDivElement>) {
    if (busy || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const next = event.key === "Home" ? "login" : event.key === "End" ? "register" : signingUp ? "login" : "register";
    select(next);
    const tabs = event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="tab"]');
    tabs[next === "login" ? 0 : 1]?.focus();
  }

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || inactiveRegistration) return;
    setError(null);
    if (signingUp) {
      if (!usernamePattern.test(username.trim())) {
        setError("invalid_username");
        event.currentTarget.querySelector<HTMLInputElement>('[autocomplete="username"]')?.focus();
        return;
      }
      const length = [...password].length;
      if (length < 8 || length > 128 || /^[\p{White_Space}]+$/u.test(password) || /[\p{Cc}\p{Cs}]/u.test(password)) {
        setError("weak_password");
        event.currentTarget.querySelector<HTMLInputElement>('[autocomplete="new-password"]')?.focus();
        return;
      }
      if (password !== confirmation) {
        setError("password_mismatch");
        event.currentTarget.querySelector<HTMLInputElement>('[name="passwordConfirmation"]')?.focus();
        return;
      }
    }
    try {
      await onSubmit(mode, signingUp ? username.trim() : username, password);
    } catch (error) {
      setError(failure(mode, error));
    }
  }

  return (
    <>
      <Logo />
      <h2>{signingUp ? tr("创建 PaperLoom 账户", "Create your PaperLoom account") : tr("登录 PaperLoom", "Sign in to PaperLoom")}</h2>
      <div className="auth-tabs" role="tablist" aria-label={tr("账户操作", "Account actions")} onKeyDown={handleTabKeys}>
        {modes.map((item) => (
          <button
            key={item}
            id={id + "-" + item}
            type="button"
            role="tab"
            aria-controls={id + "-" + item + "-panel"}
            aria-selected={item === mode}
            aria-disabled={busy}
            tabIndex={item === mode ? 0 : -1}
            className={item === mode ? "active" : ""}
            onClick={() => select(item)}
          >
            {item === "login" ? tr("登录", "Sign in") : tr("注册", "Create account")}
          </button>
        ))}
      </div>
      <div id={id + "-" + (signingUp ? "login" : "register") + "-panel"} role="tabpanel" aria-labelledby={id + "-" + (signingUp ? "login" : "register")} hidden />
      <div id={id + "-" + mode + "-panel"} role="tabpanel" aria-labelledby={id + "-" + mode}>
        {inactiveRegistration ? (
          <div className="auth-status">
            {registration === "closed" ? (
              <p className="auth-notice" role="status">
                <LockKeyhole size={18} aria-hidden="true" />
                {tr("当前未开放注册。", "Registration is currently closed.")}
              </p>
            ) : registration === "checking" ? (
              <p className="auth-notice" role="status">{tr("正在查询注册状态…", "Checking registration availability…")}</p>
            ) : (
              <>
                <p className="auth-notice" role="status">{tr("暂时无法查询注册状态。", "Registration availability could not be checked.")}</p>
                <button className="button secondary" type="button" onClick={() => void onCheckRegistration()}>
                  {tr("重试", "Retry")}
                </button>
              </>
            )}
          </div>
        ) : (
          <form onSubmit={submit} aria-busy={busy}>
            <div className="auth-field">
              <label htmlFor={id + "-username"}>{tr("账号", "Username")}</label>
              <input
                id={id + "-username"}
                name="username"
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                value={username}
                onChange={(event) => { setUsername(event.target.value); setError(null); }}
                aria-invalid={fieldErrors.username}
                aria-describedby={fieldErrors.username ? errorId : signingUp ? id + "-username-help" : undefined}
                disabled={busy}
                required
              />
              {signingUp && <p id={id + "-username-help"} className="auth-help">{usernameHelp}</p>}
            </div>
            <div className="auth-field">
              <label htmlFor={id + "-password"}>{tr("密码", "Password")}</label>
              <div className="password-field">
                <input
                  id={id + "-password"}
                  name="password"
                  type={show ? "text" : "password"}
                  autoComplete={signingUp ? "new-password" : "current-password"}
                  value={password}
                  onChange={(event) => { setPassword(event.target.value); setError(null); }}
                  aria-invalid={fieldErrors.password}
                  aria-describedby={fieldErrors.password ? errorId : signingUp ? id + "-password-help" : undefined}
                  disabled={busy}
                  required
                />
                <button
                  type="button"
                  className="icon-button"
                  aria-label={show ? tr("隐藏密码", "Hide password") : tr("显示密码", "Show password")}
                  onClick={() => setShow(!show)}
                  disabled={busy}
                >
                  {show ? <EyeOff size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}
                </button>
              </div>
              {signingUp && <p id={id + "-password-help"} className="auth-help">{passwordHelp}</p>}
            </div>
            {signingUp && (
              <div className="auth-field">
                <label htmlFor={id + "-confirm"}>{tr("确认密码", "Confirm password")}</label>
                <input
                  id={id + "-confirm"}
                  name="passwordConfirmation"
                  type="password"
                  autoComplete="new-password"
                  value={confirmation}
                  onChange={(event) => { setConfirmation(event.target.value); setError(null); }}
                  aria-invalid={fieldErrors.confirmation}
                  aria-describedby={fieldErrors.confirmation ? errorId : undefined}
                  disabled={busy}
                  required
                />
              </div>
            )}
            {error && <p id={errorId} className="form-error" role="alert">{messages[error]}</p>}
            <button className="button primary full" disabled={busy} type="submit">
              {workingMode === "register"
                ? tr("正在注册…", "Creating account…")
                : workingMode === "login"
                  ? tr("正在登录…", "Signing in…")
                  : signingUp
                    ? tr("注册并登录", "Create account and sign in")
                    : tr("登录", "Sign in")}
            </button>
          </form>
        )}
      </div>
    </>
  );
}
