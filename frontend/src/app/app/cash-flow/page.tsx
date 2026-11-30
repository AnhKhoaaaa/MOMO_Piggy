import type { Metadata } from "next";
import { CashFlowScreen } from "@/screens/flow/CashFlowScreen";
import { PlannerPage } from "@/screens/planner/PlannerPage";

export const metadata: Metadata = { title: "Dòng tiền" };

export default function Page() {
  return <PlannerPage path="/app/cash-flow"><CashFlowScreen /></PlannerPage>;
}
