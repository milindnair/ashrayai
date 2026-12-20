"use client";
import { useState } from "react";
import { Bell, MapPin, ShieldCheck } from "lucide-react";
import Brand from "./Brand";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { ASHRAY_DEMO_SERVICE_AREA } from "@/lib/map-constants";

export default function TopBar({ location = ASHRAY_DEMO_SERVICE_AREA.label, notification = true }) {
  const [showNotifications, setShowNotifications] = useState(false);
  return (
    <header className="relative flex items-center justify-between gap-3 px-5 pt-5 pb-4">
      <div className="flex min-w-0 items-center gap-3">
        <Brand />
        <span className="h-7 w-px shrink-0 bg-[#e8e5dc]" />
        <div className="min-w-0">
          <div className="flex items-center gap-1 text-[10px] font-bold uppercase tracking-[.13em] text-[#8a8d83]"><MapPin size={11} /> Your location</div>
          <div className="max-w-[145px] text-[11px] font-semibold leading-4 text-[#35453e]">{location}</div>
        </div>
      </div>
      {notification && <div className="relative shrink-0">
        <Button variant="outline" size="icon" onClick={() => setShowNotifications((v) => !v)} aria-label="Notifications" className="relative rounded-full bg-white">
          <Bell />
          <i className="absolute right-[9px] top-[8px] h-2 w-2 rounded-full bg-[#dc8454] ring-2 ring-white" />
        </Button>
        {showNotifications && <Card className="absolute right-0 top-12 z-[600] w-72 shadow-xl">
          <CardContent className="p-4">
            <div className="flex items-center justify-between"><b className="text-xs text-[#30473a]">Notifications</b><Badge variant="success"><ShieldCheck size={11}/> Updates</Badge></div>
            <p className="mt-2 text-xs leading-5 text-muted-foreground">You’re all caught up. Updates about your shelter requests will appear here.</p>
            <Button variant="ghost" size="sm" className="mt-2 h-8 px-2" onClick={() => setShowNotifications(false)}>Close</Button>
          </CardContent>
        </Card>}
      </div>}
    </header>
  );
}
