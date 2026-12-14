import { useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { useState, type KeyboardEvent } from "react";
import type { AssignmentResponse, RoleResponse } from "../../api/generated/model";
import {
  getListRoleAssignmentsCommunitiesCommunityIdRoleAssignmentsGetQueryKey,
  useEndRoleAssignmentCommunitiesCommunityIdRoleAssignmentsAssignmentIdEndPost,
  useListRoleAssignmentsCommunitiesCommunityIdRoleAssignmentsGet,
  useListRolesCommunitiesCommunityIdRolesGet,
} from "../../api/generated/residents/residents";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { StateShape } from "../../components/shapes";
import { SkeletonStatus, SkeletonTable } from "../../components/skeleton/Skeleton";
import "../communities/communities.css";
import {
  FeedbackLine,
  day,
  describe,
  lastDay,
  statusOf,
  summaryOf,
  type Feedback,
} from "./feedback";
import { RolePanel, type Done, type PanelKind } from "./RolePanels";
import "./roles.css";
import { texts } from "./texts";

const t = texts;
type Tab = "people" | "roles";
/** How long a row takes to leave before the list is read again. */
const LEAVE_MS = 380;

const initialsOf = (name: string) =>
  name
    .split(/\s+/)
    .filter((word) => word !== "")
    .map((word) => word.charAt(0))
    .slice(0, 2)
    .join("")
    .toUpperCase();

/**
 * Roles and who holds them (screen 1.3, redesigned as design roadmap 2.5, for
 * `community.configure`). One main action, "Asignar rol"; two tabs, "Personas" and "Roles", so one
 * thing is seen at a time; every form lives in a floating card. Creating, editing (with its
 * history) and assigning follow the backend's guards: nobody grants a permission they lack, and
 * the community always keeps an administrator. Its refusals are shown in Spanish, never the
 * backend's English text.
 */
export function RolesPage() {
  const { communityId } = useParams({ from: "/c/$communityId/roles" });
  const roles = useListRolesCommunitiesCommunityIdRolesGet(communityId);
  const assignments = useListRoleAssignmentsCommunitiesCommunityIdRoleAssignmentsGet(communityId);
  const heading = usePageHeading(t.title);
  const [tab, setTab] = useState<Tab>("people");
  const [panel, setPanel] = useState<PanelKind | null>(null);
  const [flash, setFlash] = useState<string | null>(null);
  const [freshId, setFreshId] = useState<string | null>(null);

  const loading = roles.isPending || assignments.isPending;
  const failed = roles.isError || assignments.isError;
  const ready = roles.isSuccess && assignments.isSuccess;
  const tabs: { id: Tab; label: string; count: number | null }[] = [
    { id: "people", label: t.tabs.people, count: ready ? assignments.data.length : null },
    { id: "roles", label: t.tabs.roles, count: ready ? roles.data.length : null },
  ];

  const onTabKey = (event: KeyboardEvent<HTMLElement>) => {
    if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
      const next = tab === "people" ? "roles" : "people";
      setTab(next);
      document.getElementById(`roles-tab-${next}`)?.focus();
    }
  };

  return (
    <div className="units roles">
      <header className="roles-head">
        <div>
          <h1 ref={heading} tabIndex={-1}>
            {t.title}
          </h1>
          <p>{t.intro}</p>
        </div>
        <button
          type="button"
          className="btn main"
          disabled={!ready}
          onClick={() => {
            setFlash(null);
            setPanel({ kind: "assign" });
          }}
        >
          <svg viewBox="0 0 24 24" aria-hidden="true" className="roles-plus">
            <path d="M12 5v14M5 12h14" />
          </svg>
          {t.assignRole}
        </button>
      </header>
      {flash !== null && (
        <output className="notice ok roles-flash">
          <StateShape shape="ok" />
          <span>{flash}</span>
        </output>
      )}
      <div className="roles-tabs" role="tablist" aria-label={t.tabs.label} tabIndex={-1}>
        {tabs.map((entry) => (
          <button
            key={entry.id}
            type="button"
            role="tab"
            id={`roles-tab-${entry.id}`}
            aria-selected={tab === entry.id}
            aria-controls="roles-tabpanel"
            tabIndex={tab === entry.id ? 0 : -1}
            onKeyDown={onTabKey}
            onClick={() => {
              setTab(entry.id);
            }}
          >
            {entry.label}{" "}
            <span className="n">{entry.count === null ? "" : String(entry.count)}</span>
          </button>
        ))}
      </div>
      <div id="roles-tabpanel" role="tabpanel" aria-labelledby={`roles-tab-${tab}`}>
        {loading ? (
          <RolesSkeleton tab={tab} />
        ) : failed ? (
          <LoadProblem
            error={roles.error ?? assignments.error}
            retry={() => {
              void roles.refetch();
              void assignments.refetch();
            }}
          />
        ) : tab === "people" ? (
          <PeopleTab
            communityId={communityId}
            roles={roles.data}
            assignments={assignments.data}
            freshId={freshId}
            onEnded={(who) => {
              setFlash(t.people.ended(who));
            }}
          />
        ) : (
          <RolesTab
            roles={roles.data}
            assignments={assignments.data}
            freshId={freshId}
            onCreate={() => {
              setFlash(null);
              setPanel({ kind: "create" });
            }}
            onOpen={(role) => {
              setFlash(null);
              setPanel({ kind: "role", roleId: role.id });
            }}
          />
        )}
      </div>
      {panel !== null && ready && (
        <RolePanel
          communityId={communityId}
          roles={roles.data}
          panel={panel}
          onSwitch={setPanel}
          onClose={() => {
            setPanel(null);
          }}
          onDone={(done: Done) => {
            setPanel(null);
            setFlash(done.message);
            setTab(done.tab);
            setFreshId(done.freshId ?? null);
          }}
        />
      )}
    </div>
  );
}

