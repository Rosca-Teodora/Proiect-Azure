import { useState } from "react";
import { microsoftSignInError, signInWithMicrosoft } from "../msal";

function MicrosoftLogo() {
    return (
        <svg aria-hidden="true" viewBox="0 0 21 21" className="size-[18px] shrink-0">
            <rect x="1" y="1" width="9" height="9" fill="#f25022" />
            <rect x="11" y="1" width="9" height="9" fill="#7fba00" />
            <rect x="1" y="11" width="9" height="9" fill="#00a4ef" />
            <rect x="11" y="11" width="9" height="9" fill="#ffb900" />
        </svg>
    );
}

// one button for signing in and signing up: the first microsoft sign-in creates the MiniJira account.
// also shows why the last sign-in failed (e.g. a wrong app registration setting) instead of failing silently
function MicrosoftButton() {
    const [redirecting, setRedirecting] = useState(false);
    const [error, setError] = useState<string | null>(() => {
        const failed = microsoftSignInError();
        return failed ? `Microsoft sign-in didn't finish: ${failed}` : null;
    });

    async function handleClick() {
        setError(null);
        setRedirecting(true);
        try {
            await signInWithMicrosoft(); // leaves the page on success
        } catch {
            setError("Couldn't open the Microsoft sign-in page. Try again.");
            setRedirecting(false);
        }
    }

    return (
        <>
            <button className="btn btn-lg btn-secondary mt-5 w-full gap-2.5" onClick={handleClick} disabled={redirecting}>
                <MicrosoftLogo />
                {redirecting ? "Opening Microsoft…" : "Continue with Microsoft"}
            </button>
            {error && (
                <p className="mt-3 rounded-control bg-danger-soft px-2.5 py-2 text-meta text-danger" role="alert">
                    {error}
                </p>
            )}
        </>
    );
}

export default MicrosoftButton;
