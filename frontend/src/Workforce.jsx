export default function Workforce({data,act,busy}){
  function submit(e,id){
    e.preventDefault()
    const values=new FormData(e.target)
    const fields=Object.fromEntries(values)
    const skills=Object.fromEntries(data.categories.map(c=>[c.id,fields["cat"+c.id]]))
    act("workforce",{...fields,skills,days:values.getAll("day"),languages:values.getAll("lang")},id)
  }
  return <>
    <label>Режим<select disabled={busy} value={data.auto?data.strategy:"manual"} onChange={e=>act("strategy",e.target.value)}>
      <option value="manual">Вручную</option>
      {Object.entries(data.modes).map(([k,v])=><option key={k} value={k}>{v}</option>)}
    </select></label>
    <small>Смены по Самарканду. Автоназначение выполняет support_scan. Языки не выбраны — ограничений нет.</small>
    {!data.staff.length&&<p>Пока нет сотрудников.</p>}
    {data.staff.map(a=><details key={a.id}><summary>{a.name} · {a.state} · {a.load}/{a.limit}</summary>
      <form onSubmit={e=>submit(e,a.id)}>
        <label>Статус<select name="state" defaultValue={a.pref.state||data.states[0]}>{data.states.map(s=><option key={s}>{s}</option>)}</select></label>
        <label>Лимит<input name="limit" type="number" min="1" max="100" required defaultValue={a.limit}/></label>
        <label>С<input name="start" type="number" min="0" max="23" required defaultValue={a.pref.start??0}/>до<input name="end" type="number" min="1" max="24" required defaultValue={a.pref.end??24}/></label>
        <div>{["Пн","Вт","Ср","Чт","Пт","Сб","Вс"].map((x,i)=><label key={x}><input type="checkbox" name="day" value={i} defaultChecked={a.pref.days?.includes(i)??true}/>{x}</label>)}</div>
        {["ru","uz","en"].map(x=><label key={x}><input type="checkbox" name="lang" value={x} defaultChecked={a.pref.languages?.includes(x)}/>{x}</label>)}
        <b>Компетенции · 0–5</b>
        {data.categories.map(c=><label key={c.id}>{c.name}<input name={"cat"+c.id} type="number" min="0" max="5" required defaultValue={a.pref.skills?.[c.id]??0}/></label>)}
        <button disabled={busy}>Сохранить профиль</button>
      </form>
    </details>)}
  </>
}