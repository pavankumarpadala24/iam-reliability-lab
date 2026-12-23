// Leaf arrays have five class weights. Split nodes hold feature, threshold, left, right.
function predict(values) {
  const p=model.classes.map(()=>0);
  for(let node of model.trees) {
    while(node.length===4) node=node[values[node[0]]<=node[1]?2:3];
    node.forEach((x,i)=>p[i]+=x/model.trees.length);
  }
  return p;
}
function assess(values) {
  const [failed,latency,lookup,days,ready]=values;
  const rules=[];
  if(!ready) rules.push('Directory outage');
  else {
    if(failed>=model.limits.failed) rules.push('Login failures');
    if(latency>=model.limits.latency) rules.push('Directory latency');
  }
  if(days<=14) rules.push('Certificate expiry');
  const scores=predict(values);
  const rank=scores.map((p,i)=>({p,i,name:model.classes[i]})).sort((a,b)=>b.p-a.p);
  const best=rank[0],label=best.name;
  let decision,reason;
  if(rules.length>1) {decision='review';reason='Two independent alerts need attention. Review both procedures.';}
  else if(best.p<model.score||best.p-rank[1].p<model.gap) {decision='review';reason='The model has no clear winner. Ask an operator to investigate.';}
  else if(rules.length&&rules[0]!==label) {decision='review';reason='The rule and the model disagree. Keep the alert open.';}
  else if(label==='Normal') {decision='normal';reason='No rule fired. Continue monitoring.';}
  else if(!rules.length) {decision='watch';reason='Only the model flagged this. Check another observation.';}
  else {decision='supported';reason='The alert and the model agree. Confirm the evidence before acting.';}
  const changes=model.reference.map((ref,i)=>{
    const alternative=values.slice();alternative[i]=ref;
    return {i,ref,drop:best.p-predict(alternative)[best.i]};
  }).sort((a,b)=>b.drop-a.drop);
  return {rank,rules,decision,reason,changes};
}
