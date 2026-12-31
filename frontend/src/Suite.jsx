import {useEffect,useState} from "react"
import {AlertTriangle,ArrowLeft,Bot,FlaskConical,LogIn,MessageSquare,RefreshCw,ShieldCheck,Sparkles,Trash2,User as UserIcon,UserCog,Ticket as TicketIcon} from "lucide-react"
import {api,post} from "./api"
import "./tokens.css"

const when=v=>v?new Date(v).toLocaleString("ru-RU",{day:"2-digit",month:"2-digit",year:"2-digit",hour:"2-digit",minute:"2-digit"}):"нет данных"
const STATUS={confirmed:"подтверждено",inferred:"предположение"}
const ICON={security:LogIn,ticket:TicketIcon,customer:UserIcon,staff:UserCog,ai:Bot}

function useLoad(path){
  const [data,setData]=useState(null),[error,setError]=useState(""),[tick,setTick]=useState(0)
  useEffect(()=>{
    let live=true
    const t=setTimeout(async()=>{
      try{const d=await api(path);if(live){setData(d);setError("")}}catch(e){if(live)setError(e.message||"Ошибка загрузки")}
    },0)
    return()=>{live=false;clearTimeout(t)}
  },[path,tick])
  return [data,error,()=>setTick(n=>n+1),setData]
}
function Err({error,retry}){return error?<p role="alert" className="tk-alert"><AlertTriangle size={16}/> {error} <button onClick={retry}>Повторить</button></p>:null}
function Skeleton(){return <div className="tk-skeleton" aria-label="Загрузка"><i/><i/></div>}
function useAct(){
  const [busy,setBusy]=useState(false),[err,setErr]=useState("")
  const run=async(body)=>{setBusy(true);setErr("");try{return await post("/suite/",body)}catch(e){setErr(e.message||"Не удалось выполнить");return null}finally{setBusy(false)}}
  return [run,busy,err]
}

export function Clients(){
  const [q,setQ]=useState(""),[open,setOpen]=useState(null)
  const [list,error,retry]=useLoad("/suite/?view=customers&q="+encodeURIComponent(q))
  if(open)return <Card id={open} back={()=>setOpen(null)}/>
  return <div className="tk">
    <div className="tk-bar-top"><label>Клиент<input placeholder="Поиск по имени" value={q} onChange={e=>setQ(e.target.value)}/></label></div>
    <Err error={error} retry={retry}/>
    {!list&&!error&&<Skeleton/>}
    {list&&!list.length&&<p className="tk-empty">Клиентов не найдено.</p>}
    <ol className="tk-feed">{list?.map(c=><li key={c.id} className="tk-event"><span className="tk-dot"><UserIcon size={15}/></span>
      <div><p><button onClick={()=>setOpen(c.id)}>{c.username}</button></p><p>Обращений: {c.n} · открытых: {c.open} · последний вход: {when(c.last_login)}</p></div></li>)}</ol>
  </div>
}

