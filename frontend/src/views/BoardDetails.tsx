import { useState, useEffect } from "react";
import { useParams, useNavigate, Link } from "react-router-dom";
import {
    getBoard,
    createColumn,
    updateColumn,
    deleteColumn,
    updateBoard,
    deleteBoard,
    type BoardDetail,
    type Column,
} from "../Api";
import DraftTask from "./DraftTask";
import CreateTaskForm from "./CreateTaskForm";
import PriorityTag from "../components/PriorityTag";
import MemberAvatars from "../components/MemberAvatars";
import MembersPanel from "../components/MembersPanel";
import { toneFor, initialsFor } from "../components/avatar";
import { formatDeadline, isOverdue } from "../components/deadline";
import { useAuth } from "../AuthContext";


function CreateColumnForm({ boardId, nextPosition, onCreated }: {
    boardId: number;
    nextPosition: number;
    onCreated: () => void;
}) {
    const [name, setName] = useState("");
    const [error, setError] = useState<string | null>(null);

    async function handleCreate() {
        setError(null);
        try {
        await createColumn({ board: boardId, name, position: nextPosition });
        setName("");
        onCreated();
        } catch (err) {
        setError(err instanceof Error ? err.message : "Failed");
        }
    }

    return (
        <div className="flex w-column shrink-0 flex-col gap-2 rounded-panel border border-dashed border-line-strong p-3">
        <input
            className="input"
            placeholder="New column name"
            value={name}
            onChange={(e) => setName(e.target.value)}
        />
        {error && <p className="field-error">{error}</p>}
        <button
            className="btn btn-md btn-secondary w-full"
            onClick={handleCreate}
            disabled={!name.trim()}
        >
            Add column
        </button>
        </div>
    );
}

function ColumnCard({ column, boardId, isOwner, onChanged }: {
        column: Column;
        boardId: number;
        isOwner: boolean; // only the owner renames or deletes columns
        onChanged: () => void;
    }) {
    const [editing, setEditing] = useState(false);
    const [name, setName] = useState(column.name);
    const [error, setError] = useState<string | null>(null);

    async function handleRename() {
        setError(null);
        try {
        await updateColumn(column.id, { name });
        setEditing(false);
        onChanged();
        } catch (err) {
        setError(err instanceof Error ? err.message : "Failed");
        }
    }

    async function handleDelete() {
        setError(null);
        if (column.tasks.length > 0) { // the backend refuses this too
            setError("Move or delete the tasks in this column first.");
            return;
        }
        if (!window.confirm(`Delete the empty column "${column.name}"?`)) return;
        try {
        await deleteColumn(column.id);
        onChanged();
        } catch (err) {
        setError(err instanceof Error ? err.message : "Failed");
        }
    }

    return (
    <section className="flex w-column shrink-0 flex-col rounded-panel border border-line bg-subtle">
      {editing ? (
        <div className="flex flex-col gap-2 px-3 pt-3 pb-2">
            <input
                className="input"
                value={name}
                onChange={(e) => setName(e.target.value)}
            />
            <div className="flex gap-1.5">
                <button
                className="btn btn-sm btn-primary"
                onClick={handleRename}
                disabled={!name.trim()}
                >
                Save
                </button>
                <button
                className="btn btn-sm btn-secondary"
                onClick={() => { setName(column.name); setEditing(false); }}
                >
                Cancel
                </button>
            </div>
            </div>
        ) : (
            <header className="flex items-center justify-between gap-2 px-3 pt-3 pb-2">
            <div className="flex min-w-0 items-center gap-2">
                <h2 className="truncate text-label font-semibold tracking-[-0.01em] text-ink">{column.name}</h2>
                <span className="text-meta tabular-nums text-ink-faint">{column.tasks.length}</span>
            </div>
            {isOwner && (
                <div className="flex items-center gap-0.5">
                    <button className="btn btn-sm btn-ghost" onClick={() => setEditing(true)}>Edit</button>
                    <button className="btn btn-sm btn-danger" onClick={handleDelete}>Delete</button>
                </div>
            )}
            </header>
        )}
        {error && <p className="field-error px-3 pb-2">{error}</p>}
        <ul className="flex flex-col gap-2 px-3 pb-3">
            {column.tasks.length === 0 ? (
            <li className="flex min-h-24 items-center justify-center rounded-card border border-dashed border-line-strong text-meta text-ink-faint">
                No tasks
            </li>
            ) : (
            column.tasks.map((task) => (
            <li key={task.id}>
            <Link
                to={`/boards/${boardId}/tasks/${task.id}`}
                className="block rounded-card border border-line bg-surface px-3 py-2.5 transition duration-150 hover:border-line-strong hover:bg-canvas focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            >
                <span className="flex items-center justify-between gap-2">
                    <span className="font-mono text-meta tracking-wide tabular-nums text-ink-faint">{task.key}</span>
                    <PriorityTag priority={task.priority} />
                </span>
                <span className="mt-1 block text-body font-medium leading-snug text-ink">{task.title}</span>
                {task.deadline && (
                    <time
                        dateTime={task.deadline}
                        className={`mt-1.5 block text-meta tabular-nums ${isOverdue(task.deadline) ? "font-medium text-danger" : "text-ink-muted"}`}
                    >
                        {isOverdue(task.deadline) ? "Overdue, was due " : "Due "}{formatDeadline(task.deadline)}
                    </time>
                )}
                {(task.assignees ?? []).length > 0 && (
                    <span className="mt-2 flex items-center">
                        {(task.assignees ?? []).slice(0, 3).map((a) => (
                            <span
                                key={a.id}
                                title={a.username}
                                className={`-ml-1.5 flex size-6 items-center justify-center rounded-full text-meta font-semibold tracking-tight ring-2 ring-surface first:ml-0 ${toneFor(a.username)}`}
                            >
                                <span aria-hidden="true">{initialsFor(a.username)}</span>
                                <span className="sr-only">Assigned to {a.username}</span>
                            </span>
                        ))}
                        {(task.assignees ?? []).length > 3 && (
                            <span className="-ml-1.5 flex size-6 items-center justify-center rounded-full bg-subtle text-meta font-medium tabular-nums text-ink-muted ring-2 ring-surface">
                                +{(task.assignees ?? []).length - 3}
                            </span>
                        )}
                    </span>
                )}
            </Link>
            </li>
            ))
            )}
        </ul>
    </section>
    );
}

