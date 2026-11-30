import type { Metadata } from "next";
import { ColorsPage } from "@/screens/brand/BrandPages";

export const metadata: Metadata = { title: "Màu sắc" };

export default function Page() {
  return <ColorsPage />;
}
