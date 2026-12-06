import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { useLogin, useMe } from "../api/hooks";
import { ErrorAlert } from "../components/ui";

export function LoginPage() {
  const me = useMe();
  const login = useLogin();
  const nav = useNavigate();
  const loc = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const from = (loc.state as { from?: string } | null)?.from ?? "/";

  if (me.data) return <Navigate to={from} replace />;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    login.mutate({ email, password }, { onSuccess: () => nav(from, { replace: true }) });
  };

  return (
    <div className="login-wrap">
      <form className="card login-card stack" onSubmit={submit} aria-label="Entrar">
        <div>
          <div className="brand-mark" style={{ width: 40, height: 40 }}>NF</div>
          <h1>Emissor NFS-e</h1>
          <p className="muted" style={{ margin: 0 }}>ENTHUS Consultoria · acesso restrito</p>
        </div>
        <div className="field">
          <label htmlFor="email">E-mail</label>
          <input id="email" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="password">Senha</label>
          <input id="password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </div>
        <ErrorAlert error={login.error} title="Falha no login." />
        <button className="btn btn-primary" type="submit" disabled={login.isPending}>
          {login.isPending ? "Entrando…" : "Entrar"}
        </button>
      </form>
    </div>
  );
}
