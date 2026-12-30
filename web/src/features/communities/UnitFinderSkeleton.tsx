import { Skeleton } from "../../components/skeleton/Skeleton";
import "./unit-search.css";

/** As many tiles as a full page on a desktop; the grid cuts them to the rows a phone shows. */
const TILES = Array.from({ length: 24 }, (_, index) => index);
const TOWERS = ["66px", "80px", "82px"];

/** The field to look for a unit, before the units arrive. */
export function FinderSkeleton() {
  return <Skeleton height="48px" />;
}

/** The units of the Unidades screen before they arrive: field, towers, a page and its buttons. */
export function BrowserSkeleton() {
  return (
    <div className="unit-browser">
      <FinderSkeleton />
      <div className="tower-row">
        {TOWERS.map((width) => (
          <Skeleton key={width} width={width} height="44px" />
        ))}
      </div>
      <div className="unit-tiles paged waiting">
        {TILES.map((tile) => (
          <Skeleton key={tile} height="48px" />
        ))}
      </div>
      <Skeleton height="44px" />
    </div>
  );
}
