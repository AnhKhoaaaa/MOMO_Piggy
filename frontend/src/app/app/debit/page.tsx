import type { Metadata } from "next";
import { DebitScreen } from "@/screens/flow/DebitScreen";
import { PlannerPage } from "@/screens/planner/PlannerPage";

export const metadata: Metadata = { title: "Góp tiền" };

export default function Page() {
  return <PlannerPage path="/app/debit"><DebitScreen /></PlannerPage>;
}
