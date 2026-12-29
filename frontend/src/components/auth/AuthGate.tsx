import { useState, type FormEvent, type ReactNode } from "react";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { useSession } from "@/hooks/useSession";

/** Show the sign-in screen instead of the app when the server requires a session. */
export function AuthGate({ children }: { children: ReactNode }) {
  const { session, signIn } = useSession();
  if (session?.auth_required && !session.authenticated) return <SignIn onSubmit={signIn} />;
  return <>{children}</>;
}

function SignIn({ onSubmit }: { onSubmit: (token: string) => Promise<void> }) {
  const [token, setToken] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    setPending(true);
    try {
      await onSubmit(token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not sign in.");
      setPending(false);
    }
  };

  return (
    <main className="grid min-h-screen place-items-center px-4">
      <form
        onSubmit={handleSubmit}
        className="w-full max-w-sm space-y-4 rounded-lg border border-border bg-surface p-6"
      >
        <h1 className="text-lg font-bold text-fg">Sign in to ContextGrid</h1>
        <div className="space-y-1">
          <label htmlFor="cg-api-token" className="text-sm text-fg-soft">
            API token
          </label>
          <Input
            id="cg-api-token"
            type="password"
            autoComplete="current-password"
            required
            autoFocus
            value={token}
            onChange={(event) => setToken(event.target.value)}
          />
          <p className="text-xs text-fg-soft">The API_TOKEN value from the server&apos;s .env file.</p>
        </div>
        {error && <p role="alert" className="text-sm text-danger">{error}</p>}
        <Button type="submit" disabled={pending} className="w-full">
          {pending ? "Signing in..." : "Sign in"}
        </Button>
      </form>
    </main>
  );
}
