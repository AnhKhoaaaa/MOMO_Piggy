"use client";
import { useEffect, useRef, type CSSProperties, type KeyboardEvent } from "react";
import { createPortal } from "react-dom";
import { cn } from "@/lib/cn";
import { CheckIcon } from "./icons";

/* ---------- Card ---------- */
export function Card({ children, className, tone = "white" }: { children: React.ReactNode; className?: string; tone?: "white" | "visor" | "pink" | "dark" }) {
  const tones = { white: "bg-white", visor: "bg-visor-50", pink: "bg-pink-50", dark: "bg-ink text-white" };
  return <div className={cn("rounded-card p-4", tones[tone], className)}>{children}</div>;
}

/* ---------- Notice (hộp chú thích màu) ---------- */
type NoticeTone = "warn" | "danger" | "info" | "success" | "visor" | "pink";
const noticeTones: Record<NoticeTone, string> = {
  warn: "bg-warn-50 text-warn-900",
  danger: "bg-danger-50 text-danger-700",
  info: "bg-info-50 text-info-700",
  success: "bg-success-50 text-success-700",
  visor: "bg-visor-50 text-ink",
  pink: "bg-pink-25 text-ink",
};
export function Notice({ children, tone = "warn", className, role }: { children: React.ReactNode; tone?: NoticeTone; className?: string; role?: string }) {
  return (
    <div role={role} className={cn("rounded-btn px-3 py-2.5 text-[13px] leading-[1.45]", noticeTones[tone], className)}>
      {children}
    </div>
  );
}

/* ---------- Tag (nhãn tròn nhỏ) ---------- */
export function Tag({ children, tone = "visor", className }: { children: React.ReactNode; tone?: NoticeTone | "dark" | "white"; className?: string }) {
  const tones = { ...noticeTones, dark: "bg-ink text-white", white: "bg-white text-ink" };
  return <span className={cn("inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold", tones[tone], className)}>{children}</span>;
}

/* ---------- Nút tròn "i" / "?" mở giải thích ---------- */
export function InfoDot({ symbol = "i", onClick, label, tone = "visor", size = 20 }: { symbol?: "i" | "?"; onClick?: () => void; label: string; tone?: "visor" | "pink" | "danger"; size?: number }) {
  const tones = { visor: "border-visor-700 text-visor-700", pink: "border-pink-700 text-pink-700", danger: "border-danger-700 text-danger-700" };
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      className={cn("relative inline-flex shrink-0 items-center justify-center rounded-full border text-[11px] font-bold leading-none", tones[tone],
        "after:absolute after:-inset-3 after:content-['']")}
      style={{ width: size, height: size }}
    >
      {symbol}
    </button>
  );
}

/* ---------- Checkbox ---------- */
export function Checkbox({ checked, onChange, children, className, descriptionId, disabled = false }: { checked: boolean; onChange: (v: boolean) => void; children: React.ReactNode; className?: string; descriptionId?: string; disabled?: boolean }) {
  return (
    <label className={cn("flex cursor-pointer items-start gap-3", disabled && "cursor-wait opacity-60", className)}>
      <input type="checkbox" className="peer sr-only" checked={checked} disabled={disabled} aria-describedby={descriptionId} onChange={(e) => onChange(e.target.checked)} />
      <span
        aria-hidden
        className={cn(
          "mt-px flex size-[22px] shrink-0 items-center justify-center rounded-[7px] peer-focus-visible:outline-2 peer-focus-visible:outline-visor-400",
          checked ? "bg-ink text-white" : "border-2 border-visor-400 bg-white",
        )}
      >
        {checked && <CheckIcon size={14} />}
      </span>
      <span className="min-w-0 flex-1">{children}</span>
    </label>
  );
}

/* ---------- Radio dot ---------- */
export function RadioDot({ on }: { on: boolean }) {
  return (
    <span
      aria-hidden
      className={cn("size-[22px] shrink-0 rounded-full", on ? "border-[7px] border-ink bg-white" : "border-2 border-visor-400 bg-white")}
    />
  );
}

