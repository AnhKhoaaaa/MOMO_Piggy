import type { Metadata } from "next";
import { EmergencyFundScreen } from "@/screens/flow/EmergencyFundScreen";
import { PlannerPage } from "@/screens/planner/PlannerPage";

export const metadata: Metadata = { title: "Quỹ khẩn cấp" };

export default function Page() {
  return <PlannerPage path="/app/emergency/fund"><EmergencyFundScreen /></PlannerPage>;
}
