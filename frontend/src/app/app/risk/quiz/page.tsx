import type { Metadata } from "next";
import { RiskQuizScreen } from "@/screens/flow/RiskQuizScreen";

export const metadata: Metadata = { title: "Khẩu vị rủi ro" };

export default function Page() {
  return <RiskQuizScreen />;
}
