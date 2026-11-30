import type { Metadata } from "next";
import { ShortfallScreen } from "@/screens/flow/ShortfallScreen";
import { PlannerPage } from "@/screens/planner/PlannerPage";

export const metadata: Metadata = { title: "3 phương án khi thiếu tiền" };

export default function Page() {
  return <PlannerPage path="/app/plan/shortfall"><ShortfallScreen /></PlannerPage>;
}
