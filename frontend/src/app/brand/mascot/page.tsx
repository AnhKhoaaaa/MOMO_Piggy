import type { Metadata } from "next";
import { MascotPage } from "@/screens/brand/BrandPages";

export const metadata: Metadata = { title: "Mascot" };

export default function Page() {
  return <MascotPage />;
}
