/** Đường dẫn ảnh mascot trong /public/piggy (dùng được ở cả server & client component). */
export type Expression = "default" | "happy" | "thinking" | "rewarded" | "alert" | "sleep";

export const MASCOT_SRC: Record<Expression | "face" | "front" | "turnaround", string> = {
  default: "/piggy/exp_default.png",
  happy: "/piggy/figma/happy.png",
  thinking: "/piggy/figma/thinking.png",
  rewarded: "/piggy/exp_rewarded.png",
  alert: "/piggy/figma/alert.png",
  sleep: "/piggy/exp_sleep.png",
  face: "/piggy/figma/avatar.png",
  front: "/piggy/front.png",
  turnaround: "/piggy/turnaround.png",
};
