chrome.action.onClicked.addListener(async tab => {
  const target = {tabId:tab.id}
  const [state] = await chrome.scripting.executeScript({target,func:()=>{
    if (!document.querySelector('body.op-sk #app, #app .ov-vitals')) return 'unknown'
    return document.documentElement.toggleAttribute('data-sopr') ? 'on' : 'off'
  }})
  if (state.result === 'on') await chrome.scripting.insertCSS({target,files:['neon.css'],origin:'USER'})
  if (state.result === 'off') await chrome.scripting.removeCSS({target,files:['neon.css'],origin:'USER'})
  await chrome.action.setBadgeText({tabId:tab.id,text:state.result==='unknown'?'?':state.result==='on'?'ON':''})
})