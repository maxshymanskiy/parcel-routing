import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, RouterProvider } from "react-router";
import { ApiError } from "./api/client";
import { AuthProvider, useAuth } from "./auth";
import { Layout } from "./Layout";
import { BatchPage } from "./pages/BatchPage";
import { Batches } from "./pages/Batches";
import { Board } from "./pages/Board";
import { IntegrationPage } from "./pages/Integration";
import { Login } from "./pages/Login";
import { Sent } from "./pages/Sent";
import "./styles.css";
import { ToastProvider } from "./ui/Toast";

const client = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      refetchOnWindowFocus: true,
      retry: (failures, error) => !(error instanceof ApiError && error.status < 500) && failures < 2,
    },
  },
});

const router = createBrowserRouter(
  [
    {
      element: <Layout />,
      children: [
        { path: "/", element: <Board />, handle: { title: "Дошка замовлень" } },
        { path: "/batches", element: <Batches />, handle: { title: "Партії" } },
        { path: "/batches/:id", element: <BatchPage />, handle: { title: "Партії" } },
        { path: "/sent", element: <Sent />, handle: { title: "Відправлені" } },
        { path: "/integration", element: <IntegrationPage />, handle: { title: "Інтеграція" } },
        { path: "*", element: <Board />, handle: { title: "Дошка замовлень" } },
      ],
    },
  ],
  { basename: "/cabinet" },
);

function Root() {
  const { status } = useAuth();
  if (status === "checking") return <p className="boot">Перевіряємо сеанс…</p>;
  if (status !== "signed-in") return <Login />;
  return <RouterProvider router={router} />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <ToastProvider>
        <AuthProvider>
          <Root />
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>
  </StrictMode>,
);
