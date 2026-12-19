"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Home, Compass, UserRound, ClipboardList } from "lucide-react";
import { Button } from "@/components/ui/button";

const items = [
  { href: "/citizen", label: "Home", icon: Home, exact: true },
  { href: "/citizen/explore", label: "Explore", icon: Compass },
  { href: "/citizen/requests", label: "Requests", icon: ClipboardList },
  { href: "/citizen/profile", label: "Profile", icon: UserRound },
];

export default function BottomNav() {
  const path = usePathname();
  return <nav className="bottom-nav">
    {items.map((item) => {
      const active = item.exact ? path === item.href : path.startsWith(item.href);
      const Icon = item.icon;
      return <Button key={item.href} asChild variant="ghost" className={`h-auto flex-col gap-1 rounded-xl px-2 py-1.5 text-[10px] ${active ? "text-primary" : "text-muted-foreground"}`}>
        <Link href={item.href} aria-current={active ? "page" : undefined}><Icon size={19} strokeWidth={active ? 2.5 : 1.8}/><span>{item.label}</span></Link>
      </Button>;
    })}
  </nav>;
}
