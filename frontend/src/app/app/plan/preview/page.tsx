import type { Metadata } from "next";
import { PlanPreviewScreen } from "@/screens/flow/PlanPreviewScreen";
import { PlannerPage } from "@/screens/planner/PlannerPage";

export const metadata: Metadata = { title: "Bản xem thử" };

export default function Page() {
  return <PlannerPage path="/app/plan/preview"><PlanPreviewScreen /></PlannerPage>;
}
