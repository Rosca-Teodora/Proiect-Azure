import { useNavigate } from "react-router-dom";
import { markNotificationRead, type AppNotification } from "../Api";

const relative = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });

// "5 minutes ago", "yesterday", ...
function timeAgo(date: string) {
    const seconds = Math.round((new Date(date).getTime() - Date.now()) / 1000);
    const steps: [Intl.RelativeTimeFormatUnit, number][] = [["day", 86400], ["hour", 3600], ["minute", 60]];
    for (const [unit, size] of steps) {
        if (Math.abs(seconds) >= size) return relative.format(Math.round(seconds / size), unit);
    }
    return "just now";
}

// one notification: clicking marks it as read and opens what it's about
function NotificationItem({ notification, onOpen }: { notification: AppNotification; onOpen?: () => void }) {
    const navigate = useNavigate();

    async function open() {
        onOpen?.();
        if (!notification.read) {
            try {
                await markNotificationRead(notification.id);
            } catch {
                // still open the link; it stays unread and can be retried
            }
        }
        navigate(notification.link);
    }

    return (
        <button
            onClick={open}
            className="flex w-full gap-2.5 rounded-card px-3 py-2.5 text-left transition-colors duration-150 hover:bg-subtle focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent"
        >
            <span
                aria-hidden="true"
                className={`mt-1.5 size-2 shrink-0 rounded-full ${notification.read ? "bg-transparent" : "bg-accent"}`}
            />
            <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                <span className={`text-label ${notification.read ? "text-ink-muted" : "font-medium text-ink"}`}>
                    {notification.message}
                    {!notification.read && <span className="sr-only"> (unread)</span>}
                </span>
                {notification.detail && (
                    <span className="line-clamp-2 text-meta text-ink-muted">{notification.detail}</span>
                )}
                <time dateTime={notification.created_date} className="text-meta text-ink-faint">
                    {timeAgo(notification.created_date)}
                </time>
            </span>
        </button>
    );
}

export default NotificationItem;
