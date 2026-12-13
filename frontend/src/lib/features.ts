/**
 * Feature flags (white-label). Build-time NEXT_PUBLIC_FEATURE_* values; code behind a disabled flag
 * stays in the repo and can be switched back on for another vertical.
 *   SMART_PLANNER  package builder («خانهٔ هوشمند من»), «چطور کار می‌کند», plans, legacy home page
 *   PROJECTS       /projects and /solutions (project portfolio + solution pillars)
 *   CONSULT        /consult multi-step request form (also used by «همکاری با ما» and «خرید عمده»)
 *   CONSULT_FAB    floating consultation button
 */
const flag = (v: string | undefined, d: boolean) => (v === undefined || v === '' ? d : v === 'true' || v === '1');

export const FEATURES = {
  club: flag(process.env.NEXT_PUBLIC_FEATURE_CLUB, false),
  wallet: flag(process.env.NEXT_PUBLIC_FEATURE_WALLET, false),
  hookahReadySets: flag(process.env.NEXT_PUBLIC_FEATURE_HOOKAH_READY_SETS, false),
  hookahBuilder: flag(process.env.NEXT_PUBLIC_FEATURE_HOOKAH_BUILDER, false),
  tasteTest: flag(process.env.NEXT_PUBLIC_FEATURE_TASTE_TEST, false),
  wholesale: flag(process.env.NEXT_PUBLIC_FEATURE_WHOLESALE, false),
  smartPlanner: flag(process.env.NEXT_PUBLIC_FEATURE_SMART_PLANNER, false),
  projects: flag(process.env.NEXT_PUBLIC_FEATURE_PROJECTS, false),
  consult: flag(process.env.NEXT_PUBLIC_FEATURE_CONSULT, true),
  consultFab: flag(process.env.NEXT_PUBLIC_FEATURE_CONSULT_FAB, false),
} as const;

/** Routes that only exist while a flag is on: [path prefix, enabled]. */
export const GATED_ROUTES: [string, boolean][] = [
  ['/account/club', FEATURES.club],
  ['/account/wallet', FEATURES.wallet],
  ['/account/taste', FEATURES.tasteTest],
  ['/hookah-builder', FEATURES.hookahBuilder],
  ['/taste-test', FEATURES.tasteTest],
  ['/guide/hookah', FEATURES.tasteTest],
  ['/club', FEATURES.club],
  ['/account/business', FEATURES.wholesale],
  ['/account/wholesale', FEATURES.wholesale],
  ['/builder', FEATURES.smartPlanner],
  ['/demo', FEATURES.smartPlanner],
  ['/projects', FEATURES.projects],
  ['/solutions', FEATURES.projects],
  ['/downloads', FEATURES.smartPlanner],
  ['/consult', FEATURES.consult],
];
