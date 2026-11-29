import { BrandNav } from "@/components/shell/BrandNav";

export default function BrandLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-dvh bg-white">
      <BrandNav />
      {children}
    </div>
  );
}
