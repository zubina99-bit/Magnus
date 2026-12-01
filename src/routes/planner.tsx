import { useEffect, useRef, useState } from 'react';
import { createFileRoute, useNavigate } from '@tanstack/react-router';
import { getPlannerSession, plannerFrameName, setPlannerSession } from '@/lib/planner-session';

export const Route = createFileRoute('/planner')({
  head: () => ({ meta: [
    { title: 'Your week — Work & Study Planner' },
    { name: 'description', content: 'Your saved work shifts, study sessions, assignments and reminders.' },
    { property: 'og:title', content: 'Your week — Work & Study Planner' },
    { property: 'og:description', content: 'Plan your college workload around the hours you work.' },
    { property: 'og:type', content: 'website' },
    { name: 'twitter:card', content: 'summary_large_image' },
  ] }),
  component: Planner,
});

function Planner() {
  const frame = useRef<HTMLIFrameElement>(null);
  const navigate = useNavigate();
  // Read after hydration; the session never exists during server rendering.
  const [session, setSession] = useState<string | null | undefined>(undefined);
  useEffect(() => { setSession(getPlannerSession()); }, []);
  useEffect(() => {
    // Sign-out and expired sessions ask this page to navigate, so it works inside the embedded editor too.
    const onMessage = (event: MessageEvent) => {
      if (event.origin !== window.location.origin || event.source !== frame.current?.contentWindow) return;
      if (event.data?.type === 'work-study:signed-out') { setPlannerSession(null); void navigate({ to: '/' }); }
      if (event.data?.type === 'work-study:signed-in') { setPlannerSession(event.data.session); setSession(getPlannerSession()); }
    };
    window.addEventListener('message', onMessage);
    return () => window.removeEventListener('message', onMessage);
  }, [navigate]);
  if (session === undefined) return null;
  // Keyed by session so a fresh sign-in reloads the planner with the new frame name.
  return <iframe key={session ?? 'cookie'} ref={frame} name={plannerFrameName(session)} className="public-document" title="Your saved Python planner" src="/flask/planner" />;
}
