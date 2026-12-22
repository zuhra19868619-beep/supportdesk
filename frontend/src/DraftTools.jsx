import {useState} from "react"
import {post} from "./api"
import {soften} from "./warning"
const modes={grammar:"Грамматика",polite:"Вежливее",short:"Короче",detail:"Подробнее",simple:"Проще",formal:"Официально",uz:"O‘zbek",en:"English",ru:"Русский",verify:"Проверить по базе"}
export default function DraftTools({ticket,text,apply}){
  const [mode,choose]=useState("grammar")
  const [preview,show]=useState(null)
  const soft=soften(text)
  const [data,set]=useState(null),[busy,wait]=useState(false),[error,warn]=useState("")
  async function run(){
    wait(true);warn("")
    try{
      const answer=await post("/desk/write/",{ticket,text,mode})
      set({original:text,mode,body:answer.text})
    }catch(e){warn(e.message)}
    finally{wait(false)}
  }
  return <>
    {soft!==text && <div className="softDraft">
      {preview===text?<><p>{soft}</p>
        <button type="button" onClick={()=>{apply(soft);show(null)}}>Применить</button>
        <button type="button" onClick={()=>show(null)}>Оставить оригинал</button></>:
        <button type="button" onClick={()=>{show(text);set(null)}}>Смягчить тон</button>}
    </div>}
    <details className="ops" style={{maxHeight:"32dvh",overflow:"auto",flexShrink:0}}>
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
  </details></>
}