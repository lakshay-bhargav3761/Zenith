import { forwardRef, useRef, type ButtonHTMLAttributes, type MouseEvent } from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { Loader2 } from "lucide-react";
import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-xl text-sm font-semibold transition-[background,color,border,box-shadow,transform] duration-200 disabled:pointer-events-none disabled:opacity-50 active:translate-y-px [&_svg]:size-4 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        primary: "bg-gold text-[#14110b] hover:bg-gold-hi shadow-[0_6px_20px_-10px_var(--gold)]",
        secondary: "border border-line-strong bg-transparent text-fg hover:border-gold hover:text-gold",
        ghost: "text-fg-2 hover:bg-surface-2 hover:text-fg",
        subtle: "bg-surface-2 text-fg border border-line hover:border-line-strong",
        danger: "bg-danger/90 text-white hover:bg-danger",
        link: "text-gold underline-offset-4 hover:underline px-0 h-auto",
      },
      size: {
        sm: "h-8 px-3 text-xs",
        md: "h-10 px-4",
        lg: "h-12 px-6 text-[15px]",
        icon: "h-9 w-9",
      },
    },
    defaultVariants: { variant: "primary", size: "md" },
  },
);

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof buttonVariants> {
  asChild?: boolean;
  /** Set on every button that saves or creates something. It also ignores the second click of a double click. */
  loading?: boolean;
}

const DOUBLE_CLICK_MS = 400;

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, asChild, loading, children, disabled, onClick, ...props }, ref) => {
    // "disabled" only arrives with the next redraw, so a very quick second click could otherwise send the request twice.
    const last = useRef(-Infinity);
    if (loading) last.current = -Infinity; // the button is disabled from here on, and must work again at once if saving fails
    const click = (e: MouseEvent<HTMLButtonElement>) => {
      if (loading !== undefined) {
        if (e.timeStamp - last.current < DOUBLE_CLICK_MS) return e.preventDefault();
        last.current = e.timeStamp;
      }
      onClick?.(e);
    };
    const Comp = asChild ? Slot : "button";
    return (
      <Comp ref={ref} className={cn(buttonVariants({ variant, size }), className)} disabled={disabled || loading} onClick={click} {...props}>
        {asChild ? children : (
          <>
            {loading && <Loader2 className="animate-spin" aria-hidden />}
            {children}
          </>
        )}
      </Comp>
    );
  },
);
Button.displayName = "Button";
export { buttonVariants };
