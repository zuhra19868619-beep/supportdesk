import {useCallback,useEffect,useRef,useState} from "react"
import {AlertTriangle,Bot,CheckCircle2,CircleSlash,Hand,RefreshCw,Search} from "lucide-react"
import {api} from "./api"
import "./tokens.css"

const OUTCOME={ok:["Выполнено",CheckCircle2],handoff:["Передано человеку",Hand],blocked:["Заблокировано",CircleSlash],error:["Ошибка",AlertTriangle]}
const KIND={answer:"Ответ",clarify:"Уточнение",greeting:"Приветствие",thanks:"Благодарность",handoff:"Передача менеджеру",draft:"Черновик",analysis:"Анализ (чтение)",send:"Отправка по подтверждению"}
const when=v=>new Date(v).toLocaleString("ru-RU",{day:"2-digit",month:"2-digit",hour:"2-digit",minute:"2-digit",second:"2-digit"})

export default function AgentLog(){
  const [f,setF]=useState({from:"",to:"",customer:"",agent:"",kind:"",outcome:""})
  const [rows,setRows]=useState([]),[next,setNext]=useState(null),[meta,setMeta]=useState({agents:[],kinds:[]})
  const [loading,setLoading]=useState(true),[error,setError]=useState(""),[loaded,setLoaded]=useState(false)
  const seq=useRef(0)
  const query=useCallback(extra=>"/control/?view=agent_log"+Object.entries({...f,...extra}).filter(([,v])=>v).map(([k,v])=>"&"+k+"="+encodeURIComponent(v)).join(""),[f])
  const load=useCallback(async(more)=>{
    const id=++seq.current
    setLoading(true);setError("")
    try{
      const d=await api(query(more?{before:more}:{}))
      if(id!==seq.current)return
      setRows(r=>more?[...r,...d.items]:d.items);setNext(d.next);setMeta({agents:d.agents,kinds:d.kinds});setLoaded(true)
    }catch(e){if(id===seq.current)setError(e.message||"Не удалось загрузить журнал")}
    finally{if(id===seq.current)setLoading(false)}
  },[query])
  useEffect(()=>{const t=setTimeout(()=>load(),f.customer?350:0);return()=>clearTimeout(t)},[load,f.customer])
  const set=k=>e=>setF(v=>({...v,[k]:e.target.value}))
  return <div className="tk" aria-busy={loading}>
    <div className="tk-bar-top">
      <label><Search size={14} aria-hidden/><input placeholder="Клиент" value={f.customer} onChange={set("customer")}/></label>
      <label>С<input type="date" value={f.from} max={f.to||undefined} onChange={set("from")}/></label>
      <label>По<input type="date" value={f.to} min={f.from||undefined} onChange={set("to")}/></label>
      <select value={f.agent} onChange={set("agent")} aria-label="Агент"><option value="">Все агенты</option>{meta.agents.map(a=><option key={a}>{a}</option>)}</select>
      <select value={f.kind} onChange={set("kind")} aria-label="Тип действия"><option value="">Все действия</option>{meta.kinds.map(k=><option key={k} value={k}>{KIND[k]||k}</option>)}</select>
      <select value={f.outcome} onChange={set("outcome")} aria-label="Результат"><option value="">Любой результат</option>{Object.entries(OUTCOME).map(([k,[t]])=><option key={k} value={k}>{t}</option>)}</select>
      <button className="tk-refresh" onClick={()=>load()} disabled={loading}><RefreshCw size={15} className={loading?"spin":""}/> Обновить</button>
    </div>
    {error&&<p role="alert" className="tk-alert"><AlertTriangle size={16}/> {error} <button onClick={()=>load()}>Повторить</button></p>}
    {!loaded&&loading&&<div className="tk-skeleton" aria-label="Загрузка"><i/><i/></div>}
    {loaded&&!rows.length&&<p className="tk-empty">Действий ИИ по выбранным условиям нет.</p>}
    <ol className="tk-feed">
      {rows.map(r=>{const [label,Icon]=OUTCOME[r.outcome]||[r.outcome,Bot];return <li key={r.id} className={"tk-event "+r.outcome}>
        <span className="tk-dot"><Icon size={15} aria-hidden/></span>
        <div>
          <p><b>{KIND[r.kind]||r.kind}</b> · {label}<small> · {when(r.created)}</small></p>
          <p>{r.summary}</p>
          <p className="tk-chips"><span>агент: {r.agent}</span>{r.customer&&<span>клиент: {r.customer}</span>}{r.ticket&&<span>обращение #{r.ticket}</span>}
            {r.sources.map((s,i)=><span key={i} className="src">источник: {s.title}</span>)}</p>
        </div>
      </li>})}
    </ol>
    {next&&<button onClick={()=>load(next)} disabled={loading}>Показать ещё</button>}
    <p className="tk-foot">Журнал только для чтения. В нём нет скрытых рассуждений модели, паролей, кодов и ключей.</p>
  </div>
}
