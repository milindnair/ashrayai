"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { Home, Compass, UserRound, ClipboardList, Store, Wrench, Siren, BedDouble, PlusCircle } from "lucide-react";
import { Button } from "@/components/ui/button";

const citizenItems = [
  { href: "/citizen", label: "Home", icon: Home, exact: true },
  { href: "/citizen/explore", label: "Explore", icon: Compass },
  { href: "/citizen/requests", label: "Requests", icon: ClipboardList },
  { href: "/marketplace", label: "Marketplace", icon: Store },
  { href: "/citizen/profile", label: "Profile", icon: UserRound },
];
const adminItems = [
  { href: "/admin", label: "Home", icon: Home, exact: true },
  { href: "/admin/explore", label: "Explore", icon: Compass },
  { href: "/admin/requests", label: "Requests", icon: ClipboardList },
  { href: "/admin/operations", label: "Operations", icon: Wrench },
];
const volunteerItems = [
  { href: "/volunteer", label: "Home", icon: Home, exact: true },
  { href: "/volunteer#overflow-sos", label: "Overflow SOS", icon: Siren },
  { href: "/volunteer#my-check-ins", label: "Check-ins", icon: BedDouble },
  { href: "/marketplace", label: "Marketplace", icon: Store },
  { href: "/volunteer/new-request", label: "New request", icon: PlusCircle },
];

export default function BottomNav({ role = "" }) {
  const path = usePathname();
  const [hash, setHash] = useState("");
  useEffect(() => {
    const update = () => setHash(window.location.hash || "");
    update();
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  const isAdmin = role === "admin" || path === "/admin" || path.startsWith("/admin/");
  const isVolunteer = role === "volunteer" || path === "/volunteer" || path.startsWith("/volunteer/");
  const items = isAdmin ? adminItems : isVolunteer ? volunteerItems : citizenItems;
  const label = isAdmin ? "Administrator" : isVolunteer ? "Volunteer" : "Citizen";
  return <nav aria-label={`${label} navigation`} className={`bottom-nav ${isAdmin ? "bottom-nav-four grid grid-cols-4" : "grid grid-cols-5"}`}>
    {items.map((item) => {
      const targetPath = item.href.split("#")[0];
      const hashTarget = item.href.includes("#") ? item.href.slice(item.href.indexOf("#")) : "";
      const active = item.exact ? path === targetPath : hashTarget ? path === targetPath && hash === hashTarget : path === targetPath || path.startsWith(`${targetPath}/`);
      const Icon = item.icon;
      return <Button key={item.href} asChild variant="ghost" className={`h-auto min-w-0 flex-col gap-1 rounded-xl px-1 py-1.5 text-[9px] ${active ? "text-primary" : "text-muted-foreground"}`}>
        <Link href={item.href} aria-current={active ? "page" : undefined}>
          <Icon size={18} strokeWidth={active ? 2.5 : 1.8}/>
          <span className="truncate">{item.label}</span>
        </Link>
      </Button>;
    })}
  </nav>;
}
