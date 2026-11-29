import type { Metadata } from "next";
import { EmergencyFundScreen } from "@/screens/flow/EmergencyFundScreen";

export const metadata: Metadata = { title: "Quỹ khẩn cấp" };

export default function Page() {
  return <EmergencyFundScreen />;
}
