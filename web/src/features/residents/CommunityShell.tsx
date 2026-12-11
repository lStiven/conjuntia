import { Link, Outlet, useParams } from "@tanstack/react-router";
import { ApiError } from "../../api/client";
import { useGetCommunityCommunitiesCommunityIdGet } from "../../api/generated/communities/communities";
import { useMyStandingCommunitiesCommunityIdMeGet } from "../../api/generated/residents/residents";
import { PanelNav, type PanelGroup } from "../../components/panel-nav/PanelNav";
import { StateShape } from "../../components/shapes";
import { SiteHeader } from "../../components/site-header/SiteHeader";
import { SignOutButton } from "../identity/SignOutButton";
import "./residents.css";
import { SECTIONS, sectionGroups, visibleSections } from "./sections";
import { texts } from "./texts";

/**
 * The frame of everything under `/c/$communityId`: the header with the community's name and
 * the way out, around the screen of the section. The community comes from the URL; a 404 is
 * shown as "not found" with no hint of why (not a member, or no such community).
 */
export function CommunityShell() {
  const { communityId } = useParams({ from: "/c/$communityId" });
  const community = useGetCommunityCommunitiesCommunityIdGet(communityId);
  const standing = useMyStandingCommunitiesCommunityIdMeGet(communityId);

  const errors = [community.error, standing.error];
  const status = (code: number) =>
    errors.some((error) => error instanceof ApiError && error.status === code);
  const notFound = status(404) || status(422);
  const sessionEnded = status(401);
  const failed = !notFound && !sessionEnded && (community.isError || standing.isError);
  const ready = community.isSuccess && standing.isSuccess;

  const header = (
    <SiteHeader
      context={
        <div className="community-context">
          {community.isSuccess && <span className="community-name">{community.data.name}</span>}
          <Link to="/inicio">{texts.shell.changeCommunity}</Link>
        </div>
      }
    >
      <SignOutButton />
    </SiteHeader>
  );

  const menu: PanelGroup[] = standing.isSuccess
    ? [
        { items: [{ id: "home", label: texts.nav.home, ready: true }] },
        ...sectionGroups(visibleSections(standing.data, import.meta.env.DEV)).map((entry) => ({
          title: texts.nav.groups[entry.group],
          items: entry.items,
        })),
      ]
    : [];

  const body = (
    <main className="community-main">
      {ready && <Outlet />}
      {!ready && !notFound && !sessionEnded && !failed && <output>{texts.shell.loading}</output>}
      {notFound && (
        <>
          <p className="notice warn" role="alert">
            <StateShape shape="warn" />
            <span>{texts.shell.notFound}</span>
          </p>
          <div className="picker-actions">
            <Link to="/inicio" className="btn main">
              {texts.shell.backToPicker}
            </Link>
          </div>
        </>
      )}
      {sessionEnded && (
        <>
          <p className="notice warn" role="alert">
            <StateShape shape="warn" />
            <span>{texts.shell.sessionEnded}</span>
          </p>
          <div className="picker-actions">
            <Link to="/ingresar" className="btn main">
              {texts.shell.signIn}
            </Link>
          </div>
        </>
      )}
      {failed && (
        <>
          <p className="notice warn" role="alert">
            <StateShape shape="warn" />
            <span>{texts.shell.loadFailed}</span>
          </p>
          <div className="picker-actions">
            <button
              type="button"
              className="btn"
              onClick={() => {
                void community.refetch();
                void standing.refetch();
              }}
            >
              {texts.shell.retry}
            </button>
          </div>
        </>
      )}
    </main>
  );

  return (
    <>
      {header}
      {ready ? (
        <div className="panel-layout">
          <PanelNav
            label={texts.nav.label}
            groups={menu}
            soon={texts.nav.soon}
            renderLink={(item, label) => {
              if (item.id === "home") {
                return (
                  <Link
                    to="/c/$communityId"
                    params={{ communityId }}
                    activeOptions={{ exact: true }}
                    className="panel-link"
                    activeProps={{ className: "panel-link on" }}
                  >
                    {label}
                  </Link>
                );
              }
              const to = SECTIONS.find((section) => section.id === item.id)?.to;
              return to === undefined ? (
                <span className="panel-link">{label}</span>
              ) : (
                <Link
                  to={to}
                  params={{ communityId }}
                  className="panel-link"
                  activeProps={{ className: "panel-link on" }}
                >
                  {label}
                </Link>
              );
            }}
          />
          {body}
        </div>
      ) : (
        body
      )}
    </>
  );
}
