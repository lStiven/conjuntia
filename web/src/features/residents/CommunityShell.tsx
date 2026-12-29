import { Link, Outlet, useLocation, useParams } from "@tanstack/react-router";
import { useEffect } from "react";
import { ApiError } from "../../api/client";
import { useGetCommunityCommunitiesCommunityIdGet } from "../../api/generated/communities/communities";
import {
  useMyCommunitiesMeCommunitiesGet,
  useMyStandingCommunitiesCommunityIdMeGet,
} from "../../api/generated/residents/residents";
import {
  ContextSkeleton,
  ContextSwitcher,
  type ContextOption,
} from "../../components/panel-frame/ContextSwitcher";
import { PanelFrame } from "../../components/panel-frame/PanelFrame";
import type { PanelGroup } from "../../components/panel-nav/PanelNav";
import { StateShape } from "../../components/shapes";
import { SkeletonPage } from "../../components/skeleton/Skeleton";
import { SignOutButton } from "../identity/SignOutButton";
import { CommunityHomeSkeleton } from "./CommunityHomePage";
import "./residents.css";
import { SECTIONS, activeEntry, barEntries, menuSections, previewOf } from "./sections";
import { forgetCommunity, rememberCommunity } from "./lastCommunity";
import { roleLine } from "./roleLine";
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

  // The device remembers the community entered last (design roadmap 2.2), and forgets it when
  // it answers 404, so the picker never offers a way back into a community that is gone.
  useEffect(() => {
    if (ready) {
      rememberCommunity(communityId);
    } else if (notFound) {
      forgetCommunity(communityId);
    }
  }, [ready, notFound, communityId]);

  const mine = useMyCommunitiesMeCommunitiesGet();
  const options: ContextOption[] = community.isSuccess
    ? [
        {
          id: communityId,
          name: community.data.name,
          initials: initialsOf(community.data.name),
          current: true,
        },
        ...(mine.data?.communities ?? [])
          .filter((entry) => entry.community_id !== communityId)
          .map((entry) => ({
            id: entry.community_id,
            name: entry.name,
            initials: initialsOf(entry.name),
            current: false,
          })),
      ]
    : [];
  const context = community.isSuccess && standing.isSuccess && (
    <ContextSwitcher
      name={community.data.name}
      initials={initialsOf(community.data.name)}
      role={roleLine(standing.data)}
      options={options}
      label={texts.shell.changeCommunity}
      renderOption={(option, className) => (
        <Link
          to="/c/$communityId"
          params={{ communityId: option.id }}
          className={className}
          aria-current={option.current ? "page" : undefined}
        >
          <span className="dot" aria-hidden="true">
            {option.initials}
          </span>
          <span style={{ flex: 1 }}>{option.name}</span>
        </Link>
      )}
      footer={
        standing.data.is_platform_administrator ? (
          <Link to="/plataforma" className="context-option">
            {texts.shell.backToPlatform}
          </Link>
        ) : undefined
      }
    />
  );

  const { pathname } = useLocation();
  const base = `/c/${communityId}`;
  const path = pathname.startsWith(base)
    ? pathname
        .slice(base.length)
        .split("/")
        .filter((part) => part !== "")
        .join("/")
    : "";

  const { groups, coming } = standing.isSuccess
    ? menuSections(standing.data)
    : { groups: [], coming: [] };
  const menu: PanelGroup[] = [
    { items: [{ id: "home", label: texts.nav.home, icon: "home", ready: true }] },
    ...groups.map((entry) => ({ title: texts.nav.groups[entry.group], items: entry.items })),
    { title: texts.nav.coming, items: coming, collapsedNote: texts.nav.comingNote },
  ];

  // The legend explains the dimmed entries: only whoever still has some in their groups needs it.
  const dimmed = groups.some((entry) => entry.items.some((section) => !section.ready));

  const activeId = standing.isSuccess ? activeEntry(standing.data, path) : undefined;

  const body = (
    <>
      {ready && standing.data.read_only && (
        <p className="notice info read-only-note" role="note">
          <StateShape shape="info" />
          <span>{texts.shell.readOnly}</span>
        </p>
      )}
      {ready && <Outlet />}
      {!ready &&
        !notFound &&
        !sessionEnded &&
        !failed &&
        (path === "" ? (
          <CommunityHomeSkeleton label={texts.shell.loading} communityId={communityId} />
        ) : (
          <SkeletonPage label={texts.shell.loading} />
        ))}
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
    </>
  );

  return (
    <PanelFrame
      skipLabel={texts.shell.skip}
      legend={dimmed ? texts.shell.legend : null}
      context={
        ready ? context : !notFound && !sessionEnded && !failed ? <ContextSkeleton /> : undefined
      }
      actions={<SignOutButton />}
      moreTexts={texts.nav.more}
      scene={path === ""}
      navPending={!ready && !notFound && !sessionEnded && !failed}
      nav={
        ready
          ? {
              label: texts.nav.label,
              groups: menu,
              soon: texts.nav.soon,
              primary: barEntries(standing.data),
              ...(activeId === undefined ? {} : { activeId }),
              renderLink: (item, label, className) => {
                const active = { className: `${className} on` };
                const section = SECTIONS.find((entry) => entry.id === item.id);
                if (section === undefined) {
                  // The start, the only entry that is not a section.
                  return (
                    <Link
                      to="/c/$communityId"
                      params={{ communityId }}
                      activeOptions={{ exact: true }}
                      className={className}
                      activeProps={active}
                    >
                      {label}
                    </Link>
                  );
                }
                return section.ready ? (
                  <Link
                    to={section.to}
                    params={{ communityId }}
                    // A sub-page lights its section, unless it has an entry of its own.
                    activeOptions={{ exact: section.id !== activeId }}
                    className={className}
                    activeProps={active}
                  >
                    {label}
                  </Link>
                ) : (
                  <Link
                    to="/c/$communityId/$section"
                    params={{ communityId, section: previewOf(section, standing.data) }}
                    className={className}
                    activeProps={active}
                  >
                    {label}
                  </Link>
                );
              },
            }
          : null
      }
    >
      {body}
    </PanelFrame>
  );
}

/** Up to two capital letters from the name: "Torres del Parque" gives "TP". */
function initialsOf(name: string): string {
  const letters = name
    .split(/\s+/)
    .filter((word) => /^\p{L}/u.test(word) && word.length > 3)
    .map((word) => word.charAt(0).toLocaleUpperCase("es-CO"));
  return (letters.length > 0 ? letters : [name.charAt(0).toLocaleUpperCase("es-CO")])
    .slice(0, 2)
    .join("");
}
