import { create } from "zustand";
import { api, onAuthChange, refreshSession, setSession } from "./api";
import { realtime } from "./realtime";
import type { AuthOut, UserMe } from "./types";

interface AuthState {
  user: UserMe | null;
  ready: boolean; // finished the initial session restore
  bootstrap: () => Promise<void>;
  login: (login: string, password: string) => Promise<void>;
  register: (data: { username: string; email: string; password: string; display_name?: string }) => Promise<void>;
  logout: () => Promise<void>;
  setUser: (user: UserMe) => void;
}

export const useAuth = create<AuthState>((set) => {
  onAuthChange((user) => {
    set({ user });
    if (user) realtime.start();
    else realtime.stop();
  });

  return {
    user: null,
    ready: false,
    async bootstrap() {
      await refreshSession();
      set({ ready: true });
    },
    async login(login, password) {
      setSession(await api<AuthOut>("/auth/login", { method: "POST", body: { login, password } }));
    },
    async register(data) {
      setSession(await api<AuthOut>("/auth/register", { method: "POST", body: data }));
    },
    async logout() {
      await api("/auth/logout", { method: "POST" }).catch(() => undefined);
      setSession(null);
    },
    setUser(user) {
      set({ user });
    },
  };
});
