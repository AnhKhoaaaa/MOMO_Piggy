import type { Metadata } from "next";
import { QaScreen } from "@/screens/flow/QaScreen";

export const metadata: Metadata = { title: "Hỏi đáp với Piggy" };

export default function Page() {
  return <QaScreen />;
}
