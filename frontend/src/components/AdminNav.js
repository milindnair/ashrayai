"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Home, Compass, ClipboardList, Wrench, Store } from "lucide-react";
import { Button } from "@/components/ui/button";
const items = [
  { href: "/admin", label: "Home", icon: Home, exact: true },
  { href: "/admin/explore", label: "Explore", icon: Compass },
  { href: "/admin/requests", label: "Requests", icon: ClipboardList },
  { href: "/admin/operations", label: "Operations", icon: Wrench },
  { href: "/marketplace", label: "Marketplace", icon: Store },
];
export default function AdminNav() {
  const pathname = usePathname();
  return <nav aria-label="Administrator navigation" className="bottom-nav bottom-nav-admin grid grid-cols-5">
    {items.map((item) => { const active = item.exact ? pathname === item.href : pathname === item.href || pathname.startsWith(`${item.href}/`); const Icon = item.icon; return <Button key={item.href} asChild variant="ghost" className={`h-auto min-w-0 flex-col gap-1 rounded-xl px-1 py-1.5 text-[9px] ${active ? "text-primary" : "text-muted-foreground"}`}><Link href={item.href} aria-current={active ? "page" : undefined}><Icon size={18} strokeWidth={active ? 2.5 : 1.8}/><span className="truncate">{item.label}</span></Link></Button>; })}
  </nav>;
}
