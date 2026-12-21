# Decard UI/UX — handoff для агента

## Цель
Сохранить цельный тёмно-фиолетовый визуальный язык, арт карт и короткие событийные анимации Decard. Улучшить читаемость, адаптивность, сенсорное управление и обратную связь без редизайна ради редизайна. Не менять правила, RNG, GameState, каталог и серверную авторитетность.

## Where things are
- `D:\projects\card_AI\Card AI play\AGENTS.md` — обязательные правила проекта.
- `D:\projects\card_AI\Card AI play\client\index.html` — экраны и диалоги.
- `D:\projects\card_AI\Card AI play\client\client.js` — состояние, Intent, reconnect, рендеринг.
- `D:\projects\card_AI\Card AI play\client\anim.js` — дискретные события и анимации.
- `D:\projects\card_AI\Card AI play\client\style.css` и `client\visual.css` — каскад, breakpoints, компоненты.

## What we decided
**P0 — устранить подтверждённые дефекты.** Унифицировать каскад галереи на ширинах 851–1000 px: при 863 px правая панель после выбора занимает 430 px, но её кнопка закрытия скрыта; до выбора пустует около 410 px. Исправить конфликт поздних базовых правил `visual.css` с media-правилами `style.css`.

Дать плееру компактный/docked-режим и безопасную зону: при 863×908 он имеет 410×62 px и перекрывает выбор колоды, продолжение матча и нижние карты. Устранить горизонтальный clipping руки: при 390×844 четвёртая карта выходит за экран примерно на 18 px, `#myBoard.right=391.09`. Сенсорные цели приблизить к 44×44 px; текущие 34×36 px формально выше WCAG AA 24 px, но неудобны для touch.

**P1 — сделать взаимодействие и события объяснимыми.** Перенести доступность карт галереи (`role=button`, Enter/Space, accessible name) в матч; добавить явный touch-просмотр карты вместо только `mouseover` с задержкой 500 мс. Сохранить отмену выбора цели без Intent.

Добавить постоянный компактный журнал с различением действий, боя и эффектов, используя существующие server actions/`diffStates`; имена карт могут открывать inspector. Snapshot при reconnect остаётся первичным, старая история не анимируется повторно. Сохранить текущие длительности (`play=320`, `summon=360`, `lunge=340`, `death=345` мс), reduce motion/flash/shake; не добавлять hit-stop и постоянную тряску.

**P2 — развить коллекцию и личный кабинет.** Добавить фильтры маны, типа/класса, владения и компактный вид. Сейчас профиль — только шапка и строка рейтинга/партий/побед; нужен спокойный экран с рейтингом, W/L, текущей колодой и последними PvP/bot-матчами исключительно из серверных данных.

## What the research showed
- [Hearthstone card library](https://hearthstone.blizzard.com/ru-ru/cards): в живом DOM — 1323 карты, фильтры маны 0–10+, поиск, группировка по классу, режимы карты/таблица.
- [Cockatrice message log](https://github.com/Cockatrice/Cockatrice/blob/master/cockatrice/src/game_graphics/log/message_log_widget.cpp): события подключены сигналами; журнал различает ходы/фазы, скрывает непубличные карты и связывает названия через `card://` с popup.
- [MTG Arena](https://magic.wizards.com/en/mtgarena): документированы аватары, рубашки и фильтрация колод; [Chess.com history](https://support.chess.com/en/articles/8598090-how-do-i-view-my-own-games) — фильтруемый архив матчей.
- [WAI button](https://www.w3.org/WAI/ARIA/apg/patterns/button/), [dialog](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/) и [WCAG target size](https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html): Enter/Space, focus management, 24 px AA и 44 px Enhanced. Настройки Decard уже в основном корректно удерживают и возвращают фокус.

## Up to you
Выбрать компоновку журнала и профиля, определить необходимость серверного endpoint истории. Отдельно вручную проверить auth screen, реальные анимации боя/гибели и reconnect на живом сервере: аудит не отправлял Intent и не менял матч.
