import { forwardRef, type HTMLAttributes } from "react";

import { cn } from "@/lib/utils";

/** A panel. Forwards its ref so a page can scroll to it (e.g. a linked document). */
export const Card = forwardRef<HTMLDivElement, HTMLAttributes<HTMLDivElement>>(({ className, ...props }, ref) => (
  <div
    ref={ref}
    className={cn("rounded-lg border border-border bg-card p-6 text-card-foreground shadow-sm", className)}
    {...props}
  />
));
Card.displayName = "Card";

export function CardTitle({ className, ...props }: HTMLAttributes<HTMLHeadingElement>) {
  return <h1 className={cn("mb-4 text-2xl font-semibold", className)} {...props} />;
}
