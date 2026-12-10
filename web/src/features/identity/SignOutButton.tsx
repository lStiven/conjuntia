import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useLogoutIdentityLogoutPost } from "../../api/generated/identity/identity";
import { CSRF_HEADERS } from "../../auth/restore";
import { replaceSession } from "../../auth/session";
import { StateShape } from "../../components/shapes";
import { texts } from "./texts";

/** Ends the session: the backend revokes the refresh cookie, then nothing of it stays here. */
export function SignOutButton() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const logout = useLogoutIdentityLogoutPost({ request: { headers: CSRF_HEADERS } });
  return (
    <>
      {logout.isError && (
        <p className="notice warn" role="alert">
          <StateShape shape="warn" />
          <span>{texts.account.signOutFailed}</span>
        </p>
      )}
      <button
        type="button"
        className="btn"
        disabled={logout.isPending}
        onClick={() => {
          logout.mutate(undefined, {
            onSuccess: () => {
              replaceSession(null);
              queryClient.clear();
              void navigate({ to: "/" });
            },
          });
        }}
      >
        {logout.isPending ? texts.account.signingOut : texts.account.signOut}
      </button>
    </>
  );
}
