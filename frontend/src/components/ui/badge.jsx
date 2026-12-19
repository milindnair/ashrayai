import * as React from "react";
import { cva } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva("inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11px] font-semibold transition-colors", {
  variants: { variant: {
    default: "border-transparent bg-primary text-primary-foreground",
    secondary: "border-transparent bg-secondary text-secondary-foreground",
    success: "border-transparent bg-emerald-50 text-emerald-700",
    warning: "border-transparent bg-amber-50 text-amber-700",
    destructive: "border-transparent bg-rose-50 text-rose-700",
    outline: "border-border bg-background text-foreground",
  } }, defaultVariants: { variant: "default" },
});
function Badge({ className, variant, ...props }) { return <span className={cn(badgeVariants({ variant }), className)} {...props} />; }
export { Badge, badgeVariants };
