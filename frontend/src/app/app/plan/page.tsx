import type { Metadata } from "next";
import { PlanScreen } from "@/screens/flow/PlanScreen";
import { PlannerPage } from "@/screens/planner/PlannerPage";

export const metadata: Metadata = { title: "Lập kế hoạch" };

export default function Page() {
  return <PlannerPage path="/app/plan"><PlanScreen /></PlannerPage>;
}
