'use strict';

/* ============================================================
   Прототип Telegram Mini App «Планировщик путешествий»
   Статичный макет (spec.md §10): ванильный JS без зависимостей.
   Все данные захардкожены ниже — в реальном приложении они
   приходят от ИИ через API (см. §5.4 spec.md).
   ============================================================ */

/* ---------- Демо-данные: концепты и маршруты ---------- */

// Слоты дня в фиксированном порядке: утро / день / вечер.
const SLOT_META = [
  { icon: '🌅', label: 'Утро' },
  { icon: '☀️', label: 'День' },
  { icon: '🌙', label: 'Вечер' },
];

const CONCEPTS = [
  {
    id: 'istanbul',
    title: 'Стамбул: мост между Европой и Азией',
    place: 'Турция · Стамбул',
    emoji: '🕌',
    photoClass: 'ph--istanbul',
    why: 'Виза не нужна, прямые рейсы и приятный для рубля курс: город совмещает музеи мирового уровня, базары и вид на Босфор. Под ваши интересы «архитектура + гастрономия» подходит идеально.',
    budget: '~70–90 тыс ₽',
    season: 'Апрель–июнь и сентябрь–октябрь',
    days: [
      {
        note: null,
        slots: [
          { title: 'Голубая мечеть и площадь Султанахмет', desc: 'Ранний вход до толп: минареты, изразцы и вид на Айя-Софию через площадь.', cost: 0 },
          { title: 'Айя-София', desc: 'Главная жемчужина города: мозаики VI века и гигантский купол. Аудиогид экономит час у очереди.', cost: 2500 },
          { title: 'Ужин с видом на Босфор', desc: 'Рыбный ресторан в Каракёе: балык-экмек и чай с видом на огни моста.', cost: 3000 },
        ],
      },
      {
        note: 'Купить Museum Pass в первый день — экономит и время, и деньги.',
        slots: [
          { title: 'Дворец Топкапы', desc: 'Резиденция султанов: сокровищница, гарем и терраса с видом на Мраморное море.', cost: 3000 },
          { title: 'Археологический музей и парк Гюльхане', desc: 'Коллекция от античности до османов, затем передышка под платанами первого городского парка.', cost: 1500 },
          { title: 'Сулеймание на закате', desc: 'Купол работы архитектора Синана и панорама Золотого Рога с террасы кофейни за мечетью.', cost: 1200 },
        ],
      },
      {
        note: null,
        slots: [
          { title: 'Круиз по Босфору', desc: 'Паром из Эминоню вверх по проливу: крепость Румели, виллы и мосты между двумя континентами.', cost: 800 },
          { title: 'Ортакёй и кумпир', desc: 'Колоритный квартал у первого моста: легендарная картошка кумпир и фото под мечетью Ортакёй.', cost: 1000 },
          { title: 'Вечер в Бешикташе', desc: 'Уличная еда, чай в тюльпане и самая живая площадь города.', cost: 2000 },
        ],
      },
      {
        note: null,
        slots: [
          { title: 'Гранд-базар', desc: 'Один из старейших рынков мира: керамика, ковры и торг как спорт.', cost: 0 },
          { title: 'Египетский базар', desc: 'Пряности, рахат-лукум и дегустация пахлавы у залива Золотой Рог.', cost: 1200 },
          { title: 'Хаммам и отдых', desc: 'Классическая парная: пилинг, пена и час абсолютной тишины после базаров.', cost: 3500 },
        ],
      },
      {
        note: null,
        slots: [
          { title: 'Галатская башня', desc: 'Панорама 360° со средневековой башни — лучше приходить сразу к открытию.', cost: 1800 },
          { title: 'Истикляль и Каракёй', desc: 'Пешеходная улица, ретро-трамвай и кофейни модного Каракёя.', cost: 1500 },
          { title: 'Ужин мезе и живая музыка', desc: 'Таверна с закусками мезе, ракы и живой музыкой — как в старом Стамбуле.', cost: 4000 },
        ],
      },
      {
        note: null,
        slots: [
          { title: 'Паром на Бююкаду', desc: 'Принцевы острова без машин: сосны, особняки и велосипеды вместо автомобилей.', cost: 500 },
          { title: 'Вело-маршрут вокруг острова', desc: 'Кольцо около 12 км со смотровой у монастыря Айос-Йоргос и купанием у каменных пляжей.', cost: 1200 },
          { title: 'Ужин в Кадыкёе', desc: 'Возвращение на азиатскую сторону: рыбные лавки, бары и вечерняя набережная.', cost: 2500 },
        ],
      },
      {
        note: null,
        slots: [
          { title: 'Кофейня в Балате', desc: 'Кофе по-турецки среди разноцветных фасадов старого еврейского квартала.', cost: 700 },
          { title: 'Рынок Кадыкёй и сувениры', desc: 'Финальный шопинг: оливковое масло, пахлава и мозаичные лампы перед дорогой.', cost: 2000 },
          { title: 'Прощальный закат на Галатском мосту', desc: 'Рыбаки, чай в стакане-тюльпане и огни города на прощание.', cost: 800 },
        ],
      },
    ],
    replaceOffer: {
      title: 'Дворец Долмабахче',
      desc: 'Барочный дворец султанов на берегу Босфора: парадные залы и одна из самых больших богемских люстр в мире.',
      cost: 3000,
      why: 'заменяет музей в помещении на прогулку у воды — в хорошую погоду приятнее, и это ещё одна, «европейская» сторона города.',
    },
    pool: [
      { slot: 'morning', title: 'Рынок Спайс рано утром', desc: 'Запахи шафрана до наплыва туристов и завтрак «симит + сыр» у залива.', cost: 600 },
      { slot: 'morning', title: 'Паром вдоль Золотого Рога', desc: 'Короткий городской маршрут Эйюп–Эминоню: пирсы, чайки и панорама старого города.', cost: 500 },
      { slot: 'day', title: 'Музей мозаик и базар Араста', desc: 'Византийские мозаики Большого дворца и тихий рынок у Айя-Софии.', cost: 1200 },
      { slot: 'day', title: 'Парк Миниатюрк', desc: 'Все достопримечательности Турции в миниатюре — забавно и фотогенично.', cost: 1000 },
      { slot: 'evening', title: 'Рофт-бар в Каракёе', desc: 'Коктейль с видом на Галатскую башню в вечерней подсветке.', cost: 2500 },
      { slot: 'evening', title: 'Паром Ускюдар–Эминоню на закате', desc: 'Самый красивый маршрут городского парома по цене билета на чай.', cost: 300 },
    ],
  },
  {
    id: 'georgia',
    title: 'Грузия: горы, вино и гостеприимство',
    place: 'Грузия · Тбилиси, Мцхета, Казбеги',
    emoji: '🏔',
    photoClass: 'ph--georgia',
    why: 'Виза не нужна, а горы, вино и застолья стоят заметно дешевле Европы. Маршрут сочетает город, Военно-Грузинскую дорогу и дегустации — ровно под ваши интересы.',
    budget: '~60–85 тыс ₽',
    season: 'Май–октябрь',
    days: [
      {
        note: null,
        slots: [
          { title: 'Прогулка по Старому городу', desc: 'Серные бани Абанотубани, водопад в ущелье Легвтахи и деревянные балконы Сололаки.', cost: 0 },
          { title: 'Канатка на Нарикалу', desc: 'Крепость IV века и лучшая панорама города; спуск к реке Мтквари пешком.', cost: 600 },
          { title: 'Ужин с грузинским многоголосием', desc: 'Хинкали, хачапури по-аджарски и живое пение в семейном ресторане.', cost: 2500 },
        ],
      },
      {
        note: null,
        slots: [
          { title: 'Дезертирский рынок', desc: 'Специи, чурчхела, сыр и фрукты — главный гастрономический рынок города.', cost: 800 },
          { title: 'Музей Грузии и серные бани', desc: 'Золото Колхиды в музее, после — классическая серная баня с пилингом.', cost: 1800 },
          { title: 'Фуникулёр на Черепашье озеро', desc: 'Закат над городом и вечерняя прогулка вокруг озера.', cost: 900 },
        ],
      },
      {
        note: null,
        slots: [
          { title: 'Мцхета и Джвари', desc: 'Древняя столица: собор Светицховели и монастырь Джвари над слиянием двух рек.', cost: 1200 },
          { title: 'Дегустация в винодельне', desc: 'Квеври-вино прямо из амфор с рассказом винодела о грузинской технологии.', cost: 2000 },
          { title: 'Вечерний проспект Руставели', desc: 'Прогулка по главному проспекту и ужин с домашним вином.', cost: 1800 },
        ],
      },
      {
        note: null,
        slots: [
          { title: 'Военно-Грузинская дорога', desc: 'Крепость Ананури и бирюзовая вода Жинвальского водохранилища по пути в горы.', cost: 1500 },
          { title: 'Гергетская церковь у Казбеги', desc: 'Подъём к церкви XIV века под ледником Казбек (внедорожник из Степанцминды).', cost: 2500 },
          { title: 'Ночь в Степанцминде', desc: 'Ужин с горным сыром и вид на Казбек на закате.', cost: 2000 },
        ],
      },
      {
        note: null,
        slots: [
          { title: 'Сигнаги и Алазанская долина', desc: 'Город свадеб с итальянским настроением и видом на виноградники Кахетии.', cost: 1500 },
          { title: 'Обед в семейной винодельне', desc: 'Хлеб из печи, сыры и амфорное вино в семейной марани.', cost: 2200 },
          { title: 'Свободный вечер в Тбилиси', desc: 'Финальный шопинг и прощальный ужин на берегу Мтквари.', cost: 2000 },
        ],
      },
      {
        note: null,
        slots: [
          { title: 'Завтрак у моста Мира', desc: 'Последний хачапури и прогулка вдоль реки через современный Тбилиси.', cost: 800 },
          { title: 'Сухой мост и блошиный рынок', desc: 'Ретро-находки: кувшины, кинжалы и пластинки в подарок.', cost: 1500 },
          { title: 'Трансфер в аэропорт', desc: 'Забрать чурчхелу в дорогу и вылет домой.', cost: 1500 },
        ],
      },
    ],
    replaceOffer: {
      title: 'Fabrika и Сухой мост',
      desc: 'Крафтовый двор Fabrika с кофе и стрит-артом, затем блошиный рынок у Сухого моста.',
      cost: 1200,
      why: 'показывает современный Тбилиси вместо ещё одного музея — если хочется увидеть город молодым и креативным.',
    },
    pool: [
      { slot: 'morning', title: 'Утро в Абанотубани', desc: 'Кофе у серных бань и подъём по улочкам к водопаду Легвтахи.', cost: 500 },
      { slot: 'morning', title: 'Сионский собор и мост Мира', desc: 'Главный собор Тбилиси и стеклянный мост над Мтквари.', cost: 0 },
      { slot: 'day', title: 'Мастер-класс по хачапури', desc: 'Короткий урок у пекаря из Сололаки: лепим и печём самим.', cost: 1500 },
      { slot: 'day', title: 'Ботанический сад', desc: 'Оазис ущелья за Нарикалой: водопад и мостики в тени платанов.', cost: 700 },
      { slot: 'evening', title: 'Кахетинская таверна', desc: 'Мцвади на углях и домашнее вино из квеври в центре города.', cost: 2200 },
      { slot: 'evening', title: 'Вечер в парке Рике', desc: 'Фонтаны, уличные музыканты и вид на подсвеченную крепость.', cost: 800 },
    ],
  },
  {
    id: 'sochi',
    title: 'Сочи: море и горы в одной поездке',
    place: 'Россия · Сочи, Красная Поляна',
    emoji: '🌴',
    photoClass: 'ph--sochi',
    why: 'Не нужен загранпаспорт, а море и горы Красной Поляны — в одной поездке. Бюджет гибкий: легко уложиться дешевле за счёт столовых и городских пляжей.',
    budget: '~45–70 тыс ₽',
    season: 'Июнь–сентябрь (море), декабрь–март (горы)',
    days: [
      {
        note: null,
        slots: [
          { title: 'Центр и набережная', desc: 'Морвокзал, скульптуры и первый выход к морю.', cost: 0 },
          { title: 'Дендрарий', desc: 'Парк с субтропиками и канаткой с видом на город и море.', cost: 1200 },
          { title: 'Ужин на набережной', desc: 'Черноморская барабуля и домашнее вино у воды.', cost: 2500 },
        ],
      },
      {
        note: null,
        slots: [
          { title: 'Подъём на Роза Пик', desc: 'Канатка на 2320 м: вершины хребта Аибга и вид на море в ясную погоду.', cost: 2500 },
          { title: 'Обед в горах и прогулка', desc: 'Кафе на плато и тропы по альпийским лугам Роза Хутора.', cost: 2000 },
          { title: 'Вечер у моря', desc: 'Возвращение в город: пляж и закат после гор.', cost: 0 },
        ],
      },
      {
        note: null,
        slots: [
          { title: 'Олимпийский парк', desc: 'Стадион «Фишт», Аллея чемпионов и велопрогулка по форумам.', cost: 1000 },
          { title: 'Пляж в Имеретинке', desc: 'Море и обед в кафе у набережной Нижнеимеретинской.', cost: 1500 },
          { title: 'Поющие фонтаны', desc: 'Вечернее шоу фонтанов под музыку у стадиона.', cost: 0 },
        ],
      },
      {
        note: null,
        slots: [
          { title: 'Агурские водопады', desc: 'Тропа через лес к водопаду и смотровой на Орлиных скалах.', cost: 800 },
          { title: 'Обед в адыгской кухне', desc: 'Халюжи с сыром и шашлык у реки.', cost: 1800 },
          { title: 'Вечер на Навагинской', desc: 'Пешеходная улица с музыкантами и мороженым.', cost: 1000 },
        ],
      },
      {
        note: null,
        slots: [
          { title: 'Рынок и сувениры', desc: 'Южные фрукты, орехи и кавказские специи в дорогу.', cost: 1200 },
          { title: 'Пляж и прощальное море', desc: 'Спокойное море и обед с видом на горизонт.', cost: 1500 },
          { title: 'Сборы и трансфер', desc: 'Аэропорт или вокзал — дорога домой.', cost: 1500 },
        ],
      },
    ],
    replaceOffer: {
      title: 'Скайпарк AJ Hackett',
      desc: 'Самый длинный подвесной мост России над каньоном Ахцу: виды на ущелье и реку с высоты.',
      cost: 2500,
      why: 'добавит адреналина, если горы и пляж уже были — точный вариант под интерес «активный отдых».',
    },
    pool: [
      { slot: 'morning', title: 'Утренний пляж', desc: 'Море до жары: купание и кофе у берега.', cost: 0 },
      { slot: 'morning', title: 'Маяк и парк Ривьера', desc: 'Старый морской маяк и роща платанов в самом известном парке города.', cost: 0 },
      { slot: 'day', title: '33 водопада', desc: 'Экскурсия в ущелье Джегош: каскады среди самшитового леса.', cost: 1500 },
      { slot: 'day', title: 'Сочи Автодром', desc: 'Трасса Формулы-1: прогулка по гоночному треку на велосипеде.', cost: 1200 },
      { slot: 'evening', title: 'Вечерняя Красная Поляна', desc: 'Гирлянды Роза Хутора и ужин с видом на огни канаток.', cost: 2000 },
      { slot: 'evening', title: 'Прогулка на катере', desc: 'Часовой выход в открытое море от Морвокзала.', cost: 1800 },
    ],
  },
];

