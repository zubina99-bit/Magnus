import { useEffect, useRef } from 'react';
import { useNavigate } from '@tanstack/react-router';
import html from '../../planner/templates/login.html?raw';
import css from '../../planner/static/login.css?raw';
import js from '../../planner/static/login.js?raw';
import scene from '../../planner/static/sample-scene.js?raw';
import desk from '@/assets/desk-photo.png.asset.json';
import { setPlannerSession } from '@/lib/planner-session';

// One implementation for the visible entry and the standalone Python submission.
const document = html
  .replaceAll('/static/desk-dusk.png', desk.url)
  .replace('<link rel="stylesheet" href="/static/login.css">', `<style>${css}</style>`)
  .replace('<script src="/static/sample-scene.js"></script>', `<script>${scene}</script>`)
  .replace('<script src="/static/login.js"></script>', `<script>${js}</script>`);

export function PublicLogin() {
  const frame = useRef<HTMLIFrameElement>(null);
  const navigate = useNavigate();
  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (event.origin !== window.location.origin || event.source !== frame.current?.contentWindow) return;
      if (event.data?.type === 'work-study:signed-in') {
        if (event.data.session) setPlannerSession(event.data.session);
        void navigate({ to: '/planner' });
      }
    };
    window.addEventListener('message', onMessage);
    return () => window.removeEventListener('message', onMessage);
  }, [navigate]);
  return <iframe ref={frame} className="public-document" title="Work and Study sign in" srcDoc={document} />;
}
