import {useCallback,useEffect,useRef,useState} from "react"
import {Activity,AlertTriangle,Clock,Cpu,Gauge,RefreshCw,FlaskConical} from "lucide-react"
import {api} from "./api"
import "./tokens.css"

const STALE_MS=120000
const num=v=>v==null?"нет данных":new Intl.NumberFormat("ru-RU").format(v)
const usd=v=>v==null?"нет данных":"≈ $"+v.toFixed(v<1?4:2)
const when=v=>new Date(v).toLocaleString("ru-RU",{day:"2-digit",month:"2-digit",hour:"2-digit",minute:"2-digit",second:"2-digit"})
const STATUS={ok:"Успешно",error:"Ошибка",limit:"Лимит",cached:"Кэш"}

function Card({icon:Icon,title,children,note}){
  return <article className="tk-card"><header><Icon size={16} aria-hidden/><span>{title}</span></header>{children}{note&&<small>{note}</small>}</article>
}
function Window({title,w}){
  return <Card icon={Activity} title={title} note={w.unknown_token_calls?w.unknown_token_calls+" без данных о токенах":undefined}>
    <b className="tk-big">{num(w.total)}</b>
    <p>запросов {num(w.requests)} · ошибок {num(w.errors)}{w.limit_errors?" (лимит "+w.limit_errors+")":""}</p>
    <p>вход {num(w.input)} · выход {num(w.output)}</p>
  </Card>
}
function Bars({rows}){
  const top=Math.max(1,...rows.map(r=>r.total||0))
  if(!rows.length)return <p className="tk-empty">За период нет вызовов.</p>
  return <div className="tk-bars" role="img" aria-label="Фактический расход токенов по дням">
    {rows.map(r=><div key={r.day} className="tk-bar" title={r.day+": "+(r.total==null?"нет данных":num(r.total)+" токенов")+", запросов "+r.requests}>
      <i style={{height:r.total==null?"4px":Math.max(4,Math.round(100*r.total/top))+"%"}} className={r.total==null?"unknown":""}/>
      <span>{r.day.slice(5)}</span>
    </div>)}
  </div>
}
function Share({title,rows,label}){
  const top=Math.max(1,...rows.map(r=>r.total||0))
  return <section className="tk-panel"><h4>{title}</h4>
    {!rows.length&&<p className="tk-empty">Нет данных</p>}
    {rows.map(r=><div key={label(r)} className="tk-share">
      <div><b>{label(r)}</b><span>{r.total==null?"токены не указаны":num(r.total)} · {r.requests} запр.{r.errors?" · ошибок "+r.errors:""}</span></div>
      <meter min="0" max={top} value={r.total||0}/>
    </div>)}
  </section>
}

