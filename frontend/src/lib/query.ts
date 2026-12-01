import { QueryClient } from "@tanstack/react-query";
import { ApiError } from "./api-client";

/** Retry only what retrying can fix: network drops and 5xx. A 4xx is an answer. */
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      refetchOnWindowFocus: false,
      retry: (count, error) =>
        count < 2 && error instanceof ApiError && (error.isNetwork || error.status >= 500),
    },
    mutations: { retry: false },
  },
});
