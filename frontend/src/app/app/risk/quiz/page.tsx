import type { Metadata } from "next";
import { RiskQuizScreen } from "@/screens/flow/RiskQuizScreen";
import { PlannerPage } from "@/screens/planner/PlannerPage";

export const metadata: Metadata = { title: "Khẩu vị rủi ro" };

export default function Page() {
  return <PlannerPage path="/app/risk/quiz"><RiskQuizScreen /></PlannerPage>;
}
