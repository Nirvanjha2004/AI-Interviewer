import type { RouteObject } from "react-router";
import { Layout } from "./components/Layout";
import { DashboardPage } from "./pages/DashboardPage";
import { HomePage } from "./pages/HomePage";
import { InterviewPage } from "./pages/InterviewPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { PreparePage } from "./pages/PreparePage";
import { ReportPage } from "./pages/ReportPage";
import { SettingsPage } from "./pages/SettingsPage";
import { SignInPage } from "./pages/SignInPage";

/** Every page of the app. Shared by the browser router (main.tsx) and the tests. */
export const routes: RouteObject[] = [
  {
    element: <Layout />,
    children: [
      { path: "/", element: <HomePage /> },
      { path: "/sign-in", element: <SignInPage /> },
      { path: "/prepare", element: <PreparePage /> },
      // No plan id: a freeform call with general questions.
      { path: "/interview", element: <InterviewPage /> },
      { path: "/interview/:planId", element: <InterviewPage /> },
      { path: "/dashboard", element: <DashboardPage /> },
      { path: "/interviews/:sessionId", element: <ReportPage /> },
      { path: "/settings", element: <SettingsPage /> },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
];
