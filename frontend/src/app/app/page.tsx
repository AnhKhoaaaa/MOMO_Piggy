import type { Metadata } from "next";
import { HomeScreen } from "@/screens/flow/HomeScreen";
import { PlannerPage } from "@/screens/planner/PlannerPage";

export const metadata: Metadata = { title: "Trang chủ" };

export default function Page() {
  return <PlannerPage path="/app"><HomeScreen /></PlannerPage>;
}
