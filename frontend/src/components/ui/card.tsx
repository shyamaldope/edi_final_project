import { forwardRef, type HTMLAttributes } from "react";

import { cn } from "@/lib/utils";

/** A panel. Forwards its ref so a page can scroll to it (e.g. a linked document). */
export const Card = forwardRef<HTMLDivElement, HTMLAttributes<HTMLDivElement>>(({ className, ...props }, ref) => (
  <div
    ref={ref}
    className={cn("rounded-xl border border-border bg-card p-6 text-card-foreground shadow-[0_1px_2px_rgba(16,24,40,0.05)]", className)}
    {...props}
  />
));
Card.displayName = "Card";

/**
 * A card heading. It is an <h2> because the page title (PageHeader) is the one <h1>.
 * Pass `pageTitle` when the card *is* the page (login, register, not found...), so
 * that page still has exactly one <h1> for screen readers.
 */
export function CardTitle({
  className,
  pageTitle = false,
  ...props
}: HTMLAttributes<HTMLHeadingElement> & { pageTitle?: boolean }) {
  const Heading = pageTitle ? "h1" : "h2";
  return <Heading className={cn("mb-4 text-xl font-semibold", className)} {...props} />;
}
