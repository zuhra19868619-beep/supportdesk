import {useState} from 'react'
import {save,post} from './api'
import {Icon} from './Visual'

export default function Auth({close}) {
  const [register,toggle] = useState(false)
  const [challenge,ask] = useState('')
  const [credentials,keep] = useState({})
  const [error,warn] = useState('')
  const [busy,lock] = useState(false)

  async function submit(event) {
    event.preventDefault()
    const data = Object.fromEntries(new FormData(event.currentTarget))
    const input = challenge ? {...credentials,...data} : data
    let created = false
    lock(true)
    warn('')
    try {
      input.username = input.username.trim()
      if (register) {
        await post('/register/',input)
        created = true
      }
      const result = await post('/token/',input)
      if (result.challenge) {
        keep(input)
        ask(result.challenge)
      } else if (result.access && result.refresh) {
        save(result)
        location.reload()
      } else throw Error('Не удалось войти')
    } catch(e) {
      if (created) toggle(false)
      warn(created ? 'Аккаунт создан. Войдите с вашим паролем.' : e.message)
    } finally { lock(false) }
  }

  return <div className="veil"><section role="dialog" aria-modal="true" aria-label="Вход" className="auth">
    <button className="square corner" onClick={close} aria-label="Закрыть"><Icon name="close"/></button>
    <h2>{challenge ? 'Код менеджера' : register ? 'Регистрация' : 'Вход в аккаунт'}</h2>
    <form key={challenge || String(register)} onSubmit={submit}>
      {challenge ? <>
        <p>{challenge === 'setup' ? 'Создайте личный код из 8 цифр, отличный от пароля, и сохраните его.' : 'Введите личный код из 8 цифр.'}</p>
        <label>Код<input autoFocus name="manager_code" type="password" inputMode="numeric" autoComplete="off" required pattern="[0-9]{8}" maxLength={8}/></label>
        {challenge === 'setup' && <label>Повторите код<input required name="confirm_code" type="password" inputMode="numeric" pattern="[0-9]{8}" maxLength={8}/></label>}
      </> : <>
        <label>Имя пользователя<input autoFocus name="username" autoComplete="username" required/></label>
        {register && <label>Электронная почта<input name="email" type="email" autoComplete="email" required/></label>}
        <label>Пароль<input name="password" type="password" autoComplete={register ? 'new-password':'current-password'} minLength={register ? 8 : undefined} required/></label>
      </>}
      {error && <p role="alert">{error}</p>}
      <button className="primary" disabled={busy}>{busy ? 'Подождите…' : register ? 'Создать аккаунт и войти' : 'Войти'}</button>
    </form>
    <button className="text" disabled={busy} onClick={()=>{if(challenge) ask('');else toggle(!register);keep({});warn('')}}>{challenge ? 'Назад' : register ? 'Уже есть аккаунт? Войти':'Зарегистрироваться'}</button>
    <small>Гостевые чаты остаются в этом браузере отдельно от аккаунта.</small>
  </section></div>
}
