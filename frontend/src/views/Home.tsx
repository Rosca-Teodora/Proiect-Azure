import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getBoards, getMyAssignedTasks, getNotifications, NOTIFICATIONS_CHANGED, type AppNotification, type Board, type MyTask } from "../Api";
import PriorityTag from "../components/PriorityTag";
import { formatRole } from "../components/avatar";
import { formatDeadline } from "../components/deadline";
import NotificationItem from "../components/NotificationItem";

const DAY = 24 * 60 * 60 * 1000;

type Group = { title: string; rule: string; tasks: MyTask[] };

// split tasks by how urgent the deadline is (the api already sorts them)
function groupByDeadline(tasks: MyTask[]): Group[] {
    const now = Date.now();
    const groups: Group[] = [
        { title: "Overdue", rule: "bg-danger", tasks: [] },
        { title: "Due in the next 7 days", rule: "bg-accent", tasks: [] },
        { title: "Due later", rule: "bg-line-strong", tasks: [] },
        { title: "No deadline", rule: "bg-line", tasks: [] },
    ];
    for (const task of tasks) {
        if (!task.deadline) { groups[3].tasks.push(task); continue; }
        const due = new Date(task.deadline).getTime();
        if (due < now) groups[0].tasks.push(task);
        else if (due - now <= 7 * DAY) groups[1].tasks.push(task);
        else groups[2].tasks.push(task);
    }
    return groups.filter((g) => g.tasks.length > 0);
}

function summary(tasks: MyTask[], groups: Group[]) {
    if (tasks.length === 0) return "Nothing is assigned to you.";
    const count = (title: string) => groups.find((g) => g.title === title)?.tasks.length ?? 0;
    const overdue = count("Overdue");
    const soon = count("Due in the next 7 days");
    const open = `${tasks.length} ${tasks.length === 1 ? "task is" : "tasks are"} assigned to you`;
    if (overdue > 0) return `${open}, ${overdue} past ${overdue === 1 ? "its" : "their"} deadline.`;
    if (soon > 0) return `${open}, ${soon} due in the next 7 days.`;
    return `${open}.`;
}

function TaskRow({ task, overdue }: { task: MyTask; overdue: boolean }) {
    return (
        <li>
            <Link
                to={`/boards/${task.board}/tasks/${task.id}`}
                className="grid grid-cols-[4.5rem_minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 px-4 py-2.5 transition-colors duration-150 hover:bg-canvas focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent sm:grid-cols-[4.5rem_minmax(0,1fr)_auto_auto_3.5rem]"
            >
                <span className="font-mono text-meta tabular-nums text-ink-muted">{task.key}</span>
                <span className="line-clamp-2 text-label font-medium text-ink sm:line-clamp-1" title={task.title}>{task.title}</span>
                <span className="justify-self-end rounded-control bg-subtle px-1.5 py-0.5 text-meta text-ink-muted" title={`${task.board_name}, column ${task.status_name}`}>
                    {task.status_name}
                </span>
                <span className="col-start-2 sm:col-start-auto">
                    <PriorityTag priority={task.priority} />
                </span>
                <span className={`justify-self-end text-meta tabular-nums ${overdue ? "font-medium text-danger" : "text-ink-faint"}`}>
                    {task.deadline ? formatDeadline(task.deadline) : ""}
                </span>
            </Link>
        </li>
    );
}

