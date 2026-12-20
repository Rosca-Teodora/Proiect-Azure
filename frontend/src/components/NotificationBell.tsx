import { useCallback, useEffect, useRef, useState } from "react";
import {
    getNotifications,
    getUnreadNotificationCount,
    markAllNotificationsRead,
    NOTIFICATIONS_CHANGED,
    type AppNotification,
} from "../Api";
import NotificationItem from "./NotificationItem";

const POLL_MS = 30_000; // how often the unread count is refreshed while the tab is visible

function BellIcon() {
    return (
        <svg aria-hidden="true" viewBox="0 0 24 24" className="size-[18px]" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
            <path d="M6 9a6 6 0 1 1 12 0c0 4.5 1.5 6.5 2.5 7.5h-17C4.5 15.5 6 13.5 6 9Z" />
            <path d="M10 19.5a2 2 0 0 0 4 0" />
        </svg>
    );
}

// bell in the navbar: red badge with the unread count, panel with the latest notifications
// (full width under the navbar on phones, anchored to the bell's right edge from sm up)
function NotificationBell() {
    const [open, setOpen] = useState(false);
    const [unread, setUnread] = useState(0);
    const [items, setItems] = useState<AppNotification[]>([]);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const wrapperRef = useRef<HTMLDivElement>(null);
    const buttonRef = useRef<HTMLButtonElement>(null);

    const refreshCount = useCallback(() => {
        getUnreadNotificationCount().then(setUnread).catch(() => { /* keep the last known count */ });
    }, []);

    const refreshList = useCallback(() => {
        setLoading(true);
        setError(null);
        getNotifications()
            .then(setItems)
            .catch(() => setError("Couldn't load notifications. Try again in a moment."))
            .finally(() => setLoading(false));
    }, []);

    // poll the count only while the tab is visible; refresh right away when it comes back
    useEffect(() => {
        refreshCount();
        const timer = window.setInterval(() => {
            if (document.visibilityState === "visible") refreshCount();
        }, POLL_MS);
        const onVisible = () => { if (document.visibilityState === "visible") refreshCount(); };
        document.addEventListener("visibilitychange", onVisible);
        window.addEventListener(NOTIFICATIONS_CHANGED, refreshCount);
        return () => {
            window.clearInterval(timer);
            document.removeEventListener("visibilitychange", onVisible);
            window.removeEventListener(NOTIFICATIONS_CHANGED, refreshCount);
        };
    }, [refreshCount]);

    // while open: reload the list on changes, close on outside click or escape
    useEffect(() => {
        if (!open) return;
        refreshList();
        const onPointer = (e: MouseEvent) => {
            if (!wrapperRef.current?.contains(e.target as Node)) setOpen(false);
        };
        const onKey = (e: KeyboardEvent) => {
            if (e.key === "Escape") {
                setOpen(false);
                buttonRef.current?.focus();
            }
        };
        document.addEventListener("mousedown", onPointer);
        document.addEventListener("keydown", onKey);
        window.addEventListener(NOTIFICATIONS_CHANGED, refreshList);
        return () => {
            document.removeEventListener("mousedown", onPointer);
            document.removeEventListener("keydown", onKey);
            window.removeEventListener(NOTIFICATIONS_CHANGED, refreshList);
        };
    }, [open, refreshList]);

    async function handleMarkAll() {
        try {
            await markAllNotificationsRead();
        } catch {
            setError("Couldn't mark notifications as read. Try again.");
        }
    }

    const label = unread > 0 ? `Notifications, ${unread} unread` : "Notifications";

    return (
        <div ref={wrapperRef} className="relative">
            <button
                ref={buttonRef}
                className={`btn btn-sm relative px-2 ${open ? "bg-accent-soft text-accent" : "btn-ghost"}`}
                aria-label={label}
                aria-expanded={open}
                aria-haspopup="dialog"
                onClick={() => setOpen((v) => !v)}
            >
                <BellIcon />
                {unread > 0 && (
                    <span
                        aria-hidden="true"
                        className="absolute -top-1 -right-1 flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-danger px-1 text-[11px] leading-none font-semibold tabular-nums text-white ring-2 ring-surface"
                    >
                        {unread > 9 ? "9+" : unread}
                    </span>
                )}
            </button>

            {open && (
                <div
                    role="dialog"
                    aria-label="Notifications"
                    className="fixed inset-x-3 top-16 z-50 flex whitespace-normal max-h-[min(32rem,calc(100dvh-5rem))] flex-col sm:absolute sm:inset-x-auto sm:top-full sm:right-0 sm:mt-2 sm:w-[23rem] overflow-hidden rounded-panel border border-line bg-surface shadow-[0_12px_32px_-12px_rgb(28_24_21/0.28)]"
                >
                    <div className="flex items-center justify-between border-b border-line px-4 py-3">
                        <h2 className="text-label font-semibold text-ink">Notifications</h2>
                        <button
                            className="btn btn-sm btn-ghost"
                            onClick={handleMarkAll}
                            disabled={unread === 0}
                        >
                            Mark all as read
                        </button>
                    </div>

                    <div className="overflow-y-auto p-1.5">
                        {error && <p className="px-3 py-2 text-label text-danger" role="alert">{error}</p>}
                        {loading && items.length === 0 ? (
                            <div className="flex flex-col gap-2 p-2">
                                <div className="h-12 animate-pulse rounded-card bg-subtle" />
                                <div className="h-12 animate-pulse rounded-card bg-subtle" />
                            </div>
                        ) : items.length === 0 && !error ? (
                            <p className="px-3 py-6 text-label text-ink-muted">
                                You're all caught up. When someone assigns you a task, comments on one of your tasks or adds you to a board, it shows up here.
                            </p>
                        ) : (
                            <ul>
                                {items.map((n) => (
                                    <li key={n.id}>
                                        <NotificationItem notification={n} onOpen={() => setOpen(false)} />
                                    </li>
                                ))}
                            </ul>
                        )}
                    </div>
                </div>
            )}
        </div>
    );
}

export default NotificationBell;
