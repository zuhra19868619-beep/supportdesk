import {useState} from "react"
import {post} from "./api"
const modes={rewrite:"Улучшить",grammar:"Грамматика",polite:"Вежливее",short:"Короче",detail:"Подробнее",simple:"Проще",formal:"Официально",uz:"O‘zbek",en:"English",ru:"Русский",verify:"Проверить по базе"}
export default function DraftTools({ticket,text,apply}){
  const [mode,choose]=useState("rewrite")
  const [data,set]=useState(null),[busy,wait]=useState(false),[error,warn]=useState("")
  async function run(){
    wait(true);warn("")
    try{
      const answer=await post("/desk/write/",{ticket,text,mode})
      set({original:text,mode,body:answer.text})
    }catch(e){warn(e.message)}
    finally{wait(false)}
  }
  return <details className="ops" style={{maxHeight:"32dvh",overflow:"auto",flexShrink:0}}>
    <summary>✧ Помощник редактора</summary>
    <small>При запуске текст обрабатывает Cloudflare.</small>
    <select disabled={busy} value={mode} onChange={e=>{choose(e.target.value);set(null)}}>
      {Object.entries(modes).map(([k,v])=><option key={k} value={k}>{v}</option>)}
    </select>
    <button disabled={busy} onClick={run}>{busy?"Обработка…":data?"Другой вариант":"Запустить"}</button>
    {error&&<p role="alert">{error}</p>}
    {data&&<section><p>{data.body}</p>
      {data.original!==text?<small>Черновик изменён. Запустите ещё раз.</small>:data.mode!=="verify"&&<button disabled={busy} onClick={()=>{apply(data.body);set(null)}}>Применить</button>}
      <button disabled={busy} onClick={()=>set(null)}>Оставить оригинал</button>
    </section>}
  </details>
}