const assert = require("node:assert/strict")
const src = require("fs").readFileSync("panel/ov_online_badge.js","utf8")
const begin = src.indexOf("  if (window.__opTone) return;")
const end = src.indexOf("  window.__opTone = C;",begin)
let css
new Function("window","document",src.slice(begin,end))({},{
  createElement:()=>({}),head:{appendChild:s=>css=s.textContent}
})
assert(css.includes("#17ddec") && css.includes("data-op-theme=\"neon\""))
for(const t of ["gold","emerald","cyan","ivory","crimson","amethyst"]) assert(css.includes('data-op-theme="'+t+'"'))
const restore = new Function("localStorage","apply",src.slice(src.indexOf("  function restoreSOTheme"),src.indexOf("  if (document.body) restoreSOTheme"))+"restoreSOTheme()")
for (const [prefs,expected] of [[{},"neon"],[{theme:"light"},null],[{op_ui_theme_v16:"gold"},null],[{op_ui_theme_v16:"neon"},"neon"]]) {
 let actual=null
 restore({getItem:key=>prefs[key]},v=>actual=v)
 assert.equal(actual,expected)
}
console.log("Theme OK")
