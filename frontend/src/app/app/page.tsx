import type { Metadata } from "next";
import { HomeScreen } from "@/screens/flow/HomeScreen";

export const metadata: Metadata = { title: "Trang chủ" };

export default function Page() {
  return <HomeScreen />;
}
