import type { RowErrorResponse } from "../../api/generated/model";
import type { CsvColumn, CsvRow, RowProblem } from "./csv";

/** Why a file that was sent was not applied, in words. */
export interface FileProblem {
  readonly message: string;
  /** The rows the backend refused, when the whole file was rejected. */
  readonly rows: readonly RowErrorResponse[];
  readonly truncated: boolean;
  /** The session is over: the way forward is to sign in, not to retry. */
  readonly signInInstead: boolean;
}

/** What a file would do, told before it is sent. */
export interface CsvReview {
  /** The rows the backend would refuse. With any of these the rest is not shown. */
  readonly problems: readonly RowProblem[];
  /** How many things the file changes ("42 pendientes para registrar"). */
  readonly title: string;
  /** What each row does; the card shows the first ones. */
  readonly rows: readonly {
    readonly line: number;
    readonly name: string;
    readonly detail: string;
  }[];
  readonly note: string | null;
  readonly warning: string | null;
  /** The button that sends it ("Registrar 42 pendientes"), or null when nothing would change. */
  readonly action: string | null;
}

/** One of the things a card does with a file. */
export interface CsvTask {
  readonly id: string;
  /** Its name in the choice ("Registrar"). */
  readonly label: string;
  readonly help: string;
  readonly columns: readonly CsvColumn[];
  readonly template: {
    readonly label: string;
    readonly fileName: string;
    /** Its rows as a spreadsheet in Spanish writes them. */
    readonly rows: readonly (readonly string[])[];
  };
  readonly review: (rows: readonly CsvRow[]) => CsvReview;
  /** What is said beside the errors found here: "No se registró nada." */
  readonly nothingDone: string;
  readonly send: (file: File) => void;
  readonly pending: boolean;
  readonly problem: FileProblem | null;
  /** What the backend did, given the rows sent; null until it answers. */
  readonly done:
    ((rows: readonly CsvRow[]) => { readonly title: string; readonly detail: string }) | null;
  /** Forgets the last answer. */
  readonly reset: () => void;
}
