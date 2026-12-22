const classes=["Недостаточно данных","Положительное","Нейтральное","Недовольство","Раздражение","Сильное недовольство","Конфликтная ситуация"]
function tone(text){
  const s=text.toLowerCase()
  if(/подам в суд|жалобу на вас|sue you|судга/.test(s))return 6
  if(/возмутительно|ужасно|disgusting|sharmanda/.test(s))return 5
  if(/сколько можно|надоело|опять|again|yana|!!!/.test(s))return 4
  if(/недоволен|недовольна|плохо|unhappy|yomon/.test(s))return 3
  if(/спасибо|благодар|thank|rahmat/.test(s))return 1
  return s.length>18?2:0
}
export function Tone({rows}){
  const history=rows.filter(m=>m.role==="user").map(m=>tone(m.text)).filter(Boolean)
  const now=history.at(-1)||0
  const worse=now>=3&&now>history.at(-2)
  return <details className="advice"><summary title="Ориентир по словам, а не диагноз">{worse?"⚠ Тон ухудшился · ":"Тон · "}{classes[now]}</summary>
    <p>Оценка по словам и пунктуации загруженных сообщений. Уверенность: {now>2?"средняя":"низкая"}. Возможна ошибка.</p>
    <p>{history.slice(-5).map(x=>classes[x]).join(" → ")}</p>
    {now>=3&&<p>Уточните проблему без спора. «Понимаю, что ситуация неприятная. Давайте проверим, на каком шаге возникла проблема».</p>}
  </details>
}
