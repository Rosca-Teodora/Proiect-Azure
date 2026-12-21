import { microsoftAccessToken, microsoftAccount } from "./msal";

const BASE_URL = import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000/api";

// bearer token for the api: from msal after a microsoft sign-in, otherwise the password login's token
async function getToken(): Promise<string | null> {
    if (microsoftAccount()) return microsoftAccessToken();
    return localStorage.getItem("access");
}

export async function login(username: string, password: string): Promise<void> {
    const res = await fetch(`${BASE_URL}/token/`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
    });
    if (!res.ok) {
        throw new Error("Invalid username or password");
    }
    const data = await res.json();
    localStorage.setItem("access", data.access);
    localStorage.setItem("refresh", data.refresh);
}

export async function register(username: string, password: string): Promise<Response> {
    const res = await fetch(`${BASE_URL}/register/`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password}),
    });
    if (!res.ok) {
        throw new Error("Could not register account");
    }
    return res;
}


export function logout(): void {
    localStorage.removeItem("access");
    localStorage.removeItem("refresh");
}

export function isLoggedIn(): boolean {
    return localStorage.getItem("access") !== null || microsoftAccount() !== null;
}



async function refreshAccessToken(): Promise<boolean> {
    if (microsoftAccount()) return (await microsoftAccessToken(true)) !== null; // msal renews its own tokens
    const refresh = localStorage.getItem("refresh");
    if (!refresh) return false;

    const res = await fetch(`${BASE_URL}/token/refresh/`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh }),
    });

    if (!res.ok) {
        // refresh itself expired/invalid — user must log in again
        localStorage.removeItem("access");
        localStorage.removeItem("refresh");
        return false;
    }

    const data = await res.json();
    localStorage.setItem("access", data.access);
    return true;
}


