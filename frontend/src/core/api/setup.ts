"use client";
/**
 * Cấu hình API cho bản web. Đọc biến môi trường lúc build:
 *   NEXT_PUBLIC_API_MODE=mock|live
 *   NEXT_PUBLIC_API_BASE_URL=https://.../api/v1
 * (File này riêng cho web; bản mobile có setup.ts riêng đọc EXPO_PUBLIC_*.)
 */
import { configureApi } from "./client";
import { plannerMode } from "./planner";

configureApi({
  sessionProtection: true,
  mode: plannerMode ? "live" : "mock",
  baseUrl: (process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1").replace(/\/planner\/?$/, ""),
  getToken: () => (typeof window === "undefined" ? null : window.localStorage.getItem("piggy.token")),
});

export function ApiSetup() {
  return null;
}
