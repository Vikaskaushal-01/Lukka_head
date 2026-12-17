import { useQuery } from "@tanstack/react-query";
import { Compass, Search, Users } from "lucide-react";
import { useDeferredValue, useState } from "react";
import { Link } from "react-router-dom";
import { Avatar, CommunityIcon, Empty, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Community, UserPublic } from "@/lib/types";

export function Home() {
  const user = useAuth((s) => s.user);
  const [q, setQ] = useState("");
  const [skill, setSkill] = useState("");
  const dq = useDeferredValue(q);
  const dskill = useDeferredValue(skill);

  const communities = useQuery({
    queryKey: ["explore", dq],
    queryFn: () => api<Community[]>("/communities", { query: { q: dq } }),
  });
  const people = useQuery({
    queryKey: ["people", dskill],
    queryFn: () => api<UserPublic[]>("/users", { query: { skill: dskill.trim(), limit: 12 } }),
  });

  return (
    <div className="flex-1 overflow-y-auto bg-surface">
      <div className="bg-[radial-gradient(ellipse_at_top_left,_#312e81_0%,_transparent_60%)] px-8 pt-12 pb-10">
        <h1 className="text-3xl font-bold">Hey {user?.display_name} 👋</h1>
        <p className="mt-2 max-w-xl text-muted">Find a project to join, a team to build with, or start your own community.</p>
        <div className="relative mt-6 max-w-lg">
          <Search size={18} className="absolute top-1/2 left-3 -translate-y-1/2 text-faint" />
          <input className="input py-2.5 pl-10" placeholder="Search communities" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search communities" />
        </div>
      </div>

      <section className="px-8 pb-10">
        <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold tracking-wide text-muted uppercase"><Compass size={16} /> Explore communities</h2>
        {communities.isPending ? (
          <Spinner />
        ) : !communities.data?.length ? (
          <div className="card"><Empty icon={<Compass size={36} />} title="No communities found">Be the first: create one with the + in the sidebar.</Empty></div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {communities.data.map((c) => (
              <Link key={c.id} to={`/c/${c.slug}`} className="card overflow-hidden transition-colors hover:border-accent/60">
                <div className="h-14 bg-gradient-to-r from-accent/40 to-sky-500/20" />
                <div className="px-4 pb-4">
                  <CommunityIcon name={c.name} iconUrl={c.icon_url} size={48} className="-mt-6 rounded-xl border-4 border-panel" />
                  <h3 className="mt-2 font-semibold">{c.name}</h3>
                  <p className="mt-1 line-clamp-2 min-h-10 text-sm text-muted">{c.description || "No description yet."}</p>
                  <p className="mt-3 flex items-center gap-1.5 text-xs text-faint"><Users size={13} /> {c.member_count.toLocaleString()} members</p>
                </div>
              </Link>
            ))}
          </div>
        )}
      </section>

      <section className="px-8 pb-12">
        <div className="mb-3 flex flex-wrap items-center gap-3">
          <h2 className="flex items-center gap-2 text-sm font-semibold tracking-wide text-muted uppercase"><Users size={16} /> Find teammates</h2>
          <input className="input w-56 py-1.5" placeholder="Filter by skill, e.g. python" value={skill} onChange={(e) => setSkill(e.target.value)} aria-label="Filter developers by skill" />
        </div>
        {people.isPending ? (
          <Spinner />
        ) : !people.data?.length ? (
          <p className="text-sm text-muted">No developers match that skill yet.</p>
        ) : (
          <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
            {people.data.map((u) => (
              <Link key={u.id} to={`/u/${u.username}`} className="card flex flex-col items-center p-4 text-center transition-colors hover:border-accent/60">
                <Avatar user={u} size={56} />
                <p className="mt-2 truncate text-sm font-semibold">{u.display_name}</p>
                <p className="truncate text-xs text-faint">@{u.username}</p>
              </Link>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
