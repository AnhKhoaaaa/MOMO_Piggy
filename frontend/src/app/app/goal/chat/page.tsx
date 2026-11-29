import type { Metadata } from "next";
import { GoalChatScreen } from "@/screens/flow/GoalChatScreen";

export const metadata: Metadata = { title: "Đặt mục tiêu qua chat" };

export default function Page() {
  return <GoalChatScreen />;
}
