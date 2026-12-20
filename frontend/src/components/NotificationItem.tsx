import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { acceptInvitation, declineInvitation, markNotificationRead, type AppNotification } from "../Api";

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

function UnreadDot({ read }: { read: boolean }) {
    return <span aria-hidden="true" className={`mt-1.5 size-2 shrink-0 rounded-full ${read ? "bg-transparent" : "bg-accent"}`} />;
}

const ANSWERED: Record<string, string> = {
    ACCEPTED: "You joined this board.",
    DECLINED: "You declined this invitation.",
    CANCELLED: "This invitation was withdrawn.",
};

// "x wants to add you to y": answered right here, since the board can't be opened before joining
function InvitationItem({ notification, onOpen }: { notification: AppNotification; onOpen?: () => void }) {
    const navigate = useNavigate();
    const [busy, setBusy] = useState<"accept" | "decline" | null>(null);
    const [error, setError] = useState<string | null>(null);
    const pending = notification.invitation_status === "PENDING";

    async function answer(choice: "accept" | "decline") {
        if (notification.invitation === null) return;
        setBusy(choice);
        setError(null);
        try {
            if (choice === "accept") {
                await acceptInvitation(notification.invitation);
                onOpen?.();
                navigate(`/boards/${notification.board}`);
            } else {
                await declineInvitation(notification.invitation);
            }
        } catch (err) {
            setError(err instanceof Error ? err.message : "Something went wrong. Try again.");
        } finally {
            setBusy(null);
        }
    }

    return (
        <div className="flex gap-2.5 rounded-card px-3 py-2.5">
            <UnreadDot read={notification.read} />
            <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                <p className={`text-label ${pending ? "font-medium text-ink" : "text-ink-muted"}`}>
                    {notification.message}
                    {!notification.read && <span className="sr-only"> (unread)</span>}
                </p>
                {pending ? (
                    <div className="mt-1.5 flex items-center gap-2">
                        <button className="btn btn-sm btn-primary" disabled={busy !== null} onClick={() => answer("accept")}>
                            {busy === "accept" ? "Joining…" : "Accept"}
                        </button>
                        <button className="btn btn-sm btn-secondary" disabled={busy !== null} onClick={() => answer("decline")}>
                            Decline
                        </button>
                    </div>
                ) : (
                    <p className="text-meta text-ink-muted">{ANSWERED[notification.invitation_status ?? ""] ?? ""}</p>
                )}
                {error && <p className="text-meta text-danger" role="alert">{error}</p>}
                <time dateTime={notification.created_date} className="text-meta text-ink-faint">
                    {timeAgo(notification.created_date)}
                </time>
            </div>
        </div>
    );
}

// one notification: clicking marks it as read and opens what it's about
function NotificationItem({ notification, onOpen }: { notification: AppNotification; onOpen?: () => void }) {
    const navigate = useNavigate();

    if (notification.kind === "BOARD_INVITE") {
        return <InvitationItem notification={notification} onOpen={onOpen} />;
    }

    async function open() {
        onOpen?.();
        if (!notification.read) {
            try {
                await markNotificationRead(notification.id);
            } catch {
                // still open the link; it stays unread and can be retried
            }
        }
        if (notification.link) navigate(notification.link);
    }

    return (
        <button
            onClick={open}
            className="flex w-full gap-2.5 rounded-card px-3 py-2.5 text-left transition-colors duration-150 hover:bg-subtle focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent"
        >
            <UnreadDot read={notification.read} />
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
