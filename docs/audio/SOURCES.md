# Звуки Decard: источники и локальный плейлист

## Что входит в клиент

Активный набор — **Circuit** из предоставленного пользователем `Decard-SFX.zip`.
В `client/assets/audio/sfx/circuit/` находятся 11 WAV-файлов: 44,1 кГц, 16 бит,
моно. Они назначены на 15 событий в `client/assets/audio/manifest.js`; прежние OGG
сохранены в родительском каталоге как архив, но production-манифест их не использует.
Фоновых композиций и музыкальных заглушек в проекте нет.

README архива не содержит отдельной лицензии или внешнего источника набора; они здесь
не выдумываются. Целостность и формат всех 11 WAV проверены при подключении.

| События Decard | Файл Circuit |
|---|---|
| `play`, `summon` | `place.wav` |
| `attack` | `swing.wav` |
| `damage` | `hit.wav` |
| `hero_damage` | `heavy.wav` |
| `buff`, `spell` | `spell.wav` |
| `death` | `break.wav` |
| `draw` | `draw.wav` |
| `turn`, `match_start` | `turn.wav` |
| `ui`, `error` | `click.wav` |
| `victory` | `victory.wav` |
| `defeat` | `defeat.wav` |

## Архивные OGG-файлы

Прежние 15 OGG взяты из работ Kenney Vleugels (Kenney.nl) под лицензией
**Creative Commons Zero 1.0 (CC0)**. Указание автора не обязательно, но сохранено
здесь для прослеживаемости. Лицензии были прочитаны и на страницах загрузки, и в
файлах `License.txt` внутри архивов; CRC архивов и OGG-заголовки выбранных файлов
проверены при извлечении.

Лицензия: https://creativecommons.org/publicdomain/zero/1.0/

### Casino Audio 1.1

Страница и архив:
https://opengameart.org/content/54-casino-sound-effects-cards-dice-chips
https://opengameart.org/sites/default/files/kenney_casino-audio.zip

| Файл Decard | Исходный файл в `Audio/` |
|---|---|
| `play.ogg` | `card-place-1.ogg` |
| `summon.ogg` | `card-slide-1.ogg` |
| `attack.ogg` | `card-shove-1.ogg` |
| `damage.ogg` | `chip-lay-1.ogg` |
| `hero_damage.ogg` | `chips-collide-4.ogg` |
| `draw.ogg` | `card-slide-4.ogg` |

### Interface Sounds 1.0

Страница и архив:
https://opengameart.org/content/interface-sounds
https://opengameart.org/sites/default/files/kenney_interfaceSounds.zip

| Файл Decard | Исходный файл в `Audio/` |
|---|---|
| `ui.ogg` | `click_001.ogg` |
| `error.ogg` | `error_001.ogg` |
| `turn.ogg` | `bong_001.ogg` |
| `buff.ogg` | `glass_001.ogg` |
| `spell.ogg` | `confirmation_004.ogg` |
| `death.ogg` | `scratch_001.ogg` |

### 85 Short Music Jingles

Используются только как короткие событийные заставки, не как фоновая музыка.

Страница и архив:
https://opengameart.org/content/85-short-music-jingles
https://opengameart.org/sites/default/files/jingleSounds_Kenney.zip

| Файл Decard | Исходный файл в `OGG/` |
|---|---|
| `match_start.ogg` | `jingles_STEEL/jingles_STEEL00.ogg` |
| `victory.ogg` | `jingles_SAX/jingles_SAX00.ogg` |
| `defeat.ogg` | `jingles_SAX/jingles_SAX10.ogg` |

## Как добавить свои саундтреки

1. Скопируйте композиции в `client/assets/audio/music/`. Рекомендуются MP3 или OGG;
   фактическая поддержка формата зависит от браузера/WebView2. Имена файлов лучше
   задавать латиницей без пробелов.
2. Откройте `client/assets/audio/manifest.js` и добавьте по одной записи на трек:

```js
music: [
  { title: "Моя первая композиция", file: "assets/audio/music/track-01.mp3" },
  { title: "Ночной стол", file: "assets/audio/music/night-table.ogg" },
],
```

3. Перезапустите клиент или обновите страницу. Порядок записей — порядок плейлиста.
   После добавления файлов в production-манифест следует изменить версию в
   `assets/audio/manifest.js?v=...` внутри `client/index.html`, чтобы кэш не оставил
   прежний список.

Плеер не сканирует папку автоматически: статический HTTP-клиент использует только
явный манифест. Пустой массив `music` — рабочее состояние, а не ошибка. Во время
разработки проверку можно выполнить командой `node client/tests/audio_test.js`;
production-проверка файлов относится к 15 SFX, пользовательские треки проверяются
вручную в плеере.

## Радио

Сетевое радио выключено по умолчанию и не создаёт запросов до явного разрешения в
настройках и нажатия Play. Потоки не проходят через игровой сервер; учётные данные,
cookies и API-ключи Decard им не передаются. После паузы выполняется новое
подключение к прямому эфиру, а не воспроизведение старого буфера. Ошибка показывается
как «Радио недоступно» и не переключает плеер на локальный трек автоматически.

Стартовый список AI.OnAir (домашняя страница: https://ai-onair.com/sender/?lang=en):

- **AI.OnAir — Main**:
  https://stream.novaporta.de/listen/ai.onair/radio.mp3
- **AI.OnAir — Chill Lounge**:
  https://stream.novaporta.de/listen/chill_lounge/radio.mp3

Оба URL 2026-12-16 ответили на HTTP-запрос диапазона и отдали аудиоданные. Это
проверка доступности адреса, а не гарантия непрерывной работы внешней службы или
проигрывания во всех браузерах. Ручная проверка эфира остаётся обязательной.

## Независимость от игры

`client/audio.js` получает уже вычисленные дискретные события клиента. Он не создаёт
Intent, не обращается к RNG, не меняет GameState, snapshot или протокол. Первый
snapshot/rejoin/duplicate отменяет только незавершённые короткие звуки; текущий трек
или радио продолжается. Музыка и радио приглушаются до 20% текущей громкости только
для начала матча, победы, ничьей и поражения.
