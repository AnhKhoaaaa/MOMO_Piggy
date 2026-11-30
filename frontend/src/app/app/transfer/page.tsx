import type { Metadata } from "next";
import { TransferWarningScreen } from "@/screens/flow/TransferWarningScreen";

export const metadata: Metadata = { title: "Cảnh báo lừa đảo" };

export default function Page() {
  return <TransferWarningScreen />;
}
