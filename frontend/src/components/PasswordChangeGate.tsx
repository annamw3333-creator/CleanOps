import { useEffect } from "react";
import { usePathname, useRouter } from "expo-router";
import { useAuth } from "@/src/AuthContext";

/** Sends signed-in users who still have a temporary password to the change-password screen. */
export default function PasswordChangeGate() {
  const { user, loading } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  useEffect(() => {
    if (loading || !user?.must_change_password) return;
    if (pathname === "/change-password") return;
    router.replace("/change-password");
  }, [user?.must_change_password, user?.user_id, pathname, loading]);
  return null;
}
