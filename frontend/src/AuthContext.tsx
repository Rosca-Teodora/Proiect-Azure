import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { login as apiLogin, logout as apiLogout, isLoggedIn, getMe, type CurrentUser } from "./Api";
import { microsoftAccount, signInWithMicrosoft, signOutOfMicrosoft } from "./msal";

type AuthContextType = {
    authenticated: boolean;
    user: CurrentUser | null;
    login: (username: string, password: string) => Promise<void>;
    loginWithMicrosoft: () => Promise<void>;
    logout: () => void;
};

const AuthContext = createContext<AuthContextType | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
    const [authenticated, setAuthenticated] = useState(isLoggedIn());
    const [user, setUser] = useState<CurrentUser | null>(null);

    useEffect(() => {
        if (!authenticated) {
            setUser(null);
            return;
        }
        let ignore = false;
        getMe()
            .then((me) => { if (!ignore) setUser(me); })
            .catch(() => { if (!ignore) setUser(null); });
        return () => { ignore = true; };
    }, [authenticated]);

    async function login(username: string, password: string) {
        await apiLogin(username, password);
        setAuthenticated(true);
    }

    // goes to microsoft's sign-in page; the app reloads signed in (see startMicrosoftLogin in main.tsx)
    async function loginWithMicrosoft() {
        await signInWithMicrosoft();
    }

    function logout() {
        if (microsoftAccount()) void signOutOfMicrosoft();
        apiLogout();
        setAuthenticated(false);
        setUser(null);
    }

    return (
        <AuthContext.Provider value={{ authenticated, user, login, loginWithMicrosoft, logout }}>
        {children}
        </AuthContext.Provider>
    );
}

export function useAuth() {
    const ctx = useContext(AuthContext);
    if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
    return ctx;
}
