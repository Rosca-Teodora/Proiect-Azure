import { useEffect, useState } from "react";
import { fetchAttachmentBlob, PREVIEW_AUTOLOAD_MAX_SIZE, type Attachment } from "../Api";

type Props = {
    attachment: Attachment; // an image (PREVIEW_TYPES)
    onDownload: () => void;
};

// full size view over the page; closes with the button, Esc or a click outside the image
function ImageViewer({ name, url, onClose, onDownload }: { name: string; url: string | null; onClose: () => void; onDownload: () => void }) {
    useEffect(() => {
        const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
        window.addEventListener("keydown", onKey);
        return () => window.removeEventListener("keydown", onKey);
    }, [onClose]);

    return (
        <div
            role="dialog"
            aria-modal="true"
            aria-label={`Preview of ${name}`}
            className="fixed inset-0 z-50 flex items-center justify-center bg-ink/75 p-4 sm:p-8"
            onClick={onClose}
        >
            <figure className="flex max-h-full max-w-full flex-col gap-3" onClick={(e) => e.stopPropagation()}>
                {url ? (
                    <img src={url} alt={name} className="max-h-[80dvh] max-w-full rounded-card bg-surface object-contain shadow-2xl" />
                ) : (
                    <div className="flex size-64 items-center justify-center rounded-card bg-surface text-label text-ink-muted">Loading…</div>
                )}
                <figcaption className="flex items-center gap-2 rounded-card bg-surface px-3 py-2">
                    <span className="min-w-0 flex-1 truncate text-label font-medium text-ink">{name}</span>
                    <button type="button" className="btn btn-sm btn-ghost" onClick={onDownload}>
                        Download
                    </button>
                    <button type="button" className="btn btn-sm btn-secondary" aria-label="Close preview" autoFocus onClick={onClose}>
                        ✕
                    </button>
                </figcaption>
            </figure>
        </div>
    );
}

// small image in the attachment row; images up to PREVIEW_AUTOLOAD_MAX_SIZE load at once, bigger ones on click
function ImagePreview({ attachment, onDownload }: Props) {
    const [requested, setRequested] = useState(attachment.size <= PREVIEW_AUTOLOAD_MAX_SIZE);
    const [url, setUrl] = useState<string | null>(null);
    const [failed, setFailed] = useState(false);
    const [open, setOpen] = useState(false);

    useEffect(() => {
        if (!requested) return;
        let ignore = false;
        let objectUrl: string | null = null;
        fetchAttachmentBlob(attachment.id)
            .then((blob) => {
                if (ignore) return;
                objectUrl = URL.createObjectURL(blob); // a "blob:" url that only lives in this tab
                setUrl(objectUrl);
            })
            .catch(() => { if (!ignore) setFailed(true); });
        return () => {
            ignore = true;
            if (objectUrl) URL.revokeObjectURL(objectUrl); // frees the memory when the row goes away
        };
    }, [requested, attachment.id]);

    function show() {
        setRequested(true);
        setOpen(true);
    }

    const box = "flex size-10 shrink-0 items-center justify-center overflow-hidden rounded-control ring-1 ring-line";

    let thumbnail;
    if (failed) {
        thumbnail = <span aria-hidden="true" className={`${box} bg-surface font-mono text-meta font-medium text-ink-muted`}>IMG</span>;
    } else if (!requested) {
        thumbnail = (
            <button type="button" className={`flex h-10 shrink-0 items-center rounded-control px-2 ring-1 ring-line bg-surface text-meta font-medium text-accent hover:bg-accent-soft focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent`} onClick={show}>
                Preview
            </button>
        );
    } else if (!url) {
        thumbnail = <span aria-hidden="true" className={`${box} animate-pulse bg-surface`} />;
    } else {
        thumbnail = (
            <button type="button" className={`${box} bg-surface transition duration-150 hover:ring-line-strong focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent`} aria-label={`Preview ${attachment.name}`} onClick={show}>
                <img src={url} alt="" className="size-full object-cover" />
            </button>
        );
    }

    return (
        <>
            {thumbnail}
            {open && !failed && (
                <ImageViewer name={attachment.name} url={url} onClose={() => setOpen(false)} onDownload={onDownload} />
            )}
        </>
    );
}

export default ImagePreview;
