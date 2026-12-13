import { useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { useState, type SubmitEvent } from "react";
import { ApiError, NetworkError } from "../../api/client";
import type {
  AssignmentResponse,
  DocumentType,
  Permission,
  RoleResponse,
} from "../../api/generated/model";
import {
  getListRoleAssignmentsCommunitiesCommunityIdRoleAssignmentsGetQueryKey,
  getListRoleChangesCommunitiesCommunityIdRolesRoleIdChangesGetQueryKey,
  getListRolesCommunitiesCommunityIdRolesGetQueryKey,
  useAssignRoleCommunitiesCommunityIdRoleAssignmentsPost,
  useCreateRoleCommunitiesCommunityIdRolesPost,
  useEditRoleCommunitiesCommunityIdRolesRoleIdPatch,
  useEndRoleAssignmentCommunitiesCommunityIdRoleAssignmentsAssignmentIdEndPost,
  useListRoleAssignmentsCommunitiesCommunityIdRoleAssignmentsGet,
  useListRoleChangesCommunitiesCommunityIdRolesRoleIdChangesGet,
  useListRolesCommunitiesCommunityIdRolesGet,
  useRegisterStaffCommunitiesCommunityIdStaffPost,
} from "../../api/generated/residents/residents";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { StateShape } from "../../components/shapes";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import { PersonPicker, type PickedPerson } from "../people";
import "../communities/communities.css";
import "./roles.css";
import { PERMISSION_LABELS, PERMISSION_ORDER, texts, type Action } from "./texts";

const t = texts;
const DOCUMENT_TYPES: readonly DocumentType[] = ["CC", "CE", "TI", "PA", "PPT"];

type Feedback = {
  readonly ok: boolean;
  readonly message: string;
  readonly signIn?: boolean;
} | null;

function describe(error: unknown, action: Action): Feedback {
  const p = t.problems;
  if (error instanceof NetworkError) {
    return { ok: false, message: p.offline };
  }
  if (!(error instanceof ApiError)) {
    return { ok: false, message: p.unknown };
  }
  switch (error.status) {
    case 401:
      return { ok: false, message: p.sessionEnded, signIn: true };
    case 403:
      return { ok: false, message: p.forbidden[action] };
    case 404:
      return { ok: false, message: p.notFound[action] };
    case 409:
      return { ok: false, message: p.conflict[action] };
    case 422:
      return { ok: false, message: p.refused[action] };
    case 429:
      return { ok: false, message: p.tooMany };
    default:
      return { ok: false, message: p.unknown };
  }
}

function statusOf(error: unknown): number | null {
  return error instanceof ApiError ? error.status : null;
}

function FeedbackLine({ feedback }: { feedback: Feedback }) {
  if (feedback === null) {
    return null;
  }
  return feedback.ok ? (
    <output className="notice ok">
      <StateShape shape="ok" />
      <span>{feedback.message}</span>
    </output>
  ) : (
    <p className="notice warn" role="alert">
      <StateShape shape="warn" />
      <span>
        {feedback.message} {feedback.signIn === true && <Link to="/ingresar">{t.signIn}</Link>}
      </span>
    </p>
  );
}

const dayFormat = new Intl.DateTimeFormat("es-CO", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "America/Bogota",
});
const day = (iso: string) => dayFormat.format(new Date(iso));
/** An assignment's `valid_until` is the next local midnight: the last day is the one before. */
const lastDay = (iso: string) => day(new Date(new Date(iso).getTime() - 60_000).toISOString());

function labelsOf(permissions: readonly Permission[]): string {
  const sorted = PERMISSION_ORDER.filter((permission) => permissions.includes(permission));
  return sorted.length === 0 ? t.roles.nobody : sorted.map((p) => PERMISSION_LABELS[p]).join(", ");
}

/**
 * Roles and who holds them (screen 1.3, for `community.configure`). Creating, editing (with its
 * history) and assigning follow the backend's guards: nobody grants a permission they lack, and
 * the community always keeps an administrator. Its refusals are shown in Spanish, never the
 * backend's English text.
 */
