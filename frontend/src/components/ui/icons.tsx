/** Bộ icon nét 24×24 dùng trong thiết kế (stroke = currentColor). */
type P = { size?: number; className?: string; strokeWidth?: number };

const Svg = ({ size = 22, className, strokeWidth = 1.8, children }: P & { children: React.ReactNode }) => (
  <svg aria-hidden width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" className={className}>
    {children}
  </svg>
);

export const BackIcon = (p: P) => <Svg {...p}><path d="M15 18l-6-6 6-6" /></Svg>;
export const CheckIcon = (p: P) => <Svg strokeWidth={3} {...p}><path d="M5 12l5 5L20 7" /></Svg>;
export const SparkIcon = (p: P) => <Svg {...p}><path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z" /></Svg>;
export const WarnIcon = (p: P) => <Svg strokeWidth={1.9} {...p}><path d="M12 3 2 20h20z" /><path d="M12 10v4M12 17h.01" /></Svg>;
export const ChevronRight = (p: P) => <Svg {...p}><path d="M9 6l6 6-6 6" /></Svg>;
export const LockIcon = (p: P) => <Svg {...p}><rect x="5" y="11" width="14" height="9" rx="2" /><path d="M8 11V8a4 4 0 0 1 8 0v3" /></Svg>;

/** Tay cầm kéo thả (6 chấm) */
export const GripIcon = ({ size = 16, className }: P) => (
  <svg aria-hidden width={size} height={size} viewBox="0 0 24 24" fill="#8B7FE8" className={className}>
    {[6, 12, 18].flatMap((y) => [9, 15].map((x) => <circle key={`${x}-${y}`} cx={x} cy={y} r="1.6" />))}
  </svg>
);
