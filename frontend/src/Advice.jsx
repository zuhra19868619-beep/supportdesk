const classes=["Недостаточно данных","Положительное","Нейтральное","Недовольство","Раздражение","Сильное недовольство","Конфликтная ситуация"]
export function Badge({value,ai}){
  const n=value??0
  const source=ai?"ИИ":"Предварительно по словам"
  return <span className={"toneBadge tone"+n} title={source+" · "+classes[n]+". Оценка сообщения может быть неточной."}>{ai?"✧ ":""}{["Неясно","Позитив","Нейтрально","Недоволен","Раздражён","Очень недоволен","Конфликт"][n]}</span>
}
export function Tone({rows}){
  const history=rows.filter(m=>m.role==="user").map(m=>m.tone??0)
  const now=history.at(-1)||0
  const worse=now>=3&&now>history.at(-2)
  return <details className="advice"><summary title="Ориентир по словам, а не диагноз">{worse?"⚠ Тон ухудшился · ":"Тон · "}{classes[now]}</summary>
    <p>✧ — оценка ИИ, без значка — по словам клиента. Это подсказка, возможна ошибка.</p>
    <p>{history.slice(-5).map(x=>classes[x]).join(" → ")}</p>
    {now>=3&&<p>Уточните проблему без спора. «Понимаю, что ситуация неприятная. Давайте проверим, на каком шаге возникла проблема».</p>}
  </details>
}
