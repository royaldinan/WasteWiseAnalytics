import { NavLink, useLocation } from "react-router-dom";
import { motion } from "framer-motion";
import {
  CalendarDays,
  Gauge,
  LayoutGrid,
  LogOut,
  Radar,
  Settings,
  ShieldCheck,
  Table2,
  Users2,
  type LucideIcon,
} from "lucide-react";
import { useAuthStore } from "@/store/auth";
import { cx } from "@/lib/format";
import { railSpring } from "@/lib/motion";

interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  end?: boolean;
}

const NAV_ITEMS: NavItem[] = [
  { to: "/", label: "Overview", icon: LayoutGrid, end: true },
  { to: "/heatmap", label: "Heatmap", icon: Radar },
  { to: "/forecast", label: "Forecast table", icon: Table2 },
  { to: "/manhour", label: "Man-hour & fleet", icon: Users2 },
  { to: "/events", label: "Event calendar", icon: CalendarDays },
  { to: "/simulator", label: "Simulator", icon: Gauge },
  { to: "/settings", label: "Settings", icon: Settings },
];

function isItemActive(pathname: string, item: NavItem) {
  return item.end ? pathname === item.to : pathname === item.to || pathname.startsWith(`${item.to}/`);
}

export function Sidebar() {
  const user = useAuthStore((s) => s.user);
  const logout = useAuthStore((s) => s.logout);
  const { pathname } = useLocation();

  return (
    <aside className="flex h-full w-64 shrink-0 flex-col bg-navy-950 text-navy-100">
      <div className="flex items-center gap-2.5 px-5 pt-6 pb-5">
        <div className="flex h-9 w-9 items-center justify-center rounded-md bg-brand-500/20 text-brand-300 ring-1 ring-brand-400/30">
          <Radar className="h-5 w-5" strokeWidth={2} />
        </div>
        <div className="leading-tight">
          <p className="font-display text-[15px] font-semibold text-white">WasteWise</p>
          <p className="text-[11px] uppercase tracking-wider text-navy-400">Analytics</p>
        </div>
      </div>

      <div className="mx-5 mb-2 rounded-md bg-navy-900/60 px-3 py-2 ring-1 ring-navy-800">
        <p className="text-[10px] uppercase tracking-wider text-navy-400">Case provider</p>
        <p className="text-[12.5px] font-medium text-navy-200">DLH DKI Jakarta</p>
      </div>

      <nav className="mt-3 flex-1 space-y-0.5 px-3">
        {NAV_ITEMS.map((item) => {
          const { to, label, icon: Icon, end } = item;
          const active = isItemActive(pathname, item);
          return (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={cx(
                "relative flex items-center gap-3 rounded-md px-3 py-2.5 text-[13.5px] font-medium",
                "transition-colors duration-200",
                active ? "text-white" : "text-navy-300 hover:bg-navy-900 hover:text-navy-100",
              )}
            >
              {active && (
                <motion.div
                  layoutId="sidebar-active-indicator"
                  className="absolute inset-0 rounded-md bg-brand-500/15 ring-1 ring-brand-400/25"
                  transition={railSpring}
                />
              )}
              {active && (
                <motion.div
                  layoutId="sidebar-active-rail"
                  className="absolute left-0 top-1.5 bottom-1.5 w-[3px] rounded-full bg-brand-400"
                  transition={railSpring}
                />
              )}
              <Icon className="relative h-[18px] w-[18px]" strokeWidth={1.8} />
              <span className="relative">{label}</span>
            </NavLink>
          );
        })}
      </nav>

      <div className="border-t border-navy-800 px-3 py-3">
        {user && (
          <div className="flex items-center gap-2.5 rounded-md px-2 py-2 transition-colors duration-200 hover:bg-navy-900/60">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-navy-800 text-[12px] font-semibold text-navy-200">
              {user.full_name.slice(0, 1).toUpperCase()}
            </div>
            <div className="min-w-0 flex-1 leading-tight">
              <p className="truncate text-[13px] font-medium text-navy-100">{user.full_name}</p>
              <p className="flex items-center gap-1 text-[11px] text-navy-400">
                <ShieldCheck className="h-3 w-3" />
                {user.role}
              </p>
            </div>
            <button
              onClick={logout}
              aria-label="Sign out"
              className="rounded-md p-1.5 text-navy-400 transition-colors duration-150 hover:bg-navy-800 hover:text-navy-100"
            >
              <LogOut className="h-4 w-4" strokeWidth={1.8} />
            </button>
          </div>
        )}
      </div>
    </aside>
  );
}
