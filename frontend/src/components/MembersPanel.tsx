import { useCallback, useEffect, useState } from "react";
import {
    cancelInvitation,
    getPendingInvitations,
    inviteMember,
    removeMembership,
    type BoardInvitation,
    type BoardMember,
} from "../Api";
import { toneFor, initialsFor, formatRole } from "./avatar";

// owner: invite by exact username, see/cancel pending invitations, remove members. member: leave the board.
function MembersPanel({ boardId, members, currentUsername, isOwner, onChanged, onLeft, onClose }: {
    boardId: number;
    members: BoardMember[];
    currentUsername: string | undefined;
    isOwner: boolean;
    onChanged: () => void;
    onLeft: () => void;
    onClose: () => void;
}) {
    const [username, setUsername] = useState("");
    const [error, setError] = useState<string | null>(null);
    const [sent, setSent] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);
    const [pending, setPending] = useState<BoardInvitation[]>([]);

    const loadPending = useCallback(() => {
        if (!isOwner) return;
        getPendingInvitations(boardId).then(setPending).catch(() => setPending([]));
    }, [boardId, isOwner]);

    useEffect(() => { loadPending(); }, [loadPending]);

    async function handleInvite() {
        const invited = username.trim();
        setError(null);
        setSent(null);
        setBusy(true);
        try {
            await inviteMember(boardId, invited);
            setUsername("");
            setSent(`Invitation sent to ${invited}. They join once they accept.`);
            loadPending();
        } catch (err) {
            setError(err instanceof Error ? err.message : "Failed");
        } finally {
            setBusy(false);
        }
    }

    async function handleCancel(invitation: BoardInvitation) {
        setError(null);
        setSent(null);
        try {
            await cancelInvitation(invitation.id);
        } catch (err) {
            setError(err instanceof Error ? err.message : "Failed");
        }
        loadPending(); // also drops it if they answered in the meantime
    }

    async function handleRemove(member: BoardMember) {
        const leaving = member.username === currentUsername;
        const question = leaving
            ? "Leave this board? You'll lose access to its tasks."
            : `Remove ${member.username} from this board?`;
        if (!window.confirm(question)) return;
        setError(null);
        try {
            await removeMembership(member.membership_id);
            if (leaving) onLeft();
            else onChanged();
        } catch (err) {
            setError(err instanceof Error ? err.message : "Failed");
        }
    }

    return (
        <section className="flex flex-col gap-3 rounded-panel border border-line bg-surface p-4">
            <div className="flex items-center justify-between">
                <h2 className="text-label font-semibold tracking-[-0.01em] text-ink">Members</h2>
                <button className="btn btn-sm btn-ghost" onClick={onClose}>
                    Close
                </button>
            </div>

            <ul className="flex flex-col gap-1.5">
                {members.map((member) => {
                    const isMe = member.username === currentUsername;
                    // owner can't be removed; others: owner removes them, or they leave themselves
                    const canRemove = member.role !== "owner" && (isOwner || isMe);
                    return (
                        <li key={member.membership_id} className="flex items-center gap-2.5">
                            <span
                                aria-hidden="true"
                                className={`flex size-7 shrink-0 items-center justify-center rounded-full text-meta font-semibold ${toneFor(member.username)}`}
                            >
                                {initialsFor(member.username)}
                            </span>
                            <span className="min-w-0 flex-1 truncate text-label text-ink">
                                {member.username}
                                {isMe && <span className="text-ink-faint"> (you)</span>}
                            </span>
                            <span className="text-meta text-ink-faint">{formatRole(member.role)}</span>
                            {canRemove && (
                                <button
                                    className={`btn btn-sm ${isMe ? "btn-secondary" : "btn-danger"}`}
                                    onClick={() => handleRemove(member)}
                                >
                                    {isMe ? "Leave board" : "Remove"}
                                </button>
                            )}
                        </li>
                    );
                })}
            </ul>

            {isOwner && pending.length > 0 && (
                <div className="flex flex-col gap-1.5 border-t border-line pt-3">
                    <h3 className="text-meta font-medium text-ink-muted">Waiting for an answer</h3>
                    <ul className="flex flex-col gap-1">
                        {pending.map((invitation) => (
                            <li key={invitation.id} className="flex items-center gap-2.5">
                                <span
                                    aria-hidden="true"
                                    className="flex size-7 shrink-0 items-center justify-center rounded-full border border-dashed border-line-strong text-meta font-semibold text-ink-faint"
                                >
                                    {initialsFor(invitation.invited_username)}
                                </span>
                                <span className="min-w-0 flex-1 truncate text-label text-ink-muted">{invitation.invited_username}</span>
                                <span className="text-meta text-ink-faint">Invited</span>
                                <button className="btn btn-sm btn-ghost" onClick={() => handleCancel(invitation)}>
                                    Cancel
                                </button>
                            </li>
                        ))}
                    </ul>
                </div>
            )}

            {isOwner && (
                <form
                    className="flex items-end gap-2"
                    onSubmit={(e) => { e.preventDefault(); handleInvite(); }}
                >
                    <label className="flex flex-1 flex-col gap-1">
                        <span className="text-meta font-medium text-ink-muted">Invite by exact username</span>
                        <input
                            className="input"
                            placeholder="username"
                            autoComplete="off"
                            value={username}
                            onChange={(e) => setUsername(e.target.value)}
                        />
                    </label>
                    <button className="btn btn-md btn-primary" type="submit" disabled={busy || !username.trim()}>
                        Invite
                    </button>
                </form>
            )}

            {sent && <p className="text-meta text-accent" role="status">{sent}</p>}
            {error && <p className="field-error" role="alert">{error}</p>}
        </section>
    );
}

export default MembersPanel;
