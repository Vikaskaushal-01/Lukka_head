import { lazy, Suspense, useEffect } from "react";
import { Navigate, Outlet, Route, Routes, useLocation } from "react-router-dom";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { Spinner } from "./components/ui";
import { useAuth } from "./lib/auth";
import { AppShell } from "./pages/AppShell";
import { AuthPage } from "./pages/AuthPage";
import { Landing } from "./pages/Landing";

const Dashboard = lazy(() => import("./pages/Dashboard").then((m) => ({ default: m.Dashboard })));
const Home = lazy(() => import("./pages/Home").then((m) => ({ default: m.Home })));
const SettingsPage = lazy(() => import("./pages/SettingsPage").then((m) => ({ default: m.SettingsPage })));
const InvitePage = lazy(() => import("./pages/InvitePage").then((m) => ({ default: m.InvitePage })));
const NotificationsPage = lazy(() => import("./pages/NotificationsPage").then((m) => ({ default: m.NotificationsPage })));
const MessagesPage = lazy(() => import("./pages/MessagesPage").then((m) => ({ default: m.MessagesPage })));
const ForgotPage = lazy(() => import("./pages/EmailPages").then((m) => ({ default: m.ForgotPage })));
const ResetPage = lazy(() => import("./pages/EmailPages").then((m) => ({ default: m.ResetPage })));
const VerifyPage = lazy(() => import("./pages/EmailPages").then((m) => ({ default: m.VerifyPage })));
const ProfilePage = lazy(() => import("./pages/ProfilePage").then((m) => ({ default: m.ProfilePage })));
const CommunityLayout = lazy(() => import("./pages/CommunityLayout").then((m) => ({ default: m.CommunityLayout })));
const CommunityHome = lazy(() => import("./pages/CommunityHome").then((m) => ({ default: m.CommunityHome })));
const CommunityManage = lazy(() => import("./pages/CommunityManage").then((m) => ({ default: m.CommunityManage })));
const ChannelPage = lazy(() => import("./pages/ChannelPage").then((m) => ({ default: m.ChannelPage })));
const ReposPage = lazy(() => import("./pages/ReposPage").then((m) => ({ default: m.ReposPage })));
const RepoPage = lazy(() => import("./pages/RepoPage").then((m) => ({ default: m.RepoPage })));
const IssuePage = lazy(() => import("./pages/IssuePage").then((m) => ({ default: m.IssuePage })));

function Loading() {
  return (
    <div className="flex h-full flex-1 items-center justify-center">
      <Spinner className="h-8 w-8" />
    </div>
  );
}

function RequireAuth() {
  const user = useAuth((s) => s.user);
  const location = useLocation();
  if (user) return <Outlet />;
  if (location.pathname === "/") return <Landing />;
  return <Navigate to="/login" replace state={{ from: location.pathname }} />;
}

export function App() {
  const { ready, bootstrap } = useAuth();

  useEffect(() => {
    void bootstrap();
  }, [bootstrap]);

  if (!ready) return <Loading />;

  return (
    <ErrorBoundary>
      <Suspense fallback={<Loading />}>
        <Routes>
          <Route path="/login" element={<AuthPage mode="login" />} />
          <Route path="/register" element={<AuthPage mode="register" />} />
          <Route path="/forgot" element={<ForgotPage />} />
          <Route path="/reset" element={<ResetPage />} />
          <Route path="/verify" element={<VerifyPage />} />
          <Route element={<RequireAuth />}>
            <Route path="invite/:code" element={<InvitePage />} />
            <Route element={<AppShell />}>
              <Route index element={<Dashboard />} />
              <Route path="explore" element={<Home />} />
              <Route path="notifications" element={<NotificationsPage />} />
              <Route path="messages" element={<MessagesPage />} />
              <Route path="messages/:channelId" element={<MessagesPage />} />
              <Route path="settings" element={<SettingsPage />} />
              <Route path="u/:username" element={<ProfilePage />} />
              <Route path="c/:slug" element={<CommunityLayout />}>
                <Route index element={<CommunityHome />} />
                <Route path="manage" element={<CommunityManage />} />
                <Route path="ch/:channelId" element={<ChannelPage />} />
                <Route path="repos" element={<ReposPage />} />
                <Route path="repos/:repo" element={<RepoPage />} />
                <Route path="repos/:repo/issues/:number" element={<IssuePage />} />
              </Route>
            </Route>
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    </ErrorBoundary>
  );
}
