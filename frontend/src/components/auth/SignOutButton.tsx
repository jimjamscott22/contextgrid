import { LogOut } from "lucide-react";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/Button";
import { useSession } from "@/hooks/useSession";

/** Hidden when the server runs without API_TOKEN, since there is no session to end. */
export function SignOutButton() {
  const { session, signOut } = useSession();
  return session?.auth_required ? <VisibleButton onSignOut={signOut} /> : null;
}

function VisibleButton({ onSignOut }: { onSignOut: () => Promise<void> }) {
  const { toast } = useToast();
  return (
    <Button
      variant="ghost"
      className="px-2"
      aria-label="Sign out"
      title="Sign out"
      onClick={() => onSignOut().catch(() => toast("Could not sign out.", "error"))}
    >
      <LogOut size={18} aria-hidden="true" />
    </Button>
  );
}
