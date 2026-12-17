import { useEffect } from "react";
import { Navigate, Outlet, Route, Routes, useLocation } from "react-router-dom";
import { Spinner } from "./components/ui";
import { useAuth } from "./lib/auth";
import { AppShell } from "./pages/AppShell";
import { AuthPage } from "./pages/AuthPage";
import { ChannelPage } from "./pages/ChannelPage";
import { CommunityHome } from "./pages/CommunityHome";
import { CommunityLayout } from "./pages/CommunityLayout";
import { Home } from "./pages/Home";
import { IssuePage } from "./pages/IssuePage";
import { ProfilePage } from "./pages/ProfilePage";
import { RepoPage } from "./pages/RepoPage";
import { ReposPage } from "./pages/ReposPage";

function RequireAuth() {
  const user = useAuth((s) => s.user);
  const location = useLocation();
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return <Outlet />;
}

export function App() {
  const { ready, bootstrap } = useAuth();

  useEffect(() => {
    void bootstrap();
  }, [bootstrap]);

  if (!ready) {
    return (
      <div className="flex h-full items-center justify-center">
        <Spinner className="h-8 w-8" />
      </div>
    );
  }

  return (
    <Routes>
      <Route path="/login" element={<AuthPage mode="login" />} />
      <Route path="/register" element={<AuthPage mode="register" />} />
      <Route element={<RequireAuth />}>
        <Route element={<AppShell />}>
          <Route index element={<Home />} />
          <Route path="u/:username" element={<ProfilePage />} />
          <Route path="c/:slug" element={<CommunityLayout />}>
            <Route index element={<CommunityHome />} />
            <Route path="ch/:channelId" element={<ChannelPage />} />
            <Route path="repos" element={<ReposPage />} />
            <Route path="repos/:repo" element={<RepoPage />} />
            <Route path="repos/:repo/issues/:number" element={<IssuePage />} />
          </Route>
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
