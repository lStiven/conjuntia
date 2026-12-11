import { Link, Outlet } from "@tanstack/react-router";
import { ApiError } from "../../api/client";
import { useMeIdentityMeGet } from "../../api/generated/identity/identity";
import { PanelNav } from "../../components/panel-nav/PanelNav";
import { StateShape } from "../../components/shapes";
import { SiteHeader } from "../../components/site-header/SiteHeader";
import { SignOutButton } from "../identity/SignOutButton";
import { visiblePlatformSections } from "./sections";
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

  const header = (
    <SiteHeader
      context={
        <div className="community-context">
          <span className="community-name">{texts.shell.brand}</span>
          <Link to="/inicio">{texts.shell.changeCommunity}</Link>
        </div>
      }
    >
      <SignOutButton />
    </SiteHeader>
  );

  const body = (
    <main className="community-main">
      {allowed && <Outlet />}
      {account.isPending && <output>{texts.shell.loading}</output>}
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
    </main>
  );

  return (
    <>
      {header}
      {allowed ? (
        <div className="panel-layout">
          <PanelNav
            label={texts.nav.label}
            soon={texts.nav.soon}
            groups={[
              { items: [{ id: "home", label: texts.nav.home, ready: true }] },
              { title: texts.nav.group, items: visiblePlatformSections(import.meta.env.DEV) },
            ]}
            renderLink={(_item, label) => (
              <Link
                to="/plataforma"
                activeOptions={{ exact: true }}
                className="panel-link"
                activeProps={{ className: "panel-link on" }}
              >
                {label}
              </Link>
            )}
          />
          {body}
        </div>
      ) : (
        body
      )}
    </>
  );
}
