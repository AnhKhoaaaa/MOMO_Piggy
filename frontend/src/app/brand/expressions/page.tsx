import type { Metadata } from "next";
import { ExpressionsPage } from "@/screens/brand/BrandPages";

export const metadata: Metadata = { title: "Biểu cảm" };

export default function Page() {
  return <ExpressionsPage />;
}
