import type { Metadata } from "next";
import { BlacklistedTransferScreen } from "@/screens/flow/TransferWarningScreen";

export const metadata: Metadata = { title: "Tài khoản trong danh sách đen" };

export default function Page() {
  return <BlacklistedTransferScreen />;
}