/* ---------- Состояние прототипа ---------- */

const state = {
  conceptId: 'istanbul',
  day: 0,
};

const SURVEY_TOTAL = 7;
let surveyStep = 1;

const THEME_KEY = 'miniapp-theme';

const $ = (sel, root = document) => root.querySelector(sel);

const concept = () => CONCEPTS.find((c) => c.id === state.conceptId) || CONCEPTS[0];

const esc = (s) => String(s).replace(/[&<>"']/g, (ch) => (
  { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]
));

const fmtCost = (n) => (n > 0 ? `~${n.toLocaleString('ru-RU')} ₽` : 'бесплатно');

/* ---------- Тема (localStorage + prefers-color-scheme) ---------- */

function applyTheme(t) {
  document.documentElement.dataset.theme = t;
}

function initTheme() {
  let saved = null;
  try { saved = localStorage.getItem(THEME_KEY); } catch (e) { /* file:// может быть строгим */ }
  applyTheme(saved || (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
}

function toggleTheme() {
  const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
  applyTheme(next);
  try { localStorage.setItem(THEME_KEY, next); } catch (e) { /* игнорируем */ }
}

/* ---------- Навигация между экранами ---------- */

function showScreen(id) {
  document.querySelectorAll('.screen').forEach((s) => {
    s.classList.toggle('is-active', s.id === id);
  });
  closeModal();
  $('#phone').scrollTop = 0;
}

function openModal() {
  renderEdit();
  $('#screen-edit').hidden = false;
}

function closeModal() {
  $('#screen-edit').hidden = true;
}

/* ---------- Тост ---------- */

let toastTimer = null;

function toast(msg) {
  const el = $('#toast');
  el.textContent = msg;
  el.hidden = false;
  el.classList.add('is-show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    el.classList.remove('is-show');
    el.hidden = true;
  }, 2200);
}

/* ---------- 02: анкета ---------- */

function renderSurvey() {
  document.querySelectorAll('.survey-step').forEach((st) => {
    st.hidden = Number(st.dataset.step) !== surveyStep;
  });
  $('#survey-progress-label').textContent = `Шаг ${surveyStep} из ${SURVEY_TOTAL}`;
  const bar = $('#survey-progress');
  bar.setAttribute('aria-valuenow', String(surveyStep));
  $('#survey-progress-fill').style.width = `${Math.round((surveyStep / SURVEY_TOTAL) * 100)}%`;
  $('#survey-next').textContent = surveyStep === SURVEY_TOTAL
    ? '✨ Подобрать варианты'
    : 'Далее →';
}

function handleChip(chip) {
  const group = chip.closest('.chips');
  if (!group) return;
  if (group.hasAttribute('data-multi')) {
    chip.classList.toggle('chip--selected');
    return;
  }
  group.querySelectorAll('.chip').forEach((c) => {
    c.classList.toggle('chip--selected', c === chip);
  });
}

/* ---------- 03: карточки концептов ---------- */

function renderResults() {
  $('#results-rail').innerHTML = CONCEPTS.map((c) => `
    <article class="concept-card">
      <div class="concept-photo ${c.photoClass}" role="img" aria-label="${esc(c.title)}"><span aria-hidden="true">${c.emoji}</span></div>
      <div class="concept-body">
        <h3>${esc(c.title)}</h3>
        <p class="concept-place muted">${esc(c.place)}</p>
        <p class="concept-why">${esc(c.why)}</p>
        <div class="concept-badges">
          <span class="badge badge--budget">💰 ${esc(c.budget)} (оценка)</span>
          <span class="badge badge--season">🗓 ${esc(c.season)}</span>
        </div>
        <button class="btn btn--primary" type="button" data-concept="${c.id}">📅 Выбрать</button>
      </div>
    </article>`).join('');
}

function selectConcept(id) {
  const c = CONCEPTS.find((x) => x.id === id);
  if (c) {
    state.conceptId = c.id;
    state.day = 0;
  }
  renderItinerary();
  showScreen('screen-itinerary');
}

/* ---------- 04: маршрут по дням ---------- */

function renderItinerary() {
  const c = concept();
  $('#itin-concept').textContent = c.place;
  $('#itin-days').textContent = `${c.days.length} дней · все расходы ниже — оценка`;

  $('#day-tabs').innerHTML = c.days.map((d, i) => `
    <button class="tab${i === state.day ? ' tab--active' : ''}" type="button" data-day="${i}">День ${i + 1}</button>`).join('');

  const activeTab = $('#day-tabs').children[state.day];
  if (activeTab && activeTab.scrollIntoView) {
    activeTab.scrollIntoView({ block: 'nearest', inline: 'center' });
  }

  renderDay();

  $('#trip-budget').innerHTML = `Бюджет поездки: <b>${esc(c.budget)}</b> <span class="muted">(оценка)</span>`;
}

function renderDay() {
  const day = concept().days[state.day];
  const sum = day.slots.reduce((acc, s) => acc + s.cost, 0);

  const slots = day.slots.map((s, i) => {
    const m = SLOT_META[i];
    return `
      <div class="slot">
        <div class="slot__icon" aria-hidden="true">${m.icon}</div>
        <div class="slot__body">
          <div class="slot__label">${m.label}</div>
          <div class="slot__card">
            <h4>${esc(s.title)}</h4>
            <p class="slot__desc">${esc(s.desc)}</p>
            <span class="cost">${fmtCost(s.cost)}</span>
          </div>
        </div>
      </div>`;
  }).join('');

  const note = day.note
    ? `<div class="day-note">📝 <b>Заметка:</b> ${esc(day.note)}</div>`
    : '';

  $('#day-content').innerHTML = slots + note + `
    <div class="day-total">💰 Ориентировочные расходы за день: <b>${fmtCost(sum)}</b> <span class="muted">(оценка)</span></div>`;
}

// Демо-«перегенерация»: подставляем случайные пункты из банка идей концепта.
function regenDay() {
  const day = concept().days[state.day];
  ['morning', 'day', 'evening'].forEach((slotKey, i) => {
    const options = concept().pool.filter((p) => p.slot === slotKey);
    if (!options.length) return;
    const pick = options[Math.floor(Math.random() * options.length)];
    day.slots[i] = { title: pick.title, desc: pick.desc, cost: pick.cost };
  });
}

/* ---------- 05: модалка редактирования ---------- */

function renderEdit() {
  const c = concept();
  const day = c.days[state.day];
  const current = day.slots[1]; // слот «☀️ День»
  const alt = c.replaceOffer;

  $('#edit-title').textContent = `✏️ Редактирование · День ${state.day + 1}`;

  $('#edit-current').innerHTML = `
    <div class="slot__card">
      <h4>${esc(current.title)}</h4>
      <p class="slot__desc">${esc(current.desc)}</p>
      <span class="cost">${fmtCost(current.cost)}</span>
    </div>`;

  $('#edit-alt').innerHTML = `
    <div class="slot__card slot__card--alt">
      <h4>${esc(alt.title)}</h4>
      <p class="slot__desc">${esc(alt.desc)}</p>
      <span class="cost">${fmtCost(alt.cost)}</span>
      <p class="why"><b>Почему подходит:</b> ${esc(alt.why)}</p>
    </div>`;

  const noteInput = $('#edit-note');
  noteInput.value = day.note || '';
  $('#note-area').classList.toggle('hidden', !day.note);
}

/* ---------- Глобальная обработка кликов ---------- */

document.addEventListener('click', (e) => {
  const themeBtn = e.target.closest('.theme-toggle');
  if (themeBtn) { toggleTheme(); return; }

  const nav = e.target.closest('[data-nav]');
  if (nav) {
    const id = nav.getAttribute('data-nav');
    if (id === 'screen-edit') openModal();
    else showScreen(id);
    return;
  }

  if (e.target.closest('[data-close-modal]')) { closeModal(); return; }

  const tab = e.target.closest('[data-day]');
  if (tab) {
    state.day = Number(tab.getAttribute('data-day'));
    renderItinerary();
    return;
  }

  const conceptBtn = e.target.closest('[data-concept]');
  if (conceptBtn) { selectConcept(conceptBtn.getAttribute('data-concept')); return; }

  const chip = e.target.closest('.chip');
  if (chip) { handleChip(chip); return; }

  if (e.target.closest('[data-demo-toast]')) {
    toast('Демо-карточка: данные захардкожены');
  }
});

document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && !$('#screen-edit').hidden) closeModal();
});

