import * as React from "react";
import { cn } from "@/lib/utils";

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "ghost" | "destructive";
  size?: "sm" | "md" | "lg";
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = "primary", size = "md", children, ...props }, ref) => {
    return (
      <button
        data-void-control="button" ref={ref}
        className={cn(
          "inline-flex items-center justify-center font-medium rounded-[10px] transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-border-strong disabled:opacity-50 disabled:pointer-events-none select-none",
          // Variant styling matching docs/design/COMPONENT_STANDARDS.md
          variant === "primary" &&
            "bg-text-primary text-canvas hover:opacity-90 shadow-specular-top",
          variant === "secondary" &&
            "bg-surface-secondary text-text-primary border border-border-primary hover:bg-surface-hover hover:border-border-strong shadow-specular-top",
          variant === "ghost" &&
            "bg-transparent text-text-secondary hover:text-text-primary hover:bg-surface-secondary",
          variant === "destructive" &&
            "bg-semantic-danger/10 text-semantic-danger border border-semantic-danger/30 hover:bg-semantic-danger/20",
          // Sizes
          size === "sm" && "h-7 px-2.5 text-xs",
          size === "md" && "h-8 px-3.5 text-[13px]",
          size === "lg" && "h-10 px-4 text-sm",
          className
        )}
        {...props}
      >
        {children}
      </button>
    );
  }
);
Button.displayName = "Button";
