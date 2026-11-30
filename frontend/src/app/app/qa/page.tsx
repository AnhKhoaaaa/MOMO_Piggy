import type { Metadata } from "next";
import { QaScreen } from "@/screens/flow/QaScreen";
import { PlannerPage } from "@/screens/planner/PlannerPage";

export const metadata: Metadata = { title: "Hỏi đáp với Piggy" };

export default function Page() {
  return <PlannerPage path="/app/qa"><QaScreen /></PlannerPage>;
}
