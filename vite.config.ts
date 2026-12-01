// @lovable.dev/vite-tanstack-config already includes the following — do NOT add them manually
// or the app will break with duplicate plugins:
//   - TanStack devtools (dev-only, first), tanstackStart, viteReact, tailwindcss, tsConfigPaths,
//     nitro (build-only using cloudflare as a default target), VITE_* env injection, @ path alias,
//     React/TanStack dedupe, error logger plugins, and sandbox detection (port/host/strictPort).
// Never set ssr.external or resolve.external: the Worker has no runtime module resolution, so
// the build fails. Never add compression (compressPublicAssets, vite-plugin-compression):
// hosting already compresses at the edge.
// You can pass additional config via defineConfig({ vite: { ... }, etc... }) if needed.
import { defineConfig } from "@lovable.dev/vite-tanstack-config";
import type { Plugin } from 'vite';
import { request as proxyRequest } from 'node:http';

// Development-only bridge. Production serves planner/ directly on a Python host.
const flaskBridge: Plugin = {
  name: 'planner-flask-development-bridge',
  apply: 'serve',
  configureServer(server) {
    server.middlewares.use((req, res, next) => {
      const path = req.url ?? '/';
      if (!/^\/(api(?:\/|$)|static(?:\/|$)|flask(?:\/|$))/.test(path)) return next();
      const headers = { ...req.headers };
      // Restore the public host after the supervised middleware's private-port hop.
      // Fetch Metadata is browser-controlled; cross-site requests remain rejected.
      const origin = headers.origin;
      const referer = headers.referer;
      if (typeof referer === 'string' && referer.startsWith('https://') && !headers['x-forwarded-proto']) headers['x-forwarded-proto'] = 'https';
      if (typeof origin === 'string' && headers['sec-fetch-site'] === 'same-origin') { const u = new URL(origin); headers.host = u.host; headers['x-forwarded-proto'] = u.protocol.replace(':', ''); }
      const upstream = proxyRequest({ hostname: '127.0.0.1', port: 5010, path: path.replace(/^\/flask/, ''), method: req.method ?? 'GET', headers }, (response) => {
        res.statusCode = response.statusCode ?? 502;
        for (const [key, value] of Object.entries(response.headers)) {
          if (value !== undefined && key !== 'transfer-encoding') res.setHeader(key, value);
        }
        if (response.headers.location === '/') res.setHeader('location', '/flask/');
        response.pipe(res);
      });
      upstream.on('error', () => {
        if (res.headersSent) { res.end(); return; }
        res.statusCode = 503;
        res.setHeader('Content-Type', 'application/json');
        res.end(JSON.stringify({ error: 'The Python planner is unavailable. Start Flask and try again.' }));
      });
      req.pipe(upstream);
    });
  },
};

export default defineConfig({
  vite: {
    plugins: [flaskBridge],
  },
  tanstackStart: {
    // Redirect TanStack Start's bundled server entry to src/server.ts (our SSR error wrapper).
    // nitro/vite builds from this
    server: { entry: "server" },
  },
});
