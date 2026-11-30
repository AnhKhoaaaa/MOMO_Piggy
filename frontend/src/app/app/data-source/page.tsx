import type { Metadata } from "next";
import { DataSourceScreen } from "@/screens/flow/DataSourceScreen";
import { PlannerPage } from "@/screens/planner/PlannerPage";

export const metadata: Metadata = { title: "Chọn nguồn dữ liệu" };

export default function Page() {
  return <PlannerPage path="/app/data-source"><DataSourceScreen /></PlannerPage>;
}
