(() => {
  const $ = id => document.getElementById(id);
  const form = $('entry'), fields=form.elements;
  const bank=fields.bank_account_id;
  const paise = value => {
    const [whole,part=''] = String(value||0).replace('-','').split('.');
    if (!/^\d*$/.test(whole+part)) return 0n;
    return (String(value).startsWith('-')?-1n:1n)*(BigInt(whole)*100n+BigInt((part+'00').slice(0,2)));
  };
  const money = n => {
    const abs = n<0n?-n:n;
    return (n<0n?'−':'')+'₹'+(abs/100n).toLocaleString('en-IN')+'.'+String(abs%100n).padStart(2,'0');
  };
  let previousBank;
  function preview(){
    const cash=fields.payment_mode.value==='Cash', cheque=fields.payment_mode.value==='Cheque';
    if(bank.selectedOptions[0]?.dataset.cash==='no')previousBank=bank.value;
    for(const option of bank.options){
      option.hidden=option.disabled=(option.dataset.cash==='yes')!==cash;
    }
    const allowed=[...bank.options].filter(o=>!o.disabled);
    bank.value=(allowed.find(o=>o.value===previousBank)||allowed[0])?.value||'';
    const opt=bank.selectedOptions[0];
    $('needsBank').hidden=!!opt;
    $('chequeLabel').hidden=!cheque; fields.cheque_number.required=cheque;
    $('utrLabel').hidden=cash;
    $('nameLabel').hidden=!!fields.customer_id.value;
    const credit=fields.direction.value==='credit';
    const amount=paise(fields.amount.value)*(credit?1n:-1n);
    $('previewAmount').textContent=money(amount);
    $('previewType').textContent=credit?'Money in':'Money out';
    $('previewAccount').textContent=opt?.textContent||'—';
    $('previewMode').textContent=fields.payment_mode.value;
    const before=paise(opt?.dataset.value);
    const reverse=bank.value===form.dataset.oldBank?paise(form.dataset.oldValue):0n;
    $('before').textContent=opt?money(before):'—';
    $('after').textContent=opt?money(before+amount-reverse):'—';
  }
  form.addEventListener('input',preview);
  form.addEventListener('change',preview);
  form.addEventListener('reset',()=>setTimeout(()=>{previousBank=null;preview();},0));
  preview();
})();
