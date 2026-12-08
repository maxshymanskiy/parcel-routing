import { useState, type FormEvent } from "react";
import { useAuth } from "../auth";

export function Login() {
  const { status, message, signIn, signOut } = useAuth();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    const failure = await signIn(String(data.get("username")), String(data.get("password")));
    setBusy(false);
    if (failure) setError(failure);
  }

  return (
    <main className="login-screen">
      <section className="login-panel" aria-labelledby="login-title">
        <a className="brand" href="/">
          <img src="/assets/parcel-mark.svg" alt="" width={36} height={36} />
          Parcel Routing
        </a>
        <h1 id="login-title">Кабінет магазину</h1>
        <p className="muted">Підготовка замовлень, партії та накладні в одному місці.</p>
        {(error || message) && (
          <p className="notice" role="status">
            {error || message}
          </p>
        )}
        {status === "disabled" ? (
          <button type="button" className="button" onClick={() => void signOut()}>
            Вийти
          </button>
        ) : (
          <form className="stack" onSubmit={submit}>
            <label>
              Логін
              <input name="username" autoComplete="username" required autoFocus />
            </label>
            <label>
              Пароль
              <input name="password" type="password" autoComplete="current-password" required />
            </label>
            <button className="button" type="submit" disabled={busy || status === "checking"}>
              {busy ? "Входимо…" : "Увійти"}
            </button>
          </form>
        )}
      </section>
    </main>
  );
}
