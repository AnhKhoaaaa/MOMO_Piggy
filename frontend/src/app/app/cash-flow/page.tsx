import type { Metadata } from "next";
import { CashFlowScreen } from "@/screens/flow/CashFlowScreen";

export const metadata: Metadata = { title: "Dòng tiền" };

export default function Page() {
  return <CashFlowScreen />;
}
