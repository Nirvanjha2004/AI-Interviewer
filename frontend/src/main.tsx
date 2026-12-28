import { ClerkProvider } from "@clerk/react";
import React from "react";
import ReactDOM from "react-dom/client";
import { createBrowserRouter, RouterProvider } from "react-router";
import { ClerkSessionProvider } from "./lib/clerkSession";
import { API_BASE_URL, CLERK_PUBLISHABLE_KEY } from "./lib/config";
import { SessionProvider } from "./lib/session";
import { routes } from "./routes";
import "./index.css";
import "./pages/pages.css";

const router = createBrowserRouter(routes);
const app = <RouterProvider router={router} />;

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    {CLERK_PUBLISHABLE_KEY ? (
      // Clerk (Google login). The backend needs CLERK_SECRET_KEY to accept its tokens.
      <ClerkProvider publishableKey={CLERK_PUBLISHABLE_KEY} afterSignOutUrl="/">
        <ClerkSessionProvider apiBaseUrl={API_BASE_URL}>{app}</ClerkSessionProvider>
      </ClerkProvider>
    ) : (
      // No Clerk key: the built-in email + password login.
      <SessionProvider apiBaseUrl={API_BASE_URL}>{app}</SessionProvider>
    )}
  </React.StrictMode>
);
