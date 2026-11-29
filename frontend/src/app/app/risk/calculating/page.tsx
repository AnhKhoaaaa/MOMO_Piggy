import type { Metadata } from "next";
import { CalculatingScreen } from "@/screens/flow/CalculatingScreen";

export const metadata: Metadata = { title: "Piggy đang tính toán" };

export default function Page() {
  return <CalculatingScreen />;
}
