import { Link, Outlet } from "@tanstack/react-router";
import { ApiError } from "../../api/client";
import { useMeIdentityMeGet } from "../../api/generated/identity/identity";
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

  const context = (
    <div className="context-chip">
      <span className="dot" aria-hidden="true">
        P
      </span>
      <span className="name">{texts.shell.brand}</span>
    </div>
  );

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
      context={
        <>
          {context}
          <Link to="/inicio" className="context-link">
            {texts.shell.changeCommunity}
          </Link>
        </>
      }
      actions={<SignOutButton />}
      navPending={account.isPending}
      nav={
        allowed
          ? {
              label: texts.nav.label,
              soon: texts.nav.soon,
              groups,
              // A connected section links to its screen; the rest open their preview.
              renderLink: (item, label, className) => {
                const section = PLATFORM_SECTIONS.find((entry) => entry.id === item.id);
                if (section?.ready === true) {
                  return (
                    <Link
                      to={section.to}
                      className={className}
                      activeProps={{ className: `${className} on` }}
                    >
                      {label}
                    </Link>
                  );
                }
                return section === undefined ? (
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
                    to="/plataforma/$section"
                    params={{ section: section.preview }}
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
