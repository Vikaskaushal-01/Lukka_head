import { Hash, Megaphone, Volume2 } from "lucide-react";
import { useParams } from "react-router-dom";
import { ChatView } from "@/components/ChatView";
import { Empty } from "@/components/ui";
import { atLeast } from "@/lib/types";
import { useCommunityContext } from "./CommunityLayout";

export function ChannelPage() {
  const { channelId = "" } = useParams();
  const community = useCommunityContext();
  const channel = community.channels.find((c) => c.id === channelId);

  if (!channel) return <Empty icon={<Hash size={40} />} title="Channel not found" />;

  const isMod = atLeast(community.my_role, "moderator");
  const Icon = channel.kind === "announcement" ? Megaphone : channel.kind === "voice" ? Volume2 : Hash;

  return (
    <>
      <header className="flex h-12 shrink-0 items-center gap-2 border-b border-line px-4">
        <Icon size={20} className="text-faint" />
        <h1 className="font-semibold">{channel.name}</h1>
        {channel.topic && (
          <>
            <span className="mx-1 h-5 w-px bg-line" />
            <p className="truncate text-sm text-muted">{channel.topic}</p>
          </>
        )}
      </header>
      {channel.kind === "voice" ? (
        <Empty icon={<Volume2 size={40} />} title="Voice rooms are coming soon">
          Drop-in voice and screen sharing for pair programming are next on the roadmap.
        </Empty>
      ) : (
        <ChatView
          key={channel.id}
          channelId={channel.id}
          kind={channel.kind === "announcement" ? "announcement" : "text"}
          placeholder={`Message #${channel.name}`}
          canWrite={channel.kind !== "announcement" || isMod}
          canModerate={isMod}
          readOnlyReason="Only moderators can post in announcement channels."
          emptyTitle={`Welcome to #${channel.name}`}
        />
      )}
    </>
  );
}
