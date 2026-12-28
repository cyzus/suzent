import { useEffect, useRef, type ReactNode } from "react";
import type { PlateName } from "./plate-scenes";
import { mountPlate } from "./plate-stage";

interface EngravedPlateProps {
  name: PlateName;
  className?: string;
  /** Describes the scene; leave out where it is only decoration. */
  label?: string;
}

/** A small living engraving of the hand and the cube. */
export function EngravedPlate({
  name,
  className,
  label,
}: EngravedPlateProps): ReactNode {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(
    () => (ref.current ? mountPlate(ref.current, name) : undefined),
    [name],
  );

  return (
    <canvas
      ref={ref}
      className={className}
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    />
  );
}
