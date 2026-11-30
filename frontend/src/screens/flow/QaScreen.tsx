"use client";
import { useState } from "react";
import Link from "next/link";
import type { AssistantAnswer } from "@/core/types";
import { api } from "@/core/api";
import { useApi } from "@/core/useApi";
import { Loading } from "@/components/ui/primitives";
import { AiBanner, AiBubble, ChatHeader, Screen, UserBubble } from "@/components/piggy";

/** 16 · Hỏi đáp với Piggy (US9.01 · US9.03 · US9.05) — trả lời bằng số engine, kèm nguồn & ngày kiểm tra. */
export function QaScreen() {
  const { data } = useApi(api.assistant.history);
  const [extra, setExtra] = useState<AssistantAnswer[]>([]);
  const [q, setQ] = useState("");
  const [sending, setSending] = useState(false);

  const send = async () => {
    if (!q.trim()) return;
    setSending(true);
    const a = await api.assistant.ask(q.trim());
    setExtra([...extra, a]);
    setQ("");
    setSending(false);
  };

  return (
    <Screen>
      <ChatHeader back="/app/plan" />
      <AiBanner />
      <main className="flex flex-1 flex-col gap-3 p-4" aria-live="polite">
        {!data ? <Loading /> : [...data, ...extra].map((a, i) => (
          <div key={i} className="flex flex-col gap-3">
            <UserBubble>{a.question}</UserBubble>
            <AiBubble>
              {a.answer}
              {a.basis && <span className="mt-2 block text-xs text-muted">{a.basis}</span>}
              {a.detailHref && (
                <Link href={a.detailHref} className="mt-2 inline-flex h-9 items-center rounded-full border border-visor-200 px-3.5 text-[13px] font-semibold">Xem chi tiết</Link>
              )}
              {a.source && <span className="mt-2 block text-xs font-semibold text-pink-700">{a.source}</span>}
            </AiBubble>
          </div>
        ))}
      </main>
      <form className="sticky bottom-0 border-t border-line bg-white px-3 pt-3 pb-[max(16px,env(safe-area-inset-bottom))]" onSubmit={(e) => { e.preventDefault(); send(); }}>
        <label>
          <span className="sr-only">Tin nhắn cho Piggy</span>
          <input value={q} onChange={(e) => setQ(e.target.value)} disabled={sending} placeholder="Tin nhắn cho Piggy" className="h-11 w-full rounded-full bg-visor-50 px-4 text-sm outline-none focus:ring-2 focus:ring-visor-200" />
        </label>
      </form>
    </Screen>
  );
}
