// deadlines are picked as a day; the api stores a datetime, so a day means its end in local time

// "2026-12-21" -> iso string for 23:59 local that day, "" -> null (no deadline)
export function toDeadline(day: string): string | null {
    if (!day) return null;
    const [year, month, date] = day.split("-").map(Number);
    return new Date(year, month - 1, date, 23, 59).toISOString();
}

// iso string -> "2026-12-21" for <input type="date">
export function toDateInput(deadline: string | null): string {
    if (!deadline) return "";
    const d = new Date(deadline);
    const pad = (n: number) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function formatDeadline(deadline: string, withYear = false) {
    return new Date(deadline).toLocaleDateString(undefined, {
        day: "numeric",
        month: "short",
        ...(withYear ? { year: "numeric" } : {}),
    });
}

export function isOverdue(deadline: string | null) {
    return deadline !== null && new Date(deadline).getTime() < Date.now();
}
