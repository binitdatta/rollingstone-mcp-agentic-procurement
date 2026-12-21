/* Academy 2.0 educational calculators: no network or business mutations. */
(()=>{'use strict';
 const money=x=>x.toLocaleString('en-US',{style:'currency',currency:'USD',minimumFractionDigits:2,maximumFractionDigits:6});
 function compute(kind,v){
  if(Object.values(v).some(x=>!Number.isFinite(x)||x<0)) throw Error('Enter nonnegative finite numbers.');
  if(kind==='replenishment'){
   if(![v.available,v.target,v.open,v.credible,v.multiple].every(Number.isSafeInteger)||v.multiple<1||v.credible>v.open)throw Error('Use whole units, a positive multiple, and credible supply no larger than open PO supply.');
   const gross=Math.max(0,v.target-v.available), opt=Math.max(0,gross-v.open), con=Math.max(0,gross-v.credible);
   return `Gross deficit: ${gross} units | Optimistic: ${opt} | Conservative: ${con} | Rounded conservative: ${Math.ceil(con/v.multiple)*v.multiple}. Not purchase authorization.`;
  }
  if(kind==='authority'){
   if(!Number.isSafeInteger(v.qty)||!Number.isSafeInteger(v.prior)||v.qty<1||v.price<=0)throw Error('Use positive whole quantity and price, and whole prior quantity.');
   const totalQ=v.qty+v.prior, amount=Math.round(v.qty*v.price*100)/100, totalA=Math.round((amount+v.priorAmount)*100)/100;
   if(!Number.isSafeInteger(totalQ)||!Number.isFinite(totalA))throw Error('Exposure exceeds simulator range.');
   const tier=totalQ<=100&&totalA<=2500?'Autonomous eligible':totalQ<=500&&totalA<=10000?'Procurement Manager':totalQ<=2000&&totalA<=50000?'Procurement Director':'Executive review or blocked';
   return `${tier} | Current ${money(amount)} | Aggregate ${totalQ} units / ${money(totalA)}. Threshold illustration only; sourcing, risk, quorum and grants still apply.`;
  }
  if(kind==='budget'){
   const a=v.allocated-v.reserved-v.committed;if(a<0)throw Error('Reserved plus committed exceeds allocation.');return `Available: ${money(a)} | Reserved: ${money(v.reserved)} | Committed: ${money(v.committed)}.`;
  }
  if(kind==='cost'){
   if(![v.input,v.output,v.cacheWrite,v.cacheRead].every(Number.isSafeInteger))throw Error('Token counts must be whole numbers.');
   const cost=(v.input*v.inRate+v.output*v.outRate+v.cacheWrite*v.writeRate+v.cacheRead*v.readRate)/1e6;
   if(!Number.isFinite(cost))throw Error('Cost exceeds simulator range.');return `Illustrative estimated cost: ${money(cost)}. Use actual provider usage and versioned rates for enforcement.`;
  }
  throw Error('Unknown teaching lab.');
 }
 function quorum(state,action){
  if(action==='reset')return {votes:[],status:'PENDING'};
  if(state.status!=='PENDING')return state;
  if(action==='reject')return {...state,status:'REJECTED'};
  if(!['vote1','vote2'].includes(action)||state.votes.includes(action))return state;
  const votes=[...state.votes,action];return {votes,status:votes.length===2?'APPROVED':'PENDING'};
 }
 // CommonJS export is used only by the offline regression test.
 if(typeof module!=='undefined'&&module.exports)module.exports={compute,quorum};
 if(typeof document==='undefined')return;
 document.querySelectorAll('[data-av2]').forEach(root=>{
  const out=root.querySelector('[data-result]'), kind=root.dataset.av2;let state={votes:[],status:'PENDING'};
  function render(){try{
   if(kind==='quorum'){
    const reserved=state.status==='PENDING'?800:0, committed=state.status==='APPROVED'?800:0;
    out.textContent=`${state.status} · ${state.votes.length}/2 distinct votes · Available ${money(3000-reserved-committed)} · Reserved ${money(reserved)} · Committed ${money(committed)}`;
    root.querySelectorAll('[data-action]').forEach(b=>{const a=b.dataset.action;b.disabled=a!=='reset'&&(state.status!=='PENDING'||state.votes.includes(a));});
   }else{const v={};root.querySelectorAll('[data-field]').forEach(f=>v[f.dataset.field]=f.value.trim()===''?NaN:Number(f.value));out.textContent=compute(kind,v);}
  }catch(e){out.textContent=e.message;}}
  root.addEventListener('input',render);root.addEventListener('click',e=>{const b=e.target.closest('[data-action]');if(b&&kind==='quorum'){state=quorum(state,b.dataset.action);render();}});render();
 });
})();
