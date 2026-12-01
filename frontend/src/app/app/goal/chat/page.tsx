import type { Metadata } from "next";
import { GoalChatScreen } from "@/screens/flow/GoalChatScreen";
import { PlannerPage } from "@/screens/planner/PlannerPage";

export const metadata: Metadata = { title: "Đặt mục tiêu qua chat" };

export default function Page() {
  return <PlannerPage path="/app/goal/chat"><GoalChatScreen /></PlannerPage>;
}
