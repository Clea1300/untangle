import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import "./index.css";
import { api, type Me } from "./api";
import Layout from "./components/Layout";
import { AppProvider } from "./state";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Projects from "./pages/Projects";
import ImportStudio from "./pages/ImportStudio";
import Separation from "./pages/Separation";
import Background from "./pages/Background";
import Enhance from "./pages/Enhance";
import Stickers from "./pages/Stickers";
import Patterns from "./pages/Patterns";
import Papers from "./pages/Papers";
import Previews from "./pages/Previews";
import Packages from "./pages/Packages";
import Listings from "./pages/Listings";
import Quality from "./pages/Quality";
import Jobs from "./pages/Jobs";
import Agents from "./pages/Agents";
import Approvals from "./pages/Approvals";
import SettingsPage from "./pages/Settings";
import { Loader2 } from "lucide-react";

function App() {
  const [me, setMe] = useState<Me | null>(null);
  const [checked, setChecked] = useState(false);

  useEffect(() => {
    api.get<Me>("/api/auth/me").then(setMe).catch(() => setMe(null)).finally(() => setChecked(true));
    const onUnauth = () => setMe(null);
    window.addEventListener("clipforge:unauthorized", onUnauth);
    return () => window.removeEventListener("clipforge:unauthorized", onUnauth);
  }, []);

  if (!checked)
    return <div className="grid h-full place-items-center"><Loader2 className="h-8 w-8 animate-spin text-gold-400" /></div>;
  if (!me) return <Login onLogin={setMe} />;

  return (
    <AppProvider me={me} setMe={setMe}>
      <Layout>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/projects" element={<Projects />} />
          <Route path="/import" element={<ImportStudio />} />
          <Route path="/separate" element={<Separation />} />
          <Route path="/background" element={<Background />} />
          <Route path="/enhance" element={<Enhance />} />
          <Route path="/stickers" element={<Stickers />} />
          <Route path="/patterns" element={<Patterns />} />
          <Route path="/papers" element={<Papers />} />
          <Route path="/previews" element={<Previews />} />
          <Route path="/packages" element={<Packages />} />
          <Route path="/listings" element={<Listings />} />
          <Route path="/quality" element={<Quality />} />
          <Route path="/approvals" element={<Approvals />} />
          <Route path="/jobs" element={<Jobs />} />
          <Route path="/agents" element={<Agents />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="*" element={<Dashboard />} />
        </Routes>
      </Layout>
    </AppProvider>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
);