/** The list loading: the real header row and rows as tall as the loaded ones. */
function RolesSkeleton({ tab }: { tab: Tab }) {
  return (
    <SkeletonStatus label={t.loading} className="skeleton-contents">
      <div className="card roles-card" aria-hidden="true">
        <SkeletonTable
          wrapClassName="roles-table"
          rows={4}
          columns={
            tab === "people"
              ? [
                  { label: t.people.person },
                  { label: t.people.role },
                  { label: t.people.validity },
                  { label: t.people.actions, hiddenLabel: true },
                ]
              : [
                  { label: t.roles.role },
                  { label: t.roles.permissions },
                  { label: t.roles.people },
                  { label: t.roles.actions, hiddenLabel: true },
                ]
          }
        />
      </div>
    </SkeletonStatus>
  );
}

function LoadProblem({ error, retry }: { error: unknown; retry: () => void }) {
  const status = statusOf(error);
  const message =
    status === 401
      ? t.problems.sessionEnded
      : status === 403
        ? t.forbidden
        : status === 404 || status === 422
          ? t.notFound
          : t.loadFailed;
  return (
    <>
      <p className="notice warn" role="alert">
        <StateShape shape="warn" />
        <span>{message}</span>
      </p>
      <div className="actions">
        {status === 401 ? (
          <Link to="/ingresar" className="btn main">
            {t.signIn}
          </Link>
        ) : (
          status !== 403 &&
          status !== 404 &&
          status !== 422 && (
            <button type="button" className="btn" onClick={retry}>
              {t.retry}
            </button>
          )
        )}
      </div>
    </>
  );
}

