import type { Metadata } from "next";
import { DebitShortageScreen } from "@/screens/flow/DebitShortageScreen";
import { PlannerPage } from "@/screens/planner/PlannerPage";

export const metadata: Metadata = { title: "Thiếu khoản dư kỳ này" };

export default function Page() {
  return <PlannerPage path="/app/debit/shortage"><DebitShortageScreen /></PlannerPage>;
}
