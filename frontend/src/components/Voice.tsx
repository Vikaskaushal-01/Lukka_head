import { Mic, MicOff, MonitorUp, PhoneOff, Volume2 } from "lucide-react";
import { useEffect, useRef } from "react";
import { Link } from "react-router-dom";
import { useVoiceRosters } from "@/hooks/queries";
import { useAuth } from "@/lib/auth";
import { useVoice, type VoicePeer } from "@/lib/voice";
import { Avatar, Spinner } from "./ui";

function useStream<T extends HTMLMediaElement>(stream: MediaStream | null) {
  const ref = useRef<T>(null);
  useEffect(() => {
    if (ref.current) ref.current.srcObject = stream;
  }, [stream]);
  return ref;
}

function PeerAudio({ stream }: { stream: MediaStream }) {
  return <audio ref={useStream<HTMLAudioElement>(stream)} autoPlay />;
}

function Screen({ stream, name }: { stream: MediaStream; name: string }) {
  return (
    <figure className="w-full">
      <video ref={useStream<HTMLVideoElement>(stream)} autoPlay playsInline muted className="max-h-[60vh] w-full rounded-lg bg-black object-contain" />
      <figcaption className="mt-1 text-xs text-muted">{name}</figcaption>
    </figure>
  );
}

function Controls() {
  const { muted, screen, toggleMute, toggleScreen, leave } = useVoice();
  const canShare = !!navigator.mediaDevices && "getDisplayMedia" in navigator.mediaDevices;
  return (
    <div className="flex gap-1">
      <button className="btn-ghost p-2" aria-pressed={muted} title={muted ? "Unmute" : "Mute"} aria-label={muted ? "Unmute" : "Mute"} onClick={toggleMute}>{muted ? <MicOff size={18} className="text-danger" /> : <Mic size={18} />}</button>
      {canShare && <button className="btn-ghost p-2" aria-pressed={!!screen} title={screen ? "Stop sharing" : "Share screen"} aria-label={screen ? "Stop sharing" : "Share screen"} onClick={() => void toggleScreen()}><MonitorUp size={18} className={screen ? "text-ok" : undefined} /></button>}
      <button className="btn-ghost p-2 hover:text-danger" title="Leave call" aria-label="Leave call" onClick={leave}><PhoneOff size={18} /></button>
    </div>
  );
}

/** Lives in the app shell, so a call goes on while you move around the app. */
export function VoiceDock() {
  const { status, peers, channelId, channelName, slug } = useVoice();
  if (status === "idle") return null;
  return (
    <div className="fixed top-14 left-[84px] md:top-auto md:bottom-3 z-40 flex items-center gap-3 rounded-lg border border-line bg-panel px-3 py-1.5 shadow-xl">
      <Link to={`/c/${slug}/ch/${channelId}`} className="text-sm">
        <span className="font-medium text-ok">{status === "joining" ? "Joining" : "In"} {channelName}</span>
        <span className="block text-xs text-faint">{peers.length + 1} in call</span>
      </Link>
      <Controls />
      {peers.map((p) => p.audio && <PeerAudio key={p.id} stream={p.audio} />)}
    </div>
  );
}

export function VoiceRoom({ channelId, name, slug }: { channelId: string; name: string; slug: string }) {
  const voice = useVoice();
  const me = useAuth((s) => s.user);
  const { data: rosters } = useVoiceRosters(slug, true);
  const here = voice.channelId === channelId && voice.status === "connected";
  const waiting = rosters?.[channelId] ?? [];

  if (!here) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center">
        <Volume2 size={40} className="text-faint" />
        <p className="font-semibold">{waiting.length ? `${waiting.map((u) => u.display_name).join(", ")} ${waiting.length === 1 ? "is" : "are"} here` : "Nobody is here yet"}</p>
        {voice.status === "joining" && voice.channelId === channelId ? <Spinner /> : <button className="btn-primary" onClick={() => void voice.join(channelId, name, slug)}>Join voice</button>}
        {voice.error && <p role="alert" className="text-sm text-danger">{voice.error}</p>}
        <p className="max-w-sm text-xs text-faint">Up to 8 people. Calls connect you directly to each other, so others in the call can see your IP address.</p>
      </div>
    );
  }
  return (
    <div className="flex flex-1 flex-col gap-6 overflow-y-auto p-6 pb-20">
      {voice.error && <p role="alert" className="text-sm text-danger">{voice.error}</p>}
      {voice.screen && <Screen stream={voice.screen} name="Your screen" />}
      {voice.peers.map((p) => p.screen && <Screen key={p.id} stream={p.screen} name={`${p.user.display_name}'s screen`} />)}
      <ul className="flex flex-wrap gap-6">
        {me && <li className="flex w-28 flex-col items-center text-center"><Avatar user={me} size={72} /><p className="mt-2 max-w-full truncate text-sm">You{voice.muted && " (muted)"}</p></li>}
        {voice.peers.map((p) => <Person key={p.id} peer={p} />)}
      </ul>
    </div>
  );
}

function Person({ peer }: { peer: VoicePeer }) {
  const note = peer.state === "connected" ? "" : peer.state === "failed" ? "Can't connect" : "Connecting…";
  return (
    <li className="flex w-28 flex-col items-center text-center">
      <Avatar user={peer.user} size={72} />
      <p className="mt-2 max-w-full truncate text-sm">{peer.user.display_name}</p>
      {note && <p className="text-xs text-faint">{note}</p>}
    </li>
  );
}
