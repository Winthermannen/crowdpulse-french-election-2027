import { ArrowLeftIcon, ArrowRightIcon } from "lucide-react";
import type { ReactNode } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { cn } from "@/lib/utils";

/** The first thing on a page: its one h1, as large as it goes. */
export function Opening({
  title,
  tone = "white",
  over,
  children,
}: {
  title: string;
  tone?: "blue" | "white";
  over?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div
      className={cn(
        "gutter pt-10 pb-12 md:pt-16 md:pb-16",
        tone === "blue" ? "bg-blue text-white" : "text-blue",
      )}
    >
      {over && <p className="mb-4 text-lg font-medium">{over}</p>}
      <h1 className="max-w-[16ch] type-display font-medium">{title}</h1>
      {children}
    </div>
  );
}

/** A section: its heading on the left, what it holds on the right, below each other when narrow. */
export function Section({
  title,
  intro,
  wide = false,
  id,
  className,
  children,
}: {
  title: string;
  intro?: ReactNode;
  wide?: boolean;
  id?: string;
  className?: string;
  children?: ReactNode;
}) {
  return (
    <section id={id} className={cn("gutter border-t py-12 md:py-20", className)}>
      <div
        className={cn(
          "grid gap-x-12 gap-y-8",
          !wide && "lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]",
        )}
      >
        <div className={cn(wide && "grid gap-x-12 lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]")}>
          <h2 className="type-title font-extrabold">{title}</h2>
          {intro && (
            <p
              className={cn(
                "max-w-[62ch] text-lg text-muted-foreground",
                wide ? "mt-4 lg:mt-1.5" : "mt-4",
              )}
            >
              {intro}
            </p>
          )}
        </div>
        <div className="min-w-0">{children}</div>
      </div>
    </section>
  );
}

/** A link that leads on, with its arrow. One that leads `back` points the other way. */
export function Onward({
  href,
  back = false,
  className,
  children,
}: {
  href: string;
  back?: boolean;
  className?: string;
  children: ReactNode;
}) {
  return (
    <a
      href={href}
      className={cn("group/onward inline-flex items-center gap-2 type-lead font-medium", className)}
    >
      {back && <Arrow back className="group-hover/onward:-translate-x-1" />}
      <span className="group-hover/onward:underline group-hover/onward:underline-offset-4">
        {children}
      </span>
      {!back && <Arrow className="group-hover/onward:translate-x-1" />}
    </a>
  );
}

export function Arrow({ back = false, className }: { back?: boolean; className?: string }) {
  const Icon = back ? ArrowLeftIcon : ArrowRightIcon;
  return (
    <Icon
      aria-hidden="true"
      className={cn("size-[1em] shrink-0 motion-safe:transition-transform", className)}
    />
  );
}

/** A caveat that belongs to what stands beside it. */
export function Note({ className, children }: { className?: string; children: ReactNode }) {
  return (
    <Alert
      role="note"
      className={cn(
        "border-0 border-l-4 border-l-blue bg-muted px-4 py-3 text-base",
        className,
      )}
    >
      <AlertDescription className="max-w-[72ch] text-base text-foreground">
        {children}
      </AlertDescription>
    </Alert>
  );
}

/** Large numbers side by side, each with what it counts. */
export function Figures({
  items,
  className,
}: {
  items: { label: ReactNode; value: string; aside?: string }[];
  className?: string;
}) {
  return (
    <dl
      className={cn(
        "grid gap-y-8 sm:grid-cols-3 sm:[&>div+div]:border-l sm:[&>div+div]:pl-6 [&>div]:border-current/30",
        className,
      )}
    >
      {items.map((item, i) => (
        <div key={i} className="flex min-w-0 flex-col pr-4">
          <dt className="text-base font-medium">{item.label}</dt>
          <dd className="mt-1 type-title font-extrabold tabular-nums">{item.value}</dd>
          {item.aside && <dd className="mt-2 text-base">{item.aside}</dd>}
        </div>
      ))}
    </dl>
  );
}
