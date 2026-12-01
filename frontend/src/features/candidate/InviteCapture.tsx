import { useEffect } from "react";
import { Navigate, useParams } from "react-router";
import { clearCandidateSession, loadCandidateSession, saveCandidateSession } from "@/lib/candidate-session";

/**
 * /interview/:token is the link the recruiter sends. The token moves straight
 * into sessionStorage and the address bar is rewritten to /interview, so it
 * does not linger in history, screenshots or a Referer (security §4; nginx
 * also skips access logs for this path).
 */
export function InviteCapture() {
  const { token = "" } = useParams();
  const prev = loadCandidateSession();
  if (prev && prev.inviteToken !== token) clearCandidateSession();
  if (token) saveCandidateSession({ inviteToken: token });
  useEffect(() => {
    window.history.replaceState(null, "", "/interview");
  }, []);
  return <Navigate to="/interview" replace />;
}
