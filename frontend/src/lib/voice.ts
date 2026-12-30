import { create } from "zustand";
import { onAuthChange } from "./api";
import { realtime } from "./realtime";
import type { UserPublic } from "./types";

/**
 * Voice calls. Audio and shared screens go directly between browsers over WebRTC; our socket
 * only carries the setup messages. Uses the "perfect negotiation" pattern, so either side can
 * start or change the connection at any time: https://www.w3.org/TR/webrtc/#perfect-negotiation-example
 */

export interface VoicePeer {
  id: string;
  user: UserPublic;
  state: RTCPeerConnectionState;
  audio: MediaStream | null;
  screen: MediaStream | null;
}

interface VoiceState {
  status: "idle" | "joining" | "connected";
  channelId: string | null;
  channelName: string;
  slug: string;
  peers: VoicePeer[];
  muted: boolean;
  screen: MediaStream | null; // the one you share
  error: string;
  join: (channelId: string, channelName: string, slug: string) => Promise<void>;
  leave: () => void;
  toggleMute: () => void;
  toggleScreen: () => Promise<void>;
}

interface Signal {
  channel_id: string;
  from: string;
  user: UserPublic;
  data: { description?: RTCSessionDescriptionInit; candidate?: RTCIceCandidateInit };
}

interface Ready {
  channel_id: string;
  peer_id: string;
  peers: { peer_id: string; user: UserPublic }[];
  ice_servers: RTCIceServer[];
}

interface Link {
  pc: RTCPeerConnection;
  onSignal: (data: Signal["data"]) => Promise<void>;
}

const links = new Map<string, Link>();
let mic: MediaStream | null = null;
let myPeerId = "";
let iceServers: RTCIceServer[] = [];
let stopListening: (() => void)[] = [];

export const useVoice = create<VoiceState>((set, get) => ({
  status: "idle",
  channelId: null,
  channelName: "",
  slug: "",
  peers: [],
  muted: false,
  screen: null,
  error: "",

  async join(channelId, channelName, slug) {
    get().leave();
    set({ status: "joining", channelId, channelName, slug, error: "" });
    try {
      if (!navigator.mediaDevices) throw new Error("Voice only works over https.");
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      if (get().status !== "joining" || get().channelId !== channelId) {
        stream.getTracks().forEach((t) => t.stop()); // left while the browser was asking
        return;
      }
      mic = stream;
      realtime.send({ op: "voice.join", channel_id: channelId });
    } catch (err) {
      const name = (err as Error).name;
      const error =
        name === "NotAllowedError" ? "Allow the microphone in your browser to join." : name === "NotFoundError" ? "No microphone was found." : (err as Error).message;
      set({ status: "idle", channelId: null, error });
    }
  },

  leave() {
    if (get().status === "idle") return;
    realtime.send({ op: "voice.leave" });
    hangUp();
    mic?.getTracks().forEach((t) => t.stop());
    mic = null;
    get().screen?.getTracks().forEach((t) => t.stop());
    set({ status: "idle", channelId: null, muted: false, screen: null });
  },

  toggleMute() {
    const muted = !get().muted;
    mic?.getAudioTracks().forEach((t) => (t.enabled = !muted));
    set({ muted });
  },

  async toggleScreen() {
    const current = get().screen;
    if (current) return stopScreen(current);
    try {
      const screen = await navigator.mediaDevices.getDisplayMedia({ video: true });
      if (get().status !== "connected") return screen.getTracks().forEach((t) => t.stop());
      set({ screen });
      for (const track of screen.getTracks()) {
        track.onended = () => stopScreen(screen); // the browser's own "Stop sharing" button
        links.forEach(({ pc }) => pc.addTrack(track, screen));
      }
    } catch (err) {
      // NotAllowedError just means the picker was cancelled.
      if ((err as Error).name !== "NotAllowedError") set({ error: "Your browser can't share its screen." });
    }
  },
}));

function stopScreen(screen: MediaStream) {
  if (useVoice.getState().screen !== screen) return;
  const tracks = new Set<MediaStreamTrack | null>(screen.getTracks());
  links.forEach(({ pc }) => pc.getSenders().forEach((s) => s.track && tracks.has(s.track) && pc.removeTrack(s)));
  screen.getTracks().forEach((t) => t.stop());
  useVoice.setState({ screen: null });
}

