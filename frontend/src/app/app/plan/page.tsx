import type { Metadata } from "next";
import { PlanScreen } from "@/screens/flow/PlanScreen";
import { PlannerPage } from "@/screens/planner/PlannerPage";

export const metadata: Metadata = { title: "Kế hoạch 3 giai đoạn" };

export default function Page() {
  return <PlannerPage path="/app/plan"><PlanScreen /></PlannerPage>;
}
