import type { Metadata } from "next";
import { CashFlowDetailScreen } from "@/screens/flow/CashFlowDetailScreen";

export const metadata: Metadata = { title: "Cách Piggy tính dòng tiền" };

export default function Page() {
  return <CashFlowDetailScreen />;
}