export default function Tokens(){
  const [days,setDays]=useState(7),[env,setEnv]=useState("production"),[range,setRange]=useState({from:"",to:""})
  const [data,setData]=useState(null),[error,setError]=useState(""),[loading,setLoading]=useState(true),[now,setNow]=useState(()=>Date.now())
  const seq=useRef(0)
  const custom=range.from&&range.to
  const load=useCallback(async()=>{
    const id=++seq.current
    setLoading(true);setError("")
    try{
      const q="&env="+env+(custom?"&from="+range.from+"&to="+range.to:"&days="+days)
      const d=await api("/control/?view=tokens"+q)
      if(id===seq.current)setData(d)
    }catch(e){if(id===seq.current)setError(e.message||"Не удалось загрузить данные")}
    finally{if(id===seq.current)setLoading(false)}
  },[days,env,custom,range.from,range.to])
  useEffect(()=>{const t=setTimeout(load,0);return()=>clearTimeout(t)},[load])
  useEffect(()=>{const t=setInterval(()=>setNow(Date.now()),15000);return()=>clearInterval(t)},[])
  const stale=data&&now-new Date(data.generated_at).getTime()>STALE_MS
  const q=data?.quota
  return <div className="tk" aria-busy={loading}>
    <div className="tk-bar-top">
      <div className="tk-seg" role="group" aria-label="Период">
        {[1,7,30].map(n=><button key={n} className={!custom&&days===n?"on":""} onClick={()=>{setRange({from:"",to:""});setDays(n)}}>{n===1?"24 ч":n+" дн."}</button>)}
      </div>
      <label>С<input type="date" value={range.from} max={range.to||undefined} onChange={e=>setRange(r=>({...r,from:e.target.value}))}/></label>
      <label>По<input type="date" value={range.to} min={range.from||undefined} onChange={e=>setRange(r=>({...r,to:e.target.value}))}/></label>
      <div className="tk-seg" role="group" aria-label="Среда">
        <button className={env==="production"?"on":""} onClick={()=>setEnv("production")}>Рабочий</button>
        <button className={env==="test"?"on":""} onClick={()=>setEnv("test")}><FlaskConical size={13} aria-hidden/> Тесты</button>
      </div>
      <button className="tk-refresh" onClick={load} disabled={loading} aria-label="Обновить данные"><RefreshCw size={15} className={loading?"spin":""}/> Обновить</button>
    </div>
    {range.from!==range.to&&!custom&&(range.from||range.to)&&<p className="tk-hint">Укажите обе даты периода.</p>}
    {error&&<p role="alert" className="tk-alert"><AlertTriangle size={16}/> {error} <button onClick={load}>Повторить</button></p>}
    {!data&&loading&&<div className="tk-skeleton" aria-label="Загрузка"><i/><i/><i/><i/></div>}
    {data&&<div className={"tk-body"+(loading?" busy":"")}>
      <p className="tk-meta"><Clock size={13} aria-hidden/> Обновлено {when(data.generated_at)}{stale&&<b className="tk-stale"> · данные могли устареть, нажмите «Обновить»</b>}
        {env==="test"&&" · показан только расход тестовой песочницы"}</p>
      <div className="tk-grid">
        <Window title="Сегодня (UTC)" w={data.windows.today}/>
        <Window title="7 дней" w={data.windows.week}/>
        <Window title="30 дней" w={data.windows.month}/>
        <Card icon={Gauge} title="Остаток" note={q.message}>
          <b className="tk-big">{q.estimated_remaining_today==null?"неизвестен":"≈ "+num(Math.round(q.estimated_remaining_today))}</b>
          <p>{q.estimated_remaining_today==null?"Нет данных о токенах за сегодня.":"нейронов из "+num(q.free_daily)+" бесплатных в сутки (расчёт)"}</p>
          <p>Сброс: {new Date(q.resets_at).toLocaleString("ru-RU",{day:"2-digit",month:"2-digit",hour:"2-digit",minute:"2-digit",timeZone:"UTC"})} UTC{q.incomplete&&" · расчёт неполный: у части вызовов нет данных о токенах"}</p>
        </Card>
      </div>
      <h3>Выбранный период{env==="test"?" · тесты":""}</h3>
      <div className="tk-grid">
        <Card icon={Cpu} title="Токены"><b className="tk-big">{num(data.selected.total)}</b><p>вход {num(data.selected.input)} · выход {num(data.selected.output)}</p></Card>
        <Card icon={Activity} title="Запросы"><b className="tk-big">{num(data.selected.requests)}</b><p>успешно {num(data.selected.ok)} · ошибок {num(data.selected.errors)} · лимит {num(data.selected.limit_errors)}</p><p>из кэша: {num(data.cache_hits)}</p></Card>
        <Card icon={Clock} title="Задержка"><b className="tk-big">{data.selected.ms==null?"нет данных":data.selected.ms+" мс"}</b><p>в среднем на запрос</p></Card>
        <Card icon={Gauge} title="Расчётная стоимость" note={"Оценка по тарифу "+data.pricing.checked+", не счёт провайдера. Единица провайдера: нейроны."}>
          <b className="tk-big">{usd(data.selected.usd_est)}</b>
          <p>{data.selected.neurons_est==null?"нет данных для расчёта":num(Math.round(data.selected.neurons_est))+" нейронов"}</p>
          {data.selected.unpriced_calls>0&&<p>без расчёта: {data.selected.unpriced_calls} запр.</p>}
        </Card>
      </div>
      <section className="tk-panel"><h4>Расход по дням (токены)</h4><Bars rows={data.daily}/></section>
      <div className="tk-two">
        <Share title="По моделям" rows={data.models} label={r=>r.model||"не указана"}/>
        <Share title="По функциям" rows={data.operations} label={r=>r.operation}/>
      </div>
      <section className="tk-panel"><h4>Последние вызовы</h4>
        {!data.calls.length?<p className="tk-empty">Вызовов пока нет.</p>:<div className="tk-scroll"><table>
          <thead><tr><th>Время</th><th>Функция</th><th>Модель</th><th>Вход</th><th>Выход</th><th>Всего</th><th>Статус</th><th>мс</th><th>Request ID</th></tr></thead>
          <tbody>{data.calls.map((c,i)=><tr key={c.request_id||c.created+i}>
            <td>{when(c.created)}</td><td>{c.operation}</td><td title={c.provider}>{c.model||"—"}</td>
            <td>{num(c.input_tokens)}</td><td>{num(c.output_tokens)}</td><td>{num(c.total_tokens)}</td>
            <td><span className={"tk-pill "+c.status}>{STATUS[c.status]||c.status}{c.http_status&&c.status!=="ok"?" "+c.http_status:""}</span></td>
            <td>{c.elapsed_ms}</td><td className="tk-id">{c.request_id||"—"}</td></tr>)}</tbody></table></div>}
      </section>
      <p className="tk-foot">В журнале не хранятся тексты запросов, ответы и ключи. «Нет данных» означает, что провайдер не вернул значение, а не ноль.</p>
    </div>}
  </div>
}
