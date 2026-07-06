import { create } from "zustand";
import { getCurrentUser, loginJson } from "@/api/auth";
import { clearToken, getToken, registerUnauthorizedHandler, setToken } from "@/api/client";
import type { UserOut } from "@/types/api";

interface AuthState {
  user: UserOut | null;
  status: "checking" | "authenticated" | "anonymous";
  error: string | null;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
  bootstrap: () => Promise<void>;
}

export const useAuthStore = create<AuthState>((set) => ({
  user: null,
  status: "checking",
  error: null,

  async login(email, password) {
    set({ error: null });
    const token = await loginJson(email, password);
    setToken(token.access_token);
    const user = await getCurrentUser();
    set({ user, status: "authenticated" });
  },

  logout() {
    clearToken();
    set({ user: null, status: "anonymous" });
  },

  async bootstrap() {
    const token = getToken();
    if (!token) {
      set({ status: "anonymous" });
      return;
    }
    try {
      const user = await getCurrentUser();
      set({ user, status: "authenticated" });
    } catch {
      clearToken();
      set({ user: null, status: "anonymous" });
    }
  },
}));

registerUnauthorizedHandler(() => {
  useAuthStore.setState({ user: null, status: "anonymous" });
});
