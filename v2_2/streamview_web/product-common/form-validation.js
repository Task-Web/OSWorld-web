'use strict';
(()=>{
 function initialize(){document.querySelectorAll('form').forEach(form=>form.noValidate=true);}
 new MutationObserver(initialize).observe(document.documentElement,{childList:true,subtree:true});initialize();
 document.addEventListener('submit',event=>{
  const form=event.target;if(!(form instanceof HTMLFormElement))return;
  const field=[...form.elements].find(field=>field.willValidate&&!field.validity.valid);
  form.querySelector('.english-form-error')?.remove();if(!field)return;
  event.preventDefault();event.stopImmediatePropagation();
  const label=field.getAttribute('aria-label')||field.name?.replaceAll('_',' ')||'this field';
  const error=document.createElement('p');error.className='english-form-error';error.setAttribute('role','alert');error.style.cssText='color:#b3261e;font:13px/1.5 Arial,sans-serif;padding:10px 14px;background:#fce8e6;border-radius:5px;margin:10px;';
  error.textContent=field.validity.valueMissing?'Please complete '+label+'.':field.validity.rangeOverflow?'Choose '+label+' at or below '+field.max+'.':field.validity.rangeUnderflow?'Choose '+label+' at or above '+field.min+'.':'Please enter a valid value for '+label+'.';form.append(error);field.focus();
 },true);
})();
