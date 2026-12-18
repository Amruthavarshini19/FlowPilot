import { useState } from "react";
import { Activity, ArrowRight, Check, Database, GitBranch, LayoutTemplate, MessageCircle, MoreHorizontal, Play, Plus, Sparkles, Workflow, Zap } from "lucide-react";
import { type Screen } from "@/lib/screens";
import { BrandLogo, Button, Badge, type BrandName } from "@/components/ui";

export const StepTypes = {
  trigger: { label: "Trigger", color: "#36d695", icon: Play },
  ai: { label: "AI action", color: "#649aff", icon: Sparkles },
  data: { label: "Data action", color: "#a484ff", icon: Database },
  logic: { label: "Condition", color: "#ffbc64", icon: GitBranch },
  message: { label: "Message", color: "#f977ad", icon: MessageCircle },
  log: { label: "Log action", color: "#48cee8", icon: Activity },
};
export type StepKind = keyof typeof StepTypes;
export type Template = { name: string; category: string; description: string; apps: BrandName[]; steps: [StepKind, string, string][] };
export const Templates: Template[] = [
  {name:"High-value order follow-up",category:"E-commerce",description:"Give high-value orders a personal touch, from the first form submission to the final confirmation.",apps:["Google Sheets","WhatsApp","Gmail"],steps:[
    ["trigger","Order form submitted","Capture a new order"],["ai","Summarize the order","Extract key details for the team"],["data","Add row to Google Sheets","Save the order and customer details"],["logic","Order above ₹5,000?","Check whether the order qualifies"],["message","Send WhatsApp offer","Send a discount only to qualifying orders"],["log","Send confirmation email","Confirm the order for every customer"],
  ]},
  {name:"GST invoice delivery",category:"Finance",description:"Turn a completed payment into a GST invoice and send it to your customer.",apps:["Razorpay","Google Sheets","Gmail"],steps:[
    ["trigger","Payment completed","Receive a Razorpay payment"],["data","Look up the order","Find the invoice details in Sheets"],["logic","Validate billing details","Check the email and GST details"],["message","Email the GST invoice","Send the invoice to the customer"],
  ]},
  {name:"Inbound lead routing",category:"Sales",description:"Classify new enquiries and notify the right team with context.",apps:["Google Sheets","Slack"],steps:[
    ["trigger","Enquiry submitted","Capture the contact and message"],["ai","Classify the enquiry","Identify the team best suited to help"],["data","Update the lead sheet","Save the classification and contact"],["message","Notify the team","Post the lead summary to Slack"],
  ]},
];

