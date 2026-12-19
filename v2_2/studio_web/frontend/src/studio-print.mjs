export function printStudioContract(mode='owner',win=window,doc=document) {
 const previous=doc.documentElement.dataset.studioPrint;
 doc.documentElement.dataset.studioPrint=mode==='client'?'contract-client':'contract-owner';
 let timer;
 const cleanup=()=>{clearTimeout(timer);if(previous===undefined)delete doc.documentElement.dataset.studioPrint;else doc.documentElement.dataset.studioPrint=previous;win.removeEventListener('afterprint',cleanup);};
 win.addEventListener('afterprint',cleanup);
 timer=setTimeout(cleanup,30000);
 try {win.print();} catch(error){cleanup();throw error;}
}
