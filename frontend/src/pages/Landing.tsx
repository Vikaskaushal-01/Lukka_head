import { GitPullRequest, MessagesSquare, Users } from "lucide-react";
import { Link } from "react-router-dom";

const POINTS = [
  { icon: GitPullRequest, title: "Your GitHub work", text: "Reviews waiting for you, assigned issues, checks and releases. Comment, review and merge without leaving." },
  { icon: MessagesSquare, title: "Your Discord servers", text: "Follow channels, threads, polls and events live. Turn any message into a GitHub issue in two clicks." },
  { icon: Users, title: "Your communities", text: "Build public or private spaces where every issue has its own discussion." },
];

export function Landing() {
  return (
    <div className="min-h-full bg-[radial-gradient(ellipse_at_top,_#1e1b4b_0%,_#0b0d12_60%)] px-6">
      <header className="mx-auto flex max-w-5xl items-center justify-between py-6">
        <span className="font-semibold">DevNex</span>
        <Link to="/login" className="btn-ghost">Log in</Link>
      </header>
      <main className="mx-auto max-w-5xl py-20">
        <h1 className="max-w-2xl text-4xl font-bold text-balance sm:text-5xl">GitHub and Discord on one dashboard</h1>
        <p className="mt-5 max-w-xl text-lg text-muted">Link both accounts, then talk and ship from the same place.</p>
        <Link to="/register" className="btn-primary mt-8 px-5 py-2.5">Create your account</Link>
        <div className="mt-20 grid gap-8 sm:grid-cols-3">
          {POINTS.map(({ icon: Icon, title, text }) => (
            <section key={title}>
              <Icon size={22} className="text-accent" aria-hidden />
              <h2 className="mt-3 font-semibold">{title}</h2>
              <p className="mt-1 text-sm text-muted">{text}</p>
            </section>
          ))}
        </div>
      </main>
    </div>
  );
}