function Card({id,back}){
  const [data,error,retry,setData]=useLoad("/suite/?view=card&id="+id)
  const [act,busy,err]=useAct()
  const apply=async(body)=>{const r=await act({...body,user:id});if(r)setData(r)}
  return <div className="tk">
    <div className="tk-bar-top"><button onClick={back}><ArrowLeft size={14}/> К списку</button>
      <button className="tk-refresh" disabled={busy} onClick={()=>apply({op:"profile_rebuild"})}><RefreshCw size={15}/> Пересчитать</button></div>
    <Err error={error||err} retry={retry}/>
    {!data&&!error&&<Skeleton/>}
    {data&&<div className="tk-body">
      <section className="tk-panel"><h3>{data.customer.username}</h3>
        <p>Клиент с {when(data.customer.joined)}</p>
        <div className="tk-grid">
          <article className="tk-card"><header>Вход</header><b>{data.summary.last_google?"Google: "+when(data.summary.last_google):when(data.summary.last_login)}</b>
            <small>{data.summary.last_google?"Источник: журнал безопасности ("+data.summary.google_event+")":"Источник: последний вход аккаунта"}</small></article>
          <article className="tk-card"><header>Обращения</header><b className="tk-big">{data.summary.tickets}</b><p>открытых: {data.summary.open}</p></article>
        </div></section>
      <section className="tk-panel"><h4><Sparkles size={14}/> AI Insights</h4>
        {!data.insights.length&&!data.facts.length&&<p className="tk-empty">Недостаточно данных</p>}
        {data.insights.map(i=><div key={i.key} className="tk-insight"><div><b>{i.text}</b><small> · {STATUS[i.status]||i.status} · {i.basis} · на {when(i.as_of)}</small></div>
          <button disabled={busy} title="Убрать из памяти" onClick={()=>apply({op:"profile_clear",field:i.key})}><Trash2 size={13}/></button></div>)}
        <div className="tk-chips">{["ru","uz","en"].map(l=><button key={l} disabled={busy} onClick={()=>apply({op:"profile_set",field:"language",value:l})}>Язык: {l}</button>)}
          {["short","detailed"].map(b=><button key={b} disabled={busy} onClick={()=>apply({op:"profile_set",field:"brevity",value:b})}>{b==="short"?"Кратко":"Подробно"}</button>)}</div>
        {data.facts.map(f=><div key={f.id} className="tk-insight"><div>{f.text}<small> · {STATUS[f.status]} · на {when(f.as_of)}</small></div>
          <button disabled={busy} title="Удалить факт" onClick={()=>apply({op:"fact_hide",id:f.id})}><Trash2 size={13}/></button></div>)}
        {data.next_step&&<p><b>Рекомендуемый шаг:</b> {data.next_step.text} <small>(предположение на {when(data.next_step.as_of)})</small></p>}
        <p className="tk-foot">{data.note}</p></section>
      <section className="tk-panel"><h4>Лента событий</h4>
        {!data.events.length&&<p className="tk-empty">Событий пока нет.</p>}
        <ol className="tk-feed">{data.events.map((e,i)=>{const I=ICON[e.kind]||MessageSquare;return <li key={i} className="tk-event"><span className="tk-dot"><I size={15}/></span>
          <div><p><b>{e.title}</b></p><p className="tk-chips"><span>{when(e.at)}</span><span>источник: {e.source}</span></p></div></li>})}</ol></section>
    </div>}
  </div>
}