/* ---------- Tabs dạng viên thuốc ---------- */
export function PillTabs<T extends string | number>({ tabs, value, onChange, label, id, sharedPanel, compact }: {
  tabs: { value: T; label: string; updated?: boolean }[];
  value: T;
  onChange: (v: T) => void;
  label: string;
  id?: string;
  sharedPanel?: boolean;
  compact?: boolean;
}) {
  function navigate(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const targets: Record<string, number> = {
      ArrowLeft: (index - 1 + tabs.length) % tabs.length,
      ArrowRight: (index + 1) % tabs.length,
      Home: 0,
      End: tabs.length - 1,
    };
    const next = targets[event.key];
    if (next === undefined) return;
    event.preventDefault();
    event.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>('[role="tab"]')[next]?.focus();
    onChange(tabs[next].value);
  }

  return (
    <div role="tablist" aria-label={label}
      className={cn("piggy-tabs relative isolate flex shrink-0 gap-1 rounded-full border border-line bg-white", compact ? "p-0.5" : "p-1")}
      data-compact={compact || undefined}
      style={{ "--piggy-tab-index": tabs.findIndex((tab) => tab.value === value), "--piggy-tab-count": Math.max(1, tabs.length) } as CSSProperties}
    >
      {tabs.map((t, index) => {
        const on = t.value === value;
        return (
          <button
            key={String(t.value)}
            role="tab"
            type="button"
            id={id && `${id}-tab-${t.value}`}
            aria-controls={id && (sharedPanel ? `${id}-panel` : `${id}-panel-${t.value}`)}
            aria-label={t.label}
            aria-describedby={t.updated && id ? `${id}-tab-${t.value}-updated` : undefined}
            aria-selected={on}
            tabIndex={on ? 0 : -1}
            onKeyDown={(event) => navigate(event, index)}
            onClick={() => onChange(t.value)}
            className={cn("piggy-press flex min-h-11 min-w-0 flex-1 items-center justify-center gap-1 rounded-full px-1.5 py-1 text-[13px] leading-tight font-semibold wrap-anywhere", on ? "text-white" : "text-ink")}
          >
            {t.label}
            {t.updated && <><span aria-hidden className="size-2 shrink-0 rounded-full bg-pink-400" /><span id={id && `${id}-tab-${t.value}-updated`} className="sr-only">Mới cập nhật</span></>}
          </button>
        );
      })}
    </div>
  );
}

/* ---------- Ô lựa chọn (OptionTile) ---------- */
export function OptionTile({ selected, onClick, label, sub, className, outline }: { selected: boolean; onClick: () => void; label: string; sub?: string; className?: string; outline?: boolean }) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onClick}
      className={cn(
        "piggy-press flex min-h-12 flex-1 flex-col items-center justify-center rounded-btn px-2 py-2 text-center text-xs font-semibold",
        outline ? cn("border bg-white text-ink", selected ? "border-ink ring-1 ring-inset ring-ink" : "border-line")
          : selected ? "bg-ink text-white" : "border border-line bg-white text-ink",
        className,
      )}
    >
      {label}
      {sub && <span className={cn("mt-0.5 text-[11px] font-medium", selected && !outline ? "text-[#D9D5EA]" : "text-muted")}>{sub}</span>}
    </button>
  );
}

/* ---------- Dòng nhãn – giá trị ---------- */
export function KV({ label, note, value, bold, last, valueClass }: { label: React.ReactNode; note?: React.ReactNode; value: React.ReactNode; bold?: boolean; last?: boolean; valueClass?: string }) {
  return (
    <div className={cn("flex items-start justify-between gap-3 py-2.5", !last && "border-b border-line")}>
      <span className="flex min-w-0 flex-col gap-0.5">
        <span className={cn("text-sm", bold && "font-semibold")}>{label}</span>
        {note && <span className="text-xs text-muted">{note}</span>}
      </span>
      <span className={cn("tnum shrink-0 text-right text-sm", bold ? "font-bold" : "font-medium", valueClass)}>{value}</span>
    </div>
  );
}

/* ---------- Trước → sau ---------- */
export function Diff({ before, after }: { before: string; after: string }) {
  return (
    <span className="tnum font-semibold">
      {before} <span className="text-visor-400">→</span> {after}
    </span>
  );
}

/* ---------- Thanh tiến độ ---------- */
export function ProgressBar({ value, className, tone = "ink" }: { value: number; className?: string; tone?: "ink" | "pink" | "white" }) {
  const fill = { ink: "bg-ink", pink: "bg-pink-400", white: "bg-white" }[tone];
  return (
    <div className={cn("h-2 overflow-hidden rounded-full bg-visor-50", className)}>
      <div className={cn("piggy-progress-fill h-full rounded-full transition-[width] duration-500", fill)} style={{ width: `${Math.max(0, Math.min(100, value * 100))}%` }} />
    </div>
  );
}

