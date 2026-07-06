import { apiClient } from "@/api/client";
import type { Token, UserOut } from "@/types/api";

export async function loginJson(email: string, password: string): Promise<Token> {
  const { data } = await apiClient.post<Token>("/auth/login-json", { email, password });
  return data;
}

export async function getCurrentUser(): Promise<UserOut> {
  const { data } = await apiClient.get<UserOut>("/auth/me");
  return data;
}
