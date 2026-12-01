import Link from "next/link";
import { cn } from "@/lib/cn";

type Variant = "primary" | "secondary" | "ghost" | "danger" | "dangerOutline" | "onDanger" | "onDangerOutline";
type Size = "lg" | "md" | "sm";

const base =
  "inline-flex shrink-0 items-center justify-center gap-2 rounded-full px-3 py-2 text-center leading-tight font-semibold wrap-anywhere no-underline " +
  "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-visor-400 disabled:cursor-not-allowed aria-disabled:cursor-not-allowed";

const variants: Record<Variant, string> = {
  primary: "bg-ink text-white hover:bg-visor-700",
  secondary: "border-[1.5px] border-visor-200 bg-white text-ink hover:bg-visor-50",
  ghost: "bg-transparent text-ink hover:bg-visor-50",
  danger: "bg-danger-700 text-white hover:bg-[#9a1d2d]",
  dangerOutline: "border border-danger-300 bg-white text-danger-700 hover:bg-danger-50",
  onDanger: "bg-white text-danger-700 font-bold",
  onDangerOutline: "border border-white bg-transparent text-white",
};

const sizes: Record<Size, string> = {
  lg: "min-h-[52px] text-base",
  md: "min-h-12 text-[15px]",
  sm: "min-h-11 text-sm",
};

const disabledCls = "bg-line text-muted border-0 hover:bg-line";

export interface ButtonProps {
  children: React.ReactNode;
  variant?: Variant;
  size?: Size;
  href?: string;
  onClick?: () => void;
  disabled?: boolean;
  className?: string;
  fullWidth?: boolean;
  type?: "button" | "submit";
  form?: string;
  "aria-label"?: string;
}

/** Nút tròn (pill) theo guideline: nút chính nền Midnight chữ trắng; khóa = nền xám chữ phụ. */
export function Button({ children, variant = "primary", size = "lg", href, onClick, disabled, className, fullWidth = true, type = "button", form, ...aria }: ButtonProps) {
  const cls = cn(base, !disabled && "piggy-press", !disabled && variant === "primary" && "piggy-press-primary", fullWidth && "w-full", disabled ? disabledCls : variants[variant], sizes[size], className);
  if (href && !disabled)
    return (
      <Link href={href} className={cls} onClick={onClick} {...aria}>
        {children}
      </Link>
    );
  return (
    <button type={type} form={form} className={cls} onClick={onClick} disabled={disabled} {...aria}>
      {children}
    </button>
  );
}

/** Link dạng chữ (màu hồng đậm) — "Cách Piggy tính", "Điều khoản đầy đủ"… */
export function TextLink({ children, href, onClick, className }: { children: React.ReactNode; href?: string; onClick?: () => void; className?: string }) {
  const cls = cn("text-sm font-semibold text-pink-700 underline-offset-2 hover:underline", className);
  return href ? (
    <Link href={href} className={cls}>
      {children}
    </Link>
  ) : (
    <button type="button" onClick={onClick} className={cn(cls, "text-left")}>
      {children}
    </button>
  );
}
