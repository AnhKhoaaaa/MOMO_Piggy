import type { Metadata } from "next";
import { CoverPage } from "@/screens/brand/BrandPages";

export const metadata: Metadata = { title: "Brand guideline" };

export default function Page() {
  return <CoverPage />;
}