function PeopleTab({
  communityId,
  roles,
  assignments,
  freshId,
  onEnded,
}: {
  communityId: string;
  roles: readonly RoleResponse[];
  assignments: readonly AssignmentResponse[];
  freshId: string | null;
  onEnded: (who: string) => void;
}) {
  if (assignments.length === 0) {
    return (
      <section className="card roles-card" aria-label={t.people.caption}>
        <div className="roles-empty">
          <span className="roles-empty-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24">
              <path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z" />
            </svg>
          </span>
          <strong>{t.people.empty}</strong>
          <span className="muted">{t.people.emptyHint}</span>
        </div>
      </section>
    );
  }
  return (
    <section className="card roles-card" aria-label={t.people.caption}>
      <div className="roles-table">
        <table>
          <caption className="sr-only">{t.people.caption}</caption>
          <thead>
            <tr>
              <th scope="col">{t.people.person}</th>
              <th scope="col">{t.people.role}</th>
              <th scope="col">{t.people.validity}</th>
              <th scope="col">
                <span className="sr-only">{t.people.actions}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {assignments.map((assignment) => (
              <AssignmentRows
                key={assignment.id}
                communityId={communityId}
                assignment={assignment}
                roleName={roles.find((role) => role.id === assignment.role_id)?.name ?? "—"}
                fresh={assignment.id === freshId}
                onEnded={onEnded}
              />
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function AssignmentRows({
  communityId,
  assignment,
  roleName,
  fresh,
  onEnded,
}: {
  communityId: string;
  assignment: AssignmentResponse;
  roleName: string;
  fresh: boolean;
  onEnded: (who: string) => void;
}) {
  const queryClient = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const [feedback, setFeedback] = useState<Feedback>(null);
  const who = assignment.person_full_name;
  const listKey =
    getListRoleAssignmentsCommunitiesCommunityIdRoleAssignmentsGetQueryKey(communityId);
  const end = useEndRoleAssignmentCommunitiesCommunityIdRoleAssignmentsAssignmentIdEndPost({
    mutation: {
      onSuccess: () => {
        setConfirming(false);
        setLeaving(true);
        onEnded(who);
        // The row leaves first, then the list is read again and it is gone.
        setTimeout(() => {
          void queryClient.invalidateQueries({ queryKey: listKey });
        }, LEAVE_MS);
      },
      onError: async (error) => {
        setConfirming(false);
        setFeedback(describe(error, "end"));
        await queryClient.invalidateQueries({ queryKey: listKey });
      },
    },
  });
  return (
    <>
      <tr className={leaving ? "leaving" : fresh ? "settle" : undefined}>
        {/* oxlint-disable-next-line jsx-a11y/control-has-associated-label -- a table cell is not a control; the name is the <strong> inside */}
        <td>
          <span className="roles-who">
            <b className="roles-avatar" aria-hidden="true">
              {initialsOf(who)}
            </b>
            <span className="roles-two">
              <strong>{who}</strong>
              <span className="muted">
                {assignment.granted_by_name === null
                  ? t.people.byPlatform
                  : t.people.by(assignment.granted_by_name)}
              </span>
            </span>
          </span>
        </td>
        <td>{roleName}</td>
        <td>
          <span className="roles-validity">
            <span>{t.people.since(day(assignment.valid_from))}</span>
            {assignment.valid_until !== null && (
              <span className="muted">{t.people.until(lastDay(assignment.valid_until))}</span>
            )}
          </span>
        </td>
        <td className="roles-act">
          <button
            type="button"
            className="quiet-act danger"
            aria-expanded={confirming}
            aria-label={t.people.endLabel(who)}
            disabled={leaving}
            onClick={() => {
              setFeedback(null);
              setConfirming(!confirming);
            }}
          >
            {t.people.end}
          </button>
        </td>
      </tr>
      {(confirming || feedback !== null) && (
        <tr className="roles-confirm-row">
          <td colSpan={4}>
            {confirming && (
              <div className="notice bad roles-confirm" role="alert">
                <StateShape shape="bad" />
                <div>
                  <p>{t.people.confirm(roleName, who)}</p>
                  <div className="actions">
                    <button
                      type="button"
                      className="btn small danger"
                      disabled={end.isPending}
                      onClick={() => {
                        end.mutate({ communityId, assignmentId: assignment.id });
                      }}
                    >
                      {t.people.confirmEnd}
                    </button>
                    <button
                      type="button"
                      className="btn small"
                      disabled={end.isPending}
                      onClick={() => {
                        setConfirming(false);
                      }}
                    >
                      {t.cancel}
                    </button>
                  </div>
                </div>
              </div>
            )}
            <FeedbackLine feedback={feedback} />
          </td>
        </tr>
      )}
    </>
  );
}

function RolesTab({
  roles,
  assignments,
  freshId,
  onCreate,
  onOpen,
}: {
  roles: readonly RoleResponse[];
  assignments: readonly AssignmentResponse[];
  freshId: string | null;
  onCreate: () => void;
  onOpen: (role: RoleResponse) => void;
}) {
  return (
    <>
      <div className="roles-intro">
        <p className="muted">{t.roles.intro}</p>
        <button type="button" className="btn small" onClick={onCreate}>
          <svg viewBox="0 0 24 24" aria-hidden="true" className="roles-plus">
            <path d="M12 5v14M5 12h14" />
          </svg>
          {t.roles.create}
        </button>
      </div>
      <section className="card roles-card" aria-label={t.roles.caption}>
        <div className="roles-table">
          <table>
            <caption className="sr-only">{t.roles.caption}</caption>
            <thead>
              <tr>
                <th scope="col">{t.roles.role}</th>
                <th scope="col">{t.roles.permissions}</th>
                <th scope="col">{t.roles.people}</th>
                <th scope="col">
                  <span className="sr-only">{t.roles.actions}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {roles.map((role) => (
                <tr key={role.id} className={role.id === freshId ? "settle" : undefined}>
                  <td>
                    <span className="roles-two">
                      <strong>{role.name}</strong>
                      {role.system && (
                        <span className="muted roles-system">
                          <svg viewBox="0 0 24 24" aria-hidden="true">
                            <rect x="5" y="11" width="14" height="10" rx="2" />
                            <path d="M8 11V7a4 4 0 0 1 8 0v4" />
                          </svg>
                          {t.roles.system}
                        </span>
                      )}
                    </span>
                  </td>
                  <td className="roles-perms">{summaryOf(role.permissions)}</td>
                  <td className="muted">
                    {t.roles.holders(
                      assignments.filter((assignment) => assignment.role_id === role.id).length,
                    )}
                  </td>
                  <td className="roles-act">
                    <button
                      type="button"
                      className="quiet-act"
                      aria-label={
                        role.system ? t.roles.viewLabel(role.name) : t.roles.editLabel(role.name)
                      }
                      onClick={() => {
                        onOpen(role);
                      }}
                    >
                      {role.system ? t.roles.view : t.roles.edit}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
