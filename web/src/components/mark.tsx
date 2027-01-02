import { cn } from "@/lib/utils";

/**
 * Each forecaster has one colour and one shape on the whole site, so that no mark depends on
 * colour alone. The white edge keeps marks apart where they overlap.
 */
export const FORECASTERS = [
  { id: "crowd", label: "Crowd", read: "crowd" },
  { id: "claude", label: "Claude", read: "claude" },
  { id: "deepseek", label: "DeepSeek", read: "deepseek" },
] as const;

export type Forecaster = (typeof FORECASTERS)[number]["id"];

export const FILL = { crowd: "fill-crowd", claude: "fill-claude", deepseek: "fill-deepseek" };
export const STROKE = {
  crowd: "stroke-crowd",
  claude: "stroke-claude",
  deepseek: "stroke-deepseek",
};

/** The shape alone, around the point (0, 0), to place in a drawing. */
export function MarkShape({ of, x = 0, y = 0 }: { of: Forecaster; x?: number; y?: number }) {
  return (
    <g
      transform={`translate(${x.toFixed(1)} ${y.toFixed(1)})`}
      className={cn(FILL[of], "stroke-white")}
      strokeWidth={1.5}
      data-mark={of}
    >
      {of === "crowd" && <rect x={-3.5} y={-8} width={7} height={16} />}
      {of === "claude" && <circle r={6} />}
      {of === "deepseek" && (
        <rect x={-5} y={-5} width={10} height={10} transform="rotate(45)" />
      )}
    </g>
  );
}

/** The shape beside a name or a number. */
export function Mark({ of, className }: { of: Forecaster; className?: string }) {
  return (
    <svg
      viewBox="-9 -9 18 18"
      aria-hidden="true"
      className={cn("inline-block size-4 shrink-0", className)}
    >
      <MarkShape of={of} />
    </svg>
  );
}
