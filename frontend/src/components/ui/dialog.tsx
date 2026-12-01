import { Dialog as D } from "radix-ui";
import { X } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

export const Dialog = D.Root;
export const DialogTrigger = D.Trigger;
export const DialogClose = D.Close;

interface ContentProps {
  title: ReactNode;
  description?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  className?: string;
  closeLabel?: string;
}

export function DialogContent({ title, description, children, footer, className, closeLabel = "Close" }: ContentProps) {
  return (
    <D.Portal>
      <D.Overlay className="fixed inset-0 z-40 bg-[#3a2e30]/30 backdrop-blur-[2px] data-[state=open]:animate-[fade-in_160ms_ease-out]" />
      <D.Content
        className={cn(
          "fixed left-1/2 top-1/2 z-50 flex max-h-[88vh] w-[min(92vw,34rem)] -translate-x-1/2 -translate-y-1/2 flex-col rounded-tile bg-surface data-[state=open]:animate-[dialog-in_200ms_var(--ease-soft)]",
          className,
        )}
      >
        <div className="flex items-start justify-between gap-4 px-6 pt-6">
          <div>
            <D.Title className="font-serif text-xl font-medium">{title}</D.Title>
            {description && <D.Description className="mt-1.5 text-sm text-ink-soft">{description}</D.Description>}
          </div>
          <D.Close className="-mr-2 -mt-1 rounded-full p-2 text-ink-soft hover:bg-sunken hover:text-ink" aria-label={closeLabel}>
            <X className="size-4" />
          </D.Close>
        </div>
        <div className="overflow-y-auto px-6 py-5">{children}</div>
        {footer && <div className="flex justify-end gap-3 border-t border-line px-6 py-4">{footer}</div>}
      </D.Content>
    </D.Portal>
  );
}

interface SheetProps {
  title: ReactNode;
  description?: ReactNode;
  children: ReactNode;
  closeLabel?: string;
  className?: string;
}

/** A panel that slides in from the right edge (audit trail, transcript). */
export function SheetContent({ title, description, children, closeLabel = "Close", className }: SheetProps) {
  return (
    <D.Portal>
      <D.Overlay className="fixed inset-0 z-40 bg-[#3a2e30]/20 data-[state=open]:animate-[fade-in_160ms_ease-out]" />
      <D.Content
        className={cn(
          "fixed inset-y-0 right-0 z-50 flex w-[min(94vw,30rem)] flex-col border-l border-line bg-surface data-[state=open]:animate-[sheet-in_240ms_var(--ease-soft)]",
          className,
        )}
      >
        <div className="flex items-start justify-between gap-4 border-b border-line px-6 py-5">
          <div>
            <D.Title className="font-serif text-xl font-medium">{title}</D.Title>
            {description && <D.Description className="mt-1 text-sm text-ink-soft">{description}</D.Description>}
          </div>
          <D.Close className="-mr-2 rounded-full p-2 text-ink-soft hover:bg-sunken hover:text-ink" aria-label={closeLabel}>
            <X className="size-4" />
          </D.Close>
        </div>
        <div className="flex-1 overflow-y-auto px-6 py-5">{children}</div>
      </D.Content>
    </D.Portal>
  );
}
