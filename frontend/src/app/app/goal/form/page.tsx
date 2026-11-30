import type { Metadata } from "next";
import { GoalFormScreen } from "@/screens/flow/GoalFormScreen";
import { PlannerPage } from "@/screens/planner/PlannerPage";

export const metadata: Metadata = { title: "Đặt mục tiêu bằng biểu mẫu" };

export default function Page() {
  return <PlannerPage path="/app/goal/form"><GoalFormScreen /></PlannerPage>;
}
