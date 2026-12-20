"use client";
import { useState } from "react";
import { Check, Copy, Phone } from "lucide-react";
import { toast } from "sonner";

function ContactLine({ label, name, phone, placeholder = false }) {
  const [copied, setCopied] = useState(false);
  const value = String(phone || "").trim();
  const isPlaceholder = placeholder === true || String(placeholder).toLowerCase() === "true";
  const callable = Boolean(value) && !isPlaceholder;
  const callTarget = value.replace(/[^+\d]/g, "");
  const fallback = label === "Volunteer phone" ? "No volunteer phone assigned" : "No shelter duty phone assigned";

  async function copyPhone() {
    if (!value) return;
    try {
      if (!navigator.clipboard?.writeText) throw new Error("Clipboard access is unavailable in this browser");
      await navigator.clipboard.writeText(value);
      setCopied(true);
      toast.success(`${label} copied`);
    } catch (error) {
      setCopied(false);
      toast.error(error.message || "Could not copy the phone number");
    }
  }

  return <div className="grid min-w-0 grid-cols-1 gap-2 py-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center">
    <div className="min-w-0 space-y-1">
      <p className="text-[11px] font-semibold leading-4 text-[#43574a]">{label}</p>
      {name && <p className="min-w-0 break-words text-[11px] leading-4 text-muted-foreground">{name}</p>}
      <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
        <span className="min-w-0 break-words text-[11px] leading-4 tabular-nums text-muted-foreground">{value || fallback}</span>
        {isPlaceholder && value && <span className="inline-flex shrink-0 rounded-full bg-slate-100 px-2 py-0.5 text-[9px] font-medium text-slate-600">Demo (not callable)</span>}
      </div>
    </div>
    <div className="flex min-w-0 shrink-0 flex-wrap items-center justify-start gap-x-3 gap-y-2 sm:justify-end">
      {callable
        ? <a href={`tel:${callTarget}`} className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap text-[11px] font-semibold text-primary underline underline-offset-2" aria-label={`Call ${label}`}><Phone size={12}/> {label === "Volunteer phone" ? "Contact Volunteer" : "Call"}</a>
        : <button type="button" disabled title={isPlaceholder ? "Demo placeholder numbers cannot be called" : "No verified phone number available"} className="inline-flex shrink-0 cursor-not-allowed items-center gap-1 whitespace-nowrap text-[11px] text-muted-foreground opacity-70"><Phone size={12}/> {label === "Volunteer phone" ? "Contact Volunteer" : "Call"}</button>}
      {value && <button type="button" onClick={copyPhone} className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap text-[11px] font-semibold text-primary underline underline-offset-2" aria-label={`Copy ${label}`}>{copied ? <Check size={12}/> : <Copy size={12}/>} {copied ? "Copied" : "Copy"}</button>}
    </div>
  </div>;
}

export default function ShelterContactActions({ shelter, contact, compact = false }) {
  const source = contact || shelter || {};
  const dutyPhone = source.contact_phone || source.caretaker_phone || "";
  const volunteerPhone = source.volunteer_phone || "";
  return <div className={`min-w-0 divide-y ${compact ? "" : "rounded-xl border bg-white px-3"}`}>
    <ContactLine label="Shelter duty phone" name={source.contact_name || source.caretaker_name || ""} phone={dutyPhone} placeholder={source.contact_phone_placeholder} />
    <ContactLine label="Volunteer phone" name={source.volunteer_name || ""} phone={volunteerPhone} placeholder={source.volunteer_phone_placeholder} />
  </div>;
}
