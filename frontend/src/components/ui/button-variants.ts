import { cva } from "class-variance-authority";

/** Shared look of buttons and button-like links. */
export const buttonVariants = cva(
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-md px-4 py-2 font-medium shadow-sm transition-colors disabled:pointer-events-none disabled:opacity-60",
  {
    variants: {
      variant: {
        default: "bg-primary text-primary-foreground hover:bg-primary/90",
        outline: "border border-border bg-background hover:bg-muted",
        ghost: "hover:bg-muted",
        danger: "border border-fail/40 bg-background text-fail hover:bg-fail-soft",
        accent: "bg-accent text-white hover:bg-accent/90",
      },
    },
    defaultVariants: { variant: "default" },
  },
);
