import type { Metadata } from "next";
import { DebitShortageScreen } from "@/screens/flow/DebitShortageScreen";

export const metadata: Metadata = { title: "Thiếu khoản dư kỳ này" };

export default function Page() {
  return <DebitShortageScreen />;
}
