'use client';

import {
  Award, BarChart, Brain, Briefcase, Brush, Building, Calculator, Camera,
  Circle, CircleCheck, CircleDot, Clock, Code, Coins, Film, Flag,
  GraduationCap, Heart, Infinity as InfinityIcon, Languages, Laptop, Layout,
  Monitor, Network, Palette, Plane, Repeat, Rocket, Ruler, Shield, Shuffle,
  Sparkles, Store, Target, TrendingUp, Users, Wallet, Wifi,
  type LucideIcon,
} from 'lucide-react';

import { cn } from '@/lib/utils';

/**
 * Maps the icon names stored on questionnaire options to Lucide components.
 *
 * Icons live in the database as strings so staff can pick one when authoring a
 * question. This registry is the allow-list: an unrecognised name renders a
 * neutral fallback rather than crashing the wizard, which matters because a
 * typo in the admin UI must never take the page down.
 */
const REGISTRY: Record<string, LucideIcon> = {
  award: Award, 'bar-chart': BarChart, brain: Brain, briefcase: Briefcase,
  brush: Brush, building: Building, calculator: Calculator, camera: Camera,
  circle: Circle, 'circle-check': CircleCheck, 'circle-dot': CircleDot,
  'circle-half': CircleDot, clock: Clock, code: Code, coins: Coins, film: Film,
  flag: Flag, 'graduation-cap': GraduationCap, heart: Heart,
  infinity: InfinityIcon, languages: Languages, laptop: Laptop, layout: Layout,
  monitor: Monitor, network: Network, palette: Palette, plane: Plane,
  repeat: Repeat, rocket: Rocket, ruler: Ruler, shield: Shield,
  shuffle: Shuffle, sparkles: Sparkles, store: Store, target: Target,
  'trending-up': TrendingUp, users: Users, wallet: Wallet, wifi: Wifi,
};

export function Icon({ name, className }: { name: string; className?: string }) {
  const Component = REGISTRY[name] ?? Circle;
  return <Component className={cn('size-5', className)} aria-hidden />;
}
