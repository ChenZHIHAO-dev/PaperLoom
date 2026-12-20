import { api } from "../../shared/api";
import type { User } from "../../shared/types";

interface Session<T> {
  user: T;
  registration_open: boolean;
}

export const getSession = () => api<Session<User | null>>("/auth/me");
export const signIn = (username: string, password: string) =>
  api<Session<User>>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
export const register = (username: string, password: string) =>
  api<Session<User>>("/auth/register", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
export const signOut = () => api<void>("/auth/logout", { method: "POST" });
