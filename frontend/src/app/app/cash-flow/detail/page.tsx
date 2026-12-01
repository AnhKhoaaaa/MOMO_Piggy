import type { Metadata } from "next";
import { CashFlowDetailScreen } from "@/screens/flow/CashFlowDetailScreen";
import { PlannerPage } from "@/screens/planner/PlannerPage";

export const metadata: Metadata = { title: "Cách Piggy tính dòng tiền" };

export default function Page() {
  return <PlannerPage path="/app/cash-flow/detail"><CashFlowDetailScreen /></PlannerPage>;
}
