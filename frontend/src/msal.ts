import { AuthError, InteractionRequiredAuthError, PublicClientApplication, type AccountInfo } from "@azure/msal-browser";

// microsoft entra id sign-in; turned off when VITE_ENTRA_CLIENT_ID isn't set
const clientId = import.meta.env.VITE_ENTRA_CLIENT_ID ?? "";
export const microsoftLoginEnabled = clientId !== "";
export const passwordLoginEnabled = import.meta.env.VITE_PASSWORD_LOGIN_ENABLED !== "false";

// the api's scope: tokens are issued for MiniJira's api, not for microsoft graph
const apiScopes = [`api://${clientId}/access_as_user`];

export const msal = microsoftLoginEnabled
    ? new PublicClientApplication({
          auth: {
              clientId,
              authority: import.meta.env.VITE_ENTRA_AUTHORITY ?? "https://login.microsoftonline.com/common", // any work/school or personal account
              redirectUri: window.location.origin, // must be registered as a spa redirect uri
          },
          cache: { cacheLocation: "localStorage" }, // stay signed in across tabs, like the password login
      })
    : null;

let signInError: string | null = null; // why the last redirect back from microsoft failed, for the login page

// runs once before the app renders: finishes a sign-in that just came back from microsoft
export async function startMicrosoftLogin(): Promise<void> {
    if (!msal) return;
    await msal.initialize();
    let account: AccountInfo | null = null;
    try {
        const result = await msal.handleRedirectPromise({ navigateToLoginRequestUrl: false });
        account = result?.account ?? null;
    } catch (error) {
        // e.g. "invalid_scope: ..." or "AADSTS...": the first line says what microsoft didn't accept
        signInError = error instanceof AuthError ? `${error.errorCode}: ${error.errorMessage.split("\n")[0]}` : String(error);
        console.error("Microsoft sign-in failed", error);
    }
    account = account ?? msal.getAllAccounts()[0] ?? null;
    if (account) msal.setActiveAccount(account);
}

export function microsoftSignInError(): string | null {
    return signInError;
}

export function microsoftAccount(): AccountInfo | null {
    return msal?.getActiveAccount() ?? null;
}

export async function signInWithMicrosoft(): Promise<void> {
    signInError = null;
    await msal?.loginRedirect({ scopes: apiScopes, prompt: "select_account" }); // leaves the page
}

// signs out of MiniJira only; the microsoft account stays signed in on microsoft's side
export async function signOutOfMicrosoft(): Promise<void> {
    if (!msal) return;
    msal.setActiveAccount(null);
    await msal.clearCache();
}

// access token for the api; msal renews it silently, and only asks the user again when it has to
export async function microsoftAccessToken(forceRefresh = false): Promise<string | null> {
    const account = microsoftAccount();
    if (!msal || !account) return null;
    try {
        const result = await msal.acquireTokenSilent({ scopes: apiScopes, account, forceRefresh });
        return result.accessToken;
    } catch (error) {
        if (error instanceof InteractionRequiredAuthError) {
            await msal.acquireTokenRedirect({ scopes: apiScopes, account }); // e.g. the session expired: sign in again
        }
        return null;
    }
}
