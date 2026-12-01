import type { Metadata } from "next";
import { ConsentScreen } from "@/screens/flow/ConsentScreen";
import { PlannerPage } from "@/screens/planner/PlannerPage";

export const metadata: Metadata = { title: "Đồng ý dữ liệu" };

export default function Page() {
  return <PlannerPage path="/app/consent"><ConsentScreen /></PlannerPage>;
}
