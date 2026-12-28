import type { Tier } from "@/api/types";
import { HINT_TIER_LABEL } from "@/i18n/agent";
import { cn } from "@/lib/utils";

/** 三格階梯：目前的提示有多具體。 */
export function TierMeter({ tier }: { tier: Tier }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-[13px] font-medium text-accent-strong">
      <span className="flex items-end gap-[3px]" aria-hidden>
        {([1, 2, 3] as const).map((n) => (
          <span
            key={n}
            style={{ height: 4 + n * 3 }}
            className={cn("w-[5px] rounded-[1.5px]", n <= tier ? "bg-accent" : "bg-line")}
          />
        ))}
      </span>
      第 {tier} 層・{HINT_TIER_LABEL[tier]}
    </span>
  );
}
