import type { RouteObject } from "react-router";
import { Layout } from "./components/Layout";
import { DashboardPage } from "./pages/DashboardPage";
import { HomePage } from "./pages/HomePage";
import { InterviewPage } from "./pages/InterviewPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { PreparePage } from "./pages/PreparePage";

/** Every page of the app. Shared by the browser router (main.tsx) and the tests. */
export const routes: RouteObject[] = [
  {
    element: <Layout />,
    children: [
      { path: "/", element: <HomePage /> },
      { path: "/prepare", element: <PreparePage /> },
      // No plan id: a freeform call with general questions.
      { path: "/interview", element: <InterviewPage /> },
      { path: "/interview/:planId", element: <InterviewPage /> },
      { path: "/dashboard", element: <DashboardPage /> },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
];