export function Quality(){
  const [d,error,retry]=useLoad("/suite/?view=quality")
  const [act,busy,err]=useAct()
  const [f,setF]=useState({question:"",answer:"",article:""}),[done,setDone]=useState("")
  return <div className="tk">
    <Err error={error||err} retry={retry}/>
    {!d&&!error&&<Skeleton/>}
    {d&&<div className="tk-body">
      <div className="tk-grid">{[["ok","Отправлено"],["handoff","Передано человеку"],["blocked","Остановлено проверкой"]].map(([k,t])=>
        <article key={k} className="tk-card"><header><ShieldCheck size={16}/>{t}</header><b className="tk-big">{d.counts[k]||0}</b><small>за 30 дней</small></article>)}</div>
      <section className="tk-panel"><h4>Проверки перед отправкой</h4><ul>{d.checks.map(c=><li key={c}>{c}</li>)}</ul>
        <p className="tk-foot">Проверки программные, без вызова модели. Ответ, не прошедший проверку, не уходит клиенту: обращение передаётся менеджеру.</p></section>
      <section className="tk-panel"><h4>Остановленные ответы</h4>{!d.blocked.length&&<p className="tk-empty">Нет остановленных ответов.</p>}
        {d.blocked.map(b=><p key={b.id}>{when(b.created)} · обращение #{b.ticket_id}: {b.summary}</p>)}</section>
      <section className="tk-panel"><h4>Одобренные примеры</h4>
        <form onSubmit={async e=>{e.preventDefault();setDone("");const r=await act({op:"example_add",...f});if(r){setDone("Пример сохранён");setF({question:"",answer:"",article:""});retry()}}}>
          <input required placeholder="Вопрос клиента" value={f.question} onChange={e=>setF({...f,question:e.target.value})}/>
          <input required placeholder="Исправленный ответ" value={f.answer} onChange={e=>setF({...f,answer:e.target.value})}/>
          <select required value={f.article} onChange={e=>setF({...f,article:e.target.value})}><option value="">Статья-источник</option>{d.articles.map(a=><option key={a.id} value={a.id}>{a.title}</option>)}</select>
          <button disabled={busy}>Проверить и сохранить</button> {done&&<small>{done}</small>}</form>
        {d.examples.map(x=><p key={x.id}><b>{x.question}</b> → {x.answer} <small>· {x.article__title} · {x.approved_by__username} · {when(x.created)}</small></p>)}
        <p className="tk-foot">Пример сохраняется только после тех же проверок. Автоматического обучения на примерах нет.</p></section>
    </div>}
  </div>
}

function Report({r,title}){
  return <section className="tk-panel"><h4>{title}</h4>
    <div className="tk-grid">
      <article className="tk-card"><header>Точность</header><b className="tk-big">{r.accuracy==null?"нет данных":r.accuracy+"%"}</b><small>{r.passed} из {r.total}</small></article>
      <article className="tk-card"><header>Скорость</header><b className="tk-big">{r.avg_ms==null?"нет данных":r.avg_ms+" мс"}</b><small>в среднем на сценарий</small></article>
      <article className="tk-card"><header>Передача человеку</header><b className="tk-big">{r.handoff_correct}/{r.handoff_expected}</b><small>верно там, где ответа быть не должно</small></article>
      <article className="tk-card"><header>Токены</header><b className="tk-big">{r.tokens==null?"нет данных":r.tokens}</b><small>вызовов модели: {r.llm_calls}{r.tokens_unknown_calls?", без данных: "+r.tokens_unknown_calls:""}</small></article>
    </div>
    <div className="tk-scroll"><table><thead><tr><th>Сценарий</th><th>Тип</th><th>Сложность</th><th>Результат</th><th>Ожидалось</th><th>мс</th><th></th></tr></thead>
      <tbody>{r.scenarios.map(s=><tr key={s.id}><td>{s.persona}</td><td>{s.type}</td><td>{s.level}</td><td>{s.outcome}</td><td>{s.expected.join(" / ")}</td><td>{s.ms}</td><td><span className={"tk-pill "+(s.ok?"ok":"error")}>{s.ok?"OK":"Ошибка"}</span></td></tr>)}</tbody></table></div>
  </section>
}

export function Lab(){
  const [d,error,retry]=useLoad("/suite/?view=lab")
  const [act,busy,err]=useAct()
  const [llm,setLlm]=useState(false),[result,setResult]=useState(null),[cmp,setCmp]=useState(null)
  return <div className="tk">
    <Err error={error||err} retry={retry}/>
    {!d&&!error&&<Skeleton/>}
    {d&&<div className="tk-body">
      <section className="tk-panel"><h4><FlaskConical size={14}/> Песочница: только синтетические клиенты</h4>
        <p>Сценарии не создают обращений и не пишут клиентам. Расход идёт в отдельную тестовую среду. Без включённой модели проверяется логика ответов по базе знаний без платных вызовов.</p>
        <label><input type="checkbox" checked={llm} onChange={e=>setLlm(e.target.checked)}/> Использовать модель ИИ (платные запросы, не больше 12 за запуск)</label>
        <div className="tk-chips"><button disabled={busy} onClick={async()=>{setCmp(null);const r=await act({op:"lab_run",label:"Ручной запуск",llm,checks:true});if(r){setResult(r);retry()}}}>Запустить {d.scenarios.length} сценариев</button>
          <button disabled={busy} onClick={async()=>{setResult(null);const r=await act({op:"lab_compare",a:{llm,checks:true},b:{llm,checks:false}});if(r){setCmp(r);retry()}}}>Сравнить: с проверками и без</button></div>
        {busy&&<p className="tk-meta"><RefreshCw size={13} className="spin"/> Идёт прогон…</p>}</section>
      {result&&<Report r={result} title="Отчёт запуска"/>}
      {cmp&&<><Report r={cmp.a} title="Конфигурация A: с проверками"/><Report r={cmp.b} title="Конфигурация B: без проверок"/></>}
      <section className="tk-panel"><h4>Сценарии</h4>{d.scenarios.map(s=><p key={s.id}><b>{s.type}</b> · {s.level} · {s.persona}: «{s.text}»</p>)}</section>
      <section className="tk-panel"><h4>История запусков</h4>{!d.runs.length&&<p className="tk-empty">Запусков пока не было.</p>}
        {d.runs.map(r=><p key={r.id}>{when(r.created)} · {r.label} · точность {r.report.accuracy==null?"нет данных":r.report.accuracy+"%"} · {r.config.llm?"с моделью":"без модели"}{r.config.checks===false?" · без проверок":""}</p>)}</section>
    </div>}
  </div>
}

export function Studio(){
  const [d,error,retry]=useLoad("/suite/?view=studio")
  const [act,busy,err]=useAct()
  const empty={name:"",specialization:"",style:"",instructions:"",memory:true,self_check:true,tools:["answer_from_kb","ask_clarify","handoff"],confirm:false}
  const [f,setF]=useState(empty),[sel,setSel]=useState(null),[pv,setPv]=useState(null),[text,setText]=useState("Как вернуть товар?"),[msg,setMsg]=useState("")
  const cfg=x=>({style:x.style,instructions:x.instructions,memory:x.memory,self_check:x.self_check,tools:x.tools,model:d?.models[0]})
  const toggle=t=>setF(v=>({...v,tools:v.tools.includes(t)?v.tools.filter(x=>x!==t):[...v.tools,t]}))
  const agent=d?.agents.find(a=>a.id===sel)
  const load=a=>{const v=a.versions.find(x=>x.number===a.active)||a.versions[0];setSel(a.id);setPv(null);setF({...empty,name:a.name,specialization:a.specialization,...v.config,confirm:false})}
  const risky=f.tools.some(t=>d?.tools.find(x=>x.id===t)?.dangerous)
  return <div className="tk">
    <Err error={error||err} retry={retry}/>
    {!d&&!error&&<Skeleton/>}
    {d&&<div className="tk-body"><p className="tk-hint">{d.note}</p>
      <section className="tk-panel"><h4>Цифровые сотрудники</h4>{!d.agents.length&&<p className="tk-empty">Агентов пока нет. Создайте первого ниже.</p>}
        {d.agents.map(a=><div key={a.id} className="tk-insight"><div><b>{a.name}</b> · {a.specialization||"без специализации"} · версия {a.active??"—"} {a.live&&<span className="tk-pill ok">в работе</span>}</div>
          <div><button onClick={()=>load(a)}>Открыть</button>
          <button disabled={busy} onClick={async()=>{const r=await act({op:"agent_live",id:a.id,on:!a.live,confirm:false});if(r)retry()}}>{a.live?"Выключить":"Включить в работу"}</button></div></div>)}</section>
      <section className="tk-panel"><h4>{agent?"Агент «"+agent.name+"»":"Новый агент"}</h4>
        <form onSubmit={async e=>{e.preventDefault();setMsg("");const body=agent?{op:"agent_version",id:agent.id,config:cfg(f),confirm:f.confirm}:{op:"agent_create",name:f.name,specialization:f.specialization,config:cfg(f),confirm:f.confirm}
          const r=await act(body);if(r){setMsg(agent?"Сохранена версия "+r.number:"Агент создан");retry();setSel(null);setF(empty)}}}>
          {!agent&&<><input required placeholder="Имя" maxLength={60} value={f.name} onChange={e=>setF({...f,name:e.target.value})}/><input placeholder="Специализация" maxLength={80} value={f.specialization} onChange={e=>setF({...f,specialization:e.target.value})}/></>}
          <input placeholder="Стиль общения" maxLength={500} value={f.style} onChange={e=>setF({...f,style:e.target.value})}/>
          <textarea placeholder="Инструкции" maxLength={1500} rows={3} value={f.instructions} onChange={e=>setF({...f,instructions:e.target.value})}/>
          <label>Модель<select value={d.models[0]} disabled>{d.models.map(m=><option key={m}>{m}</option>)}</select></label>
          <label><input type="checkbox" checked={f.memory} onChange={e=>setF({...f,memory:e.target.checked})}/> Учитывать память о клиенте</label>
          <label><input type="checkbox" checked={f.self_check} onChange={e=>setF({...f,self_check:e.target.checked})}/> Самопроверка ответа перед отправкой</label>
          <div className="tk-chips">{d.tools.map(t=><label key={t.id}><input type="checkbox" checked={f.tools.includes(t.id)} disabled={t.id==="handoff"} onChange={()=>toggle(t.id)}/> {t.title}{t.dangerous&&" ⚠"}</label>)}</div>
          {risky&&<label className="tk-alert"><input type="checkbox" checked={f.confirm} onChange={e=>setF({...f,confirm:e.target.checked})}/> Подтверждаю как владелец: включить опасные действия</label>}
          <button disabled={busy}>{agent?"Сохранить новую версию":"Создать агента"}</button> {agent&&<button type="button" onClick={()=>{setSel(null);setF(empty)}}>Отмена</button>} {msg&&<small>{msg}</small>}</form></section>
      {agent&&<section className="tk-panel"><h4>Предпросмотр и версии</h4>
        <div className="tk-bar-top"><input value={text} maxLength={300} onChange={e=>setText(e.target.value)}/>
          <button disabled={busy} onClick={async()=>{const r=await act({op:"preview",id:agent.id,number:agent.active,text,llm:false});if(r)setPv(r)}}>Проверить в песочнице</button></div>
        {pv&&<p><b>{pv.outcome}</b>: {pv.reply}</p>}
        {agent.versions.map(v=><div key={v.number} className="tk-insight"><div>Версия {v.number} · {when(v.created)} · {v.author||"—"} {v.number===agent.active&&<span className="tk-pill ok">активна</span>}</div>
          {v.number!==agent.active&&<button disabled={busy} onClick={async()=>{const r=await act({op:"agent_rollback",id:agent.id,number:v.number});if(r)retry()}}>Откатить на неё</button>}</div>)}
        <p className="tk-foot">A/B-сравнение конфигураций запускается во вкладке «Лаборатория ИИ».</p></section>}
    </div>}
  </div>
}
