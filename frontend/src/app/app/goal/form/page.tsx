import type { Metadata } from "next";
import { GoalFormScreen } from "@/screens/flow/GoalFormScreen";

export const metadata: Metadata = { title: "Đặt mục tiêu bằng biểu mẫu" };

export default function Page() {
  return <GoalFormScreen />;
}
