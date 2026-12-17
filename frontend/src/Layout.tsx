import { useIsFetching } from "@tanstack/react-query";
import { useState } from "react";
import { NavLink, Outlet, useMatches } from "react-router";
import { useRefreshWork } from "./api/queries";
import { useAuth } from "./auth";
import { Icon, type IconName } from "./ui/Icon";
import { useToast } from "./ui/Toast";
import { WorkingBatchCard } from "./ui/WorkingBatchCard";
import { WorkbenchProvider } from "./workbench/Workbench";

const navigation: { to: string; label: string; icon: IconName; end?: boolean }[] = [
  { to: "/", label: "Дошка", icon: "board", end: true },
  { to: "/batches", label: "Партії", icon: "layers" },
  { to: "/sent", label: "Відправлені", icon: "truck" },
  { to: "/integration", label: "Інтеграція", icon: "plug" },
];

export interface RouteHandle {
  title: string;
}

export function Layout() {
  const { signOut } = useAuth();
  const notify = useToast();
  const refresh = useRefreshWork();
  const fetching = useIsFetching() > 0;
  const [leaving, setLeaving] = useState(false);
  const title = (useMatches().at(-1)?.handle as RouteHandle | undefined)?.title ?? "Кабінет";

  async function logout() {
    setLeaving(true);
    try {
      await signOut();
    } catch {
      notify("Не вдалося вийти. Спробуйте ще раз.", "error");
      setLeaving(false);
    }
  }

  return (
    <div className="shell">
      <aside className="sidebar">
        <a className="brand" href="/">
          <img src="/assets/parcel-mark.svg" alt="" width={32} height={32} />
          <span>Parcel Routing</span>
        </a>
        <nav aria-label="Розділи кабінету">
          <p className="nav-caption">Робота</p>
          {navigation.map((item) => (
            <NavLink key={item.to} to={item.to} end={item.end} className="nav-item">
              <Icon name={item.icon} />
              <span>{item.label}</span>
            </NavLink>
          ))}
          <p className="nav-caption">Довідка</p>
          <a className="nav-item" href="/docs/" target="_blank" rel="noopener">
            <Icon name="book" />
            <span>Документація</span>
          </a>
        </nav>
        <WorkingBatchCard />
        <div className="sidebar-foot">
          <div className="profile">
            <span className="avatar" aria-hidden="true">
              М
            </span>
            <span>
              <strong>Менеджер</strong>
              <small>Кабінет магазину</small>
            </span>
          </div>
          <button type="button" className="nav-item" onClick={logout} disabled={leaving}>
            <Icon name="logout" />
            <span>Вийти</span>
          </button>
        </div>
      </aside>

      <div className="main">
        <header className="topbar">
          <img className="topbar-mark" src="/assets/parcel-mark.svg" alt="" width={30} height={30} />
          <h1>{title}</h1>
          <button
            type="button"
            className="icon-button"
            aria-label="Оновити дані"
            title="Оновити дані"
            data-spinning={fetching || undefined}
            onClick={() => void refresh()}
          >
            <Icon name="refresh" />
          </button>
          <button type="button" className="icon-button topbar-logout" aria-label="Вийти" onClick={logout} disabled={leaving}>
            <Icon name="logout" />
          </button>
        </header>
        <main className="content" id="main-content">
          <WorkbenchProvider>
            <Outlet />
          </WorkbenchProvider>
        </main>
      </div>

      <nav className="tabbar" aria-label="Розділи кабінету">
        {navigation.map((item) => (
          <NavLink key={item.to} to={item.to} end={item.end} className="tab">
            <Icon name={item.icon} size={22} />
            <span>{item.label}</span>
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
