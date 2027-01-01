import {useEffect,useState} from 'react'
import {save,post} from './api'
import {Icon} from './Visual'
import EmailChallenge from './EmailChallenge'
import GoogleButton from './GoogleButton'
import InteractiveParticleBackground from './InteractiveParticleBackground'
import './neural.css'

export default function Auth() {
  const [register,toggle] = useState(true)
  const [challenge,ask] = useState('')
  const [error,warn] = useState('')
  const [busy,lock] = useState(false)

  const [options,setOptions] = useState(null)
  useEffect(()=>{
    fetch('/api/signin/options/').then(r=>r.json()).then(setOptions).catch(()=>setOptions({}))
    const state = new URLSearchParams(location.search).get('signin')
    if(!state)return
    history.replaceState(null,'','/')
    if(state==='done'){
      fetch('/api/signin/exchange/',{method:'POST',headers:{'X-Login':'customer'}})
        .then(r=>r.json()).then(pair=>{
          if(!pair.access || !pair.refresh)throw Error()
          save(pair)
          location.reload()
        }).catch(()=>warn('Вход не завершён. Попробуйте ещё раз.'))
    }else queueMicrotask(()=>warn('Вход не завершён. Если почта уже зарегистрирована, войдите с паролем.'))
  },[])

  async function submit(event) {
    event.preventDefault()
    const data = Object.fromEntries(new FormData(event.currentTarget))
    const input = data
    if (busy) return
    lock(true)
    warn('')
    try {
      input.username = input.username.trim()
      const result = await post(register ? '/register/' : '/token/',input)
      if (result.challenge==='email_otp') {
        ask(result)
      } else if (result.access && result.refresh) {
        save(result)
        dispatchEvent(new Event('auth-success'))
        location.reload()
      } else throw Error('Не удалось войти')
    } catch(e) {
      warn(e.message)
    } finally { lock(false) }
  }

  return <main className="desk entry neural dark">
    <InteractiveParticleBackground/>
    <section className="auth" aria-labelledby="entry-title">
      <div className="brand"><i><Icon name="chat" size={24}/></i>Support<span>Desk</span></div>
      <h1 id="entry-title">{challenge ? 'Подтверждение личности' : register ? 'Регистрация' : 'Вход в аккаунт'}</h1>
      {!challenge && <p className="intro">{register ? 'Создайте аккаунт, чтобы написать в поддержку и сохранить историю чатов.' : 'Введите логин или e-mail и пароль от своего аккаунта.'}</p>}
    {challenge?<EmailChallenge initial={challenge} onSuccess={pair=>{save(pair);dispatchEvent(new Event('auth-success'));location.reload()}} onBack={()=>{ask("");warn("")}}/>:<form key={String(register)} onSubmit={submit}>
        <label>{register?'Имя пользователя':'Логин или e-mail'}<input name="username" maxLength={150} autoComplete="username" required/></label>
        {register && <label>Электронная почта<input name="email" type="email" maxLength={254} autoComplete="email" required/></label>}
        <label>Пароль<input name="password" type="password" placeholder={register ? 'Не менее 8 символов' : undefined} autoComplete={register ? 'new-password':'current-password'} minLength={register ? 8 : undefined} required/></label>
      {error && <p role="alert">{error}</p>}
      <button className="primary" disabled={busy}>{busy ? 'Подождите…' : register ? 'Создать аккаунт и войти' : 'Войти'}</button>
    </form>}
    {!challenge&&<div className="providers">
      <div className="orLine"><span>или</span></div>
      {options===null
        ? <span className="googleLoading" role="status"><i className="spinner"/>Загружаем способы входа…</span>
        : <GoogleButton clientId={options.google_client_id||''} disabled={busy} onBusy={lock} onError={warn}/>}
    </div>}
    {!challenge&&<button className="text" disabled={busy} onClick={()=>{toggle(!register);warn('')}}>{register ? 'Уже есть аккаунт? Войти':'Зарегистрироваться'}</button>}
    </section>
  </main>
}
