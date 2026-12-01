import type { Metadata, Viewport } from "next";
import "@fontsource/be-vietnam-pro/400.css";
import "@fontsource/be-vietnam-pro/500.css";
import "@fontsource/be-vietnam-pro/600.css";
import "@fontsource/be-vietnam-pro/700.css";
import "./globals.css";
import "./motion.css";
import { ApiSetup } from "@/core/api/setup";

export const metadata: Metadata = {
  title: { default: "Piggy — Trợ lý tài chính AI", template: "%s · Piggy" },
  description: "Giao diện Piggy: brand guideline và luồng khách hàng Must Have.",
};

export const viewport: Viewport = {
  themeColor: "#1B153C",
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  interactiveWidget: "resizes-content",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="vi">
      <body className="min-h-dvh">
        <ApiSetup />
        {children}
      </body>
    </html>
  );
}
