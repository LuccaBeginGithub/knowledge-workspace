import { cva } from "class-variance-authority";
import { clsx } from "clsx";
import { twMerge } from "tailwind-merge";
import type { ComponentProps } from "react";

const buttonVariants = cva(
  "inline-flex items-center justify-center rounded-md px-4 py-2 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 disabled:pointer-events-none disabled:opacity-45",
  {
    variants: {
      variant: {
        primary: "bg-[#254d3b] text-white hover:bg-[#173a2b]",
        outline: "border border-[#d4ded4] bg-white text-[#254d3b] hover:bg-[#edf2ec]",
        ghost: "text-[#254d3b] hover:bg-[#edf2ec]",
      },
      size: { default: "", sm: "px-2.5 py-1.5 text-xs" },
    },
    defaultVariants: { variant: "primary", size: "default" },
  },
);

export function Button({ className, variant, size, ...props }: ComponentProps<"button"> & {
  variant?: "primary" | "outline" | "ghost";
  size?: "default" | "sm";
}) {
  return <button className={twMerge(clsx(buttonVariants({ variant, size }), className))} {...props} />;
}
