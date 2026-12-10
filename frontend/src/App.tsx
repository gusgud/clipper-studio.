import React, { useEffect, useState } from "react";
import { Clapperboard, History as HistoryIcon, LayoutDashboard, PlusCircle, Search, Settings as SettingsIcon } from "lucide-react";
import { api, getToken, msg } from "./api";
import { go, Spinner } from "./ui";
import Auth from "./pages/Auth";
import Dashboard from "./pages/Dashboard";
import { NewProject, UploadPage, UrlPage } from "./pages/NewProject";
import Project from "./pages/Project";
import Editor from "./pages/Editor";
import ExportPage from "./pages/Export";
import HistoryPage from "./pages/History";
import SettingsPage from "./pages/Settings";
import Finder, { FinderResults } from "./pages/Finder";

const NAV = [
  { path: "/", label: "Beranda", icon: LayoutDashboard },
  { path: "/new", label: "Baru", icon: PlusCircle },
  { path: "/finder", label: "AI Finder", icon: Search },
  { path: "/history", label: "Riwayat", icon: HistoryIcon },
  { path: "/settings", label: "Pengaturan", icon: SettingsIcon },
];

function useRoute() {
  const read = () => location.hash.replace(/^#/, "") || "/";
  const [r, setR] = useState(read());
  useEffect(() => {
    const f = () => { setR(read()); window.scrollTo(0, 0); };
    window.addEventListener("hashchange", f);
    return () => window.removeEventListener("hashchange", f);
  }, []);
  return r;
}

function View({ route }: { route: string }) {
  const parts = route.split("/").filter(Boolean);
  if (parts[0] === "new") return parts[1] === "upload" ? <UploadPage /> : parts[1] === "url" ? <UrlPage /> : <NewProject />;
  if (parts[0] === "finder") return parts[1] ? <FinderResults key={parts[1]} id={parts[1]} /> : <Finder />;
  if (parts[0] === "project" && parts[1]) return <Project key={parts[1]} id={parts[1]} />;
  if (parts[0] === "clip" && parts[1]) return <Editor key={parts[1]} id={parts[1]} />;
  if (parts[0] === "export" && parts[1]) return <ExportPage key={parts[1]} id={parts[1]} />;
  if (parts[0] === "history") return <HistoryPage />;
  if (parts[0] === "settings") return <SettingsPage />;
  return <Dashboard />;
}

export default function App() {
  const route = useRoute();
  const [authed, setAuthed] = useState<boolean | null>(null);
  const [connErr, setConnErr] = useState("");

  const check = () => {
    setConnErr("");
    if (!getToken()) { setAuthed(false); return; }
    setAuthed(null);
    api("/dashboard").then(() => setAuthed(true)).catch((e) => {
      // Only the app itself saying 401 means "log in again"; network/proxy trouble must not look like a logout.
      if (e?.status === 401 && e?.viaApp) setAuthed(false);
      else { setConnErr(msg(e)); setAuthed(false); }
    });
  };
  useEffect(check, []);

  if (authed === null) return <Spinner />;
  if (connErr) return (
    <div className="min-h-screen flex items-center justify-center p-4">
      <div className="w-full max-w-sm rounded-2xl bg-surface p-4 space-y-4">
        <div className="font-medium">Tidak bisa menghubungi server</div>
        <div role="alert" className="text-sm text-red-300">{connErr}</div>
        <button className="w-full min-h-12 rounded-xl bg-accent text-white font-medium" onClick={check}>Coba lagi</button>
      </div>
    </div>
  );
  if (!authed) return <Auth onDone={() => setAuthed(true)} />;

  const active = "/" + (route.split("/")[1] || "");
  const activeNav = ["/", "/new", "/finder", "/history", "/settings"].includes(active) ? active : active === "/project" || active === "/clip" || active === "/export" ? "/history" : "/";

  return (
    <div className="app-shell md:flex">
      <aside className="app-sidebar hidden md:flex md:w-64 md:flex-col md:gap-1 md:p-4 md:sticky md:top-0 md:h-screen">
        <div className="app-brand px-3 py-5 text-lg"><span className="app-brand-mark"><Clapperboard size={19} /></span> Clipper Studio</div>
        {NAV.map(({ path, label, icon: Icon }) => (
          <button key={path} onClick={() => go(path)}
            className={`flex items-center gap-3 rounded-xl px-3 min-h-12 text-left ${activeNav === path ? "bg-surface2 text-ink" : "text-muted"}`}>
            <Icon size={20} /> {label}
          </button>
        ))}
      </aside>
      <main className="flex-1 min-w-0 w-full">
        <div className="app-main">
          <header className="app-header md:hidden mb-5">
            <div className="app-brand text-lg"><span className="app-brand-mark"><Clapperboard size={19} /></span> Clipper Studio</div>
            <span className="text-[11px] text-muted rounded-full border border-white/10 px-3 py-1.5">PERSONAL</span>
          </header>
          <View route={route} />
        </div>
      </main>
      <nav className="app-nav md:hidden fixed bottom-0 inset-x-0 grid grid-cols-5 z-20">
        {NAV.map(({ path, label, icon: Icon }) => (
          <button key={path} onClick={() => go(path)} aria-current={activeNav === path ? "page" : undefined}
            className="flex flex-col items-center justify-center gap-1 text-xs">
            <Icon size={21} strokeWidth={activeNav === path ? 2.4 : 1.8} /> {label}
          </button>
        ))}
      </nav>
    </div>
  );
}
