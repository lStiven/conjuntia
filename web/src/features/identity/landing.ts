import { meIdentityMeGet } from "../../api/generated/identity/identity";
import { myCommunitiesMeCommunitiesGet } from "../../api/generated/residents/residents";

export type Landing =
  | { readonly to: "/plataforma" }
  | { readonly to: "/inicio" }
  | { readonly to: "/c/$communityId"; readonly communityId: string };

/**
 * Where a person lands right after signing in, by role (decided 2026-12-11): a platform
 * administrator opens the platform panel, someone in one community opens it, and anyone else
 * (several communities, none, or an answer that failed) sees the picker. Only a convenience:
 * every screen checks the session and the permissions again, and the picker itself never jumps.
 */
export async function chooseLanding(): Promise<Landing> {
  try {
    const account = await meIdentityMeGet();
    if (account.is_platform_administrator) {
      return { to: "/plataforma" };
    }
    const mine = await myCommunitiesMeCommunitiesGet();
    const [only, ...others] = mine.communities;
    if (only !== undefined && others.length === 0) {
      return { to: "/c/$communityId", communityId: only.community_id };
    }
  } catch {
    // Any failure leaves the picker, which explains it with its own message.
  }
  return { to: "/inicio" };
}