function hangUp() {
  stopListening.forEach((stop) => stop());
  stopListening = [];
  links.forEach(({ pc }) => pc.close());
  links.clear();
  useVoice.setState({ peers: [] });
}

function patchPeer(id: string, change: Partial<VoicePeer>) {
  useVoice.setState((s) => ({ peers: s.peers.map((p) => (p.id === id ? { ...p, ...change } : p)) }));
}

function dropPeer(id: string) {
  links.get(id)?.pc.close();
  links.delete(id);
  useVoice.setState((s) => ({ peers: s.peers.filter((p) => p.id !== id) }));
}

function connect(id: string, user: UserPublic): Link {
  const pc = new RTCPeerConnection({ iceServers });
  const polite = myPeerId < id; // when both sides start at once, the polite one gives way
  let makingOffer = false;
  let ignoringOffer = false;
  const send = (data: Signal["data"]) => realtime.send({ op: "voice.signal", to: id, data });

  pc.onnegotiationneeded = async () => {
    try {
      makingOffer = true;
      await pc.setLocalDescription();
      if (pc.localDescription) send({ description: pc.localDescription });
    } catch (err) {
      if (pc.signalingState !== "closed") console.error("Voice negotiation failed", err);
    } finally {
      makingOffer = false;
    }
  };
  pc.onicecandidate = (e) => e.candidate && send({ candidate: e.candidate.toJSON() });
  pc.onconnectionstatechange = () => {
    patchPeer(id, { state: pc.connectionState });
    if (pc.connectionState === "failed") pc.restartIce();
  };
  pc.ontrack = ({ track, streams: [stream] }) => {
    if (!stream) return;
    if (track.kind === "audio") return patchPeer(id, { audio: stream });
    patchPeer(id, { screen: stream });
    stream.onremovetrack = () => patchPeer(id, { screen: null });
  };

  const link: Link = {
    pc,
    async onSignal({ description, candidate }) {
      try {
        if (description) {
          const clash = description.type === "offer" && (makingOffer || pc.signalingState !== "stable");
          ignoringOffer = !polite && clash;
          if (ignoringOffer) return;
          await pc.setRemoteDescription(description);
          if (description.type === "offer") {
            await pc.setLocalDescription();
            if (pc.localDescription) send({ description: pc.localDescription });
          }
        } else if (candidate) {
          await pc.addIceCandidate(candidate).catch((err) => {
            if (!ignoringOffer) throw err;
          });
        }
      } catch (err) {
        if (pc.signalingState !== "closed") console.error("Voice signal failed", err);
      }
    },
  };
  links.set(id, link);
  useVoice.setState((s) => ({ peers: [...s.peers, { id, user, state: "new", audio: null, screen: null }] }));
  // Adding tracks starts the negotiation.
  mic?.getTracks().forEach((t) => pc.addTrack(t, mic!));
  const { screen } = useVoice.getState();
  screen?.getTracks().forEach((t) => pc.addTrack(t, screen));
  return link;
}

realtime.on("voice", (e) => {
  const state = useVoice.getState();
  if (e.event === "failed") {
    state.leave();
    useVoice.setState({ error: (e.data as { error: string }).error });
    return;
  }
  const ready = e.data as Ready;
  if (e.event !== "ready" || ready.channel_id !== state.channelId || !mic) return;
  hangUp();
  myPeerId = ready.peer_id;
  iceServers = ready.ice_servers;
  stopListening = [
    realtime.on(`peer:${myPeerId}`, (msg) => {
      const signal = msg.data as Signal;
      if (signal.channel_id !== useVoice.getState().channelId) return;
      void (links.get(signal.from) ?? connect(signal.from, signal.user)).onSignal(signal.data);
    }),
    realtime.on(`voice:${ready.channel_id}`, (msg) => {
      if (msg.event === "voice.left") dropPeer((msg.data as { peer_id: string }).peer_id);
    }),
  ];
  useVoice.setState({ status: "connected" });
  // Whoever arrives calls everyone already there; they answer.
  ready.peers.forEach((p) => connect(p.peer_id, p.user));
});

// The server forgets a call when the socket drops, so take our place again.
realtime.onReconnect(() => {
  const { status, channelId } = useVoice.getState();
  if (status !== "idle" && mic) realtime.send({ op: "voice.join", channel_id: channelId });
});

onAuthChange((user) => {
  if (!user) useVoice.getState().leave();
});