export function TemplateStudio({go, draft, index, setIndex}: {go:(screen:Screen)=>void; draft:boolean; index:number; setIndex:(index:number)=>void}) {
  const template = Templates[index];
  const [step,setStep] = useState(0);
  const [zoom,setZoom] = useState(100);
  const [tested,setTested] = useState(false);
  const [saved,setSaved] = useState(false);
  const [name,setName] = useState(template.name);
  const selected = template.steps[step];
  const frame = "rounded-xl border border-[var(--line)] bg-[var(--surface)]";
  const tile = "grid size-8 shrink-0 place-items-center rounded-lg bg-[var(--node-tint)] text-[var(--node-ink)]";
  return <section className="templateStudio min-w-0 space-y-4">
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div><div className="mb-2 flex items-center gap-2 text-sm text-[var(--muted)]"><LayoutTemplate /> Workflow library <span aria-hidden="true">/</span> {draft ? "Draft" : "Templates"}</div><h1 className="text-3xl font-semibold text-[var(--headline)]">{draft ? "Configure workflow" : "Templates"}</h1></div>
      <div className="flex flex-wrap items-center gap-2">
        {draft ? <><Button variant="secondary" onClick={()=>{setTested(true);setSaved(false)}}><Play/> Preview test</Button><Button onClick={()=>setSaved(true)}><Check/> Save draft</Button></> :
        <label className="flex items-center gap-2 text-sm tracking-normal [text-transform:none]"><span className="sr-only">Choose a template</span><select value={index} onChange={e=>{setIndex(Number(e.target.value));setStep(0);setZoom(100)}} className={`${frame} min-h-11 px-3 text-sm text-[var(--cream)]`}>{Templates.map((item,i)=><option key={item.name} value={i}>{item.name}</option>)}</select></label>}
      </div>
    </div>
    <div className="grid min-w-0 gap-4 lg:grid-cols-[minmax(0,1fr)_17rem] xl:grid-cols-[minmax(0,1fr)_19rem]">
      <div className={`${frame} min-w-0 overflow-hidden`}>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--line)] px-4 py-3">
          <div className="flex min-w-0 flex-wrap items-center gap-3">{draft ? <input className="min-w-0 rounded-md border border-[var(--line)] px-2 py-2 text-sm" aria-label="Workflow name" value={name} onChange={event=>{setName(event.target.value);setSaved(false)}}/> : <h2 className="text-lg font-semibold">{template.name}</h2>}<Badge>{draft ? "Draft" : "Preview"}</Badge></div>
          {!draft && <Button onClick={()=>go("builder")}>Use template <ArrowRight/></Button>}
        </div>
        <div className="templateCanvas relative min-h-[29rem] overflow-auto">
          <div className="sticky left-0 top-0 z-10 flex h-0 justify-start p-3">
            <div className={`${frame} flex h-fit flex-col items-center p-1 shadow-lg`} aria-label="Canvas zoom controls">
              <button aria-label="Zoom in" disabled={zoom>=120} onClick={()=>setZoom(zoom+10)} className="grid size-11 place-items-center rounded-md hover:bg-[var(--elevated)] disabled:opacity-50"><Plus/></button>
              <button aria-label="Zoom out" disabled={zoom<=80} onClick={()=>setZoom(zoom-10)} className="size-11 rounded-md text-xl hover:bg-[var(--elevated)] disabled:opacity-50">−</button>
              <button title="Reset zoom" aria-label={`Reset zoom, currently ${zoom}%`} onClick={()=>setZoom(100)} className="size-11 rounded-md text-xs text-[var(--muted)] hover:bg-[var(--elevated)]">{zoom}%</button>
            </div>
          </div>
          <div className="mx-auto flex w-full max-w-md flex-col items-center px-14 py-4" style={{zoom:zoom/100}}>
            {template.steps.map(([kind,title,description],i)=>{
              const type=StepTypes[kind];
              return <div key={title} className="flex w-full flex-col items-center" style={{"--node":type.color} as React.CSSProperties}>
                {i>0&&<span aria-hidden="true" className="templateEdge relative h-5 w-px bg-[var(--node)]"/>}
                <button onClick={()=>setStep(i)} aria-pressed={step===i} className="templateNode flex min-h-14 w-full max-w-72 items-center gap-3 rounded-lg border px-3 py-2 text-left transition-colors">
                  <span className={tile}><type.icon/></span><span className="min-w-0 flex-1"><strong className="block text-sm leading-tight">{title}</strong><span className="mt-0.5 block text-sm leading-tight text-[var(--muted)]">{description}</span></span><MoreHorizontal className="shrink-0 text-[var(--muted)]"/>
                </button>
              </div>;
            })}
          </div>
          <div className="absolute bottom-3 right-3 hidden w-20 rounded-md border border-[var(--line)] bg-[var(--surface)] p-2 sm:block" aria-hidden="true">
            {template.steps.map(([kind,title])=><span key={title} className="mx-auto my-1 block h-1 w-8 rounded-full" style={{background:StepTypes[kind].color}}/>)}
          </div>
        </div>
      </div>
      <aside className={`${frame} divide-y divide-[var(--line)]`}>
        <div className="space-y-3 p-4"><div className="flex items-center justify-between gap-2"><h2 className="text-lg font-semibold">Workflow overview</h2><Badge>{template.category}</Badge></div><p className="text-sm">{template.description}</p><div className="grid grid-cols-2 gap-2">{[[template.steps.length,"Steps"],[template.apps.length,"Apps"]].map(([value,label])=><div key={label} className={`${frame} px-3 py-2`}><b className="block text-xl text-[var(--headline)]">{value}</b><span className="text-sm text-[var(--muted)]">{label}</span></div>)}</div></div>
        <div className="space-y-3 p-4"><h3 className="text-base font-semibold">Selected step</h3><div className="flex items-center gap-2" style={{"--node":StepTypes[selected[0]].color} as React.CSSProperties}><span className={`${tile} templateNode`}><Zap/></span><div><b className="block text-sm">{selected[1]}</b><span className="text-sm text-[var(--muted)]">{StepTypes[selected[0]].label}</span></div></div><p className="text-sm">{selected[2]}.</p></div>
        <div className="space-y-3 p-4"><h3 className="text-base font-semibold">Connected apps</h3><div className="flex flex-wrap gap-2">{template.apps.map(app=><span key={app} className="flex items-center gap-2 text-sm"><BrandLogo name={app} labelled/>{app}</span>)}</div></div>
        {draft && (tested || saved) && <p role="status" className="p-4 text-sm">{saved ? "Draft saved for this preview session." : `Preview passed: ${template.steps.length} steps checked. No external apps were contacted.`}</p>}
      </aside>
    </div>
    <div className="grid gap-3 sm:grid-cols-3">
      {Templates.map((item,i)=><button key={item.name} aria-pressed={index===i} onClick={()=>{setIndex(i);setStep(0);setZoom(100);setName(item.name);setSaved(false);setTested(false)}} className={`${frame} min-h-24 p-4 text-left transition-colors hover:border-[var(--accent)] aria-pressed:border-[var(--accent)]`}><span className="mb-2 flex items-center gap-2 text-sm text-[var(--accent)]"><LayoutTemplate/>{item.category}</span><strong className="text-sm">{item.name}</strong><span className="mt-1 block text-sm text-[var(--muted)]">{item.steps.length} steps · {item.apps.length} apps</span></button>)}
    </div>
  </section>;
}