/* ---------- Ô nhập có nhãn & lỗi ---------- */
export function Field({ label, value, onChange, placeholder, inputMode, error, big, className }: {
  label: React.ReactNode; value: string; onChange: (v: string) => void; placeholder?: string; inputMode?: "numeric" | "text"; error?: string; big?: boolean; className?: string;
}) {
  return (
    <label className={cn("flex flex-col gap-1.5 text-[13px] font-medium", className)}>
      {label}
      <input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        inputMode={inputMode}
        aria-invalid={!!error || undefined}
        className={cn(
          "h-12 w-full rounded-field border bg-white px-3 font-normal text-ink outline-none focus:border-visor-400",
          big ? "text-xl font-semibold" : "text-[15px]",
          error ? "border-danger-700" : "border-line",
        )}
      />
      {error && (
        <span role="alert" className="text-xs font-medium text-danger-700">
          {error}
        </span>
      )}
    </label>
  );
}

/* ---------- Tấm trượt từ dưới (bottom sheet) ---------- */
export function Sheet({ open, onClose, children, label }: { open: boolean; onClose?: () => void; children: React.ReactNode; label: string }) {
  if (!open) return null;
  return <OpenSheet onClose={onClose} label={label}>{children}</OpenSheet>;
}

function OpenSheet({ onClose, label, children }: { onClose?: () => void; label: string; children: React.ReactNode }) {
  const dialog = useRef<HTMLDivElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const opener = document.activeElement;
    const background = [...document.querySelectorAll<HTMLElement>("[data-piggy-background]")].filter((element) => !element.inert);
    background.forEach((element) => { element.inert = true; });
    (closeButton.current ?? dialog.current)?.focus({ preventScroll: true });
    return () => {
      background.forEach((element) => { element.inert = false; });
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus({ preventScroll: true });
    };
  }, []);

  function keepFocus(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "Escape" && onClose) {
      event.preventDefault();
      onClose();
    }
    if (event.key !== "Tab") return;
    const controls = [...event.currentTarget.querySelectorAll<HTMLElement>(
      'a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), summary, [tabindex="0"]',
    )].filter((element) => element.tabIndex >= 0 && element.getClientRects().length > 0);
    const first = controls[0];
    const last = controls.at(-1);
    if (!first || (event.shiftKey && (document.activeElement === first || document.activeElement === dialog.current)) || (!event.shiftKey && document.activeElement === last)) {
      event.preventDefault();
      (event.shiftKey ? last : first)?.focus();
    }
  }

  const frame = typeof document === "undefined" ? null : document.getElementById("piggy-app-frame");
  const overlay = (
    <div className={cn("inset-0 z-40", frame ? "absolute" : "fixed mx-auto max-w-(--app-w)")}>
      <div aria-hidden="true" onClick={onClose} className="piggy-backdrop-enter absolute inset-0 bg-ink/45" />
      <div
        ref={dialog}
        role="dialog"
        aria-modal="true"
        aria-label={label}
        tabIndex={-1}
        onKeyDown={keepFocus}
        className="piggy-sheet-enter absolute inset-x-0 bottom-0 flex max-h-[92%] flex-col gap-3 overflow-y-auto rounded-t-sheet bg-white px-5 pt-2.5 pb-[max(16px,env(safe-area-inset-bottom))] outline-none overscroll-y-contain md:pb-4"
      >
        <div className="flex min-h-11 shrink-0 items-center justify-center">
          <span aria-hidden className="h-[5px] w-10 shrink-0 rounded-full bg-line" />
          {onClose && (
            <button
              ref={closeButton}
              type="button"
              aria-label="Đóng hộp thoại"
              onClick={onClose}
              className="absolute right-4 top-2.5 grid size-11 place-items-center rounded-full bg-visor-50 text-sm font-bold text-ink hover:bg-visor-200"
            >
              ✕
            </button>
          )}
        </div>
        {children}
      </div>
    </div>
  );
  return frame ? createPortal(overlay, frame) : overlay;
}

/* ---------- Skeleton / lỗi tải ---------- */
export function Loading({ lines = 3 }: { lines?: number }) {
  return (
    <div className="flex flex-col gap-3" role="status">
      <span className="sr-only">Đang tải dữ liệu</span>
      {Array.from({ length: lines }, (_, i) => (
        <div aria-hidden key={i} className="h-16 animate-pulse rounded-card bg-white/70" />
      ))}
    </div>
  );
}

export function LoadError({ error, onRetry }: { error: Error; onRetry: () => void }) {
  return (
    <Notice tone="danger" role="alert" className="m-4">
      Không tải được dữ liệu: {error.message}.{" "}
      <button type="button" onClick={onRetry} className="font-semibold underline">
        Thử lại
      </button>
    </Notice>
  );
}
