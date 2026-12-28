import type { RouteObject } from "react-router";
import { Layout } from "./components/Layout";
import { HomePage } from "./pages/HomePage";
import { NotFoundPage } from "./pages/NotFoundPage";

/**
 * Every page of the app. Shared by the browser router (main.tsx) and the tests.
 *
 * The landing page and 404 ship in the first download. Every other page is its own file,
 * fetched the first time someone opens it (`lazy`), so the landing page loads faster.
 */
export const routes: RouteObject[] = [
  {
    element: <Layout />,
    children: [
      { path: "/", element: <HomePage /> },
      { path: "/sign-in", lazy: () => import("./pages/SignInPage").then((m) => ({ Component: m.SignInPage })) },
      { path: "/prepare", lazy: () => import("./pages/PreparePage").then((m) => ({ Component: m.PreparePage })) },
      // No plan id: a freeform call with general questions.
      { path: "/interview", lazy: loadInterview },
      { path: "/interview/:planId", lazy: loadInterview },
      { path: "/dashboard", lazy: () => import("./pages/DashboardPage").then((m) => ({ Component: m.DashboardPage })) },
      { path: "/interviews/:sessionId", lazy: () => import("./pages/ReportPage").then((m) => ({ Component: m.ReportPage })) },
      { path: "/settings", lazy: () => import("./pages/SettingsPage").then((m) => ({ Component: m.SettingsPage })) },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
];

function loadInterview() {
  return import("./pages/InterviewPage").then((m) => ({ Component: m.InterviewPage }));
}
