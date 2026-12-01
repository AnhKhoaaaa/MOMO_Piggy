import type { Metadata } from "next";
import { EssentialsScreen } from "@/screens/flow/EssentialsScreen";
import { PlannerPage } from "@/screens/planner/PlannerPage";

export const metadata: Metadata = { title: "Chi tiêu thiết yếu" };

export default function Page() {
  return <PlannerPage path="/app/emergency/essentials"><EssentialsScreen /></PlannerPage>;
}
