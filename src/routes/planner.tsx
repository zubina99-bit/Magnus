import { createFileRoute, redirect } from '@tanstack/react-router';

// Legacy URL kept working: /planner permanently redirects to /magnus.
export const Route = createFileRoute('/planner')({
  beforeLoad: () => {
    throw redirect({ to: '/magnus', replace: true });
  },
});
