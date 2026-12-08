import { useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { ApiError, onAuthError, request } from "./api/client";
import { setWorkingBatch } from "./api/queries";

type Status = "checking" | "signed-in" | "signed-out" | "disabled";

interface Auth {
  status: Status;
  message: string;
  signIn: (username: string, password: string) => Promise<string | null>;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<Auth | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const [status, setStatus] = useState<Status>("checking");
  const [message, setMessage] = useState("");

  const leave = useCallback(
    (next: Status, text: string) => {
      client.clear();
      setMessage(text);
      setStatus(next);
    },
    [client],
  );

  useEffect(() => {
    request("/orders?state=accepted&limit=1")
      .then(() => setStatus("signed-in"))
      .catch((error) => {
        if (error instanceof ApiError && error.status === 403) leave("disabled", "Доступ до магазину вимкнено.");
        else leave("signed-out", error instanceof ApiError && error.status === 401 ? "" : "Не вдалося відкрити кабінет. Оновіть сторінку.");
      });
    return onAuthError((code) => {
      if (code === 403) leave("disabled", "Доступ до магазину вимкнено.");
      else leave("signed-out", "Сеанс завершився. Увійдіть ще раз.");
    });
  }, [leave]);

  const signIn = useCallback(async (username: string, password: string) => {
    try {
      await request("/auth/login", "POST", new URLSearchParams({ username, password }));
      setMessage("");
      setStatus("signed-in");
      return null;
    } catch (error) {
      if (error instanceof ApiError && error.status === 400) return "Перевірте логін і пароль або доступ магазину.";
      return "Не вдалося з’єднатися з кабінетом. Спробуйте ще раз.";
    }
  }, []);

  const signOut = useCallback(async () => {
    try {
      await request("/auth/logout", "POST");
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 401)) throw error;
    }
    setWorkingBatch(null);
    leave("signed-out", "Ви вийшли з кабінету.");
  }, [leave]);

  return <AuthContext.Provider value={{ status, message, signIn, signOut }}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  return useContext(AuthContext)!;
}
