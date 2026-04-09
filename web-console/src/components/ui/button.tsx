import * as React from "react";

import { cn } from "@/lib/utils";

type ButtonProps = React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "default" | "outline" | "ghost" | "destructive";
};

const styles: Record<NonNullable<ButtonProps["variant"]>, string> = {
  default:
    "bg-slate-950 text-white hover:bg-slate-800 disabled:bg-slate-300 disabled:text-slate-500",
  outline:
    "border border-slate-200 bg-white text-slate-900 hover:border-slate-400 hover:bg-slate-50 disabled:text-slate-400",
  ghost: "bg-transparent text-slate-600 hover:bg-slate-100 hover:text-slate-900",
  destructive: "bg-red-600 text-white hover:bg-red-500 disabled:bg-red-200 disabled:text-red-50",
};

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = "default", ...props }, ref) => (
    <button
      ref={ref}
      className={cn(
        "inline-flex h-9 items-center justify-center rounded-md px-4 text-sm font-medium transition-colors disabled:cursor-not-allowed",
        styles[variant],
        className,
      )}
      {...props}
    />
  ),
);

Button.displayName = "Button";
