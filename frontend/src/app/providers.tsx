import { QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Toaster } from "sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { configureApi } from "@/lib/api-client";
import { clearStaffSession, getStaffToken } from "@/lib/auth";
import { candidateToken } from "@/lib/candidate-session";
import { queryClient } from "@/lib/query";
import "@/lib/i18n";

configureApi({
  staffToken: getStaffToken,
  candidateToken,
  onUnauthorized: (audience) => {
    if (audience === "staff") {
      clearStaffSession();
      queryClient.clear();
    }
  },
});

export function Providers({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        {children}
        <Toaster
          position="bottom-center"
          toastOptions={{
            classNames: {
              toast: "!rounded-panel !border-line !bg-ink !text-[#f7f2f1] !font-sans !shadow-none",
              description: "!text-[#d9cccd]",
            },
          }}
        />
      </TooltipProvider>
    </QueryClientProvider>
  );
}
