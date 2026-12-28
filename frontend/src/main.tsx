import React from "react";
import ReactDOM from "react-dom/client";
import { createBrowserRouter, RouterProvider } from "react-router";
import { API_BASE_URL, CLERK_PUBLISHABLE_KEY } from "./lib/config";
import { SessionProvider } from "./lib/session";
import { routes } from "./routes";
import "./index.css";
import "./pages/pages.css";

const router = createBrowserRouter(routes);
const app = <RouterProvider router={router} />;
const root = ReactDOM.createRoot(document.getElementById("root")!);

if (CLERK_PUBLISHABLE_KEY) {
  // Clerk (Google login): its code is fetched only in this mode.
  import("./ClerkRoot").then(({ ClerkRoot }) =>
    root.render(
      <React.StrictMode>
        <ClerkRoot>{app}</ClerkRoot>
      </React.StrictMode>
    )
  );
} else {
  // No Clerk key: the built-in email + password login.
  root.render(
    <React.StrictMode>
      <SessionProvider apiBaseUrl={API_BASE_URL}>{app}</SessionProvider>
    </React.StrictMode>
  );
}
