"use client";
import { LoaderCircle } from "lucide-react";

export default function AshrayLoader({ label = "Loading", compact = false, className = "" }) {
  return (
    <div className={`flex items-center justify-center gap-3 ${compact ? "py-5" : "min-h-[180px] flex-col py-10"} ${className}`} role="status" aria-live="polite">
      <span className="grid h-11 w-11 place-items-center rounded-2xl bg-[#e9f1e9] text-[#287756] shadow-sm">
        <LoaderCircle className="h-6 w-6 animate-spin" strokeWidth={2.3} />
      </span>
      <span className="text-xs font-semibold tracking-wide text-[#617365]">{label}</span>
      <span className="sr-only">Please wait</span>
    </div>
  );
}
