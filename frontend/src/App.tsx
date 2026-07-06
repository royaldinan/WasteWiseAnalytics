import { useEffect } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { useAuthStore } from "@/store/auth";
import { AppShell } from "@/components/layout/AppShell";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { LoginPage } from "@/pages/LoginPage";
import { OverviewPage } from "@/pages/OverviewPage";
import { HeatmapPage } from "@/pages/HeatmapPage";
import { ForecastPage } from "@/pages/ForecastPage";
import { ManHourPage } from "@/pages/ManHourPage";
import { EventsPage } from "@/pages/EventsPage";
import { SimulatorPage } from "@/pages/SimulatorPage";
import { SettingsPage } from "@/pages/SettingsPage";

export function App() {
  const bootstrap = useAuthStore((s) => s.bootstrap);

  // Resolves the initial "checking" auth status (token-in-storage -> real
  // user, or -> anonymous) exactly once per app load, before any
  // ProtectedRoute in the tree below has to decide whether to redirect.
  useEffect(() => {
    bootstrap();
  }, [bootstrap]);

  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />

      <Route
        element={
          <ProtectedRoute>
            <AppShell />
          </ProtectedRoute>
        }
      >
        <Route index element={<OverviewPage />} />
        <Route path="heatmap" element={<HeatmapPage />} />
        <Route path="forecast" element={<ForecastPage />} />
        <Route path="manhour" element={<ManHourPage />} />
        <Route path="events" element={<EventsPage />} />
        <Route path="simulator" element={<SimulatorPage />} />
        <Route path="settings" element={<SettingsPage />} />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
