import {useState} from 'react'
import {save,post} from './api'
import {Icon} from './Visual'

export default function Auth({theme}) {
  const [register,toggle] = useState(true)
  const [challenge,ask] = useState('')
  const [credentials,keep] = useState({})
  const [error,warn] = useState('')
  const [busy,lock] = useState(false)

  async function submit(event) {
    event.preventDefault()
    const data = Object.fromEntries(new FormData(event.currentTarget))
    const input = challenge ? {...credentials,...data} : data
    if (busy) return
    lock(true)
    warn('')
    try {
      input.username = input.username.trim()
      const result = await post(register ? '/register/' : '/token/',input)
      if (result.challenge) {
        keep(input)
        ask(result.challenge)
      } else if (result.access && result.refresh) {
        save(result)
        location.reload()
      } else throw Error('Не удалось войти')
    } catch(e) {
      warn(e.message)
    } finally { lock(false) }
  }

  return <main className={'desk entry '+theme}>
    <section className="auth" aria-labelledby="entry-title">
      <div className="brand"><i><Icon name="chat" size={24}/></i>Support<span>Desk</span></div>
      <h1 id="entry-title">{challenge ? 'Код менеджера' : register ? 'Регистрация' : 'Вход в аккаунт'}</h1>
      {!challenge && <p className="intro">{register ? 'Создайте аккаунт, чтобы написать в поддержку и сохранить историю чатов.' : 'Введите логин или e-mail и пароль от своего аккаунта.'}</p>}
    <form key={challenge || String(register)} onSubmit={submit}>
      {challenge ? <>
        <p>{challenge === 'setup' ? 'Создайте личный код из 8 цифр, отличный от пароля, и сохраните его.' : 'Введите личный код из 8 цифр.'}</p>
        <label>Код<input autoFocus name="manager_code" type="password" inputMode="numeric" autoComplete="off" required pattern="[0-9]{8}" maxLength={8}/></label>
        {challenge === 'setup' && <label>Повторите код<input required name="confirm_code" type="password" inputMode="numeric" pattern="[0-9]{8}" maxLength={8}/></label>}
      </> : <>
        <label>{register?'Имя пользователя':'Логин или e-mail'}<input name="username" maxLength={150} autoComplete="username" required/></label>
        {register && <label>Электронная почта<input name="email" type="email" maxLength={254} autoComplete="email" required/></label>}
        <label>Пароль<input name="password" type="password" placeholder={register ? 'Не менее 8 символов' : undefined} autoComplete={register ? 'new-password':'current-password'} minLength={register ? 8 : undefined} required/></label>
      </>}
      {error && <p role="alert">{error}</p>}
      <button className="primary" disabled={busy}>{busy ? 'Подождите…' : register ? 'Создать аккаунт и войти' : 'Войти'}</button>
    </form>
    <button className="text" disabled={busy} onClick={()=>{if(challenge) ask('');else toggle(!register);keep({});warn('')}}>{challenge ? 'Назад' : register ? 'Уже есть аккаунт? Войти':'Зарегистрироваться'}</button>
    </section>
  </main>
}
