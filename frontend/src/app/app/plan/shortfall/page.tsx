import type { Metadata } from "next";
import { ShortfallScreen } from "@/screens/flow/ShortfallScreen";

export const metadata: Metadata = { title: "3 phương án khi thiếu tiền" };

export default function Page() {
  return <ShortfallScreen />;
}
