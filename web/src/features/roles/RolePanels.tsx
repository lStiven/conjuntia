import { useQueryClient } from "@tanstack/react-query";
import { useState, type SubmitEvent } from "react";
import type { DocumentType, Permission, RoleResponse } from "../../api/generated/model";
import {
  getListRoleAssignmentsCommunitiesCommunityIdRoleAssignmentsGetQueryKey,
  getListRoleChangesCommunitiesCommunityIdRolesRoleIdChangesGetQueryKey,
  getListRolesCommunitiesCommunityIdRolesGetQueryKey,
  useAssignRoleCommunitiesCommunityIdRoleAssignmentsPost,
  useCreateRoleCommunitiesCommunityIdRolesPost,
  useEditRoleCommunitiesCommunityIdRolesRoleIdPatch,
  useListRoleChangesCommunitiesCommunityIdRolesRoleIdChangesGet,
  useRegisterStaffCommunitiesCommunityIdStaffPost,
} from "../../api/generated/residents/residents";
import { SidePanel } from "../../components/side-panel/SidePanel";
import { StateShape } from "../../components/shapes";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import { PersonPicker, type PickedPerson } from "../people";
import { FeedbackLine, day, describe, type Feedback } from "./feedback";
import { PERMISSION_LABELS, PERMISSION_ORDER, texts } from "./texts";

const t = texts;
const DOCUMENT_TYPES: readonly DocumentType[] = ["CC", "CE", "TI", "PA", "PPT"];
const FORM_ID = "roles-panel-form";

/** Which form the floating card holds. */
export type PanelKind =
  | { readonly kind: "assign" }
  | { readonly kind: "staff" }
  | { readonly kind: "create" }
  | { readonly kind: "role"; readonly roleId: string };

/** What the screen does once a form succeeds: say it, and show where the result is. */
export interface Done {
  readonly message: string;
  readonly tab: "people" | "roles";
  /** The id of the row that just arrived, so it can settle in. */
  readonly freshId?: string;
}

interface PanelProps {
  readonly communityId: string;
  readonly roles: readonly RoleResponse[];
  readonly panel: PanelKind;
  readonly onSwitch: (panel: PanelKind) => void;
  readonly onClose: () => void;
  readonly onDone: (done: Done) => void;
}

/**
 * The floating card of the roles screen (design roadmap 2.5): one card for the four forms, so the
 * screen keeps only what matters. It stays mounted while one form leads to another (assign to
 * "register staff"), so the focus returns to the button that opened it.
 */
export function RolePanel({ communityId, roles, panel, onSwitch, onClose, onDone }: PanelProps) {
  const [pending, setPending] = useState(false);
  const role = panel.kind === "role" ? roles.find((r) => r.id === panel.roleId) : undefined;
  const readOnly = role?.system === true;
  const title =
    panel.kind === "assign"
      ? t.panel.assignTitle
      : panel.kind === "staff"
        ? t.panel.staffTitle
        : panel.kind === "create"
          ? t.panel.createTitle
          : (role?.name ?? "");
  const submit =
    panel.kind === "assign"
      ? t.assign.submit
      : panel.kind === "staff"
        ? t.staff.submit
        : panel.kind === "create"
          ? t.create.submit
          : t.edit.save;
  const busy = {
    assign: t.assign.submitting,
    staff: t.staff.submitting,
    create: t.create.submitting,
    role: t.edit.saving,
  }[panel.kind];

  return (
    <SidePanel
      title={title}
      onClose={onClose}
      closeLabel={t.close}
      footer={
        readOnly ? (
          <button type="button" className="btn main" onClick={onClose}>
            {t.close}
          </button>
        ) : (
          <>
            <button type="button" className="btn" disabled={pending} onClick={onClose}>
              {t.cancel}
            </button>
            <button type="submit" form={FORM_ID} className="btn main" disabled={pending}>
              {pending ? busy : submit}
            </button>
          </>
        )
      }
    >
      {panel.kind === "assign" && (
        <AssignForm
          communityId={communityId}
          roles={roles}
          onPending={setPending}
          onDone={onDone}
          onStaff={() => {
            onSwitch({ kind: "staff" });
          }}
        />
      )}
      {panel.kind === "staff" && (
        <StaffForm communityId={communityId} onPending={setPending} onDone={onDone} />
      )}
      {panel.kind === "create" && (
        <CreateForm communityId={communityId} onPending={setPending} onDone={onDone} />
      )}
      {panel.kind === "role" && role !== undefined && (
        <RoleForm
          key={role.id}
          communityId={communityId}
          role={role}
          onPending={setPending}
          onDone={onDone}
        />
      )}
    </SidePanel>
  );
}

