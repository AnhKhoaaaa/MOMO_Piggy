import type { Metadata } from "next";
import { IntroScreen } from "@/screens/flow/IntroScreen";

export const metadata: Metadata = { title: "Giới thiệu trợ lý AI" };

export default function Page() {
  return <IntroScreen />;
}
