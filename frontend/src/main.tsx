import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { toast, Toaster } from "sonner";
import "./index.css";
import App from "./App";
import { AuthProvider } from "./lib/auth";
import { initialTheme } from "./lib/theme";
import { ApiError } from "./lib/api";

initialTheme();

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 20_000, refetchOnWindowFocus: false, retry: (n, e) => !(e instanceof ApiError && e.status < 500) && n < 2,
      gcTime: 30 * 60_000, // visited tabs reopen with their last content, then refresh quietly
    },
    // Safety net: an action without its own error handling still tells the user that it failed.
    mutations: { onError: (e) => { toast.error(e.message); } },
  },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      {/* v7_startTransition: route changes render as transitions, so a page whose code is still loading keeps the
          current page on screen instead of replacing the whole app with a Suspense fallback. */}
      <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <AuthProvider>
          <App />
          <Toaster position="bottom-right" theme="system" toastOptions={{ className: "!bg-surface !text-fg !border-line-strong" }} />
        </AuthProvider>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
