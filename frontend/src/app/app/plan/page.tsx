import type { Metadata } from "next";
import { PlanScreen } from "@/screens/flow/PlanScreen";

export const metadata: Metadata = { title: "Kế hoạch 3 giai đoạn" };

export default function Page() {
  return <PlanScreen />;
}
