import { useMutation } from "@tanstack/react-query";
import { useEffect, useId, useRef } from "react";
import { eraseVisitorCommunitiesCommunityIdVisitorsVisitorIdErasePost } from "../../api/generated/gatehouse/gatehouse";
import type { StaffMovementResponse } from "../../api/generated/model";
import { DOCUMENT_LIMIT, DocumentLookup, MovementRows } from "./Movements";
import { Done, Notice, ProblemNotice } from "./parts";
import { eraseProblem } from "./problem";
import { texts } from "./texts";

const t = texts.erase;

/**
 * Screen 3.5 (mockup "MC · 11"): a visitor, or the resident who invited them, asks the
 * administration to erase their data. The visitor is found by the document they give.
 */
export function VisitorErasure({ communityId }: { communityId: string }) {
  const id = useId();
  return (
    <section className="panel gate-card" aria-labelledby={id}>
      <h2 id={id}>{t.title}</h2>
      <p className="muted">{t.lead}</p>
      <DocumentLookup communityId={communityId} note={texts.movements.documentNote}>
        {(movements, clear) => (
          <Found communityId={communityId} movements={movements} onCancel={clear} />
        )}
      </DocumentLookup>
    </section>
  );
}

function Found({
  communityId,
  movements,
  onCancel,
}: {
  communityId: string;
  movements: readonly StaffMovementResponse[];
  onCancel: () => void;
}) {
  // Each visit keeps its own copy of the data, so one document can name several visitors.
  const visitors = [...new Set(movements.flatMap(({ visitor_ref: visitor }) => visitor ?? []))];
  const erasure = useMutation({
    // One after the other; erasing again changes nothing, so a retry starts over.
    mutationFn: async () => {
      for (const visitor of visitors) {
        // oxlint-disable-next-line no-await-in-loop -- a failure must stop the rest and be told
        await eraseVisitorCommunitiesCommunityIdVisitorsVisitorIdErasePost(communityId, visitor);
      }
    },
  });
  const told = useRef<HTMLOutputElement>(null);
  useEffect(() => {
    if (erasure.isSuccess) {
      told.current?.focus();
    }
  }, [erasure.isSuccess]);

  if (erasure.isSuccess) {
    return (
      <>
        <Done ref={told}>{t.done}</Done>
        {movements.length >= DOCUMENT_LIMIT && <Notice shape="warn">{t.older}</Notice>}
      </>
    );
  }
  return (
    <>
      <MovementRows communityId={communityId} movements={movements} everywhere />
      {visitors.length === 0 ? (
        <Notice shape="info">{t.nothing}</Notice>
      ) : (
        <div className="notice bad erase-confirm">
          <p>
            <strong>{t.what}</strong> {t.consequences}
          </p>
          {erasure.error !== null && <ProblemNotice problem={eraseProblem(erasure.error)} />}
          <div className="gate-actions">
            <button
              type="button"
              className="btn danger"
              disabled={erasure.isPending}
              onClick={() => erasure.mutate()}
            >
              {erasure.isPending ? t.erasing : t.erase}
            </button>
            <button type="button" className="btn" disabled={erasure.isPending} onClick={onCancel}>
              {texts.register.cancel}
            </button>
          </div>
        </div>
      )}
    </>
  );
}
