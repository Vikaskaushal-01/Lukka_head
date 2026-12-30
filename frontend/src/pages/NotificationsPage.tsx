import clsx from "clsx";
import { Bell } from "lucide-react";
import { useEffect } from "react";
import { Link } from "react-router-dom";
import { Avatar, Empty, ErrorText, Spinner } from "@/components/ui";
import { useNotifications } from "@/hooks/queries";
import { api } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { notificationText } from "@/lib/notificationText";

export function NotificationsPage() {
  const { data, error } = useNotifications();
  const hasUnread = data?.some((n) => !n.read_at) ?? false;

  // Seeing the list is reading it. The list itself isn't refetched, so new ones stay marked.
  useEffect(() => {
    if (hasUnread) api("/notifications/read", { method: "POST" }).catch(() => undefined);
  }, [hasUnread, data]);

  return (
    <div className="flex-1 overflow-y-auto bg-surface">
      <div className="mx-auto max-w-2xl px-6 py-8">
        <h1 className="mb-4 text-xl font-bold">Notifications</h1>
        {!data ? (
          error ? <ErrorText error={error} /> : <Spinner />
        ) : !data.length ? (
          <Empty icon={<Bell size={36} />} title="No notifications yet">Mentions, replies, new followers and comments on your issues show up here.</Empty>
        ) : (
          <ul className="card divide-y divide-line">
            {data.map((n) => (
              <li key={n.id}>
                <Link to={n.data.link ?? "/"} className="flex gap-3 px-4 py-3 hover:bg-raised/40">
                  <Avatar user={n.actor} size={32} />
                  <div className="min-w-0 flex-1 text-sm">
                    <p className={clsx(!n.read_at && "font-semibold")}>{n.actor.display_name} {notificationText(n)}</p>
                    {n.data.excerpt && <p className="truncate text-muted">{n.data.excerpt}</p>}
                  </div>
                  <span className="shrink-0 text-xs text-faint">{timeAgo(n.created_at)}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
