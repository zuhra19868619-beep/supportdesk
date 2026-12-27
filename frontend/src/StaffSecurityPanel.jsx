import {useEffect,useState} from "react"
import {api} from "./api"

const events={staff_login_ok:"Вход сотрудника подтверждён",customer_login_ok:"Вход клиента",password_failed:"Неверный логин или пароль",
code_sent:"Код отправлен",delivery_failed:"Ошибка доставки",resend_limited:"Запрос раньше срока",send_limited:"Лимит отправки",
verify_limited:"Лимит проверки",password_limited:"Лимит входа",invalid_challenge:"Недействительная попытка",code_expired:"Код истёк",
code_failed:"Неверный код",attempts_exhausted:"Попытки исчерпаны",email_required:"Адрес не назначен",
staff_email_changed:"Почта сотрудника изменена",staff_created:"Сотрудник создан",owner_email_change_rejected:"Изменение почты владельца отклонено"}

export default function StaffSecurityPanel({journal=false}){
  const [data,set]=useState(null),[offset,page]=useState(0),[version,refresh]=useState(0)
  const [busy,lock]=useState(null),[error,warn]=useState(""),[notice,say]=useState("")
  const resource=journal?"/staff/security-events/":"/staff/security/"
  const limit=journal?40:25
  useEffect(()=>{
    let active=true
    api(resource+"?limit="+limit+"&offset="+offset).then(res=>{if(active)set(res)}).catch(err=>{if(active)warn(err.message)})
    return ()=>{active=false}
  },[offset,version,resource,limit])
  async function replace(e,item){
    e.preventDefault()
    if(busy)return
    const email=new FormData(e.currentTarget).get("email")
    if(email?.trim().toLowerCase()===item.email)return
    if(!window.confirm("Сменить адрес? Активные сеансы и коды сотрудника станут недействительны."))return
    lock(item.id);warn("");say("")
    try{
      await api(resource+item.id+"/",{method:"PATCH",body:JSON.stringify({email})})
      say("Адрес назначен. Нужен новый вход с кодом.")
      refresh(n=>n+1)
    }catch(err){warn(err.message)}finally{lock(null)}
  }
  return <div className="staffSecurity">
    {error&&<p role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
    {!data&&!error&&<p>Загружаю…</p>}
    {data?.results.length===0&&<p>{journal?"Пока нет событий":"Нет сотрудников"}</p>}
    {journal?data?.results.map((row,i)=><section className="securityRow" key={i}>
      <b>{events[row.kind]||row.kind}</b><small>{new Date(row.created).toLocaleString()} · IP {row.ip||"не определён"}</small>
      <small>{row.client} {row.user_id&&" · аккаунт #"+row.user_id} {row.actor_id&&" · администратор #"+row.actor_id}</small>
    </section>):data?.results.map(row=><form key={row.id+":"+row.email} className="securityRow" onSubmit={e=>replace(e,row)}>
      <b>{row.name} · {row.username}</b>
      <small>{row.email_verified?"Почта подтверждена":row.email?"Ожидает подтверждения":"Адрес не назначен"}{!row.active?" · неактивен":""}</small>
      <label>Электронная почта<input name="email" type="email" required maxLength={254} defaultValue={row.email||""}/></label>
      <button disabled={busy!==null}>{busy===row.id?"Сохранение…":"Назначить адрес"}</button>
    </form>)}
    {data&&(data.previous||data.next)&&<div className="mx-line">
      <button disabled={!data.previous} onClick={()=>page(n=>Math.max(0,n-limit))}>Назад</button>
      <button disabled={!data.next} onClick={()=>page(n=>n+limit)}>Далее</button>
    </div>}
  </div>
}
