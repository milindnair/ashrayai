"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowLeft, ClipboardCheck, RefreshCw, Search, ShieldCheck, Wrench, Store } from "lucide-react";
import { toast } from "sonner";
import Brand from "@/components/Brand";
import {
  getAdminAmenityIssues,
  updateAdminAmenityIssue,
  getAdminAuditLogs,
  getShelters,
  updateShelterVerification,
} from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { Input } from "@/components/ui/input";
import ShelterStatusChips from "@/components/ShelterStatusChips";
import ColdWaveAlertBanner from "@/components/ColdWaveAlertBanner";
import OvercrowdingAlertBanner from "@/components/OvercrowdingAlertBanner";
import { filterShelterRows, ShelterListControls } from "@/components/ShelterListControls";
import AdminNav from "@/components/AdminNav";

export default function AdminOperationsPage() {
  const [issues, setIssues] = useState([]);
  const [auditLogs, setAuditLogs] = useState([]);
  const [shelters, setShelters] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [issueFilter, setIssueFilter] = useState("OPEN");
  const [issueSearch, setIssueSearch] = useState("");
  const [shelterSearch, setShelterSearch] = useState("");
  const [auditSearch, setAuditSearch] = useState("");
  const [issueLimit, setIssueLimit] = useState(8);
  const [shelterLimit, setShelterLimit] = useState(8);
  const [auditLimit, setAuditLimit] = useState(10);
  const [verification, setVerification] = useState({});
  const [shelterFilters, setShelterFilters] = useState({});

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [issueData, auditData, shelterData] = await Promise.all([
        getAdminAmenityIssues("ALL"),
        getAdminAuditLogs(100),
        getShelters(),
      ]);
      setIssues(issueData.items || []);
      setAuditLogs(auditData.items || []);
      setShelters(shelterData.items || []);
    } catch (error) {
      toast.error(`Could not load control-room telemetry: ${error.message}`);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, 30000);
    return () => clearInterval(timer);
  }, [load]);

  useEffect(() => { setIssueLimit(8); }, [issueSearch, issueFilter]);
  useEffect(() => { setShelterLimit(8); }, [shelterSearch, shelterFilters]);
  useEffect(() => { setAuditLimit(10); }, [auditSearch]);

  async function setIssueStatus(issue, status) {
    const key = `issue:${issue.issue_id}:${status}`;
    setBusy(key);
    try {
      const payload = {
        status,
        resolution_note: status === "RESOLVED"
          ? "Repair checked in field and marked resolved by admin."
          : "Assigned for repair follow-up.",
      };
      if (status === "RESOLVED") {
        for (const flag of issue.failed_flags || []) {
          if (flag === "food_status") payload.food_status = "DRY_RATION";
          else if (flag === "health_hygiene_status") payload.health_hygiene_status = "CLEAN_BEDDING";
          else payload[flag] = true;
        }
      }
      await updateAdminAmenityIssue(issue.issue_id, payload);
      toast.success(status === "RESOLVED" ? "Amenity issue resolved and shelter telemetry refreshed" : "Amenity issue moved to in progress");
      await load();
    } catch (error) {
      toast.error(error.message);
    } finally {
      setBusy("");
    }
  }

  async function saveVerification(shelter) {
    const id = shelter.shelter_id || shelter.id;
    const status = verification[id] || shelter.verification_status || (shelter.verified ? "VERIFIED_OK" : "NEEDS_AUDIT");
    setBusy(`verify:${id}`);
    try {
      await updateShelterVerification(id, {
        verification_status: status,
        note: "Updated from admin shelter verification console.",
      });
      toast.success(`${shelter.name}: ${status}`);
      await load();
    } catch (error) {
      toast.error(error.message);
    } finally {
      setBusy("");
    }
  }

  const visibleIssues = useMemo(() => issues.filter((issue) => {
    const statusMatch = issueFilter === "ALL" || issue.status === issueFilter;
    const haystack = [issue.issue_id, issue.shelter_name, issue.shelter_id, issue.note, issue.latest_note, ...(issue.failed_flags || [])]
      .filter(Boolean).join(" ").toLowerCase();
    return statusMatch && haystack.includes(issueSearch.trim().toLowerCase());
  }), [issues, issueFilter, issueSearch]);

  const visibleShelters = useMemo(() => filterShelterRows(shelters, shelterSearch, shelterFilters), [shelters, shelterSearch, shelterFilters]);

  const visibleAuditLogs = useMemo(() => auditLogs.filter((log) =>
    `${log.event_type || ""} ${log.entity_type || ""} ${log.entity_id || ""} ${log.actor_role || ""} ${log.actor_sub || ""}`
      .toLowerCase().includes(auditSearch.trim().toLowerCase())
  ), [auditLogs, auditSearch]);

  const openCount = issues.filter((issue) => issue.status === "OPEN").length;
  const inProgressCount = issues.filter((issue) => issue.status === "IN_PROGRESS").length;
  const staleCount = shelters.filter((shelter) => shelter.amenity_ttl_stale).length;

  return (
    <main className="app-screen min-h-screen space-y-6 overflow-x-hidden pb-28">
      <header className="flex min-w-0 flex-wrap items-center justify-between gap-3 px-5 pt-5 pb-4">
        <div className="flex items-center gap-3">
          <Button asChild variant="outline" size="icon"><Link href="/admin"><ArrowLeft /></Link></Button>
          <div><p className="eyebrow">CONTROL ROOM</p><h1 className="text-lg font-bold text-[#203c32]">Shelter operations</h1></div>
        </div>
        <div className="ml-auto flex min-w-0 flex-wrap items-center gap-2"><Button asChild size="sm" variant="outline"><Link href="/marketplace"><Store size={14} className="mr-1"/>Marketplace</Link></Button><Button size="icon" variant="outline" onClick={load} disabled={loading} aria-label="Refresh operator telemetry"><RefreshCw size={16} /></Button></div>
      </header>

      <div className="px-5"><Brand /><p className="mt-3 text-xs leading-5 text-muted-foreground">Triage amenity outages, verify shelter conditions and review operator audit history.</p></div>
      <ColdWaveAlertBanner />
      <OvercrowdingAlertBanner shelters={shelters}/>

      <section className="mx-5 mt-5 grid grid-cols-2 gap-3">
        <Card><CardContent className="p-3"><p className="text-[10px] uppercase text-muted-foreground">Open amenity issues</p><p className="mt-1 text-2xl font-bold">{openCount}</p></CardContent></Card>
        <Card><CardContent className="p-3"><p className="text-[10px] uppercase text-muted-foreground">Repair in progress</p><p className="mt-1 text-2xl font-bold">{inProgressCount}</p></CardContent></Card>
        <Card className="col-span-2"><CardContent className="flex items-center justify-between p-3"><div><p className="text-[10px] uppercase text-muted-foreground">Amenity checks overdue</p><p className="mt-1 text-2xl font-bold">{staleCount}</p></div><Badge variant={staleCount ? "warning" : "success"}>{staleCount ? "Needs field pulse" : "Fresh"}</Badge></CardContent></Card>
      </section>

      <section className="mx-5 mt-7">
        <div className="mb-3 flex items-center gap-2"><Wrench size={17} className="text-primary" /><div><h2 className="text-base font-bold text-[#203c32]">Amenity outage triage</h2><p className="text-[10px] text-muted-foreground">Issues are raised automatically when a critical amenity is reported unavailable.</p></div></div>
        <div className="mb-3 flex gap-2 overflow-x-auto">{["OPEN", "IN_PROGRESS", "RESOLVED", "ALL"].map((status) => <Button key={status} size="sm" variant={issueFilter === status ? "default" : "outline"} onClick={() => setIssueFilter(status)}>{status.replace("_", " ")}</Button>)}</div>
        <div className="mb-3 flex items-center gap-2 rounded-xl border bg-white px-3"><Search size={15} className="text-muted-foreground" /><Input value={issueSearch} onChange={(event) => setIssueSearch(event.target.value)} placeholder="Search issue, shelter or failed amenity" className="h-10 border-0 shadow-none focus-visible:ring-0" /></div>
        {loading ? <Skeleton className="h-40" /> : !visibleIssues.length ? <div className="rounded-xl border border-dashed p-6 text-center text-xs text-muted-foreground">No amenity issues in this view.</div> : <div className="space-y-3">{visibleIssues.slice(0, issueLimit).map((issue) => <Card key={issue.issue_id}><CardContent className="p-4">
          <div className="flex items-start justify-between gap-2"><div><Badge variant="destructive">AMENITY ISSUE</Badge><h3 className="mt-2 text-sm font-bold text-[#2c4437]">{issue.shelter_name || issue.shelter_id}</h3><p className="mt-1 text-[10px] text-muted-foreground">{issue.issue_id} · Reported {issue.created_at ? new Date(issue.created_at).toLocaleString("en-IN") : "recently"}</p></div><Badge variant={issue.status === "RESOLVED" ? "success" : issue.status === "IN_PROGRESS" ? "warning" : "destructive"}>{issue.status}</Badge></div>
          <div className="mt-3 flex flex-wrap gap-1.5">{(issue.failed_flags || []).map((flag) => <Badge key={flag} variant="outline">{flag.replaceAll("_", " ")}</Badge>)}</div>
          {issue.note && <p className="mt-2 text-xs text-muted-foreground">{issue.note}</p>}
          {issue.latest_note && issue.latest_note !== issue.note && <p className="mt-2 text-xs text-muted-foreground">Latest update: {issue.latest_note}</p>}
          {issue.status === "OPEN" && <Button className="mt-3 w-full" size="sm" variant="outline" disabled={busy === `issue:${issue.issue_id}:IN_PROGRESS`} onClick={() => setIssueStatus(issue, "IN_PROGRESS")}>Assign / start repair</Button>}
          {issue.status === "IN_PROGRESS" && <Button className="mt-3 w-full" size="sm" disabled={busy === `issue:${issue.issue_id}:RESOLVED`} onClick={() => setIssueStatus(issue, "RESOLVED")}>Confirm repaired & resolve</Button>}
        </CardContent></Card>)}</div>}
        {!loading && visibleIssues.length > issueLimit && <Button variant="outline" className="mt-3 w-full" onClick={() => setIssueLimit((value) => value + 8)}>Show {Math.min(8, visibleIssues.length - issueLimit)} more issues</Button>}
      </section>

      <section className="mx-5 mt-7">
        <div className="mb-3 flex items-center gap-2"><ShieldCheck size={17} className="text-primary" /><div><h2 className="text-base font-bold text-[#203c32]">Shelter verification</h2><p className="text-[10px] text-muted-foreground">A verification status change is recorded in the audit trail.</p></div></div>
        <div className="mb-3"><ShelterListControls search={shelterSearch} onSearchChange={setShelterSearch} filters={shelterFilters} onFilterChange={(key, value) => setShelterFilters((old) => ({...old, [key]: value}))} onReset={() => { setShelterSearch(""); setShelterFilters({}); }}/></div>
        {loading ? <Skeleton className="h-36" /> : !visibleShelters.length ? <p className="rounded-xl border border-dashed p-4 text-center text-xs text-muted-foreground">No shelters match that search.</p> : <div className="space-y-2">{visibleShelters.slice(0, shelterLimit).map((shelter) => {
          const id = shelter.shelter_id || shelter.id;
          const selected = verification[id] || shelter.verification_status || (shelter.verified ? "VERIFIED_OK" : "NEEDS_AUDIT");
          return <Card key={id}><CardContent className="flex items-center gap-2 p-3"><div className="min-w-0 flex-1"><Link href={`/admin/shelters/${encodeURIComponent(id)}`} className="block truncate text-xs font-semibold hover:underline">{shelter.name}</Link><p className="text-[10px] text-muted-foreground">{shelter.amenity_ttl_stale ? "Amenity data stale" : "Field pulse current"}</p><ShelterStatusChips shelter={shelter} className="mt-2" /></div><select className="h-9 max-w-36 rounded-md border bg-white px-2 text-[10px]" value={selected} onChange={(event) => setVerification((value) => ({ ...value, [id]: event.target.value }))}><option value="VERIFIED_OK">Verified</option><option value="NEEDS_AUDIT">Needs audit</option></select><Button size="sm" variant="outline" disabled={busy === `verify:${id}`} onClick={() => saveVerification(shelter)}>Save</Button></CardContent></Card>;
        })}</div>}
        {!loading && visibleShelters.length > shelterLimit && <Button variant="outline" className="mt-3 w-full" onClick={() => setShelterLimit((value) => value + 8)}>Show {Math.min(8, visibleShelters.length - shelterLimit)} more shelters</Button>}
      </section>

      <section className="mx-5 mt-7">
        <div className="mb-3 flex items-center gap-2"><ClipboardCheck size={17} className="text-primary" /><div><h2 className="text-base font-bold text-[#203c32]">Recent audit log</h2><p className="text-[10px] text-muted-foreground">Operator actions and status changes.</p></div></div>
        <div className="mb-3 flex items-center gap-2 rounded-xl border bg-white px-3"><Search size={15} className="text-muted-foreground" /><Input value={auditSearch} onChange={(event) => setAuditSearch(event.target.value)} placeholder="Search event, operator or record ID" className="h-10 border-0 shadow-none focus-visible:ring-0" /></div>
        {loading ? <Skeleton className="h-32" /> : !visibleAuditLogs.length ? <p className="rounded-xl border border-dashed p-4 text-center text-xs text-muted-foreground">No audit records match that search.</p> : <div className="space-y-2">{visibleAuditLogs.slice(0, auditLimit).map((log) => <div key={log.audit_id} className="rounded-lg border bg-white p-3"><div className="flex items-center justify-between gap-2"><p className="text-xs font-semibold">{log.event_type?.replaceAll("_", " ")}</p><span className="text-[9px] text-muted-foreground">{log.created_at ? new Date(log.created_at).toLocaleString("en-IN") : ""}</span></div><p className="mt-1 text-[10px] text-muted-foreground">{log.entity_type} · {log.entity_id} · {log.actor_role}</p></div>)}</div>}
        {!loading && visibleAuditLogs.length > auditLimit && <Button variant="outline" className="mt-3 w-full" onClick={() => setAuditLimit((value) => value + 10)}>Show {Math.min(10, visibleAuditLogs.length - auditLimit)} more audit entries</Button>}
      </section>
    <AdminNav />
  </main>
  );
}
