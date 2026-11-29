import type { Metadata } from "next";
import { PlanPreviewScreen } from "@/screens/flow/PlanPreviewScreen";

export const metadata: Metadata = { title: "Bản xem thử" };

export default function Page() {
  return <PlanPreviewScreen />;
}
