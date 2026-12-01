import { createFileRoute } from '@tanstack/react-router';
import { PublicLogin } from '@/components/public-login';

export const Route = createFileRoute('/')({
  head: () => ({ meta: [
    { title: 'Work & Study — A place for both' },
    { name: 'description', content: 'Make room for study when work runs late. Sign in to your personal Work & Study Planner.' },
    { property: 'og:title', content: 'Work & Study — A place for both' },
    { property: 'og:description', content: 'Follow a study hour from your desk into your week when a shift runs late.' },
    { property: 'og:type', content: 'website' },
    { name: 'twitter:card', content: 'summary_large_image' },
  ] }),
  component: PublicLogin,
});