export function RolesPage() {
  const { communityId } = useParams({ from: "/c/$communityId/roles" });
  const roles = useListRolesCommunitiesCommunityIdRolesGet(communityId);
  const assignments = useListRoleAssignmentsCommunitiesCommunityIdRoleAssignmentsGet(communityId);
  const heading = usePageHeading(t.title);

  return (
    <div className="units roles">
      <nav aria-label="Ruta" className="crumb">
        <Link to="/c/$communityId" params={{ communityId }}>
          {t.back}
        </Link>
      </nav>
      <header className="units-head">
        <h1 ref={heading} tabIndex={-1}>
          {t.title}
        </h1>
        <p>{t.intro}</p>
      </header>
      {roles.isPending || assignments.isPending ? (
        <SkeletonStatus label={t.loading} className="panel">
          <Skeleton width="40%" height="20px" />
          <Skeleton height="18px" />
          <Skeleton height="18px" />
        </SkeletonStatus>
      ) : roles.isError || assignments.isError ? (
        <LoadProblem
          error={roles.error ?? assignments.error}
          retry={() => {
            void roles.refetch();
            void assignments.refetch();
          }}
        />
      ) : (
        <>
          <div className="roles-grid">
            <RolesCard communityId={communityId} roles={roles.data} />
            <CreateCard communityId={communityId} />
          </div>
          <div className="roles-grid">
            <AssignmentsCard
              communityId={communityId}
              roles={roles.data}
              assignments={assignments.data}
            />
            <div className="roles-side">
              <AssignCard communityId={communityId} roles={roles.data} />
              <StaffCard communityId={communityId} />
            </div>
          </div>
        </>
      )}
    </div>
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

function PermissionBoxes({
  value,
  onChange,
  disabled,
}: {
  value: readonly Permission[];
  onChange: (next: Permission[]) => void;
  disabled: boolean;
}) {
  return (
    <fieldset className="perm" disabled={disabled}>
      <legend>{t.create.permissions}</legend>
      {PERMISSION_ORDER.map((permission) => (
        <label key={permission} className="rule-option">
          <input
            type="checkbox"
            checked={value.includes(permission)}
            onChange={(event) => {
              onChange(
                event.target.checked
                  ? PERMISSION_ORDER.filter((p) => p === permission || value.includes(p))
                  : value.filter((p) => p !== permission),
              );
            }}
          />
          {PERMISSION_LABELS[permission]}
        </label>
      ))}
    </fieldset>
  );
}

function RolesCard({
  communityId,
  roles,
}: {
  communityId: string;
  roles: readonly RoleResponse[];
}) {
  return (
    <section className="panel" aria-labelledby="roles-list">
      <div className="panel-head">
        <h2 id="roles-list">{t.roles.title}</h2>
        <span className="muted">{t.roles.count(roles.length)}</span>
      </div>
      <ul className="role-list">
        {roles.map((role) => (
          <RoleItem key={role.id} communityId={communityId} role={role} />
        ))}
      </ul>
    </section>
  );
}

function RoleItem({ communityId, role }: { communityId: string; role: RoleResponse }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<Permission[]>([]);
  const [showHistory, setShowHistory] = useState(false);
  const [feedback, setFeedback] = useState<Feedback>(null);
  const edit = useEditRoleCommunitiesCommunityIdRolesRoleIdPatch({
    mutation: {
      onSuccess: async () => {
        setFeedback({ ok: true, message: t.roles.saved });
        setEditing(false);
        await Promise.all([
          queryClient.invalidateQueries({
            queryKey: getListRolesCommunitiesCommunityIdRolesGetQueryKey(communityId),
          }),
          queryClient.invalidateQueries({
            queryKey: getListRoleChangesCommunitiesCommunityIdRolesRoleIdChangesGetQueryKey(
              communityId,
              role.id,
            ),
          }),
        ]);
      },
      onError: (error) => {
        setFeedback(describe(error, "edit"));
      },
    },
  });
  const changes = useListRoleChangesCommunitiesCommunityIdRolesRoleIdChangesGet(
    communityId,
    role.id,
    { query: { enabled: showHistory } },
  );

  return (
    <li className="role-item">
      <div className="role-top">
        <strong>{role.name}</strong>
        <span className={`pill ${role.system ? "info" : "ok"}`}>
          {role.system ? t.roles.system : t.roles.custom}
        </span>
      </div>
      {editing ? (
        <form
          className="add-form"
          onSubmit={(event: SubmitEvent<HTMLFormElement>) => {
            event.preventDefault();
            if (draft.length === 0) {
              setFeedback({ ok: false, message: t.roles.noPermission });
              return;
            }
            setFeedback(null);
            edit.mutate({ communityId, roleId: role.id, data: { permissions: draft } });
          }}
        >
          <PermissionBoxes value={draft} onChange={setDraft} disabled={edit.isPending} />
          <p className="muted">{t.roles.editHelp}</p>
          <div className="actions">
            <button type="submit" className="btn main small" disabled={edit.isPending}>
              {edit.isPending ? t.roles.saving : t.roles.save}
            </button>
            <button
              type="button"
              className="btn small"
              disabled={edit.isPending}
              onClick={() => {
                setEditing(false);
              }}
            >
              {t.roles.cancel}
            </button>
          </div>
        </form>
      ) : (
        <div className="chips">
          {PERMISSION_ORDER.filter((permission) => role.permissions.includes(permission)).map(
            (permission) => (
              <span key={permission} className="chip">
                {PERMISSION_LABELS[permission]}
              </span>
            ),
          )}
        </div>
      )}
      <div className="person-actions">
        {!role.system && !editing && (
          <button
            type="button"
            className="btn small"
            onClick={() => {
              setFeedback(null);
              setDraft([...role.permissions]);
              setEditing(true);
            }}
          >
            {t.roles.edit}
          </button>
        )}
        {role.system ? (
          <span className="muted">{t.roles.systemNote}</span>
        ) : (
          <button
            type="button"
            className="btn small"
            aria-expanded={showHistory}
            onClick={() => {
              setShowHistory(!showHistory);
            }}
          >
            {showHistory ? t.roles.hideHistory : t.roles.history}
          </button>
        )}
      </div>
      <FeedbackLine feedback={feedback} />
      {showHistory &&
        (changes.isPending ? (
          <SkeletonStatus label={t.roles.historyLoading}>
            <Skeleton height="18px" />
          </SkeletonStatus>
        ) : changes.isError ? (
          <p className="notice warn" role="alert">
            <StateShape shape="warn" />
            <span>{describe(changes.error, "history")?.message ?? t.roles.historyFailed}</span>
          </p>
        ) : changes.data.length === 0 ? (
          <p className="muted">{t.roles.historyEmpty}</p>
        ) : (
          <ul className="feed">
            {changes.data.map((change) => (
              <li key={change.id}>
                <time dateTime={change.changed_at}>{day(change.changed_at)}</time>
                <span>
                  {t.roles.changed(
                    change.changed_by_name ?? t.roles.someone,
                    labelsOf(change.previous_permissions),
                    labelsOf(change.new_permissions),
                  )}
                </span>
              </li>
            ))}
          </ul>
        ))}
    </li>
  );
}

function CreateCard({ communityId }: { communityId: string }) {
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [permissions, setPermissions] = useState<Permission[]>([]);
  const [feedback, setFeedback] = useState<Feedback>(null);
  const create = useCreateRoleCommunitiesCommunityIdRolesPost({
    mutation: {
      onSuccess: async (role) => {
        setFeedback({ ok: true, message: t.create.created(role.name) });
        setName("");
        setPermissions([]);
        await queryClient.invalidateQueries({
          queryKey: getListRolesCommunitiesCommunityIdRolesGetQueryKey(communityId),
        });
      },
      onError: (error) => {
        setFeedback(describe(error, "create"));
      },
    },
  });
  return (
    <section className="panel" aria-labelledby="role-create">
      <div className="panel-head">
        <h2 id="role-create">{t.create.title}</h2>
      </div>
      <form
        className="add-form"
        onSubmit={(event: SubmitEvent<HTMLFormElement>) => {
          event.preventDefault();
          if (create.isPending) {
            return;
          }
          if (name.trim() === "" || permissions.length === 0) {
            setFeedback({ ok: false, message: t.create.missing });
            return;
          }
          setFeedback(null);
          create.mutate({ communityId, data: { name: name.trim(), permissions } });
        }}
      >
        <label className="field">
          {t.create.name}
          <input
            value={name}
            maxLength={60}
            readOnly={create.isPending}
            onChange={(event) => {
              setName(event.target.value);
            }}
          />
          <span className="muted">{t.create.nameHelp}</span>
        </label>
        <PermissionBoxes
          value={permissions}
          onChange={setPermissions}
          disabled={create.isPending}
        />
        <div className="actions">
          <button type="submit" className="btn main" disabled={create.isPending}>
            {create.isPending ? t.create.submitting : t.create.submit}
          </button>
        </div>
        <FeedbackLine feedback={feedback} />
      </form>
    </section>
  );
}

function AssignmentsCard({
  communityId,
  roles,
  assignments,
}: {
  communityId: string;
  roles: readonly RoleResponse[];
  assignments: readonly AssignmentResponse[];
}) {
  const [ended, setEnded] = useState(false);
  return (
    <section className="panel" aria-labelledby="role-assignments">
      <div className="panel-head">
        <h2 id="role-assignments">{t.assignments.title}</h2>
        <span className="muted">{t.assignments.count(assignments.length)}</span>
      </div>
      {/* Here, not in the row: an ended assignment leaves the list and takes its row's message. */}
      {ended && <FeedbackLine feedback={{ ok: true, message: t.assignments.ended }} />}
      {assignments.length === 0 ? (
        <p className="muted">{t.assignments.empty}</p>
      ) : (
        // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- a scrollable area must be reachable by keyboard (WCAG 2.1.1)
        <section className="table-wrap" aria-label={t.assignments.caption} tabIndex={0}>
          <table>
            <caption className="sr-only">{t.assignments.caption}</caption>
            <thead>
              <tr>
                <th scope="col">{t.assignments.person}</th>
                <th scope="col">{t.assignments.role}</th>
                <th scope="col">{t.assignments.since}</th>
                <th scope="col">{t.assignments.until}</th>
                <th scope="col">{t.assignments.by}</th>
                <th scope="col">{t.assignments.actions}</th>
              </tr>
            </thead>
            <tbody>
              {assignments.map((assignment) => (
                <AssignmentRow
                  onEnded={() => {
                    setEnded(true);
                  }}
                  key={assignment.id}
                  communityId={communityId}
                  assignment={assignment}
                  roleName={roles.find((role) => role.id === assignment.role_id)?.name ?? "—"}
                />
              ))}
            </tbody>
          </table>
        </section>
      )}
      <p className="notice info">
        <StateShape shape="info" />
        <span>{t.assignments.note}</span>
      </p>
    </section>
  );
}

function AssignmentRow({
  communityId,
  assignment,
  roleName,
  onEnded,
}: {
  communityId: string;
  assignment: AssignmentResponse;
  roleName: string;
  onEnded: () => void;
}) {
  const queryClient = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const [feedback, setFeedback] = useState<Feedback>(null);
  const end = useEndRoleAssignmentCommunitiesCommunityIdRoleAssignmentsAssignmentIdEndPost({
    mutation: {
      onSuccess: async () => {
        setConfirming(false);
        onEnded();
        await queryClient.invalidateQueries({
          queryKey:
            getListRoleAssignmentsCommunitiesCommunityIdRoleAssignmentsGetQueryKey(communityId),
        });
      },
      onError: async (error) => {
        setConfirming(false);
        setFeedback(describe(error, "end"));
        await queryClient.invalidateQueries({
          queryKey:
            getListRoleAssignmentsCommunitiesCommunityIdRoleAssignmentsGetQueryKey(communityId),
        });
      },
    },
  });
  return (
    <tr>
      <td>
        <strong>{assignment.person_full_name}</strong>
      </td>
      <td>{roleName}</td>
      <td>{day(assignment.valid_from)}</td>
      <td>
        {assignment.valid_until === null ? t.assignments.noEnd : lastDay(assignment.valid_until)}
      </td>
      <td>{assignment.granted_by_name ?? t.assignments.platform}</td>
      <td>
        {confirming ? (
          <span className="confirm">
            <button
              type="button"
              className="btn small main"
              disabled={end.isPending}
              onClick={() => {
                end.mutate({ communityId, assignmentId: assignment.id });
              }}
            >
              {t.assignments.confirmEnd}
            </button>
            <button
              type="button"
              className="btn small"
              disabled={end.isPending}
              onClick={() => {
                setConfirming(false);
              }}
            >
              {t.assignments.cancel}
            </button>
          </span>
        ) : (
          <button
            type="button"
            className="btn small"
            aria-label={`${t.assignments.end}: ${assignment.person_full_name}, ${roleName}`}
            onClick={() => {
              setFeedback(null);
              setConfirming(true);
            }}
          >
            {t.assignments.end}
          </button>
        )}
        <FeedbackLine feedback={feedback} />
      </td>
    </tr>
  );
}

function AssignCard({
  communityId,
  roles,
}: {
  communityId: string;
  roles: readonly RoleResponse[];
}) {
  const queryClient = useQueryClient();
  const [person, setPerson] = useState<PickedPerson | null>(null);
  const [roleId, setRoleId] = useState("");
  const [until, setUntil] = useState("");
  const [feedback, setFeedback] = useState<Feedback>(null);
  const assign = useAssignRoleCommunitiesCommunityIdRoleAssignmentsPost({
    mutation: {
      onSuccess: async (answer) => {
        setFeedback({
          ok: true,
          message: t.assign.done(
            answer.person_full_name,
            roles.find((role) => role.id === answer.role_id)?.name ?? "",
          ),
        });
        setPerson(null);
        setRoleId("");
        setUntil("");
        await queryClient.invalidateQueries({
          queryKey:
            getListRoleAssignmentsCommunitiesCommunityIdRoleAssignmentsGetQueryKey(communityId),
        });
      },
      onError: (error) => {
        setFeedback(describe(error, "assign"));
      },
    },
  });
  const chosen = person;
  return (
    <section className="panel" aria-labelledby="role-assign">
      <div className="panel-head">
        <h2 id="role-assign">{t.assign.title}</h2>
      </div>
      <form
        className="add-form"
        onSubmit={(event: SubmitEvent<HTMLFormElement>) => {
          event.preventDefault();
          if (assign.isPending) {
            return;
          }
          if (chosen === null || roleId === "") {
            setFeedback({ ok: false, message: t.assign.missing });
            return;
          }
          setFeedback(null);
          assign.mutate({
            communityId,
            data: { person_id: chosen.id, role_id: roleId, until: until === "" ? null : until },
          });
        }}
      >
        <PersonPicker communityId={communityId} value={person} onChange={setPerson} withAccount />
        <label className="field">
          {t.assign.role}
          <select
            value={roleId}
            onChange={(event) => {
              setRoleId(event.target.value);
            }}
          >
            <option value="">{t.assign.roleChoose}</option>
            {roles.map((role) => (
              <option key={role.id} value={role.id}>
                {role.name}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          {t.assign.until}
          <input
            type="date"
            value={until}
            onChange={(event) => {
              setUntil(event.target.value);
            }}
          />
          <span className="muted">{t.assign.untilHelp}</span>
        </label>
        <div className="actions">
          <button type="submit" className="btn main" disabled={assign.isPending}>
            {assign.isPending ? t.assign.submitting : t.assign.submit}
          </button>
        </div>
        <FeedbackLine feedback={feedback} />
      </form>
    </section>
  );
}

function StaffCard({ communityId }: { communityId: string }) {
  const [fullName, setFullName] = useState("");
  const [documentType, setDocumentType] = useState<DocumentType>("CC");
  const [documentNumber, setDocumentNumber] = useState("");
  const [email, setEmail] = useState("");
  const [feedback, setFeedback] = useState<Feedback>(null);
  const staff = useRegisterStaffCommunitiesCommunityIdStaffPost({
    mutation: {
      onSuccess: (_answer, variables) => {
        setFeedback({ ok: true, message: t.staff.done(variables.data.full_name) });
        setFullName("");
        setDocumentNumber("");
        setEmail("");
      },
      onError: (error) => {
        setFeedback(describe(error, "staff"));
      },
    },
  });
  return (
    <section className="panel" aria-labelledby="role-staff">
      <div className="panel-head">
        <h2 id="role-staff">{t.staff.title}</h2>
      </div>
      <p className="muted">{t.staff.intro}</p>
      <form
        className="add-form"
        onSubmit={(event: SubmitEvent<HTMLFormElement>) => {
          event.preventDefault();
          if (staff.isPending) {
            return;
          }
          if (fullName.trim() === "" || documentNumber.trim() === "" || email.trim() === "") {
            setFeedback({ ok: false, message: t.staff.missing });
            return;
          }
          setFeedback(null);
          staff.mutate({
            communityId,
            data: {
              full_name: fullName.trim(),
              document_type: documentType,
              document_number: documentNumber.trim(),
              email: email.trim(),
            },
          });
        }}
      >
        <label className="field">
          {t.staff.fullName}
          <input
            value={fullName}
            maxLength={200}
            readOnly={staff.isPending}
            onChange={(event) => {
              setFullName(event.target.value);
            }}
          />
        </label>
        <label className="field">
          {t.staff.documentType}
          <select
            value={documentType}
            onChange={(event) => {
              const chosen = DOCUMENT_TYPES.find((type) => type === event.target.value);
              if (chosen !== undefined) {
                setDocumentType(chosen);
              }
            }}
          >
            {DOCUMENT_TYPES.map((type) => (
              <option key={type} value={type}>
                {t.documentTypes[type]}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          {t.staff.documentNumber}
          <input
            value={documentNumber}
            maxLength={30}
            readOnly={staff.isPending}
            onChange={(event) => {
              setDocumentNumber(event.target.value);
            }}
          />
        </label>
        <label className="field">
          {t.staff.email}
          <input
            type="email"
            value={email}
            maxLength={254}
            readOnly={staff.isPending}
            onChange={(event) => {
              setEmail(event.target.value);
            }}
          />
        </label>
        <div className="actions">
          <button type="submit" className="btn main" disabled={staff.isPending}>
            {staff.isPending ? t.staff.submitting : t.staff.submit}
          </button>
        </div>
        <FeedbackLine feedback={feedback} />
      </form>
    </section>
  );
}