async function request(path: string) { // request helper to attach auth, check status and parse json 
    let token = await getToken();
    let res = await fetch(`${BASE_URL}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });

  if (res.status === 401) { // token expired
    const isRefreshed = await refreshAccessToken();
    if (isRefreshed) {
        token = await getToken();
        res = await fetch(`${BASE_URL}${path}`, {
            headers: token ? { Authorization: `Bearer ${token}` } : {},
        });
    }
  }

  if (!res.ok) {
    throw new Error(`API returned ${res.status}`);
  }
  return res.json();
}






// POST helper that retries once after a token refresh, so callers can keep
// their own status handling instead of going through mutate()
async function post(path: string, body: unknown): Promise<Response> {
    const send = async () => {
        const token = await getToken();
        return fetch(`${BASE_URL}${path}`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                ...(token ? { Authorization: `Bearer ${token}` } : {}),
            },
            body: JSON.stringify(body),
        });
    };

    const res = await send();
    if (res.status === 401 && await refreshAccessToken()) {
        return send();
    }
    return res;
}

export async function draftTask(input: string): Promise<DraftResult>{
    const res = await post("/tasks/draft/", {input});
    if (res.status === 503)
        throw new Error("AI service unavailable");
    if (!res.ok)
        throw new Error("Couldn't draft a task from input");
    return res.json();
}

export async function createTask(task:CreateTaskInput): Promise<void> {
    const res = await post("/tasks/", task);
    if (!res.ok)
        throw new Error(`Could not create task: ${res.status}`);
}

export async function createBoard(board: { name: string; key: string }): Promise<Board> {
    const res = await post("/boards/", board);
    if (!res.ok) throw new Error(`Could not create board: ${res.status}`);
    return res.json();
}

export async function createColumn(column: { board: number; name: string; position: number }): Promise<void> {
    const res = await post("/columns/", column);
    if (!res.ok) throw new Error(`Could not create column: ${res.status}`);
}

export async function createComment(comment: CreateCommentInput): Promise<void>{
    const res = await post("/comments/", comment);
    if (!res.ok) throw new Error(`Could not post comment: ${res.status}`);
}

// the owner invites someone by exact username; shows the backend's message on failure
export async function inviteMember(boardId: number, username: string): Promise<void> {
    const res = await post("/invitations/", { board: boardId, username });
    if (res.ok) return;
    const data = await res.json().catch(() => null);
    const message = data?.username?.[0] ?? data?.detail ?? `Could not send the invitation: ${res.status}`;
    throw new Error(message);
}

export type InvitationStatus = "PENDING" | "ACCEPTED" | "DECLINED" | "CANCELLED";

export type BoardInvitation = {
    id: number;
    board: number;
    board_name: string;
    invited_username: string;
    invited_by_username: string | null;
    status: InvitationStatus;
    created_date: string;
    answered_date: string | null;
};

export function getPendingInvitations(boardId: number): Promise<BoardInvitation[]> {
    return request(`/invitations/?board=${boardId}&status=pending`);
}

// accept / decline (invited user) or cancel (owner); the backend explains why when it refuses
async function closeInvitation(id: number, action: "accept" | "decline" | "cancel"): Promise<BoardInvitation> {
    const res = await post(`/invitations/${id}/${action}/`, {});
    const data = await res.json().catch(() => null);
    if (!res.ok) throw new Error(data?.detail ?? `Could not ${action} the invitation: ${res.status}`);
    window.dispatchEvent(new Event(NOTIFICATIONS_CHANGED)); // the bell, the home page and the boards list refresh
    return data;
}

export const acceptInvitation = (id: number) => closeInvitation(id, "accept");
export const declineInvitation = (id: number) => closeInvitation(id, "decline");
export const cancelInvitation = (id: number) => closeInvitation(id, "cancel");

export type Priority = "LOW" | "MED" | "HIGH";

export type DraftResult = {
    title: string;
    description: string;
    priority: Priority;
}

export type CreateTaskInput = {
    board: number;
    status: number;
    title: string;
    description: string;
    position: number;
    priority?: Priority;
    deadline?: string | null;
};

export type Board = {
    id: number;
    key: string;
    name: string;
    role: string | null; // my role on this board
};

export type Task = {
    id: number;
    key: string;
    title: string;
    description: string;
    priority: Priority;
    deadline: string | null;
    assignees: Assignment[];
};

export type Column = {
    id: number;
    name: string;
    tasks: Task[];
};

export type BoardMember = {
    id: number;
    membership_id: number; // used to remove a member / leave the board
    username: string;
    role: string;
}

export type MyTask = {
    id: number;
    key: string;
    title: string;
    priority: Priority;
    deadline: string | null;
    board: number;
    board_key: string;
    board_name: string;
    status: number;
    status_name: string;
};

export type CurrentUser = {
    id: number;
    username: string;
}

export type BoardDetail = {
    id: number;
    name: string;
    key: string;
    members: BoardMember[];
    columns: Column[];
};

export type CreateCommentInput = {
    task: number;
    text: string;
};

export type Comment = {
    id: number;
    text: string;
    task: number;
    author: string;
    created_date: string;
    last_edited_date: string;
}

export type TaskDetail = {
    id: number;
    key: string;
    title: string;
    description: string;
    comments: Comment[]
    assignees: Assignment[];
    attachments: Attachment[];
    created_date: string;
    last_edited_date: string;
    status: number;
    board: number;
    priority: Priority;
    deadline: string | null;
};

export type Assignment = {
    id: number;
    task: number;
    user: number;
    username: string;
};

export type Attachment = {
    id: number;
    task: number;
    name: string; // original file name, cleaned by the backend
    content_type: string; // detected from the contents, e.g. "image/png"
    size: number; // bytes
    uploaded_by: number | null;
    uploaded_by_username: string | null;
    created_date: string;
};


// get functions
export function getBoards(): Promise<Board[]> {
    return request("/boards/");
}

export function getBoard(id: string): Promise<BoardDetail> {
    return request("/boards/" + id + "/");
}

export function getTask(id: string): Promise<TaskDetail> {
    return request("/tasks/" + id + "/");
}

export function getComments(taskId: number): Promise<Comment[]> {
    return request(`/comments/?task=${taskId}`);
}

export function getMe(): Promise<CurrentUser> {
    return request("/me/");
}

export function getAssignments(taskId: number): Promise<Assignment[]> {
    return request(`/assignments/?task=${taskId}`);
}

export function getMyAssignedTasks(): Promise<MyTask[]> {
    return request("/tasks/assigned-to-me/");
}

// helper to handle both delete and patch (both post requests)
async function mutate(path: string, method: string, body?: unknown) {
  const send = async () => {
    const token = await getToken();
    return fetch(`${BASE_URL}${path}`, {
      method,
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
    });
  };

  let res = await send();

  if (res.status === 401) { // token expired
    const isRefreshed = await refreshAccessToken();
    if (isRefreshed) res = await send();
  }

  if (!res.ok) throw new Error(`${method} ${path} failed: ${res.status}`);
  return res.status === 204 ? null : res.json();
}

// DELETES
export async function deleteBoard(id: number): Promise<void> {
  await mutate(`/boards/${id}/`, "DELETE");
}

export async function deleteColumn(id: number): Promise<void> {
  await mutate(`/columns/${id}/`, "DELETE");
}

export async function deleteTask(id: number): Promise<void> {
  await mutate(`/tasks/${id}/`, "DELETE");
}

export async function deleteComment(id: number): Promise<void> {
    await mutate(`/comments/${id}/`, "DELETE");
}

export async function deleteAssignment(id: number): Promise<void> {
    await mutate(`/assignments/${id}/`, "DELETE");
}

export type NotificationKind = "ASSIGNED" | "COMMENT" | "ADDED_TO_BOARD" | "BOARD_INVITE" | "INVITE_ACCEPTED" | "ATTACHMENT";

export type AppNotification = {
    id: number;
    kind: NotificationKind;
    read: boolean;
    created_date: string;
    actor_username: string | null;
    board: number;
    task: number | null;
    comment: number | null;
    invitation: number | null;
    invitation_status: InvitationStatus | null;
    message: string; // e.g. "andrei commented on ALP-12"
    detail: string | null; // comment excerpt or task title
    link: string | null; // frontend route, e.g. /boards/3/tasks/12#comment-45; none for invitations
};

// fired after notifications are marked as read, so the bell and the home page stay in sync
export const NOTIFICATIONS_CHANGED = "notifications-changed";

function announceNotificationsChanged() {
    window.dispatchEvent(new Event(NOTIFICATIONS_CHANGED));
}

export function getNotifications(): Promise<AppNotification[]> {
    return request("/notifications/");
}

export async function getUnreadNotificationCount(): Promise<number> {
    const data = await request("/notifications/unread-count/");
    return data.count;
}

export async function markNotificationRead(id: number): Promise<void> {
    const res = await post(`/notifications/${id}/read/`, {});
    if (!res.ok) throw new Error(`Could not mark notification as read: ${res.status}`);
    announceNotificationsChanged();
}

export async function markAllNotificationsRead(): Promise<void> {
    const res = await post("/notifications/read-all/", {});
    if (!res.ok) throw new Error(`Could not mark notifications as read: ${res.status}`);
    announceNotificationsChanged();
}

// owner removes a member, or a member leaves the board
export async function removeMembership(id: number): Promise<void> {
    await mutate(`/memberships/${id}/`, "DELETE");
}

export async function createAssignment(taskId: number, userId: number): Promise<Assignment> {
    return mutate("/assignments/", "POST", { task: taskId, user: userId });
}


// EDITS (patch only)
export async function updateBoard(id: number, data: { name?: string; key?: string }): Promise<void> {
  await mutate(`/boards/${id}/`, "PATCH", data);
}

export async function updateColumn(id: number, data: { name?: string }): Promise<void> {
  await mutate(`/columns/${id}/`, "PATCH", data);
}

export async function updateTask(id: number, data: { title?: string; description?: string; status?: number; priority?: Priority; deadline?: string | null }): Promise<void> {
  await mutate(`/tasks/${id}/`, "PATCH", data);
}

export async function updateComment(id: number, data: { text: string }): Promise<Comment> {
    return mutate(`/comments/${id}/`, "PATCH", data);
}


// ATTACHMENTS
// same limits as the backend (ATTACHMENT_MAX_SIZE, allowed types); checked here only for a quick message, the api decides
export const ATTACHMENT_MAX_SIZE = 10 * 1024 * 1024;
export const ATTACHMENT_EXTENSIONS = [".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf", ".txt", ".md", ".csv", ".log"];

// images shown in the page; the type is the one the backend detected from the contents, not the file name
export const PREVIEW_TYPES = ["image/png", "image/jpeg", "image/gif", "image/webp"];
// a thumbnail is the full file, so only small images load by themselves; bigger ones wait for a click
export const PREVIEW_AUTOLOAD_MAX_SIZE = 2 * 1024 * 1024;

// fetch with the bearer token, retried once after a token refresh; the caller reads the response
async function authorizedFetch(path: string, init: RequestInit = {}): Promise<Response> {
    const send = async () => {
        const token = await getToken();
        return fetch(`${BASE_URL}${path}`, {
            ...init,
            headers: { ...(init.headers ?? {}), ...(token ? { Authorization: `Bearer ${token}` } : {}) },
        });
    };
    const res = await send();
    if (res.status === 401 && await refreshAccessToken()) {
        return send();
    }
    return res;
}

export async function uploadAttachment(taskId: number, file: File): Promise<Attachment> {
    const body = new FormData(); // no Content-Type header: the browser sets multipart with its boundary
    body.append("task", String(taskId));
    body.append("file", file);
    const res = await authorizedFetch("/attachments/", { method: "POST", body });
    if (!res.ok) {
        const data = await res.json().catch(() => null); // the backend explains why (size, type, limit)
        const reason = Array.isArray(data?.file) ? data.file[0] : data?.detail;
        throw new Error(reason ?? `Upload failed: ${res.status}`);
    }
    return res.json();
}

// a plain <a href> or <img src> can't send the token, so files are fetched as blobs
export async function fetchAttachmentBlob(id: number): Promise<Blob> {
    const res = await authorizedFetch(`/attachments/${id}/download/`);
    if (!res.ok) throw new Error(`Download failed: ${res.status}`);
    return res.blob(); // keeps the response's content type, so an image blob displays as an image
}

// saved from a temporary link
export async function downloadAttachment(attachment: Attachment): Promise<void> {
    const url = URL.createObjectURL(await fetchAttachmentBlob(attachment.id));
    const link = document.createElement("a");
    link.href = url;
    link.download = attachment.name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000); // give the browser time to start the download
}

export async function deleteAttachment(id: number): Promise<void> {
    await mutate(`/attachments/${id}/`, "DELETE");
}
