async function checkTab() {
  const [tab] = await chrome.tabs.query({active:true,currentWindow:true});
  if (!tab?.url || new URL(tab.url).origin !== 'https://www.avito.ru') {
    return 'Для проверки нужна открытая вкладка www.avito.ru с результатами поиска.';
  }
  const [frame] = await chrome.scripting.executeScript({
    target:{tabId:tab.id}, func:inspectCards
  });
  const result = frame.result;
  if (result.stop) return 'Остановлено. Обнаружена проверка доступа или форма входа.';
  return [
    'Карточек в разметке: ' + result.cards,
    'С ID: ' + result.ids,
    'С ценой в рублях: ' + result.prices,
    'Уникальных ID с ценой: ' + result.pairs,
    'Конфликтующих ID: ' + result.conflicts,
    '',
    result.pairs ? 'Поля доступны на этой странице. Повторная проверка не выполнялась.'
                 : 'Подходящих пар нет. Это не доказывает отсутствие объявлений.'
  ].join('\n');
}
const output = document.getElementById('result');
checkTab().then(text => {output.textContent = text;})
  .catch(() => {output.textContent = 'Проверка недоступна. Доступ к вкладке не получен или вкладка изменилась.';});
