import { useState } from "react";
import { ArrowRight, Check, Lightbulb, RefreshCcw, Sparkles, WandSparkles, X } from "lucide-react";
import { cx } from "@/lib/cx";
import { type Screen } from "@/lib/screens";
import { Button, Badge, IconTile , SampleBadge } from "@/components/ui";

export function RunDetail({ go }: { go:(s:Screen)=>void }) {
  const [fixed,setFixed]=useState(false);
  return <><div className="runHeader"><Button variant="ghost" onClick={()=>go("runs")}><ArrowRight className="back"/> Runs</Button><div><h1>GST invoice email</h1><code>run_9F41Z</code> <SampleBadge /></div><Badge tone={fixed?"success":"error"}>{fixed?<><Check/> Success</>:<><X/> Failed</>}</Badge><span>4.2s · 12 Dec 2026, 3:40 PM IST</span><Button variant="secondary" onClick={()=>setFixed(true)}><RefreshCcw/> Retry run</Button></div><div className="runDetail"><section className="runTimeline"><div className="liveLine"><Badge tone="success"><span className="pulse"/> Live updates</Badge><span>All events shown in IST</span></div>{[["Razorpay payment received","Trigger","320ms"],["Fetch order details","HTTP request","840ms"],["Create GST invoice","Document","1.2s"],["Send invoice email","Gmail","1.8s"]].map(([a,b,c],i)=><div className={cx("step",i===3&&!fixed&&"failed")} key={a}><span className="stepDot">{i===3&&!fixed?<X/>:<Check/>}</span><div><b>{a}</b><span>{b}</span></div><small>{c}</small>{i===3&&!fixed&&<div className="stepError"><code>EMAIL_ADDRESS_REJECTED</code><p>Recipient address “kavya@nilgirilabs,com” is invalid.</p></div>}</div>)}</section><section className="runInspector">{!fixed?<div className="aiExplain"><div><IconTile><Sparkles/></IconTile><span><b>Why did this fail?</b><small>Plain-language explanation from FlowPilot AI</small></span></div><h3>The customer’s email address contains a typo.</h3><p>The address uses a comma before “com”, so Gmail rejected it before sending. No email was delivered and it is safe to retry.</p><div className="suggestion"><Lightbulb/><div><b>Suggested fix</b><span>Replace <code>nilgirilabs,com</code> with <code>nilgirilabs.com</code></span></div></div><div><Button variant="secondary">View source data</Button><Button onClick={()=>setFixed(true)}><WandSparkles/> Apply fix & retry</Button></div></div>:<div className="successState"><IconTile tone="green"><Check/></IconTile><h2>Run completed successfully</h2><p>The email address was corrected and the GST invoice was delivered at 3:46 PM IST.</p><Button onClick={()=>go("dashboard")}>Back to dashboard</Button></div>}<article className="panel logPanel"><div className="tabs"><button className="active">Input</button><button>Output</button><button>Logs</button></div><pre>{`{
  "customer": "Kavya Nair",
  "invoice": "INV-2026-1842",
  "amount": "₹8,450.00",
  "gst": "18%",
  "email": "kavya@nilgirilabs${fixed?".":","}com"
}`}</pre></article></section></div></>;
}
