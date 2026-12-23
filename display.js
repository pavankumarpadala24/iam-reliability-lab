const el=id=>document.getElementById(id);
const labels=['Normal','Login spike','Slow directory','Certificate due','Outage','Outage + certificate'];
const maxes=[100,2500,2000,120,1], suffixes=['%',' ms',' ms',' days',''];
const names=['Failed logins','Login latency (p95)','Directory lookup','Certificate validity','Directory readiness'];
const format=(i,v)=>i===4?(v?'Ready':'Unavailable'):v+suffixes[i];
const inputs=names.map((name,i)=>{
  const div=document.createElement('div');div.className='control';
  div.innerHTML='<div class="row"><label for="s'+i+'">'+name+'</label><output for="s'+i+'" id="v'+i+'"></output></div><input type="range" min="0" max="'+maxes[i]+'" id="s'+i+'">';
  el('controls').append(div);
  const input=el('s'+i);
  input.addEventListener('input',()=>render(-1));return input;
});
const buttons=labels.map((label,i)=>{
  const b=document.createElement('button');b.textContent=label;b.addEventListener('click',()=>loadSample(i));
  el('buttons').append(b);return b;
});
function loadSample(i){inputs.forEach((control,k)=>control.value=model.presets[i][k]);render(i);}
function render(selected){
  buttons.forEach((b,i)=>b.setAttribute('aria-pressed',String(i===selected)));
  const values=inputs.map((input,i)=>{
    const value=Number(input.value);el('v'+i).textContent=format(i,value);
    input.setAttribute('aria-valuetext',format(i,value));return value;
  });
  const result=assess(values);
  el('decision').dataset.status=result.decision;
  el('decision').textContent={normal:'Normal',supported:'Rule agrees',review:'Needs review',watch:'Watch'}[result.decision];
  el('outcome').textContent=result.reason;
  el('ranking').innerHTML=result.rank.map(({name,p})=>'<div class="result"><div class="row"><span>'+name+'</span><span>'+(100*p).toFixed(1)+'%</span></div><div class="bar"><i style="width:'+p*100+'%"></i></div></div>').join('');
  const {i,ref,drop}=result.changes[0];
  el('evidence').textContent=drop>0.005?'Changing only '+names[i].toLowerCase()+' to '+format(i,ref)+' lowers the leading score by '+(100*drop).toFixed(1)+' percentage points. This measures sensitivity. A root cause needs independent verification.':'No individual reset strongly lowers the leading score. Review the readings together.';
  el('alerts').textContent=result.rules.length?'Active rules · '+result.rules.join(' / '):'No threshold alerts';
  const topics=result.decision==='watch'?[result.rank[0].name]:result.rules;
  el('procedures').innerHTML=topics.map(topic=>{
    const [severity,text]=model.book[topic];
    return '<div class="procedure"><h3>'+(result.decision==='watch'?'Candidate':severity)+' · '+topic+'</h3><p>'+text+'</p><a href="https://github.com/pavankumarpadala24/iam-reliability-lab/blob/main/monitor.py">Source · monitor.py</a></div>';
  }).join('');
}
loadSample(2);
