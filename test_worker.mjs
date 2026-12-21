import worker from "./worker.mjs";
import { DatabaseSync } from "node:sqlite";
import { createHmac,randomBytes } from "node:crypto";
import assert from "node:assert/strict";
const db = new DatabaseSync(":memory:");
const env = { BMC_SIGNING_SECRET:randomBytes(32).toString("hex"), COFFEE_READ_TOKEN:randomBytes(32).toString("hex"),
  DB:{prepare(sql){let q=db.prepare(sql),args=[]; return {bind(...a){args=a;return this},
    run(){return q.run(...args)},all(){return {results:q.all(...args)}}}}}};
const request=(route,args)=>worker.fetch(new Request("https://example.org/"+route,args),env);
const get=()=>request("receipts",{headers:{Authorization:"Bearer "+env.COFFEE_READ_TOKEN}}).then(r=>r.json());
const data={id:1,object:"payment",status:"succeeded",refunded:"false",amount:15,currency:"USD",
  created_at:1719825600,supporter_name:"Sample",supporter_name_type:"default",note_hidden:"false",supporter_email:"private@example.org"};
const send=(extra={},valid=true)=>{
 const body=JSON.stringify({type:"donation.created",live_mode:true,data,...extra});
 const signature=createHmac("sha256",env.BMC_SIGNING_SECRET).update(body).digest("hex");
 return request("webhook",{method:"POST",body:valid?body:body+" ",headers:{"x-signature-sha256":signature}});
};
assert.equal((await request("health")).status,200);
assert.equal((await request("receipts")).status,401);
assert.equal((await send({},false)).status,401);
assert.equal((await send({live_mode:false})).status,200);
await send({type:"recurring_donation.started"});
assert.deepEqual((await get()).receipts,[]);
await send(); await send();
assert.equal((await get()).receipts.length,1);
assert.equal((await get()).receipts[0].amount,"15");
assert.doesNotMatch(JSON.stringify(await get()),/Sample|example.org/);
await send({type:"donation.refunded"}); await send();
assert.equal((await get()).receipts[0].refunded,1);
await send({data:{...data,id:2,supporter_name:"Someone"}});
assert.equal((await get()).receipts[1].anonymous,1);
await send({type:"donation.refunded",data:{...data,id:3}});
await send({data:{...data,id:3}});
assert.equal((await get()).receipts[2].refunded,1);
assert.equal((await send({data:{...data,id:4,amount:-3}})).status,400);
console.log("Webhook and SQLite tests passed.");
