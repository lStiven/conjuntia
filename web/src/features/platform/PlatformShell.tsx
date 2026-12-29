import { Link, Outlet, useLocation } from "@tanstack/react-router";
import { ApiError } from "../../api/client";
import { useMeIdentityMeGet } from "../../api/generated/identity/identity";
import { useMyCommunitiesMeCommunitiesGet } from "../../api/generated/residents/residents";
import { ContextSwitcher } from "../../components/panel-frame/ContextSwitcher";
import { PanelFrame } from "../../components/panel-frame/PanelFrame";
import type { PanelGroup } from "../../components/panel-nav/PanelNav";
import { StateShape } from "../../components/shapes";
import { SkeletonPage } from "../../components/skeleton/Skeleton";
import { SignOutButton } from "../identity/SignOutButton";
import { PLATFORM_SECTIONS } from "./sections";
import { texts } from "./texts";

/**
 * The frame of the platform panel (`/plataforma`): the menu beside the screen, for the people
 * who administer the platform. They need no community to be here. Anyone else sees "not found",
 * with no hint that the panel exists; the backend checks the role on every call anyway.
 */
export function PlatformShell() {
  const account = useMeIdentityMeGet();
  const sessionEnded = account.error instanceof ApiError && account.error.status === 401;
  const failed = !sessionEnded && account.isError;
  const allowed = account.isSuccess && account.data.is_platform_administrator;
  const notFound = account.isSuccess && !allowed;

  const mine = useMyCommunitiesMeCommunitiesGet({ query: { enabled: allowed } });
  const context = (
    <ContextSwitcher
      name={texts.shell.brand}
      initials="P"
      role={texts.shell.role}
      label={texts.shell.changeCommunity}
      options={(mine.data?.communities ?? []).map((entry) => ({
        id: entry.community_id,
        name: entry.name,
        initials: entry.name.charAt(0).toLocaleUpperCase("es-CO"),
        current: false,
      }))}
      renderOption={(option, className) => (
        <Link to="/c/$communityId" params={{ communityId: option.id }} className={className}>
          <span className="dot" aria-hidden="true">
            {option.initials}
          </span>
          <span style={{ flex: 1 }}>{option.name}</span>
        </Link>
      )}
    />
  );

  const { pathname } = useLocation();
  const openSection = PLATFORM_SECTIONS.find((entry) => pathname.startsWith(entry.to));
  const groups: PanelGroup[] = [
    { items: [{ id: "home", label: texts.nav.home, icon: "home", ready: true }] },
    { title: texts.nav.group, items: PLATFORM_SECTIONS },
  ];

  const body = (
    <>
      {allowed && <Outlet />}
      {account.isPending && <SkeletonPage label={texts.shell.loading} />}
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
            <button type="button" className="btn" onClick={() => void account.refetch()}>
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
      legend={texts.shell.legend}
      context={context}
      actions={<SignOutButton />}
      moreTexts={texts.nav.more}
      scene={openSection === undefined}
      navPending={account.isPending}
      nav={
        allowed
          ? {
              label: texts.nav.label,
              soon: texts.nav.soon,
              groups,
              // Three entries in all: every one fits in the phone's bar.
              primary: ["home", ...PLATFORM_SECTIONS.map((section) => section.id)],
              activeId: openSection?.id ?? "home",
              renderLink: (item, label, className) => {
                const target = PLATFORM_SECTIONS.find((entry) => entry.id === item.id);
                return target === undefined ? (
                  <Link
                    to="/plataforma"
                    activeOptions={{ exact: true }}
                    className={className}
                    activeProps={{ className: `${className} on` }}
                  >
                    {label}
                  </Link>
                ) : (
                  <Link
                    to={target.to}
                    className={className}
                    activeProps={{ className: `${className} on` }}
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
