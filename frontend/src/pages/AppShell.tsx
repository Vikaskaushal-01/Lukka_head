import clsx from "clsx";
import { Compass, LogOut, Plus } from "lucide-react";
import { useState } from "react";
import { Link, NavLink, Outlet, useMatch } from "react-router-dom";
import { CreateCommunityModal } from "@/components/CreateCommunityModal";
import { Avatar, CommunityIcon } from "@/components/ui";
import { useMyCommunities } from "@/hooks/queries";
import { useAuth } from "@/lib/auth";

/** Left rail of community icons, like a server list. */
export function AppShell() {
  const { user, logout } = useAuth();
  const { data: communities = [] } = useMyCommunities();
  const [creating, setCreating] = useState(false);
  const active = useMatch("/c/:slug/*")?.params.slug;

  return (
    <div className="flex h-full">
      <nav aria-label="Communities" className="flex w-[72px] shrink-0 flex-col items-center gap-2 overflow-y-auto bg-rail py-3">
        <NavLink to="/" end title="Home" className={({ isActive }) => clsx("rail-item flex h-12 w-12 items-center justify-center rounded-2xl transition-all", isActive ? "rounded-xl bg-accent text-white" : "bg-surface text-muted hover:rounded-xl hover:bg-accent hover:text-white")}>
          <Compass size={22} />
        </NavLink>
        <div className="my-1 h-px w-8 bg-line" />
        {communities.map((c) => (
          <Link key={c.id} to={`/c/${c.slug}`} title={c.name} className="relative">
            <span className={clsx("absolute top-1/2 -left-3 w-1 -translate-y-1/2 rounded-r bg-ink transition-all", active === c.slug ? "h-10" : "h-0")} />
            <CommunityIcon name={c.name} iconUrl={c.icon_url} className={clsx("transition-all", active === c.slug ? "rounded-xl" : "rounded-2xl hover:rounded-xl")} />
          </Link>
        ))}
        <button onClick={() => setCreating(true)} title="Create a community" className="flex h-12 w-12 items-center justify-center rounded-2xl bg-surface text-ok transition-all hover:rounded-xl hover:bg-ok hover:text-white">
          <Plus size={22} />
        </button>
        <div className="flex-1" />
        {user && (
          <Link to={`/u/${user.username}`} title="Your profile">
            <Avatar user={user} size={40} />
          </Link>
        )}
        <button onClick={() => void logout()} title="Log out" className="btn-ghost p-2">
          <LogOut size={18} />
        </button>
      </nav>
      <main className="flex min-w-0 flex-1">
        <Outlet />
      </main>
      {creating && <CreateCommunityModal onClose={() => setCreating(false)} />}
    </div>
  );
}
