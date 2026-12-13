/**
 * Admin feature flags (build-time, NEXT_PUBLIC_*). Mirror of the storefront flags.
 * Smart-planner / projects screens stay in the codebase and come back by setting the flag to "true".
 */
const on = (v: string | undefined, dflt: boolean) => (v === undefined || v === '' ? dflt : ['1', 'true', 'yes', 'on'].includes(v.toLowerCase()));

export const FEATURES = {
  club: on(process.env.NEXT_PUBLIC_FEATURE_CLUB, false),
  wallet: on(process.env.NEXT_PUBLIC_FEATURE_WALLET, false),
  walletVendor: on(process.env.NEXT_PUBLIC_FEATURE_WALLET_VENDOR, false),
  walletCreator: on(process.env.NEXT_PUBLIC_FEATURE_WALLET_CREATOR, false),
  walletGifts: on(process.env.NEXT_PUBLIC_FEATURE_WALLET_GIFTS, false),
  walletOffers: on(process.env.NEXT_PUBLIC_FEATURE_WALLET_OFFERS, false),
  creators: on(process.env.NEXT_PUBLIC_FEATURE_CREATORS, false),
  wholesale: on(process.env.NEXT_PUBLIC_FEATURE_WHOLESALE, false),
  smartPlanner: on(process.env.NEXT_PUBLIC_FEATURE_SMART_PLANNER, false),
  projects: on(process.env.NEXT_PUBLIC_FEATURE_PROJECTS, false),
  consult: on(process.env.NEXT_PUBLIC_FEATURE_CONSULT, true),
  tasteBuilderAdmin: on(process.env.NEXT_PUBLIC_FEATURE_TASTE_BUILDER_ADMIN, false),
};
