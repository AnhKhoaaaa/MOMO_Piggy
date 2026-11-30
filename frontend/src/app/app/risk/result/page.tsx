import type { Metadata } from "next";
import { RiskResultScreen } from "@/screens/flow/RiskResultScreen";
import { PlannerPage } from "@/screens/planner/PlannerPage";

export const metadata: Metadata = { title: "Kết quả mức rủi ro" };

export default function Page() {
  return <PlannerPage path="/app/risk/result"><RiskResultScreen /></PlannerPage>;
}
