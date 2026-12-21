import { useRef, useState } from "react";
import {
    uploadAttachment,
    downloadAttachment,
    deleteAttachment,
    ATTACHMENT_MAX_SIZE,
    ATTACHMENT_EXTENSIONS,
    PREVIEW_TYPES,
    type Attachment,
} from "../Api";
import ImagePreview from "./ImagePreview";

type Props = {
    taskId: number;
    attachments: Attachment[];
    onChange: (attachments: Attachment[]) => void;
    canDelete: (attachment: Attachment) => boolean; // uploader or owner (the backend checks it too)
};

function formatSize(bytes: number) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDay(value: string) {
    return new Date(value).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

// short label instead of an icon: IMG, PDF or TXT (images get a thumbnail instead, see ImagePreview)
function typeLabel(contentType: string) {
    if (contentType.startsWith("image/")) return "IMG";
    if (contentType === "application/pdf") return "PDF";
    return "TXT";
}

// quick check before uploading, so the user doesn't wait for a file the api will refuse anyway
function localProblem(file: File) {
    const extension = file.name.includes(".") ? file.name.slice(file.name.lastIndexOf(".")).toLowerCase() : "";
    if (!ATTACHMENT_EXTENSIONS.includes(extension)) return `${file.name}: this file type isn't allowed.`;
    if (file.size > ATTACHMENT_MAX_SIZE) return `${file.name}: the file is too large (max ${ATTACHMENT_MAX_SIZE / (1024 * 1024)} MB).`;
    if (file.size === 0) return `${file.name}: the file is empty.`;
    return null;
}

function AttachmentsPanel({ taskId, attachments, onChange, canDelete }: Props) {
    const inputRef = useRef<HTMLInputElement>(null);
    const [uploading, setUploading] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [downloading, setDownloading] = useState<number | null>(null);
    const [confirmDelete, setConfirmDelete] = useState<number | null>(null);
    const [deleting, setDeleting] = useState<number | null>(null);

    async function handleFiles(files: FileList | null) {
        if (!files || files.length === 0) return;
        setError(null);
        setUploading(true);
        let current = attachments;
        try {
            for (const file of Array.from(files)) { // one by one, so each file gets its own answer
                const problem = localProblem(file);
                if (problem) {
                    setError(problem);
                    continue;
                }
                try {
                    const created = await uploadAttachment(taskId, file);
                    current = [...current, created];
                    onChange(current);
                } catch (err) {
                    setError(`${file.name}: ${err instanceof Error ? err.message : "upload failed"}`);
                }
            }
        } finally {
            setUploading(false);
            if (inputRef.current) inputRef.current.value = ""; // the same file can be picked again
        }
    }

    async function handleDownload(attachment: Attachment) {
        setError(null);
        setDownloading(attachment.id);
        try {
            await downloadAttachment(attachment);
        } catch (err) {
            setError(err instanceof Error ? err.message : "Could not download the file");
        } finally {
            setDownloading(null);
        }
    }

    async function handleDelete(attachment: Attachment) {
        setError(null);
        setDeleting(attachment.id);
        try {
            await deleteAttachment(attachment.id);
            onChange(attachments.filter((a) => a.id !== attachment.id));
            setConfirmDelete(null);
        } catch (err) {
            const forbidden = err instanceof Error && err.message.includes("403");
            setError(forbidden ? "Only the uploader or the board owner can delete this file." : "Could not delete the file");
        } finally {
            setDeleting(null);
        }
    }

    return (
        <section className="mt-4 rounded-panel border border-line bg-surface p-5">
            <div className="flex items-center justify-between gap-3">
                <h2 className="text-meta font-medium text-ink-muted">
                    Attachments{attachments.length > 0 && ` (${attachments.length})`}
                </h2>
                <input
                    ref={inputRef}
                    type="file"
                    multiple
                    accept={ATTACHMENT_EXTENSIONS.join(",")}
                    className="sr-only"
                    onChange={(e) => handleFiles(e.target.files)}
                />
                <button
                    type="button"
                    className="btn btn-sm btn-secondary"
                    disabled={uploading}
                    onClick={() => inputRef.current?.click()}
                >
                    {uploading ? "Uploading…" : "Add file"}
                </button>
            </div>

            {attachments.length === 0 ? (
                <p className="mt-3 text-body text-ink-faint">
                    No attachments yet. Images, PDF and text files up to {ATTACHMENT_MAX_SIZE / (1024 * 1024)} MB.
                </p>
            ) : (
                <ul className="mt-3 flex flex-col gap-2">
                    {attachments.map((a) => (
                        <li key={a.id} className="group/attachment rounded-card bg-subtle px-3 py-2">
                            <div className="flex items-center gap-3">
                                {PREVIEW_TYPES.includes(a.content_type) ? (
                                    <ImagePreview attachment={a} onDownload={() => handleDownload(a)} />
                                ) : (
                                    <span
                                        aria-hidden="true"
                                        className="flex h-7 w-9 shrink-0 items-center justify-center rounded-control bg-surface font-mono text-meta font-medium text-ink-muted ring-1 ring-line"
                                    >
                                        {typeLabel(a.content_type)}
                                    </span>
                                )}
                                <div className="min-w-0 flex-1">
                                    <button
                                        type="button"
                                        className="block max-w-full truncate rounded-control text-left text-label font-medium text-ink underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:opacity-60"
                                        title={`Download ${a.name}`}
                                        disabled={downloading === a.id}
                                        onClick={() => handleDownload(a)}
                                    >
                                        {a.name}
                                    </button>
                                    <p className="text-meta tabular-nums text-ink-faint">
                                        {formatSize(a.size)} · {a.uploaded_by_username ?? "deleted user"} · {formatDay(a.created_date)}
                                    </p>
                                </div>
                                <div className="flex shrink-0 items-center gap-0.5">
                                    <button
                                        type="button"
                                        className="btn btn-sm btn-ghost"
                                        aria-label={`Download ${a.name}`}
                                        disabled={downloading === a.id}
                                        onClick={() => handleDownload(a)}
                                    >
                                        {downloading === a.id ? "…" : "Download"}
                                    </button>
                                    {canDelete(a) && (
                                        <button
                                            type="button"
                                            className="btn btn-sm btn-danger opacity-0 transition duration-150 group-hover/attachment:opacity-100 focus-visible:opacity-100"
                                            aria-label={`Delete ${a.name}`}
                                            onClick={() => setConfirmDelete(a.id)}
                                        >
                                            Delete
                                        </button>
                                    )}
                                </div>
                            </div>
                            {confirmDelete === a.id && (
                                <div className="mt-2 flex flex-wrap items-center justify-between gap-3 rounded-control bg-danger-soft px-3 py-2">
                                    <p className="text-meta text-danger">Delete {a.name}?</p>
                                    <div className="flex gap-2">
                                        <button
                                            type="button"
                                            className="btn btn-sm btn-primary"
                                            disabled={deleting === a.id}
                                            onClick={() => handleDelete(a)}
                                        >
                                            {deleting === a.id ? "Deleting…" : "Delete"}
                                        </button>
                                        <button
                                            type="button"
                                            className="btn btn-sm btn-secondary"
                                            onClick={() => setConfirmDelete(null)}
                                        >
                                            Keep it
                                        </button>
                                    </div>
                                </div>
                            )}
                        </li>
                    ))}
                </ul>
            )}

            {error && (
                <p className="mt-3 rounded-control bg-danger-soft px-2.5 py-2 text-meta text-danger" role="alert">
                    {error}
                </p>
            )}
        </section>
    );
}

export default AttachmentsPanel;
