"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowLeft, CheckCircle2, HandHeart, Plus, Search, Store } from "lucide-react";
import { toast } from "sonner";
import { useAuth } from "@/components/AuthProvider";
import { createMarketplaceRequest, getMarketplaceRequests, getShelters, resolveMarketplaceRequest } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { PaginationControls } from "@/components/ShelterListControls";
import BottomNav from "@/components/BottomNav";
import AdminNav from "@/components/AdminNav";

const CATEGORIES = ["BLANKETS", "FOOD", "MEDICINE", "HYGIENE_KITS", "CLOTHING", "OTHER"];
const EMPTY_FORM = { shelter_id: "", shelter_name: "", title: "", item_category: "BLANKETS", quantity: "1", description: "", urgency: "MEDIUM", requester_phone: "" };

export default function MarketplacePage() {
  const { user } = useAuth();
  const [items, setItems] = useState([]);
  const [shelters, setShelters] = useState([]);
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("ALL");
  const [status, setStatus] = useState("OPEN");
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [dialogOpen, setDialogOpen] = useState(false);
  const [form, setForm] = useState(EMPTY_FORM);
  const canCreate = ["admin", "volunteer"].includes(user?.role);
  const load = useCallback(async () => {
    setLoading(true);
    try { const data = await getMarketplaceRequests({ status: "ALL" }); setItems(data.items || []); }
    catch (error) { toast.error(`Could not load marketplace: ${error.message}`); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { load(); getShelters().then((data) => setShelters(data.items || [])).catch(() => {}); }, [load]);
  const visible = useMemo(() => items.filter((item) => {
    const q = search.trim().toLowerCase();
    const matchesText = !q || [item.title, item.shelter_name, item.description, item.requester_name, item.item_category].join(" ").toLowerCase().includes(q);
    return matchesText && (category === "ALL" || item.item_category === category) && (status === "ALL" || item.status === status);
  }), [items, search, category, status]);
  const pageItems = visible.slice((page - 1) * 10, page * 10);
  async function submit(event) {
    event.preventDefault();
    if (!form.requester_phone.trim()) return toast.error("A contact phone number is required so donors can verify the request");
    const selectedShelter = shelters.find((s) => (s.shelter_id || s.id) === form.shelter_id);
    const payload = { ...form, shelter_id: form.shelter_id || null, shelter_name: selectedShelter?.name || form.shelter_name.trim(), quantity: Number(form.quantity) };
    if (!payload.shelter_name) return toast.error("Choose a shelter or enter a shelter name");
    setBusy("create");
    try { await createMarketplaceRequest(payload); toast.success("Supply request published to the marketplace"); setForm(EMPTY_FORM); setDialogOpen(false); await load(); }
    catch (error) { toast.error(error.message); }
    finally { setBusy(""); }
  }
  async function resolve(item) {
    setBusy(item.request_id);
    try { await resolveMarketplaceRequest(item.request_id); toast.success("Supply request marked resolved"); await load(); }
    catch (error) { toast.error(error.message); }
    finally { setBusy(""); }
  }
  return <main className="app-screen min-h-screen space-y-6 overflow-x-hidden pb-28">
    <header className="flex min-w-0 flex-wrap items-center justify-between gap-3 px-5 pt-5 pb-4"><div className="flex min-w-0 items-center gap-3"><Button asChild size="icon" variant="outline"><Link href={user?.role === "admin" ? "/admin" : user?.role === "volunteer" ? "/volunteer" : "/citizen"}><ArrowLeft/></Link></Button><div><p className="eyebrow">COMMUNITY SUPPORT</p><h1 className="text-lg font-bold text-[#203c32]">Supply marketplace</h1></div></div>{canCreate && <Button size="sm" variant="accent" className="ml-auto shrink-0" onClick={() => setDialogOpen(true)}><Plus size={15} className="mr-1"/>Post request</Button>}</header>
    <section className="px-5"><div className="rounded-2xl bg-[#173e32] p-4 text-white"><div className="flex items-center gap-2"><HandHeart size={19}/><Badge className="border-white/20 bg-white/15 text-white">Shelter needs</Badge></div><h2 className="mt-2 text-lg font-bold">Help fulfil verified supply needs</h2><p className="mt-1 text-xs leading-5 text-white/75">Browse requests from registered field operators and administrators. Contact the requester directly to coordinate a donation or delivery.</p></div></section>
    <section className="mx-5 mt-4 space-y-3"><div className="flex items-center gap-2 rounded-xl border bg-white px-3"><Search size={15} className="text-muted-foreground"/><Input value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} placeholder="Search item, shelter or requester" className="h-10 border-0 shadow-none focus-visible:ring-0"/></div><div className="grid grid-cols-2 gap-2"><select className="h-10 rounded-md border bg-white px-2 text-xs" value={category} onChange={(e) => { setCategory(e.target.value); setPage(1); }}><option value="ALL">All categories</option>{CATEGORIES.map((v) => <option key={v} value={v}>{v.replaceAll("_", " ")}</option>)}</select><select className="h-10 rounded-md border bg-white px-2 text-xs" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}><option value="OPEN">Open requests</option><option value="RESOLVED">Resolved</option><option value="ALL">All statuses</option></select></div><div className="flex items-center justify-between"><p className="text-[10px] text-muted-foreground">{visible.length} matching requests</p><Button size="sm" variant="ghost" onClick={load}>Refresh</Button></div></section>
    <section className="mx-5 mt-3 space-y-3">{loading ? <Card><CardContent className="p-6 text-center text-xs text-muted-foreground">Loading supply requests…</CardContent></Card> : !visible.length ? <div className="rounded-xl border border-dashed p-8 text-center"><Store className="mx-auto text-primary"/><p className="mt-2 text-sm font-semibold">No supply requests found</p><p className="mt-1 text-xs text-muted-foreground">Try another filter or check back later.</p></div> : pageItems.map((item) => {
      const canResolve = user?.role === "admin" || (user?.role === "volunteer" && (item.requester_sub === user?.user_id));
      const urgencyVariant = item.urgency === "HIGH" ? "destructive" : item.urgency === "MEDIUM" ? "warning" : "secondary";
      return <Card key={item.request_id}><CardContent className="p-4"><div className="flex items-start justify-between gap-2"><div className="min-w-0"><div className="flex flex-wrap gap-1.5"><Badge variant="outline">{String(item.item_category || "OTHER").replaceAll("_", " ")}</Badge><Badge variant={urgencyVariant}>{item.urgency} urgency</Badge></div><h2 className="mt-2 break-words text-sm font-bold text-[#294337]">{item.title}</h2><p className="mt-1 text-xs text-muted-foreground">{item.shelter_name || "Community request"} · Quantity: {item.quantity}</p></div><Badge variant={item.status === "RESOLVED" ? "success" : "secondary"}>{item.status}</Badge></div>{item.description && <p className="mt-3 whitespace-pre-wrap break-words text-xs leading-5 text-[#536257]">{item.description}</p>}<div className="mt-3 rounded-xl border bg-[#f8faf7] p-3"><div className="flex items-center justify-between gap-2"><p className="text-[10px] font-bold uppercase tracking-wide text-[#526457]">Requester contact</p><Badge variant={item.requester_email_verified ? "success" : "outline"}>{item.requester_email_verified ? "Email verified by Cognito" : "Signed-in operator"}</Badge></div><p className="mt-2 text-xs font-semibold text-[#30473a]">{item.requester_name}</p><a className="mt-1 block break-all text-xs text-primary underline" href={`mailto:${item.requester_email}`}>{item.requester_email || "Email unavailable"}</a><a className="mt-1 block text-xs text-primary underline" href={`tel:${item.requester_phone}`}>{item.requester_phone}</a><p className="mt-2 text-[9px] text-muted-foreground">Posted by {item.requester_role || "operator"} · {item.created_at ? new Date(item.created_at).toLocaleString("en-IN") : "Recently"}</p></div>{canResolve && item.status === "OPEN" && <Button size="sm" variant="outline" className="mt-3 w-full" disabled={busy === item.request_id} onClick={() => resolve(item)}><CheckCircle2 size={14} className="mr-1"/>{busy === item.request_id ? "Updating…" : "Mark as resolved"}</Button>}</CardContent></Card>;
    })}</section>
    {!loading && <div className="mx-5"><PaginationControls page={page} pageSize={10} total={visible.length} onPageChange={setPage}/></div>}
    {user?.role === "admin" ? <AdminNav/> : ["citizen", "volunteer"].includes(user?.role) ? <BottomNav role={user?.role}/> : null}
    <Dialog open={dialogOpen} onOpenChange={setDialogOpen}><DialogContent className="box-border max-h-[90vh] w-[min(92vw,640px)] max-w-full overflow-x-hidden overflow-y-auto"><DialogHeader><DialogTitle>Post a supply request</DialogTitle><DialogDescription>Contact details are taken from your signed-in account. Your phone number is required so donors can verify delivery coordination.</DialogDescription></DialogHeader><form onSubmit={submit} className="space-y-3"><div><label className="mb-1 block text-xs font-semibold">Shelter</label><select className="h-10 w-full rounded-md border bg-white px-3 text-xs" value={form.shelter_id} onChange={(e) => setForm((v) => ({...v, shelter_id:e.target.value, shelter_name:""}))}><option value="">Other / enter shelter name</option>{shelters.map((s) => <option key={s.shelter_id || s.id} value={s.shelter_id || s.id}>{s.name}</option>)}</select>{!form.shelter_id && <Input className="mt-2" required value={form.shelter_name} onChange={(e) => setForm((v) => ({...v, shelter_name:e.target.value}))} placeholder="Shelter / community location"/>}</div><div><label className="mb-1 block text-xs font-semibold">What is needed?</label><Input required minLength={3} maxLength={160} value={form.title} onChange={(e) => setForm((v) => ({...v, title:e.target.value}))} placeholder="e.g. 30 winter blankets"/></div><div className="grid grid-cols-2 gap-2"><div><label className="mb-1 block text-xs font-semibold">Category</label><select className="h-10 w-full rounded-md border bg-white px-2 text-xs" value={form.item_category} onChange={(e) => setForm((v) => ({...v, item_category:e.target.value}))}>{CATEGORIES.map((v) => <option key={v} value={v}>{v.replaceAll("_", " ")}</option>)}</select></div><div><label className="mb-1 block text-xs font-semibold">Quantity</label><Input type="number" min="1" max="100000" required value={form.quantity} onChange={(e) => setForm((v) => ({...v, quantity:e.target.value}))}/></div></div><div><label className="mb-1 block text-xs font-semibold">Urgency</label><select className="h-10 w-full rounded-md border bg-white px-3 text-xs" value={form.urgency} onChange={(e) => setForm((v) => ({...v, urgency:e.target.value}))}><option>LOW</option><option>MEDIUM</option><option>HIGH</option></select></div><div><label className="mb-1 block text-xs font-semibold">Description</label><textarea rows="3" maxLength={2000} className="w-full rounded-md border p-3 text-xs" value={form.description} onChange={(e) => setForm((v) => ({...v, description:e.target.value}))} placeholder="Sizes, delivery window, quantity breakdown…"/></div><div><label className="mb-1 block text-xs font-semibold">Contact phone (required)</label><Input type="tel" required minLength={7} maxLength={30} value={form.requester_phone} onChange={(e) => setForm((v) => ({...v, requester_phone:e.target.value}))} placeholder="+91…"/></div><Button type="submit" className="w-full" disabled={busy === "create"}>{busy === "create" ? "Publishing…" : "Publish supply request"}</Button></form></DialogContent></Dialog>
  </main>;
}
