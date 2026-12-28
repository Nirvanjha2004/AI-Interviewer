import React from "react";
import ReactDOM from "react-dom/client";
import { createBrowserRouter, RouterProvider } from "react-router";
import { API_BASE_URL } from "./lib/config";
import { SessionProvider } from "./lib/session";
import { routes } from "./routes";
import "./index.css";
import "./pages/pages.css";

const router = createBrowserRouter(routes);

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <SessionProvider apiBaseUrl={API_BASE_URL}>
      <RouterProvider router={router} />
    </SessionProvider>
  </React.StrictMode>
);