interface FormProps {
  readonly communityId: string;
  readonly onPending: (pending: boolean) => void;
  readonly onDone: (done: Done) => void;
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
    <fieldset className="choice" disabled={disabled}>
      <legend>{t.create.permissions}</legend>
      {PERMISSION_ORDER.map((permission) => (
        <label key={permission}>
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

function AssignForm({
  communityId,
  roles,
  onPending,
  onDone,
  onStaff,
}: FormProps & { roles: readonly RoleResponse[]; onStaff: () => void }) {
  const queryClient = useQueryClient();
  const [person, setPerson] = useState<PickedPerson | null>(null);
  const [roleId, setRoleId] = useState("");
  const [until, setUntil] = useState("");
  const [feedback, setFeedback] = useState<Feedback>(null);
  const assign = useAssignRoleCommunitiesCommunityIdRoleAssignmentsPost({
    mutation: {
      onMutate: () => {
        onPending(true);
      },
      onSettled: () => {
        onPending(false);
      },
      onSuccess: async (answer) => {
        await queryClient.invalidateQueries({
          queryKey:
            getListRoleAssignmentsCommunitiesCommunityIdRoleAssignmentsGetQueryKey(communityId),
        });
        onDone({
          message: t.assign.done(
            answer.person_full_name,
            roles.find((role) => role.id === answer.role_id)?.name ?? "",
          ),
          tab: "people",
          freshId: answer.id,
        });
      },
      onError: (error) => {
        setFeedback(describe(error, "assign"));
      },
    },
  });
  return (
    <form
      id={FORM_ID}
      className="panel-form"
      onSubmit={(event: SubmitEvent<HTMLFormElement>) => {
        event.preventDefault();
        if (assign.isPending) {
          return;
        }
        if (person === null || roleId === "") {
          setFeedback({ ok: false, message: t.assign.missing });
          return;
        }
        setFeedback(null);
        assign.mutate({
          communityId,
          data: { person_id: person.id, role_id: roleId, until: until === "" ? null : until },
        });
      }}
    >
      <FeedbackLine feedback={feedback} />
      <PersonPicker communityId={communityId} value={person} onChange={setPerson} withAccount />
      <button type="button" className="link-btn" onClick={onStaff}>
        {t.assign.notListed}
      </button>
      <fieldset className="choice">
        <legend>{t.assign.role}</legend>
        {roles.map((role) => (
          <label key={role.id}>
            <input
              type="radio"
              name="role"
              value={role.id}
              checked={roleId === role.id}
              onChange={() => {
                setRoleId(role.id);
              }}
            />
            {role.name}
          </label>
        ))}
      </fieldset>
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
    </form>
  );
}

function StaffForm({ communityId, onPending, onDone }: FormProps) {
  const [fullName, setFullName] = useState("");
  const [documentType, setDocumentType] = useState<DocumentType>("CC");
  const [documentNumber, setDocumentNumber] = useState("");
  const [email, setEmail] = useState("");
  const [feedback, setFeedback] = useState<Feedback>(null);
  const staff = useRegisterStaffCommunitiesCommunityIdStaffPost({
    mutation: {
      onMutate: () => {
        onPending(true);
      },
      onSettled: () => {
        onPending(false);
      },
      onSuccess: (_answer, variables) => {
        onDone({ message: t.staff.done(variables.data.full_name), tab: "people" });
      },
      onError: (error) => {
        setFeedback(describe(error, "staff"));
      },
    },
  });
  return (
    <form
      id={FORM_ID}
      className="panel-form"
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
      <p className="muted">{t.staff.intro}</p>
      <FeedbackLine feedback={feedback} />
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
    </form>
  );
}

function CreateForm({ communityId, onPending, onDone }: FormProps) {
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [permissions, setPermissions] = useState<Permission[]>([]);
  const [feedback, setFeedback] = useState<Feedback>(null);
  const create = useCreateRoleCommunitiesCommunityIdRolesPost({
    mutation: {
      onMutate: () => {
        onPending(true);
      },
      onSettled: () => {
        onPending(false);
      },
      onSuccess: async (role) => {
        await queryClient.invalidateQueries({
          queryKey: getListRolesCommunitiesCommunityIdRolesGetQueryKey(communityId),
        });
        onDone({ message: t.roles.created(role.name), tab: "roles", freshId: role.id });
      },
      onError: (error) => {
        setFeedback(describe(error, "create"));
      },
    },
  });
  return (
    <form
      id={FORM_ID}
      className="panel-form"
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
      <FeedbackLine feedback={feedback} />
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
      <PermissionBoxes value={permissions} onChange={setPermissions} disabled={create.isPending} />
    </form>
  );
}

function RoleForm({ communityId, role, onPending, onDone }: FormProps & { role: RoleResponse }) {
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState<Permission[]>([...role.permissions]);
  const [feedback, setFeedback] = useState<Feedback>(null);
  const edit = useEditRoleCommunitiesCommunityIdRolesRoleIdPatch({
    mutation: {
      onMutate: () => {
        onPending(true);
      },
      onSettled: () => {
        onPending(false);
      },
      onSuccess: async () => {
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
        onDone({ message: t.roles.saved, tab: "roles", freshId: role.id });
      },
      onError: (error) => {
        setFeedback(describe(error, "edit"));
      },
    },
  });
  const changes = useListRoleChangesCommunitiesCommunityIdRolesRoleIdChangesGet(
    communityId,
    role.id,
    { query: { enabled: !role.system } },
  );

  return (
    <form
      id={FORM_ID}
      className="panel-form"
      onSubmit={(event: SubmitEvent<HTMLFormElement>) => {
        event.preventDefault();
        if (role.system || edit.isPending) {
          return;
        }
        if (draft.length === 0) {
          setFeedback({ ok: false, message: t.edit.noPermission });
          return;
        }
        setFeedback(null);
        edit.mutate({ communityId, roleId: role.id, data: { permissions: draft } });
      }}
    >
      <p className="muted">{role.system ? t.edit.systemNote : t.edit.help}</p>
      <FeedbackLine feedback={feedback} />
      {role.system ? (
        <div className="field">
          <span className="lbl">{t.create.permissions}</span>
          <ul className="plist">
            {PERMISSION_ORDER.filter((permission) => role.permissions.includes(permission)).map(
              (permission) => (
                <li key={permission}>{PERMISSION_LABELS[permission]}</li>
              ),
            )}
          </ul>
        </div>
      ) : (
        <>
          <PermissionBoxes value={draft} onChange={setDraft} disabled={edit.isPending} />
          <section className="hist" aria-labelledby="role-history">
            <strong id="role-history">{t.edit.history}</strong>
            {changes.isPending ? (
              <SkeletonStatus label={t.edit.historyLoading}>
                <Skeleton className="skeleton-line" width="70%" />
              </SkeletonStatus>
            ) : changes.isError ? (
              <p className="notice warn" role="alert">
                <StateShape shape="warn" />
                <span>{describe(changes.error, "history")?.message ?? t.edit.historyFailed}</span>
              </p>
            ) : changes.data.length === 0 ? (
              <span className="muted">{t.edit.historyEmpty}</span>
            ) : (
              <ul className="feed">
                {changes.data.map((change) => (
                  <li key={change.id}>
                    <time dateTime={change.changed_at}>{day(change.changed_at)}</time>
                    <span>
                      {t.edit.changed(
                        change.changed_by_name ?? t.roles.someone,
                        labelsOf(change.previous_permissions),
                        labelsOf(change.new_permissions),
                      )}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </form>
  );
}

function labelsOf(permissions: readonly Permission[]): string {
  const sorted = PERMISSION_ORDER.filter((permission) => permissions.includes(permission));
  return sorted.length === 0 ? t.roles.nobody : sorted.map((p) => PERMISSION_LABELS[p]).join(", ");
}