function BoardDetailPage() {
    const { boardId } = useParams();
    const navigate = useNavigate();
    const [board, setBoard] = useState<BoardDetail | null>(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [showAddTask, setShowAddTask] = useState(false);
    const [showDraft, setShowDraft] = useState(false);

    const [editingBoard, setEditingBoard] = useState(false);
    const [boardName, setBoardName] = useState("");
    const [boardKey, setBoardKey] = useState("");
    const [actionError, setActionError] = useState<string | null>(null);
    const [showMembers, setShowMembers] = useState(false);
    const { user } = useAuth();

    function refetchBoard() {
        if (!boardId) return;
        setLoading(true);
        getBoard(boardId)
            .then((data) => setBoard(data))
            .catch((err) => setError(err.message))
            .finally(() => setLoading(false));
    }

    useEffect(() => {
        if (!boardId) return;
        let ignore = false;
        setLoading(true);
        getBoard(boardId)
        .then((data) => { if (!ignore) setBoard(data); })
        .catch((err) => { if (!ignore) setError(err.message); })
        .finally(() => { if (!ignore) setLoading(false); });
        return () => { ignore = true; };
    }, [boardId]);

    function startEditBoard() {
        if (!board) return;
        setActionError(null);
        setBoardName(board.name);
        setBoardKey(board.key);
        setEditingBoard(true);
    }

    async function handleSaveBoard() {
        if (!board) return;
        setActionError(null);
        try {
            await updateBoard(board.id, { name: boardName, key: boardKey });
            setEditingBoard(false);
            refetchBoard();
        } catch (err) {
            setActionError(err instanceof Error ? err.message : "Failed");
        }
    }

    async function handleDeleteBoard() {
        if (!board) return;
        if (!window.confirm(`Delete board "${board.name}" and everything in it?`)) return;
        setActionError(null);
        try {
            await deleteBoard(board.id);
            navigate("/boards");
        } catch (err) {
            setActionError(err instanceof Error ? err.message : "Failed");
        }
    }

    if (loading) {
        return (
            <main className="mx-auto max-w-[1240px] px-10 py-8">
                <div className="h-8 w-64 animate-pulse rounded-card bg-subtle" />
                <div className="mt-6 flex gap-4">
                    <div className="h-64 w-column animate-pulse rounded-panel bg-subtle" />
                    <div className="h-64 w-column animate-pulse rounded-panel bg-subtle" />
                    <div className="h-64 w-column animate-pulse rounded-panel bg-subtle" />
                </div>
            </main>
        );
    }
    if (error) {
        return (
            <main className="mx-auto max-w-[1240px] px-10 py-8">
                <p className="rounded-panel bg-danger-soft px-4 py-3 text-body text-danger" role="alert">{error}</p>
            </main>
        );
    }
    if (!board) return null;

    // only the owner can rename or delete the board (enforced by the backend as well)
    const isOwner = board.members.some((m) => m.username === user?.username && m.role === "owner");

    return (
        <main className="min-h-dvh">
        <header className="mx-auto max-w-[1240px] px-10 pt-8 pb-6">
        <Link
            to="/boards"
            className="inline-flex items-center gap-1.5 rounded-control text-label text-ink-muted transition duration-150 hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
        >
            <span aria-hidden="true">←</span> Back to boards
        </Link>
        <div className="mt-3">
        {editingBoard ? (
            <div className="flex items-center gap-2">
                <input
                    className="input max-w-xs"
                    value={boardName}
                    onChange={(e) => setBoardName(e.target.value)}
                />
                <input
                    className="input w-24 font-mono tabular-nums"
                    value={boardKey}
                    onChange={(e) => setBoardKey(e.target.value)}
                />
                <button
                    className="btn btn-md btn-primary"
                    onClick={handleSaveBoard}
                    disabled={!boardName.trim() || !boardKey.trim()}
                >
                    Save
                </button>
                <button
                    className="btn btn-md btn-secondary"
                    onClick={() => setEditingBoard(false)}
                >
                    Cancel
                </button>
            </div>
        ) : (
            <div className="flex items-center justify-between gap-6">
                <div className="flex min-w-0 items-center gap-2.5">
                    <span className="rounded-control bg-accent-soft px-1.5 py-0.5 font-mono text-meta font-medium tracking-wide tabular-nums text-accent">
                        {board.key}
                    </span>
                    <h1 className="truncate text-title font-semibold tracking-[-0.02em] text-ink">{board.name}</h1>
                </div>
                <div className="flex shrink-0 items-center gap-1">
                    {isOwner && (
                        <>
                            <button className="btn btn-sm btn-ghost" onClick={startEditBoard}>
                                Edit
                            </button>
                            <button className="btn btn-sm btn-danger" onClick={handleDeleteBoard}>
                                Delete
                            </button>
                            <span aria-hidden="true" className="mx-2 h-5 w-px bg-line" />
                        </>
                    )}
                    <button
                        className="btn btn-md btn-secondary"
                        aria-expanded={showDraft}
                        onClick={() => { setShowDraft((open) => !open); setShowAddTask(false); }}
                    >
                        Draft with AI
                    </button>
                    <button
                        className="btn btn-md btn-primary"
                        aria-expanded={showAddTask}
                        onClick={() => { setShowAddTask((open) => !open); setShowDraft(false); }}
                    >
                        + Add task
                    </button>
                </div>
            </div>
        )}
        </div>
        {!editingBoard && (
            <div className="mt-3.5 flex items-center gap-3">
                <h2 className="sr-only">Board members</h2>
                <MemberAvatars members={board.members} />
                <button
                    className="btn btn-sm btn-ghost"
                    aria-expanded={showMembers}
                    onClick={() => setShowMembers((open) => !open)}
                >
                    {isOwner ? "Manage members" : "Members"}
                </button>
            </div>
        )}
        {showMembers && !editingBoard && (
            <div className="mt-3 max-w-md">
            <MembersPanel
                boardId={board.id}
                members={board.members}
                currentUsername={user?.username}
                isOwner={isOwner}
                onChanged={refetchBoard}
                onLeft={() => navigate("/home")}
                onClose={() => setShowMembers(false)}
            />
            </div>
        )}
        {actionError && <p className="field-error mt-2">{actionError}</p>}

        {showAddTask && (
            <div className="mt-4 max-w-md">
            <CreateTaskForm
                boardId={board.id}
                columns={board.columns}
                onCreated={() => { setShowAddTask(false); refetchBoard(); }}
                onCancel={() => setShowAddTask(false)}
            />
            </div>
        )}

        {showDraft && (
            <div className="mt-4 max-w-xl">
            <DraftTask
                boardId={board.id}
                columns={board.columns}
                onCreated={() => { setShowDraft(false); refetchBoard(); }}
            />
            </div>
        )}
        </header>

        {/* left padding matches the header's edge (max-w 1240 + px-10), so wide boards still line up and scroll right */}
        <div className="overflow-x-auto pb-8 pl-[max(2.5rem,calc((100%_-_1240px)/2_+_2.5rem))]">
        <div className="flex w-max items-start gap-4 pr-10">
            {board.columns.map((column) => (
            <ColumnCard
                key={column.id}
                column={column}
                boardId={board.id}
                isOwner={isOwner}
                onChanged={refetchBoard}
            />
            ))}
            {isOwner && (
            <CreateColumnForm
                    boardId={board.id}
                    nextPosition={board.columns.length + 1}
                    onCreated={refetchBoard}
            />
            )}
        </div>
        </div>
        </main>
    );
}

export default BoardDetailPage;
