import { useEffect } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { useMe } from "./api/hooks";
import { Layout } from "./components/Layout";
import { IssuerProvider } from "./context/IssuerContext";
import { Loading } from "./components/ui";
import { ClientsPage } from "./pages/ClientsPage";
import { HistoryPage } from "./pages/HistoryPage";
import { IssueDetailPage } from "./pages/IssueDetailPage";
import { LoginPage } from "./pages/LoginPage";
import { MonthlyPage } from "./pages/MonthlyPage";
import { RecurrencesPage } from "./pages/RecurrencesPage";
import { ServiceModelsPage } from "./pages/ServiceModelsPage";
import { SettingsPage } from "./pages/SettingsPage";

function RequireAuth({ children }: { children: JSX.Element }) {
  const me = useMe();
  const loc = useLocation();
  if (me.isLoading) return <Loading label="Verificando sessão…" />;
  if (!me.data) return <Navigate to="/login" replace state={{ from: loc.pathname }} />;
  return children;
}

export default function App() {
  const qc = useQueryClient();
  const nav = useNavigate();
  useEffect(() => {
    const onUnauthorized = () => {
      qc.setQueryData(["me"], null);
      nav("/login");
    };
    window.addEventListener("nfse:unauthorized", onUnauthorized);
    return () => window.removeEventListener("nfse:unauthorized", onUnauthorized);
  }, [qc, nav]);

  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        element={
          <RequireAuth>
            <IssuerProvider>
              <Layout />
            </IssuerProvider>
          </RequireAuth>
        }
      >
        <Route index element={<MonthlyPage />} />
        <Route path="historico" element={<HistoryPage />} />
        <Route path="historico/:id" element={<IssueDetailPage />} />
        <Route path="clientes" element={<ClientsPage />} />
        <Route path="recorrencias" element={<RecurrencesPage />} />
        <Route path="modelos" element={<ServiceModelsPage />} />
        <Route path="configuracoes" element={<SettingsPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
