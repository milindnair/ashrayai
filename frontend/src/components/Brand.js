import { HeartHandshake } from "lucide-react";

export default function Brand({ compact = false, light = false }) {
  return (
    <div className="flex items-center gap-2.5">
      <span className={`brand-mark ${light ? "brand-mark-light" : ""}`}><HeartHandshake size={21} strokeWidth={2.2} /></span>
      {!compact && <span className={`text-[19px] font-extrabold tracking-tight ${light ? "text-white" : "text-[#163d32]"}`}>ashray<span className="text-[#d18a42]">AI</span></span>}
    </div>
  );
}
