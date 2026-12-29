// Run on a local page you are allowed to inspect. Review labels before sharing.
(() => {
 const elements = []
 for (const e of document.querySelectorAll('button,a[href],input,select,textarea,[role="button"]')) {
  const r=e.getBoundingClientRect(), s=getComputedStyle(e)
  if(!r.width||!r.height||s.visibility==='hidden'||!Number(s.opacity)||r.bottom<0||r.top>=innerHeight)continue
  const top=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)
  elements.push({label:(e.ariaLabel||e.innerText||e.labels?.[0]?.innerText||e.title||'').trim().slice(0,90),
   role:e.getAttribute('role')||e.tagName.toLowerCase(),x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
   style:[s.fontSize,s.fontWeight,s.color,s.backgroundColor,s.borderRadius].join(' / '),
   overflow:e.scrollWidth>e.clientWidth+1&&s.overflowX==='hidden',occluded:!!top&&!e.contains(top)})
 }
 const a=document.createElement('a')
 a.download='ui.json';a.href=URL.createObjectURL(new Blob([JSON.stringify({width:innerWidth,elements},null,2)],{type:'application/json'}))
 a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)
})()
