import {useState} from "react"
import {api,post} from "./api"
export default function Incident({item,jump,refresh}){
  const [data,set]=useState(null),[busy,lock]=useState(false),[error,warn]=useState("")
  const [ids,pick]=useState([]),[text,write]=useState(""),[key,renew]=useState("")
  async function action(op,value){
    if(busy)return
    warn("");lock(true)
    try{
      if(op){
        await post("/control/",{id:item.pk,op:"incident_"+op,value})
        if(op==="message"){write("");renew("");pick([])}
        refresh(v=>v+1)
      }
      const next=await api("/control/?view=incident_detail&id="+item.pk)
      set(next)
      pick(old=>old.filter(id=>next.cases.some(c=>c.id===id)))
    }catch(e){warn(e.message)}finally{lock(false)}
  }
  function send(){
    if(!confirm("Отправить сообщение в обращения: "+ids.join(", ")+"?"))return
    const token=key||crypto.randomUUID()
    renew(token);action("message",{key:token,text,ids,confirm:true})
  }
  return <div>
    <button disabled={busy} onClick={()=>data?set(null):action()}>{data?"Свернуть":"Связанные обращения и история"}</button>
    {error&&<p role="alert">{error}</p>}
    {data&&<fieldset disabled={busy}>
      <label>Ответственный<select value={data.owner||""} onChange={e=>action("owner",e.target.value)}>
      <option value="" disabled>Не назначен</option>{data.staff.map(x=><option key={x.id} value={x.id}>{x.username}</option>)}</select></label>
      <form onSubmit={e=>{e.preventDefault();action("link",e.target.ticket.value)}}><input required type="number" min="1" name="ticket" placeholder="№ обращения"/><button>Связать</button></form>
      <small>Последние 100 обращений. Выберите до 50 для общего ответа.</small>
      {data.cases.map(t=><div key={t.id}>
        <input type="checkbox" aria-label={"Выбрать "+t.id} checked={ids.includes(t.id)} onChange={e=>{renew("");pick(e.target.checked?[...ids,t.id]:ids.filter(i=>i!==t.id))}}/>
        <button onClick={()=>jump(t.id)}>#{t.id} · {t.title}</button>
        <button onClick={()=>{if(confirm("Исключить из группы без удаления?"))action("unlink",t.id)}}>Исключить</button></div>)}
      <textarea value={text} maxLength={2000} placeholder="Общий ответ" onChange={e=>{renew("");write(e.target.value)}}/>
      <button disabled={!ids.length||ids.length>50||!text.trim()} onClick={send}>Подтвердить отправку · {ids.length}</button>
      {data.events.map((ev,i)=><p key={i}>{new Date(ev.created).toLocaleString()} · {ev.actor__username||"Система"} · {ev.detail}</p>)}
    </fieldset>}
  </div>
}