function Home() {
    const [boards, setBoards] = useState<Board[]>([]);
    const [tasks, setTasks] = useState<MyTask[]>([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [notifications, setNotifications] = useState<AppNotification[]>([]);

    // latest notifications, reloaded when they're marked as read elsewhere (e.g. from the bell)
    useEffect(() => {
        let ignore = false;
        const load = () => getNotifications()
            .then((data) => { if (!ignore) setNotifications(data.slice(0, 5)); })
            .catch(() => { /* the bell shows its own error */ });
        load();
        window.addEventListener(NOTIFICATIONS_CHANGED, load);
        return () => { ignore = true; window.removeEventListener(NOTIFICATIONS_CHANGED, load); };
    }, []);

    useEffect(() => {
        let ignore = false;
        Promise.all([getBoards(), getMyAssignedTasks()])
            .then(([boardData, taskData]) => {
                if (ignore) return;
                setBoards(boardData);
                setTasks(taskData);
            })
            .catch((err) => { if (!ignore) setError(err.message); })
            .finally(() => { if (!ignore) setLoading(false); });
        return () => { ignore = true; };
    }, []);

    const groups = groupByDeadline(tasks);

    return (
        <main className="mx-auto min-h-dvh max-w-[1100px] px-6 py-8 sm:px-10">
            <h1 className="max-w-[38ch] text-title font-semibold tracking-[-0.02em] text-balance text-ink">
                {loading ? "Loading your work…" : summary(tasks, groups)}
            </h1>

            {error && <p className="mt-4 rounded-panel bg-danger-soft px-4 py-3 text-body text-danger" role="alert">{error}</p>}

            <div className="mt-7 grid items-start gap-x-10 gap-y-8 lg:grid-cols-[minmax(0,2fr)_minmax(16rem,1fr)]">
                <section aria-labelledby="my-tasks">
                    <h2 id="my-tasks" className="sr-only">Tasks assigned to me</h2>
                    {loading ? (
                        <div className="h-48 animate-pulse rounded-panel bg-subtle" />
                    ) : tasks.length === 0 ? (
                        <div className="rounded-panel border border-dashed border-line-strong px-6 py-10">
                            <p className="max-w-[46ch] text-label text-ink-muted">
                                Open a board and assign yourself a task. Everything assigned to you shows up here, sorted by deadline.
                            </p>
                        </div>
                    ) : (
                        <div className="overflow-hidden rounded-panel border border-line bg-surface">
                            {groups.map((group) => (
                                <div key={group.title} className="relative border-t border-line first:border-t-0">
                                    <span aria-hidden="true" className={`absolute inset-y-0 left-0 w-1 ${group.rule}`} />
                                    <h3 className="flex items-baseline gap-2 px-4 pt-3 pb-1 text-label font-semibold text-ink">
                                        {group.title}
                                        <span className="text-meta font-normal tabular-nums text-ink-faint">{group.tasks.length}</span>
                                    </h3>
                                    <ul className="pb-1.5">
                                        {group.tasks.map((task) => <TaskRow key={task.id} task={task} overdue={group.title === "Overdue"} />)}
                                    </ul>
                                </div>
                            ))}
                        </div>
                    )}
                </section>

                <section aria-labelledby="my-boards">
                    <div className="flex items-baseline justify-between border-b border-line pb-2">
                        <h2 id="my-boards" className="text-label font-semibold text-ink">Your boards</h2>
                        <Link to="/boards" className="rounded-control text-meta text-ink-muted hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">
                            Manage boards
                        </Link>
                    </div>
                    {loading ? (
                        <div className="mt-3 h-24 animate-pulse rounded-card bg-subtle" />
                    ) : boards.length === 0 ? (
                        <p className="mt-3 text-label text-ink-muted">
                            You're not on any board yet. <Link to="/boards" className="font-medium text-accent underline-offset-2 hover:underline">Create a board</Link> to start tracking tasks.
                        </p>
                    ) : (
                        <ul className="mt-1">
                            {boards.map((board) => (
                                <li key={board.id}>
                                    <Link
                                        to={`/boards/${board.id}`}
                                        className="-mx-2 flex items-center gap-3 rounded-control px-2 py-2 hover:bg-subtle focus-visible:outline-2 focus-visible:outline-accent"
                                    >
                                        <span className="w-11 shrink-0 font-mono text-meta font-medium tracking-wide text-accent">{board.key}</span>
                                        <span className="min-w-0 flex-1 truncate text-label text-ink">{board.name}</span>
                                        {board.role && <span className="text-meta text-ink-faint">{formatRole(board.role)}</span>}
                                    </Link>
                                </li>
                            ))}
                        </ul>
                    )}

                    <div className="mt-8 border-b border-line pb-2">
                        <h2 className="text-label font-semibold text-ink">Recent notifications</h2>
                    </div>
                    {notifications.length === 0 ? (
                        <p className="mt-3 text-label text-ink-muted">Nothing new. Assignments and comments on your tasks show up here.</p>
                    ) : (
                        <ul className="-mx-3 mt-1">
                            {notifications.map((n) => (
                                <li key={n.id}><NotificationItem notification={n} /></li>
                            ))}
                        </ul>
                    )}
                </section>
            </div>

        </main>
    );
}

export default Home;
