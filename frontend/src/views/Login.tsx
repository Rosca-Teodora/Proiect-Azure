import { useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../AuthContext";
import { microsoftLoginEnabled, passwordLoginEnabled } from "../msal";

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

function Login() {
    const notice = (useLocation().state as { message?: string } | null)?.message;
    const [username, setUsername] = useState("");
    const [password, setPassword] = useState("");
    const [error, setError] = useState<string | null>(null);
    const [submitting, setSubmitting] = useState(false);
    const { authenticated, login, loginWithMicrosoft } = useAuth();
    const [redirecting, setRedirecting] = useState(false);
    const navigate = useNavigate();

    if (authenticated) {
        return <Navigate to="/home" replace />;
    }

    async function handleMicrosoft() {
        setError(null);
        setRedirecting(true);
        try {
            await loginWithMicrosoft(); // leaves the page on success
        } catch {
            setError("Couldn't open the Microsoft sign-in page. Try again.");
            setRedirecting(false);
        }
    }

    async function handleSubmit(e: React.FormEvent) {
        e.preventDefault();
        setError(null);
        setSubmitting(true);
        try {
            await login(username.trim(), password);
            navigate("/home");
        } catch (err) {
            setError(err instanceof Error ? err.message : "Login failed");
        } finally {
            setSubmitting(false);
        }
    }

    return (
        <main className="mx-auto grid min-h-[calc(100dvh-3.5rem)] max-w-5xl place-content-center items-center gap-x-14 gap-y-10 px-6 py-16 sm:px-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,23rem)]">
            <section className="max-w-lg">
                <h1 className="text-title font-semibold tracking-[-0.03em] text-balance text-ink lg:text-display lg:leading-[1.05]">
                    Every task in one place.
                </h1>
                <p className="mt-4 max-w-[46ch] text-body leading-relaxed text-ink-muted">
                    Sign in to pick up where you left off.
                </p>
            </section>

            <section className="w-full rounded-panel border border-line bg-surface p-6 shadow-[0_20px_50px_-30px_rgba(28,24,21,0.45)]">
                <h2 className="text-label font-semibold tracking-[-0.01em] text-ink">Sign in</h2>

                {notice && (
                    <p className="mt-4 rounded-control bg-accent-soft px-2.5 py-2 text-meta text-accent">
                        {notice}
                    </p>
                )}

                {microsoftLoginEnabled && (
                    <button
                        className="btn btn-lg btn-secondary mt-5 w-full gap-2.5"
                        onClick={handleMicrosoft}
                        disabled={redirecting}
                    >
                        <MicrosoftLogo />
                        {redirecting ? "Opening Microsoft…" : "Sign in with Microsoft"}
                    </button>
                )}

                {microsoftLoginEnabled && passwordLoginEnabled && (
                    <div className="mt-5 flex items-center gap-3 text-meta text-ink-faint">
                        <span className="h-px flex-1 bg-line" />
                        or with a MiniJira account
                        <span className="h-px flex-1 bg-line" />
                    </div>
                )}

                {!passwordLoginEnabled && error && (
                    <p className="mt-4 rounded-control bg-danger-soft px-2.5 py-2 text-meta text-danger" role="alert">
                        {error}
                    </p>
                )}

                {passwordLoginEnabled && (
                <>
                <form onSubmit={handleSubmit} className="mt-5 flex flex-col gap-4" noValidate>
                    <label className="flex flex-col gap-1">
                        <span className="text-meta font-medium text-ink-muted">Username</span>
                        <input
                            className="input"
                            autoComplete="username"
                            autoFocus
                            required
                            value={username}
                            onChange={(e) => setUsername(e.target.value)}
                        />
                    </label>

                    <label className="flex flex-col gap-1">
                        <span className="text-meta font-medium text-ink-muted">Password</span>
                        <input
                            className="input"
                            type="password"
                            autoComplete="current-password"
                            required
                            value={password}
                            onChange={(e) => setPassword(e.target.value)}
                        />
                    </label>

                    {error && (
                        <p
                            className="rounded-control bg-danger-soft px-2.5 py-2 text-meta text-danger"
                            role="alert"
                        >
                            {error}
                        </p>
                    )}

                    <button
                        className="btn btn-lg btn-primary mt-1 w-full"
                        type="submit"
                        disabled={submitting || !username.trim() || !password}
                    >
                        {submitting ? "Signing in…" : "Sign in"}
                    </button>
                </form>

                <p className="mt-5 border-t border-line pt-4 text-center text-label text-ink-muted">
                    Don&rsquo;t have an account?{" "}
                    <Link
                        to="/register"
                        className="rounded-control font-medium text-accent underline-offset-2 transition duration-150 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                    >
                        Sign up
                    </Link>
                </p>
                </>
                )}
            </section>
        </main>
    );
}

export default Login;
