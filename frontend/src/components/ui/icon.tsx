import { cn } from '@/lib/utils';

/**
 * Maps the icon names stored on questionnaire options (see
 * `backend/questionnaire/seed_data.py`) to Bootstrap Icons class names.
 *
 * Icons live in the database as strings so staff can pick one when authoring
 * a question. This registry is the allow-list: an unrecognised name renders
 * a neutral fallback rather than crashing the wizard, which matters because
 * a typo in the admin UI must never take the page down.
 */
const REGISTRY: Record<string, string> = {
  award: 'award',
  'bar-chart': 'bar-chart',
  brain: 'cpu',
  briefcase: 'briefcase',
  brush: 'brush',
  building: 'building',
  calculator: 'calculator',
  chat: 'chat-text',
  camera: 'camera',
  circle: 'circle',
  'circle-check': 'check-circle',
  'circle-dot': 'record-circle',
  'circle-half': 'circle-half',
  'dash-circle': 'dash-circle',
  clock: 'clock',
  code: 'code-slash',
  coins: 'coin',
  film: 'film',
  flag: 'flag',
  'graduation-cap': 'mortarboard',
  heart: 'heart',
  infinity: 'infinity',
  languages: 'translate',
  laptop: 'laptop',
  layout: 'grid-1x2',
  monitor: 'display',
  network: 'diagram-3',
  palette: 'palette',
  'patch-check': 'patch-check',
  plane: 'airplane',
  repeat: 'arrow-repeat',
  rocket: 'rocket-takeoff',
  ruler: 'rulers',
  scissors: 'scissors',
  shield: 'shield-check',
  shuffle: 'shuffle',
  sparkles: 'stars',
  store: 'shop',
  target: 'bullseye',
  'trending-up': 'graph-up-arrow',
  users: 'people',
  wallet: 'wallet2',
  wifi: 'wifi',
};

export function Icon({ name, className }: { name: string; className?: string }) {
  const iconName = REGISTRY[name] ?? 'circle';
  return <i className={cn(`bi bi-${iconName}`, className)} aria-hidden />;
}
