import type { Metadata } from "next";
import { DebitScreen } from "@/screens/flow/DebitScreen";

export const metadata: Metadata = { title: "Phiếu trích kỳ đầu" };

export default function Page() {
  return <DebitScreen />;
}