/* ---------- Кнопки анкеты и модалки (статичные, bind один раз) ---------- */

$('#survey-next').addEventListener('click', () => {
  if (surveyStep < SURVEY_TOTAL) {
    surveyStep += 1;
    renderSurvey();
  } else {
    showScreen('screen-results');
  }
});

$('#survey-prev').addEventListener('click', () => {
  if (surveyStep > 1) {
    surveyStep -= 1;
    renderSurvey();
  } else {
    showScreen('screen-home');
  }
});

$('#btn-other-day').addEventListener('click', () => {
  regenDay();
  renderItinerary();
  toast('День обновлён из демо-банка идей');
});

$('#btn-replace').addEventListener('click', () => {
  const alt = concept().replaceOffer;
  concept().days[state.day].slots[1] = { title: alt.title, desc: alt.desc, cost: alt.cost };
  closeModal();
  renderItinerary();
  toast('Пункт заменён (демо)');
});

$('#btn-note-toggle').addEventListener('click', () => {
  $('#note-area').classList.toggle('hidden');
  $('#edit-note').focus();
});

$('#btn-save-note').addEventListener('click', () => {
  const value = $('#edit-note').value.trim();
  concept().days[state.day].note = value || null;
  closeModal();
  renderItinerary();
  toast(value ? 'Заметка сохранена' : 'Заметка удалена');
});

$('#btn-regen').addEventListener('click', () => {
  regenDay();
  closeModal();
  renderItinerary();
  toast('День перегенерирован (демо)');
});

/* ---------- Инициализация ---------- */

initTheme();
renderSurvey();
renderResults();
renderItinerary();
