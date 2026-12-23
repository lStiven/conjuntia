import type { DocumentType, PersonData } from "../../api/generated/model";

/** A new person as the form holds it, before it is the API's. */
export interface PersonDraft {
  readonly minor: boolean;
  readonly fullName: string;
  readonly documentType: DocumentType;
  readonly documentNumber: string;
  readonly email: string;
}

export const EMPTY_PERSON: PersonDraft = {
  minor: false,
  fullName: "",
  documentType: "CC",
  documentNumber: "",
  email: "",
};

export type PersonError = "name" | "document" | "email";

/** What is missing. An adult needs a document and an address; a minor, neither. */
export function personErrors(draft: PersonDraft): PersonError[] {
  const errors: PersonError[] = [];
  if (draft.fullName.trim() === "") {
    errors.push("name");
  }
  if (!draft.minor && draft.documentNumber.trim() === "") {
    errors.push("document");
  }
  if (!draft.minor && !/^\S+@\S+\.\S+$/.test(draft.email.trim())) {
    errors.push("email");
  }
  return errors;
}

/** The person to send: nothing typed for an adult travels with a minor. */
export function personDataOf(draft: PersonDraft): PersonData {
  const full_name = draft.fullName.trim();
  return draft.minor
    ? { full_name, is_minor: true }
    : {
        full_name,
        is_minor: false,
        document_type: draft.documentType,
        document_number: draft.documentNumber.trim(),
        email: draft.email.trim(),
      };
}
