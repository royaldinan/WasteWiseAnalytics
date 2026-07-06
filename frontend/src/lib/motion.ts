import type { Transition, Variants } from "framer-motion";

/**
 * WasteWise Analytics — shared motion tokens.
 *
 * Same discipline as the risk-chip color scale and --ease-console token in
 * globals.css: one small, deliberate set of motion primitives, reused
 * everywhere, rather than improvised per-component. A municipal console
 * should feel precise, not playful — short durations, small distances,
 * a single consistent curve.
 */

/** The one easing curve used for every hover/press/entrance in the product. */
const EASE_CONSOLE: Transition["ease"] = [0.2, 0.7, 0.2, 1];

/**
 * Spring used for shared-layout indicators (`layoutId`) — the sidebar's
 * active-section rail and the forecast page's active-day highlight. Tuned
 * to settle quickly without overshoot: a console control, not a bouncy toy.
 */
export const railSpring: Transition = {
  type: "spring",
  stiffness: 420,
  damping: 38,
  mass: 0.9,
};

/**
 * Entrance for card/panel-level content — a KPI card, a whole Panel.
 * Rises 8px while fading in (matches .animate-fade-rise's distance in
 * globals.css), staggered via the `custom` index passed at each call site.
 */
export const staggerFadeUp: Variants = {
  hidden: { opacity: 0, y: 8 },
  show: (index = 0) => ({
    opacity: 1,
    y: 0,
    transition: {
      duration: 0.42,
      delay: index * 0.055,
      ease: EASE_CONSOLE,
    },
  }),
};

/**
 * Entrance for repeated inline elements inside an already-visible panel —
 * table rows, list items. Opacity-only (no y-shift): rows sit in a fixed
 * grid and shouldn't visibly "arrive" from below, which reads as jitter
 * once there are more than a handful of them.
 */
export const staggerFadeIn: Variants = {
  hidden: { opacity: 0 },
  show: (index = 0) => ({
    opacity: 1,
    transition: {
      duration: 0.32,
      delay: index * 0.03,
      ease: EASE_CONSOLE,
    },
  }),
};
