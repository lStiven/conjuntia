/**
 * The shapes of a preview screen. A preview is presentation only: example data drawn from the
 * sketch "MC · 1 Boceto · Panel interno" (not an approved mockup), never an API type and never sent anywhere.
 * When a section's real screen lands, its preview is deleted, not adapted.
 */

export type Tone = "ok" | "warn" | "bad" | "info";

export interface Pill {
  readonly tone: Tone;
  readonly text: string;
}

/** How wide a card is on the 12-column grid of a wide screen; narrow screens stack them. */
export type Span = "full" | "wide" | "narrow" | "third" | "two-thirds";

interface CardBase {
  readonly title: string;
  readonly span: Span;
  /** A short line at the head's end ("Valores de ejemplo"). */
  readonly aside?: string;
  readonly note?: string;
}

export interface Row {
  readonly title: string;
  readonly sub?: string;
  readonly pill?: Pill;
  /** The label of a button that does nothing in a preview. */
  readonly action?: string;
}

export type Cell = string | Pill;

export interface FeedItem {
  readonly time: string;
  readonly who?: string;
  readonly text: string;
  readonly pill?: Pill;
  readonly sub?: string;
}

export interface EventItem {
  readonly day: string;
  readonly month: string;
  readonly title: string;
  readonly sub: string;
  readonly pill?: Pill;
}

export interface TodoItem {
  readonly count: number;
  readonly title: string;
  readonly sub: string;
  readonly pill: Pill;
  readonly action: string;
}

export interface Person {
  readonly initials: string;
  readonly name: string;
  readonly role: string;
  readonly pill: Pill;
}

export interface Field {
  readonly label: string;
  readonly value: string;
  readonly multiline?: boolean;
}

export type PreviewCard =
  | (CardBase & { readonly kind: "rows"; readonly rows: readonly Row[] })
  | (CardBase & {
      readonly kind: "table";
      readonly caption: string;
      readonly columns: readonly { readonly label: string; readonly numeric?: boolean }[];
      readonly rows: readonly (readonly Cell[])[];
    })
  | (CardBase & {
      readonly kind: "facts";
      readonly facts: readonly { readonly term: string; readonly value: string }[];
    })
  | (CardBase & {
      readonly kind: "stat";
      readonly figure: string;
      readonly unit?: string;
      readonly sub: string;
      /** The share of a bar, as a CSS percentage ("96.42%"). */
      readonly meter?: string;
      readonly split?: { readonly good: number; readonly owed: number };
      readonly keys?: readonly string[];
      readonly callout?: {
        readonly tone: "ok" | "warn";
        readonly strong: string;
        readonly text: string;
      };
    })
  | (CardBase & { readonly kind: "feed"; readonly items: readonly FeedItem[] })
  | (CardBase & { readonly kind: "events"; readonly items: readonly EventItem[] })
  | (CardBase & { readonly kind: "todo"; readonly items: readonly TodoItem[] })
  | (CardBase & {
      readonly kind: "people";
      readonly groups: readonly {
        readonly title: string;
        readonly note: string;
        readonly people: readonly Person[];
      }[];
    })
  | (CardBase & {
      readonly kind: "form";
      readonly fields: readonly Field[];
      readonly submit: string;
    })
  | (CardBase & {
      readonly kind: "today";
      readonly items: readonly {
        readonly title: string;
        readonly sub: string;
        readonly action?: string;
      }[];
    });

export interface PreviewScreenData {
  readonly title: string;
  readonly intro: string;
  /** When the real screen comes ("Llega con el hito M13."). */
  readonly when: string;
  /** Buttons at the head that do nothing in a preview. */
  readonly actions?: readonly string[];
  readonly cards: readonly PreviewCard[];
}
