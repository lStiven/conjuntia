import { Skeleton } from "../skeleton/Skeleton";
import "./csv-card.css";

/** The card before the screen knows the units its files are checked against. */
export function CsvCardSkeleton({ title }: { title: string }) {
  return (
    <section className="panel csv-card" aria-hidden="true">
      <div className="panel-head">
        <h2>{title}</h2>
      </div>
      <Skeleton height="52px" />
      <Skeleton height="44px" />
      <Skeleton height="44px" />
      <div className="csv-waiting">
        <Skeleton height="100%" />
      </div>
    </section>
  );
}
