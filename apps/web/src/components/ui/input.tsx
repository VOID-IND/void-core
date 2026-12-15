import * as React from "react";
import { cn } from "@/lib/utils";

export interface InputProps
  extends React.InputHTMLAttributes<HTMLInputElement> {
  error?: boolean;
}

export const Input = React.forwardRef<HTMLInputElement, InputProps>(
  ({ className, type = "text", error, ...props }, ref) => {
    return (
      <input
        type={type}
        className={cn(
          "flex h-8 w-full rounded-[10px] bg-surface-primary px-3 py-1 text-[13px] text-text-primary shadow-specular-top transition-colors file:border-0 file:bg-transparent file:text-sm file:font-medium placeholder:text-text-muted focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-border-strong disabled:cursor-not-allowed disabled:opacity-50",
          error
            ? "border border-semantic-danger/60 focus-visible:ring-semantic-danger"
            : "border border-border-primary hover:border-border-strong",
          className
        )}
        data-void-control="input" ref={ref}
        {...props}
      />
    );
  }
);
Input.displayName = "Input";
