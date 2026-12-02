import { api } from "../../shared/api";
import type { User } from "../../shared/types";
export const getSession = () => api<{ user: User | null }>("/auth/me");
export const signIn = (username: string, password: string) =>
  api<{ user: User }>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
export const signOut = () => api<void>("/auth/logout", { method: "POST" });
