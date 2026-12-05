const returnPaths = {
  home: "/app",
  cashflow: "/app/cash-flow",
  contribution: "/app/debit",
  chat: "/app/plan?view=chat",
  saved: "/app/plan?view=plan",
  preview: "/app/plan?view=preview",
} as const;

type ExpenseOrigin = keyof typeof returnPaths;

export function expenseHref(origin?: ExpenseOrigin, caseId?: string) {
  const query = new URLSearchParams();
  if (origin) query.set("from", origin);
  if (caseId) query.set("caseId", caseId);
  return query.size ? `/app/expense?${query}` : "/app/expense";
}

export function expenseOrigin(value: string | null): ExpenseOrigin | undefined {
  return value && Object.hasOwn(returnPaths, value) ? value as ExpenseOrigin : undefined;
}

export function expenseReturnHref(origin?: ExpenseOrigin) {
  return origin ? returnPaths[origin] : returnPaths.home;
}
