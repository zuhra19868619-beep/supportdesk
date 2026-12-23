import Incident from "./Incident"
import Workforce from "./Workforce"
import Report from "./Report"
import {useEffect,useState} from "react"
import {api,post} from "./api"
const levels=["Низкий","Обычный","Высокий","Срочный","Критический"]

const clock=s=>Math.floor(Math.abs(s)/60)+" мин"
export default function Control({view,jump,customer}){
  const [days,period]=useState(7),[data,set]=useState(null),[rev,refresh]=useState(0)
  const [busy,lock]=useState(false),[error,warn]=useState(""),[chat,select]=useState(null)
  useEffect(()=>{
    let live=true,timer
    async function load(){
      try{
        const d=await api("/control/?view="+view+"&days="+days+(customer?"&id="+customer:""))
        if(live)set(d)
      }catch(e){if(live)warn(e.message)}
      finally{if(live&&view==="monitor")timer=setTimeout(load,30000)}
    }
    load()
    return ()=>{live=false;clearTimeout(timer)}
  },[view,days,rev,customer])
  async function act(op,value,id){
    if(busy)return
    lock(true);warn("")
    try{
      const result=await post("/control/",{op,value,id,days})
      if(op==="preview")warn("Подходит обращений: "+result.count+". Действия не выполнялись.")
      if(result.entries)select(result)
      if(op==="remove")select(null)
      refresh(n=>n+1)
    }catch(e){warn(e.message)}
    finally{lock(false)}
  }
  return <div className="ops">
    {["reports","usage","quality"].includes(view)&&<label>Последние <select value={days} onChange={e=>{period(+e.target.value);set(null)}}>{[1,7,30].map(n=><option key={n} value={n}>{n} сут.</option>)}</select></label>}
    {error&&<p role="alert">{error} <button onClick={()=>{warn("");refresh(n=>n+1)}}>Повторить</button></p>}
    {!data&&!error&&<p>Загрузка…</p>}
    {view==="grants"&&data&&<>
      <p>Доступ к сводным показателям всей команды и собственным диалогам. Обновите страницу сотрудника после изменения.</p>
      {!data.length&&<p>Нет активных сотрудников</p>}
      {data.map(x=><label key={x.pk}><input type="checkbox" disabled={busy} checked={x.analytics} onChange={e=>act("grant",e.target.checked,x.pk)}/>{x.user__username}</label>)}
    </>}
    {view==="workforce"&&data&&<Workforce data={data} act={act} busy={busy}/>}
    {view==="rules"&&data&&<>
      <form onSubmit={e=>{e.preventDefault();act("assign_mode",e.target.active.checked,e.target.capacity.value)}}>
        <label><input name="active" type="checkbox" defaultChecked={data.auto}/> Автоназначение по выбранной стратегии</label>
        <label>Лимит чатов<input type="number" required name="capacity" defaultValue={data.capacity} min="1" max="100"/></label>
        <button disabled={busy}>Сохранить</button>
      </form>
      <form onSubmit={e=>{e.preventDefault();act(e.nativeEvent.submitter.value,Object.fromEntries(new FormData(e.currentTarget)))}}>
        <label>Если обращение без сотрудника старше (мин)<input type="number" required min="1" name="minutes" defaultValue="5"/></label>
        {["priority","raise_to"].map(k=><label key={k}>{k==="priority"?"Приоритет от":"Повысить до"}<select name={k}>{levels.map((s,i)=><option key={s} value={i}>{s}</option>)}</select></label>)}
        <small>И создать задачу. Для исполнения требуется фоновая команда support_scan.</small>
        <button disabled={busy} value="preview">Проверить</button><button disabled={busy} value="rule">Создать выключенным</button>
      </form>
      {data.items.map(i=><label key={i.id}><input type="checkbox" checked={i.enabled} disabled={busy} onChange={e=>act("enable",e.target.checked,i.id)}/>#{i.id} · {i.minutes} мин · {levels[i.priority]} → {levels[i.raise_to]}</label>)}
    </>}
    {view==="reviews"&&data&&<>
      <small>Рекомендация, не основание для санкций. Последние 40 проверок. Итог рассчитан по текущим весам доступных оценок.</small>
      <details><summary>Веса критериев</summary>
        <form onSubmit={e=>{e.preventDefault();act("weights",Object.fromEntries(new FormData(e.target)))}}>
          {Object.entries(data.labels).map(([k,label])=><label key={k}>{label}<input required type="number" name={k} min="0" max="100" defaultValue={data.weights[k]??1}/></label>)}
          <button disabled={busy}>Сохранить</button>
        </form></details>
      {!data.items.length&&<p>Завершённых диалогов на проверке пока нет</p>}
      {data.items.map(i=><details key={i.ticket_id}><summary>#{i.ticket_id} · {i.status==="ready"?(i.score??"Недостаточно данных"):i.status==="failed"?"Ошибка анализа":"В очереди"}</summary>
        <button onClick={()=>jump(i.ticket_id)}>Перейти в чат</button>
        {i.status==="ready"&&<>
          {Object.entries(data.labels).map(([k,label])=><p key={k}>{label}: {i.result[k]?<>{i.result[k].score} · «{i.result[k].quote}» · {i.result[k].reason}</>:"Недостаточно данных"}</p>)}
          <p>{i.result.advice}</p>
          {i.override!=null&&<p>Руководитель: {i.override} · {i.comment}</p>}
          <form onSubmit={e=>{e.preventDefault();act("review",Object.fromEntries(new FormData(e.target)),i.ticket_id)}}>
            <input type="number" required min="0" max="100" name="score" placeholder="0–100"/>
            <textarea required maxLength={1000} name="comment" placeholder="Обоснование"/>
            <button disabled={busy}>Пересмотреть</button>
          </form>
        </>}
      </details>)}
    </>}
    {view==="quality"&&data&&<>
      <small>По первому ответившему сотруднику. Оценка относится ко всему чату.</small>
      {!data.length&&<p>Нет ответов сотрудников за период</p>}
      {data.map(r=><section key={r.responder}>{r.responder} · {r.total} чатов · первый ответ в среднем {r.wait} с · {r.rated?Number(r.stars).toFixed(1)+" ★ ("+r.rated+")":"нет оценок"}</section>)}
    </>}
    {view==="customer"&&data&&<>
      <p>С {new Date(data.joined).toLocaleDateString()} · всего {data.total} · открыто {data.open} · решено {data.resolved} · ★ {data.rating?.toFixed(1)??"—"}</p>
      {data.history.map(t=><button key={t.id} onClick={()=>jump(t.id)}>#{t.id} · {t.title} · {new Date(t.created_at).toLocaleDateString()}</button>)}
    </>}
    {view==="versions"&&data&&<>
      <section>
        <button role="switch" aria-checked={Boolean(data.schedule?.enabled)} disabled={busy} onClick={()=>act("draft_clock",!data.schedule?.enabled)}>
          <span className="aiPill">{data.schedule?.enabled?"Вкл":"Выкл"}</span> ИИ · Авточерновики каждые 5 мин
        </button>
        <p>До одной статьи из решённых обращений за цикл. Только после проверки менеджером статья попадёт в ответы.</p>
        <small>{data.schedule?.status||"Выключено"} {data.schedule?.due&&" · Проверка: "+new Date(data.schedule.due).toLocaleTimeString()}</small>
      </section>
      <b>На проверку в базе знаний</b>
      {data.drafts.map(t=><p key={t.id}>#{t.id} · {t.title}</p>)}
      <b>История изменений</b>
      {!data.versions.length&&<small>Пока нет сохранённых версий</small>}
      {data.versions.map(t=><section key={t.id}>{t.title} · {new Date(t.saved).toLocaleString()}
        <button disabled={busy} onClick={()=>{if(confirm("Создать неопубликованную копию?"))act("restore",null,t.id)}}>В черновик</button>
      </section>)}
    </>}
    {view==="incidents"&&data&&<>
      <form onSubmit={e=>{e.preventDefault();act("threshold",e.target.limit.value)}}>
        <label>Уникальных клиентов за 15 минут<input type="number" name="limit" defaultValue={data.threshold} min="2" max="500" required/></label>
        <button disabled={busy}>Сохранить порог</button>
      </form>
      {!data.rows.length&&<p>Инцидентов не зарегистрировано</p>}
      {data.rows.map(i=><section key={i.pk}><b>#{i.pk} · {i.topic} · {i.severity}</b>
        <p>Клиентов: {i.users} · Обращений: {i.tickets}</p>
        <small>{new Date(i.first).toLocaleString()} — {new Date(i.last).toLocaleString()}</small>
        <Incident item={i} jump={jump} refresh={refresh}/>
        <select disabled={busy} value={i.state} onChange={e=>act("incident",e.target.value,i.pk)}>{data.states.map(s=><option key={s}>{s}</option>)}</select>
      </section>)}
    </>}
    {view==="monitor"&&data&&<>
      <p>Активно: {data.active} · Критические инциденты: {data.critical} · Доступно: {data.staff.filter(x=>x.available).length}</p>
      {data.staff.map(a=><details key={a.id}><summary>{a.name} · {a.state} · {a.load}/{a.limit}</summary>
        <progress value={a.load} max={a.limit}/> {Math.round(100*a.load/a.limit)}% · {a.working?"На смене":"Вне смены"}
        <div>{a.links.map(k=><button key={k} onClick={()=>jump(k)}>#{k}</button>)}</div>
      </details>)}

      <b>Ожидают: {data.waiting} · С ИИ: {data.ai}</b>
      <details><summary>Нормативы SLA · минуты, 24/7</summary>
        <form onSubmit={e=>{e.preventDefault();act("targets",Array.from(new FormData(e.currentTarget).values()).map(Number))}}>
          {levels.map((s,i)=><label key={s}>{s}<input type="number" min="1" max="43200" required name={s} defaultValue={data.targets[i]}/></label>)}
          <button disabled={busy}>Сохранить</button>
        </form>
      </details>
      {data.rows.length===0&&<p>Нет ожидающих ответа</p>}
      {data.rows.map(r=><section key={r.id}><button onClick={()=>jump(r.id)}>#{r.id} · {r.owner}</button>
        <select disabled={busy} value={r.priority} onChange={e=>act("priority",+e.target.value,r.id)}>{levels.map((s,i)=><option key={s} value={i}>{s}</option>)}</select>
        <p style={{color:r.left<=0?"#ffa0a0":r.left<r.target/4?"#ffd571":"#80eed2"}}>{r.first?"Первый ответ":"Текущий ответ"} · ждёт {clock(r.age)} · {r.left<=0?"просрочено":"осталось"} {clock(r.left)}</p>
      </section>)}
    </>}
    {view==="usage"&&data&&<>
      <details><summary>Функции ИИ</summary>{data.features.map(f=><label key={f}><input type="checkbox" disabled={busy} checked={!data.disabled.includes(f)} onChange={e=>act("features",e.target.checked?data.disabled.filter(x=>x!==f):[...data.disabled,f])}/>{f}</label>)}</details>
      {!data.rows.length&&<p>Пока нет запросов за период</p>}
      {data.rows.map(r=><section key={r.feature}><b>{r.feature} · {r.total} обращений к сервису</b><p>Ошибки: {r.errors} · Кэш: {r.hits} · {Math.round(r.ms)} мс · Токены: {r.tokens??"нет данных"}</p></section>)}
    </>}
    {view==="audit"&&data&&(!data.length?<p>Нет событий</p>:data.map((r,i)=><section key={i}>{new Date(r.created).toLocaleString()} · {r.actor__username} · {r.kind} {r.ticket_id&&"#"+r.ticket_id} {r.detail}</section>))}
    {view==="reports"&&data&&<>
      <h3>ИИ-помощник менеджера</h3>
      <small>Показатели из SupportDesk · время Самарканда</small>
      <Report data={data.stats} jump={jump}/>
      <b>За {days} сут.: {data.stats.total} · Изменение: {data.stats.change===null?"нет базы":data.stats.change+"%"}</b>
      {data.stats.categories.map(c=><label key={c.category__name}>{c.category__name} <progress value={c.n} max={data.stats.total}/> {c.n}</label>)}
      <button onClick={()=>select(null)}>Новый диалог</button>
      <select disabled={busy} value={chat?.id||""} onChange={async e=>{
        const id=+e.target.value
        if(!id)return select(null)
        lock(true)
        try{select({id,entries:await api("/control/?view=thread&id="+id)})}catch(err){warn(err.message)}finally{lock(false)}
      }}><option value="">История</option>{data.threads.map(t=><option value={t.id} key={t.id}>{t.name}</option>)}</select>
      {chat&&<div><button onClick={()=>{const name=prompt("Новое название");if(name)act("rename",name,chat.id)}}>Переименовать</button>
      <button onClick={()=>{if(confirm("Удалить личный диалог?"))act("remove",null,chat.id)}}>Удалить</button></div>}
      {chat?.entries.map((x,i)=><section className="analystTurn" key={i}><b>{x.question}</b><p>{x.answer}</p>{x.stats&&<small>{new Date(x.stats.start).toLocaleString()} — {new Date(x.stats.end).toLocaleString()} · {x.stats.total} обращений</small>}{x.stats?.hours&&<Report data={x.stats} jump={jump}/>}</section>)}
      <div>{["Сколько обращений сегодня?","Сколько обращений решил каждый менеджер сегодня?","Отчёт","Сравнить","Частые категории","Оценки","Кто быстрее?","В какое время пик?"].map(q=><button key={q} disabled={busy} onClick={()=>act("ask",q,chat?.id)}>{q}</button>)}</div>
      <form onSubmit={e=>{e.preventDefault();act("ask",e.target.question.value,chat?.id);e.target.reset()}}>
        <input required maxLength={300} name="question" aria-label="Вопрос помощнику" placeholder="Например, сколько сегодня решили?" /><button disabled={busy}>{busy?"Считаю…":"Спросить"}</button>
      </form>
    </>}
  </div>
}
