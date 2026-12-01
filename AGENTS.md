<!-- LOVABLE:BEGIN -->
> [!IMPORTANT]
> This project is connected to [Lovable](https://lovable.dev). Avoid rewriting
> published git history — force pushing, or rebasing/amending/squashing commits
> that are already pushed — as it rewrites history on Lovable's side and the
> user will likely lose their project history.
>
> Commits you push to the connected branch sync back to Lovable and show up in
> the editor, so keep the branch in a working state.

## What Lovable manages

Rules outside this block are the project's own. Change the pieces below in
Lovable, not by hand. With the [Lovable MCP](https://mcp.lovable.dev)
connected, `send_message` asks Lovable to do it; otherwise ask the user to
use the editor.

- **Database.** Do not add or edit `supabase/migrations/` or `drizzle/`.
  Ask Lovable to change the schema.
- **Generated files.** Do not edit a file whose header says it is automatically
  generated.
- **AI gateway.** Keep model calls on Lovable's gateway, and keep
  `LOVABLE_API_KEY` out of browser code.
- **Connectors.** Lovable provides native connectors. `list_connectors` shows
  which are enabled; `add_connector` only returns the dashboard link. When a
  connector is enabled, calls go through the connector gateway and need
  `LOVABLE_API_KEY`. When Lovable does not provide one, users can bring their
  own key and store it in Secrets.
- **Secrets.** Lovable manages them. Do not put secret values in the repo.
<!-- LOVABLE:END -->

## Planner deliverable
- Keep the self-contained Flask/SQLite submission in `planner/` independent of the TanStack preview; it must run with Python alone.
- Offer PostgreSQL only as an opt-in backend via `PLANNER_DB_BACKEND=postgres` (one schema per former SQLite file, RDS IAM authentication); SQLite remains the default for the standalone submission.
- Select demo SQLite files using validated opaque browser cookies, and persist their fixed clock in the selected database; this keeps resets isolated and consistent across Python restarts.
- Route browser time decisions through the shared clock helper; only demo mode freezes time, while real mode uses the actual browser clock.
- Keep voice drafts in the browser and parse English text in a separate Python module; this preserves the standalone submission without external AI credentials or retained audio.
- Store date-only deadlines as ISO dates with their timezone, not synthetic timestamps; scheduling requires an explicitly chosen time.
- Project reminder occurrences and catch-up counts through the shared Python recurrence module from persisted anchors, local weekdays and acknowledgment; reads never create notification records, so tabs and restarts cannot duplicate them.
- Use the same browser reminder settings control and Flask preview for voice and task forms, and guard task creation with a unique request ID; both entry paths must save equivalent rules safely.

## Visible planner AI
- Keep preview speech capture in the browser and AI Gateway extraction in server functions with server-only credentials; this enables editable voice drafts without changing the standalone Python submission.
- Preserve missing deadline times as date-only values in AI drafts and preview tasks; this avoids inventing deadlines.
- Keep appearance selection in a dedicated browser-initialized menu with semantic light, dark and night tokens; this keeps every planner surface consistent without coupling theme choice to account setup.

## Public login
- Share the standalone login HTML, CSS and JavaScript with the TanStack entry through an unframed document; this keeps the submitted Python page identical to the visible login.
- Authenticate Flask requests with hashed passwords and opaque, server-persisted session tokens sent as a cookie or, from embedded preview frames, an `X-Planner-Session` header handed over via postMessage and the frame name (editor frames may block third-party cookies); account UUIDs select separate SQLite files so every planner API is account-scoped without weakening existing scheduling queries.
- Preserve the pre-account database without assigning it to a registrant; this avoids giving existing student data to the first public visitor.
- Proxy Flask only in Vite development; production uses the standalone Python host or a same-origin reverse proxy, because the preview runtime cannot run Python.
- Keep the public animated sample entirely in browser memory with stable event IDs; it must never request a microphone or touch account data.
- Drive the public desk scene from one reversible native-scroll progress value and a pure pose helper that maps the calendar sheet onto the photographed notebook in image coordinates; this keeps the overlay aligned at every crop, fast scroll and reduced-motion state.
- Request preview navigation (sign-in, sign-out, expired session) through an origin- and source-checked parent message rather than top-frame access; this works inside an embedded editor without cross-origin location errors.
- Route public classroom credentials only to browser-isolated practice accounts selected by a hashed opaque cookie, never to a real administrator or shared student account; this enables simple demonstrations without weakening personal-account security.
