import type { Metadata } from "next";
import { RiskResultScreen } from "@/screens/flow/RiskResultScreen";

export const metadata: Metadata = { title: "Kết quả mức rủi ro" };

export default function Page() {
  return <RiskResultScreen />;
}
