import type { ReactNode } from "react";
import { useAppearance } from "../appearance/appearance";
import { MOMENTS, skyProgress } from "../appearance/hour";
import { NARROW, useMediaQuery } from "../panel-frame/useMediaQuery";
import flow from "./flow.svg";
import hills from "./hills.svg";
import { OUTLINES } from "./outlines";
import "./landscape.css";

/**
 * One moving drawing. It is an `svg` of its own, so the browser paints it once and then only moves
 * it: moved inside a larger `svg`, the whole landscape would be painted again on every frame.
 */
function Moving({ of, file, className }: { of: string; file: string; className: string }) {
  return (
    <svg className={className} viewBox="0 0 1440 900">
      <use href={`${file}#${of}`} />
    </svg>
  );
}

const drawn = (id: string, className?: string) => (
  <use href={`${hills}#${id}`} className={className} />
);

function Hill({ index, children }: { index: 0 | 1 | 2; children?: ReactNode }) {
  const nth = index.toString();
  return (
    <>
      <svg className="land" viewBox="0 0 1440 900" preserveAspectRatio="xMaxYMax slice">
        <clipPath id={`hill-${nth}`} clipPathUnits="objectBoundingBox">
          <path d={OUTLINES[index]} transform="scale(0.000694444 0.001111111)" />
        </clipPath>
        {children}
        <path d={OUTLINES[index]} className={`hill-${nth}`} />
      </svg>
      <div className="canvas" style={{ clipPath: `url(#hill-${nth})` }}>
        <Moving
          of={`strokes-${(index + 1).toString()}`}
          file={hills}
          className={`strokes strokes-${nth}`}
        />
      </div>
    </>
  );
}

/** The sky, the sun or moon, three hills with their moving strokes and the lit buildings. */
function Hills({ minute }: { minute: number }) {
  const progress = skyProgress(minute);
  const sun = {
    "--sun-x": `${(66 + 26 * progress).toFixed(1)}cqw`,
    "--sun-y": `${(40 - 23 * Math.sin(Math.PI * progress)).toFixed(1)}cqh`,
  };
  return (
    <>
      <svg className="land stars" viewBox="0 0 1440 900" preserveAspectRatio="xMaxYMax slice">
        {drawn("stars")}
      </svg>
      <div className="sun" style={sun}>
        <div className="halo">
          {(["halo-1", "halo-2"] as const).map((ring) => (
            <svg key={ring} className={`ring ${ring}`} viewBox="0 0 1400 1400">
              {drawn(ring)}
            </svg>
          ))}
        </div>
      </div>
      <div className="hills">
        <Hill index={0} />
        <Hill index={1} />
        <Hill index={2}>
          <g transform="translate(40 -212)">
            {drawn("walls", "hill-2")}
            {drawn("panes", "panes")}
            {drawn("lit-early", "lit early")}
            {drawn("lit-late", "lit")}
          </g>
        </Hill>
      </div>
    </>
  );
}

/** A phone's landscape: two families of lines, drawn differently at each moment of the day. */
function Flow() {
  return MOMENTS.map((moment) => (
    <div key={moment} className={`flow flow-${moment}`}>
      <div className="canvas">
        <Moving of={`${moment}-1`} file={flow} className="line" />
        <Moving of={`${moment}-2`} file={flow} className="line second" />
      </div>
    </div>
  ));
}

/**
 * The landscape behind the starts, the sign-in and the public page (visual identity approved
 * 2026-12-28). It is decoration: hidden from assistive technology and still under reduced motion
 * or once paused. A page that shows it also offers `PauseButton`.
 */
export function Landscape() {
  const narrow = useMediaQuery(NARROW);
  const { minute, paused } = useAppearance();
  return (
    <div
      className={`landscape${narrow ? " narrow" : ""}${paused ? " paused" : ""}`}
      aria-hidden="true"
    >
      {narrow ? <Flow /> : <Hills minute={minute} />}
    </div>
  );
}
